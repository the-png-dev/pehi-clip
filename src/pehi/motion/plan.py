"""Génération du script motion par l'IA (ou par le moteur hors-ligne)."""

from __future__ import annotations

import json
import logging
import re

from pydantic import ValidationError

from ..ai import AiClient
from ..config import AiConfig, Settings
from ..errors import AiError
from ..i18n import tr
from . import mock as mock_engine
from . import prompts
from .catalog import GROUNDS, TEMPLATES, TRANSITIONS
from .custom import validate_custom_script
from .models import (
    HEX_COLOR,
    MAX_DURATION_S,
    MAX_SCENE_S,
    MAX_SCENES,
    MIN_SCENE_S,
    MotionScript,
    validate_scene_code,
)
from .palettes import DEFAULT_PALETTE, PALETTES, palette_colors

log = logging.getLogger("pehi.motion.plan")

TEMPLATE_ALIASES = {
    "title": "kinetic_title",
    "kinetic": "kinetic_title",
    "kinetic-title": "kinetic_title",
    "headline": "kinetic_title",
    "logo": "brand",
    "brand_intro": "brand",
    "brand-intro": "brand",
    "lockup": "brand",
    "swap": "exchange",
    "alternates": "exchange",
    "list": "roll",
    "ticker": "roll",
    "number": "stat",
    "figure": "stat",
    "statistic": "stat",
    "passing": "passing_words",
    "passing-words": "passing_words",
    "flying_words": "passing_words",
    "words": "passing_words",
    "end": "end_card",
    "ending": "end_card",
    "end-card": "end_card",
    "outro": "end_card",
    "signature": "end_card",
    "code": "custom",
    "python": "custom",
    "py": "custom",
    "cinetic": "custom",
    "scene": "custom",
}

TRANSITION_ALIASES = {
    "hard": "cut",
    "none": "cut",
    "fade": "cut",
    "coarse": "resolution_cut",
    "resolution": "resolution_cut",
    "resolution-cut": "resolution_cut",
    "split": "seam",
    "open_seam": "seam",
    "front": "matte",
    "advancing_matte": "matte",
    "focus": "rack",
    "focus_pull": "rack",
}


def _clean(value: object, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit].strip()


def _clean_list(value: object, *, max_items: int, max_len: int) -> list[str]:
    if not isinstance(value, list):
        value = [value] if value else []
    out: list[str] = []
    for raw in value:
        item = _clean(raw, max_len)
        if item and item not in out:
            out.append(item)
    return out[:max_items]


def _clamp(value: object, low: float, high: float, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number != number:  # NaN
        return fallback
    return max(low, min(high, number))


def _resolve_palette(raw: object, palette_id: str) -> dict[str, str]:
    """Palette explicite du film prioritaire ; sinon celle proposée par l'IA."""
    chosen = palette_id.strip().lower() if palette_id else ""
    explicit = chosen in PALETTES
    base_id = chosen if explicit else DEFAULT_PALETTE
    colors: dict[str, str] = {}
    if isinstance(raw, dict):
        raw_colors = {
            key: str(raw.get(key) or "").strip()
            for key in ("ground", "ink", "accent")
            if HEX_COLOR.match(str(raw.get(key) or "").strip())
        }
        if not explicit:
            raw_id = str(raw.get("id") or "").strip().lower()
            if raw_id in PALETTES:
                base_id = raw_id
            elif raw_colors:
                for key, values in PALETTES.items():
                    if all(
                        raw_colors.get(ch, values[ch]).upper() == values[ch]
                        for ch in ("ground", "ink", "accent")
                    ):
                        base_id = key
                        break
        if not explicit:
            colors = {key: value.upper() for key, value in raw_colors.items()}
    elif isinstance(raw, str) and not explicit:
        raw_id = raw.strip().lower()
        if raw_id in PALETTES:
            base_id = raw_id
    merged = palette_colors(base_id)
    merged.update(colors)
    return merged


def _normalize_transition(raw: object, duration: float, *, first: bool) -> dict:
    if first:
        return {"type": "cut", "duration": 0.0}
    kind = "cut"
    trans_duration = 0.0
    if isinstance(raw, dict):
        kind = str(raw.get("type") or "cut").strip().lower()
        trans_duration = _clamp(raw.get("duration"), 0.0, 0.9, 0.0)
    elif isinstance(raw, str):
        kind = raw.strip().lower()
        trans_duration = 0.35 if kind not in ("cut", "none", "", "hard") else 0.0
    kind = TRANSITION_ALIASES.get(kind, kind)
    if kind not in TRANSITIONS:
        kind = "cut"
    if kind == "cut":
        return {"type": "cut", "duration": 0.0}
    trans_duration = min(trans_duration, max(0.0, duration * 0.45))
    if trans_duration < 0.05:
        trans_duration = 0.0
    return {"type": kind, "duration": round(trans_duration, 2)}


def _normalize_scene(
    raw: object,
    index: int,
    *,
    language: str,
    title_fallback: str,
    used_ids: set[str],
    allow_custom: bool = True,
) -> dict | None:
    if not isinstance(raw, dict):
        return None
    template = str(raw.get("template") or "kinetic_title").strip().lower()
    template = TEMPLATE_ALIASES.get(template, template)
    if template not in TEMPLATES:
        template = "kinetic_title"
    if template == "custom" and not allow_custom:
        template = "kinetic_title"
    duration = round(_clamp(raw.get("duration"), MIN_SCENE_S, MAX_SCENE_S, 3.0), 2)
    text = _clean(raw.get("text"), 120)
    kicker = _clean(raw.get("kicker"), 40)
    subtext = _clean(raw.get("subtext"), 160)
    lines = _clean_list(raw.get("lines"), max_items=6, max_len=60)
    emphasis = _clean_list(raw.get("emphasis"), max_items=6, max_len=40)
    ground = str(raw.get("ground") or "auto").strip().lower()
    if ground not in GROUNDS:
        ground = "auto"
    code = ""
    if template == "custom":
        code = str(raw.get("code") or raw.get("python") or raw.get("source") or "").strip()
        code = validate_scene_code(code)
    else:
        text = text or title_fallback

    if template != "custom":
        if template == "exchange" and not subtext:
            subtext = lines[0] if lines else ""
            if not (text and subtext):
                template = "kinetic_title"
        if template == "stat" and not subtext:
            subtext = lines[0] if lines else ""
            if not (text and subtext):
                template = "kinetic_title"
        if template == "roll":
            readings = lines or [value for value in (text, subtext) if value]
            if len(readings) < 2:
                template = "kinetic_title"
        if template in ("kinetic_title", "brand", "end_card") and not text:
            text = title_fallback
        if template == "passing_words":
            if not text:
                text = title_fallback
            if not lines and subtext:
                lines = [word for word in re.split(r"[\s,·]+", subtext) if word][:6]
            if not lines:
                lines = (
                    ["idée", "preuve", "rythme", "silence", "retour"]
                    if language.startswith("fr")
                    else ["idea", "proof", "rhythm", "silence", "return"]
                )
        if not (text or subtext or lines):
            return None

    scene_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(raw.get("id") or ""))[:24]
    if not scene_id or scene_id in used_ids:
        scene_id = f"s{index + 1}"
        while scene_id in used_ids:
            scene_id = f"s{index + 1}_{len(used_ids)}"
    used_ids.add(scene_id)

    return {
        "id": scene_id,
        "template": template,
        "duration": duration,
        "text": text,
        "kicker": kicker,
        "subtext": subtext,
        "lines": lines,
        "emphasis": emphasis,
        "ground": ground,
        "code": code,
        "transition": _normalize_transition(raw.get("transition"), duration, first=index == 0),
    }


def _fit_durations(scenes: list[dict], target: float, max_total: float) -> None:
    """Ajuste les durées pour approcher la cible sans sortir des bornes."""
    if not scenes:
        return
    total = sum(scene["duration"] for scene in scenes)
    if total <= 0:
        return
    scale = target / total
    for scene in scenes:
        scene["duration"] = round(
            max(MIN_SCENE_S, min(MAX_SCENE_S, scene["duration"] * scale)), 2
        )
    target = min(target, max_total)
    for _ in range(200):
        diff = round(target - sum(scene["duration"] for scene in scenes), 2)
        if abs(diff) < 0.05:
            break
        moved = False
        for scene in scenes:
            if diff > 0:
                room = round(MAX_SCENE_S - scene["duration"], 2)
                if room <= 0:
                    continue
                step = min(room, diff)
                scene["duration"] = round(scene["duration"] + step, 2)
                diff = round(diff - step, 2)
            else:
                room = round(scene["duration"] - MIN_SCENE_S, 2)
                if room <= 0:
                    continue
                step = min(room, -diff)
                scene["duration"] = round(scene["duration"] - step, 2)
                diff = round(diff + step, 2)
            moved = True
            if abs(diff) < 0.05:
                break
        if not moved:
            break


def normalize_script_payload(
    payload: dict,
    *,
    title_fallback: str,
    language: str,
    palette_id: str = "",
    target_duration: float | None = None,
    max_duration: float = MAX_DURATION_S,
    assets: list[dict] | None = None,
    allow_custom: bool = True,
) -> MotionScript:
    """Répare et valide la réponse du modèle avant stockage."""
    raw = dict(payload or {})
    title = _clean(raw.get("title"), 120) or _clean(title_fallback, 120) or "Motion"
    script_language = _clean(raw.get("language"), 8).lower() or language or "en"
    palette = _resolve_palette(raw.get("palette"), palette_id)
    raw_scenes = raw.get("scenes") if isinstance(raw.get("scenes"), list) else []
    scenes: list[dict] = []
    used_ids: set[str] = set()
    for index, item in enumerate(raw_scenes[:MAX_SCENES]):
        scene = _normalize_scene(
            item,
            index,
            language=language or script_language,
            title_fallback=title,
            used_ids=used_ids,
            allow_custom=allow_custom,
        )
        if scene is not None:
            scenes.append(scene)
    if not scenes:
        scenes = [
            {
                "id": "s1",
                "template": "kinetic_title",
                "duration": 3.0,
                "text": title,
                "kicker": "",
                "subtext": "",
                "lines": [],
                "emphasis": [],
                "ground": "auto",
                "code": "",
                "transition": {"type": "cut", "duration": 0},
            }
        ]
    if target_duration:
        _fit_durations(scenes, float(target_duration), max_duration)
    # La transition est recalculée après l'ajustement des durées.
    for index, scene in enumerate(scenes):
        scene["transition"] = _normalize_transition(
            scene.get("transition"), scene["duration"], first=index == 0
        )
    font = str(raw.get("font") or "inter").strip().lower()
    if font not in ("inter", "geist"):
        font = "inter"
    audio_cues: list[dict] = []
    audio_assets: dict[str, str] = {}
    if assets is not None:
        for asset in assets:
            if asset.get("kind") == "audio":
                asset_id = str(asset.get("id") or "")
                if not asset_id:
                    continue
                if asset.get("name"):
                    audio_assets[str(asset["name"])] = asset_id
                audio_assets[asset_id] = asset_id
    raw_audio = raw.get("audio") or raw.get("audio_cues") or []
    if isinstance(raw_audio, list):
        for item in raw_audio[:24]:
            if not isinstance(item, dict):
                continue
            key = str(
                item.get("asset") or item.get("name") or item.get("id") or ""
            ).strip()
            if not key:
                continue
            if assets is not None:
                asset_id = audio_assets.get(key)
                if not asset_id:
                    continue
            else:
                asset_id = key[:120]
            audio_cues.append(
                {
                    "asset": asset_id,
                    "at": round(_clamp(item.get("at", item.get("time")), 0.0, MAX_DURATION_S, 0.0), 2),
                    "gain_db": round(
                        _clamp(item.get("gain_db", item.get("gain")), -40.0, 12.0, 0.0), 2
                    ),
                    "loop": bool(item.get("loop", False)),
                }
            )
    data = {
        "title": title,
        "logline": _clean(raw.get("logline"), 240),
        "language": script_language,
        "font": font,
        "palette": palette,
        "audio": audio_cues,
        "scenes": scenes,
    }
    script = MotionScript.model_validate(data)
    if script.total_duration > max_duration + 0.01:
        raise ValueError(tr("schema.motion_total_too_long", max=max_duration))
    return script


def plan_motion(
    settings: Settings,
    *,
    film: dict,
    context_text: str = "",
    instruction: str = "",
    ai_config: AiConfig | None = None,
    previous_script: str = "",
    assets: list[dict] | None = None,
) -> MotionScript:
    """Génère (ou révise) le script motion d'un film via l'IA configurée."""
    config = ai_config or settings.ai()
    language = str(film.get("language") or "en")
    title_fallback = str(film.get("title") or film.get("brief") or "Motion")
    palette_id = str(film.get("palette_id") or "")
    target = float(film.get("duration_s") or settings.motion_default_duration_s)
    max_duration = float(settings.motion_max_duration_s)
    mode = str(film.get("mode") or "cinetic")
    if mode not in ("templates", "cinetic"):
        mode = "cinetic"
    allow_custom = mode == "cinetic"

    if config.provider == "mock":
        payload = mock_engine.mock_plan(film, context_text)
        return normalize_script_payload(
            payload,
            title_fallback=title_fallback,
            language=language,
            palette_id=palette_id,
            target_duration=target,
            max_duration=max_duration,
            assets=assets,
            allow_custom=allow_custom,
        )

    client = AiClient(settings, config)
    system = prompts.system_prompt(mode, assets)
    user = prompts.user_prompt(
        film,
        context_text=context_text,
        previous_script=previous_script,
        instruction=instruction,
    )
    max_tokens = (
        int(getattr(settings, "motion_ai_max_tokens", 7000))
        if mode == "cinetic"
        else 2600
    )
    attempts = 3 if mode == "cinetic" else 2
    last_error = ""
    last_payload: dict | None = None
    for attempt in range(attempts):
        prompt_text = user
        if attempt > 0:
            if last_payload is not None:
                prompt_text = (
                    user
                    + "\n\nYour previous answer was:\n"
                    + json.dumps(last_payload, ensure_ascii=False)[:20000]
                    + "\n\nIt was rejected: "
                    + last_error[:1200]
                    + "\nFix the problem and return ONLY the complete valid JSON object."
                )
            else:
                prompt_text = (
                    user
                    + "\n\nYour previous answer was rejected: "
                    + last_error[:600]
                    + "\nReturn ONLY a valid JSON object matching the required schema."
                )
        temperature = max(0.35, 0.65 - 0.12 * attempt)
        try:
            payload = client.chat_json(
                system,
                prompt_text,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            last_payload = payload
            script = normalize_script_payload(
                payload,
                title_fallback=title_fallback,
                language=language,
                palette_id=palette_id,
                target_duration=target,
                max_duration=max_duration,
                assets=assets,
                allow_custom=allow_custom,
            )
            if allow_custom and any(scene.template == "custom" for scene in script.scenes):
                error = validate_custom_script(
                    settings, film=film, script=script, assets=assets
                )
                if error:
                    raise ValueError(error)
            return script
        except (AiError, ValidationError, ValueError) as exc:
            last_error = str(exc)
            log.warning(
                "plan motion : réponse invalide (essai %s) : %s", attempt + 1, last_error
            )
    raise AiError(tr("motion.plan_failed", detail=last_error[:400]))


def script_to_json(script: MotionScript) -> str:
    return json.dumps(script.model_dump(), ensure_ascii=False)
