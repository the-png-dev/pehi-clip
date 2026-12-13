"""Analyse du contenu : passes locales fenêtrées, puis passe globale.

Un live de quatre heures ne part jamais en un seul appel. Chaque fenêtre
(~6 000 caractères, 90 s de recouvrement) est analysée séparément ; la passe
globale compare ensuite les candidats pour supprimer les doublons et garder
les meilleurs.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from ..ai import AiClient
from ..ai import mock as mock_engine
from ..config import SCORE_WEIGHTS, AiConfig, Settings
from ..errors import AiError
from ..i18n import tr
from ..models import Criteria, MomentCandidate, ResolvedMoment, Segment
from ..util import fmt_timecode
from . import prompts
from .select import dedupe, extend_moment, resolve_candidate

log = logging.getLogger("pehi.analyze")

StageCallback = Callable[[str], None]
ProgressCallback = Callable[[float, str], None]


@dataclass
class Window:
    index: int
    segments: list[Segment]

    @property
    def start(self) -> float:
        return self.segments[0].start

    @property
    def end(self) -> float:
        return self.segments[-1].end


def build_windows(
    segments: list[Segment], *, char_budget: int = 6000, overlap_s: float = 90.0
) -> list[Window]:
    """Découpe en blocs sans jamais couper un segment, avec chevauchement."""
    windows: list[Window] = []
    start = 0
    while start < len(segments):
        chars = 0
        end = start
        while end < len(segments) and (chars < char_budget or end == start):
            chars += len(segments[end].text) + 1
            end += 1
        chunk = segments[start:end]
        windows.append(Window(len(windows), chunk))
        if end >= len(segments):
            break
        cut_time = chunk[-1].end - overlap_s
        nxt = start
        while nxt < end and segments[nxt].start < cut_time:
            nxt += 1
        start = nxt if nxt > start else end - 1
    return windows


def _criteria_from_payload(raw: object) -> Criteria:
    if not isinstance(raw, dict):
        return Criteria()
    aliases = {
        "controverse": "controverse",
        "controversé": "controverse",
        "emotion": "emotion",
        "émotion": "emotion",
        "emotionnel": "emotion",
        "réactions": "reaction",
        "reactions": "reaction",
        "reaction": "reaction",
        "originality": "originality",
        "originalité": "originality",
        "autonomie": "autonomy",
        "autonomy": "autonomy",
        "informative": "informative",
        "informatif": "informative",
        "valeur informative": "informative",
    }
    values: dict[str, float] = {}
    for key, value in raw.items():
        target = aliases.get(str(key).strip().lower())
        if target is None:
            continue
        try:
            values[target] = float(value)
        except (TypeError, ValueError):
            continue
    return Criteria(**values)


def parse_candidates(payload: dict) -> list[MomentCandidate]:
    items = payload.get("moments")
    if not isinstance(items, list):
        return []
    candidates: list[MomentCandidate] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            candidate = MomentCandidate(
                title=str(item.get("title") or ""),
                description=str(item.get("description") or ""),
                category=item.get("category") or "autre",
                quote=str(item.get("quote") or ""),
                criteria=_criteria_from_payload(item.get("criteria")),
                justification=str(item.get("justification") or ""),
                standalone=bool(item.get("standalone", True)),
                context_before=str(item.get("context_before") or ""),
                context_after=str(item.get("context_after") or ""),
            )
        except ValueError:
            continue
        candidates.append(candidate)
    return candidates


def _analyze_window(
    client: AiClient,
    *,
    settings: Settings,
    project_title: str,
    window: Window,
    window_count: int,
) -> list[MomentCandidate]:
    max_local = max(2, min(6, settings.max_moments))
    user = prompts.build_window_prompt(
        project_title=project_title,
        window_index=window.index,
        window_count=window_count,
        start_clock=fmt_timecode(window.start),
        end_clock=fmt_timecode(window.end),
        transcript=prompts.build_transcript_lines(window.segments),
        max_moments=max_local,
        clip_max_s=settings.clip_max_s,
    )
    payload = client.chat_json(prompts.SYSTEM, user, max_tokens=2400, temperature=0.35)
    return parse_candidates(payload)


def _global_pass(
    client: AiClient,
    settings: Settings,
    candidates: list[ResolvedMoment],
) -> list[ResolvedMoment]:
    """Demande au modèle de dédupliquer et de réécrire les titres."""
    compact = []
    for index, item in enumerate(candidates):
        full_text = item.text or item.quote
        compact.append(
            {
                "id": index,
                "title": item.title,
                "quote_start": full_text[:180],
                "quote_end": full_text[-180:],
                "category": item.category,
                "score": item.score,
                "window": item.window_index,
                "criteria": item.criteria.model_dump(),
            }
        )
    user = prompts.build_global_prompt(
        candidates=compact, max_moments=settings.max_moments
    )
    payload = client.chat_json(prompts.SYSTEM, user, max_tokens=1600, temperature=0.2)
    items = payload.get("moments")
    if not isinstance(items, list) or not items:
        return candidates

    by_id = {index: item for index, item in enumerate(candidates)}
    selected: list[ResolvedMoment] = []
    chosen: set[int] = set()
    for item in items:
        if not isinstance(item, dict) or len(selected) >= settings.max_moments:
            continue
        try:
            index = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        moment = by_id.get(index)
        if moment is None or id(moment) in chosen:
            continue
        title = str(item.get("title") or "").strip()
        if title:
            moment.title = title[:90]
        justification = str(item.get("justification") or "").strip()
        if justification:
            moment.justification = justification[:320]
        selected.append(moment)
        chosen.add(id(moment))

    # Le modèle renvoie parfois moins d'identifiants que demandé. On complète
    # avec les meilleurs candidats déjà dédupliqués plutôt que de perdre des
    # passages importants.
    target = min(settings.max_moments, len(candidates))
    if len(selected) < target:
        covered = {moment.window_index for moment in selected}
        for moment in sorted(candidates, key=lambda item: item.score, reverse=True):
            if id(moment) in chosen:
                continue
            if moment.window_index >= 0 and moment.window_index in covered:
                continue
            selected.append(moment)
            chosen.add(id(moment))
            covered.add(moment.window_index)
            if len(selected) >= target:
                break
    return selected or candidates


def _head(text: str, limit: int = 700) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else f"{cleaned[:limit]}…"


def _tail(text: str, limit: int = 700) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else f"…{cleaned[-limit:]}"


def _completeness_items(
    moments: list[ResolvedMoment], segments: list[Segment]
) -> list[dict]:
    items: list[dict] = []
    for index, moment in enumerate(moments):
        before = " ".join(
            segment.text
            for segment in segments[max(0, moment.first_segment - 2) : moment.first_segment]
        ).strip()
        after = " ".join(
            segment.text
            for segment in segments[
                moment.last_segment + 1 : moment.last_segment + 4
            ]
        ).strip()
        passage = moment.text or moment.quote
        if len(passage) > 1400:
            passage = f"{passage[:700]} […] {passage[-700:]}"
        items.append(
            {
                "id": index,
                "title": moment.title,
                "category": moment.category,
                "passage": passage,
                "before": _tail(before),
                "after": _head(after),
            }
        )
    return items


def _apply_completeness(
    moments: list[ResolvedMoment],
    segments: list[Segment],
    settings: Settings,
    payload: dict,
) -> list[ResolvedMoment]:
    checks = payload.get("checks")
    if not isinstance(checks, list):
        return moments
    updated = {index: moment for index, moment in enumerate(moments)}
    dropped: set[int] = set()
    for item in checks:
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        moment = updated.get(index)
        if moment is None:
            continue
        add_before = str(item.get("add_before") or "").strip()[:1200]
        add_after = str(item.get("add_after") or "").strip()[:1200]
        if not add_before and not add_after:
            continue
        extended = extend_moment(
            moment,
            segments,
            settings,
            add_before=add_before,
            add_after=add_after,
        )
        if extended is None:
            log.warning(
                "passage %d écarté : la séquence complète dépasse le budget",
                index,
            )
            dropped.add(index)
        else:
            updated[index] = extended
    return [
        updated[index]
        for index in sorted(updated)
        if index not in dropped
    ]


def _completeness_pass(
    client: AiClient,
    settings: Settings,
    moments: list[ResolvedMoment],
    segments: list[Segment],
) -> list[ResolvedMoment]:
    """Demande au modèle de finir les séquences dont la chute manque."""
    items = _completeness_items(moments, segments)
    user = prompts.build_completeness_prompt(
        items=items, clip_max_s=settings.clip_max_s
    )
    payload = client.chat_json(prompts.SYSTEM, user, max_tokens=2600, temperature=0.1)
    return _apply_completeness(moments, segments, settings, payload)


def analyze(
    settings: Settings,
    *,
    project_title: str,
    segments: list[Segment],
    ai_config: AiConfig | None = None,
    on_stage: StageCallback | None = None,
    on_progress: ProgressCallback | None = None,
) -> list[ResolvedMoment]:
    if not segments:
        return []
    config = ai_config or settings.ai()

    def stage(message: str) -> None:
        if on_stage:
            on_stage(message)

    def progress(ratio: float, message: str) -> None:
        if on_progress:
            on_progress(max(0.0, min(1.0, ratio)), message)

    resolved: list[ResolvedMoment] = []

    if config.provider == "mock":
        stage(tr("progress.offline_analysis"))
        for position, candidate in enumerate(
            mock_engine.propose(segments, max_moments=settings.max_moments * 2)
        ):
            moment = resolve_candidate(candidate, segments, settings)
            if moment is not None:
                resolved.append(moment)
            progress((position + 1) / max(1, settings.max_moments * 2), tr("progress.offline_analysis"))
    else:
        client = AiClient(settings, config)
        windows = build_windows(
            segments,
            char_budget=settings.window_chars,
            overlap_s=settings.window_overlap_s,
        )
        stage(
            tr(
                "progress.analysis_windows_one"
                if len(windows) == 1
                else "progress.analysis_windows_many",
                n=len(windows),
            )
        )
        log.info(
            "analyse IA : %s fenêtres, modèle %s (%s)",
            len(windows),
            client.cfg.model,
            client.cfg.provider,
        )

        def run(window: Window) -> list[MomentCandidate]:
            return _analyze_window(
                client,
                settings=settings,
                project_title=project_title,
                window=window,
                window_count=len(windows),
            )

        errors: list[AiError] = []
        with ThreadPoolExecutor(max_workers=max(1, settings.ai_concurrency)) as pool:
            futures = [pool.submit(run, window) for window in windows]
            for done, future in enumerate(futures, start=1):
                window = windows[done - 1]
                try:
                    candidates = future.result()
                except AiError as exc:
                    log.error("fenêtre %s : %s", window.index, exc)
                    errors.append(exc)
                    progress(
                        done / len(windows),
                        f"Analyse — bloc {done}/{len(windows)} (échec)",
                    )
                    continue
                if not candidates:
                    log.warning("fenêtre %s : aucun passage proposé", window.index)
                unresolved = 0
                for candidate in candidates:
                    moment = resolve_candidate(candidate, segments, settings)
                    if moment is None:
                        unresolved += 1
                        continue
                    moment.window_index = window.index
                    resolved.append(moment)
                if unresolved:
                    log.info(
                        "fenêtre %s : %d proposition(s) non ancrée(s)",
                        window.index,
                        unresolved,
                    )
                progress(done / len(windows), tr("progress.analysis_block", done=done, total=len(windows)))

        if not resolved and errors:
            raise errors[0]
        if errors:
            log.warning("analyse partielle : %d bloc(s) en échec", len(errors))

        resolved = dedupe(resolved, hard_max_s=settings.clip_hard_max_s)
        if len(resolved) > settings.max_moments:
            stage(tr("progress.global_ranking"))
            try:
                resolved = _global_pass(client, settings, resolved)
            except AiError as exc:
                log.warning("passe globale ignorée (%s), classement local conservé", exc)
            progress(1.0, tr("progress.global_done"))

        resolved = dedupe(resolved, hard_max_s=settings.clip_hard_max_s)
        resolved.sort(key=lambda item: item.score, reverse=True)
        if len(resolved) > settings.max_moments:
            resolved = resolved[: settings.max_moments]

        if settings.ai_completeness_pass and resolved:
            stage(tr("progress.completeness"))
            try:
                resolved = _completeness_pass(client, settings, resolved, segments)
            except AiError as exc:
                log.warning("passe de complétude ignorée (%s)", exc)
            progress(1.0, tr("progress.completeness_done"))

    resolved = dedupe(resolved, hard_max_s=settings.clip_hard_max_s)
    resolved.sort(key=lambda item: item.score, reverse=True)
    if len(resolved) > settings.max_moments:
        resolved = resolved[: settings.max_moments]

    log.info(
        "analyse : %d moment(s) retenu(s), meilleur score %.1f",
        len(resolved),
        resolved[0].score if resolved else 0.0,
    )
    if config.provider != "mock":
        log.info(
            "IA : %d requête(s), %d tokens entrée, %d sortie",
            client.usage["requests"],
            client.usage["prompt_tokens"],
            client.usage["completion_tokens"],
        )
    return resolved


def criteria_total(criteria: Criteria) -> float:
    return round(
        sum(getattr(criteria, key) / 10.0 * weight for key, weight in SCORE_WEIGHTS.items()), 1
    )
