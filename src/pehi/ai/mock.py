"""Analyse hors-ligne déterministe.

Sert aux tests, à la démo et au dépannage quand aucune IA n'est joignable.
Le principe reste le même que le vrai moteur : repérer des passages, les
ancrer sur des segments réels, noter des critères — jamais inventer un texte.
"""

from __future__ import annotations

import re

from ..config import SCORE_WEIGHTS
from ..models import Criteria, MomentCandidate, Segment
from ..util import clamp

MARKERS: dict[str, tuple[str, ...]] = {
    "controverse": (
        "jamais", "toujours", "ridicule", "faux", "erreur", "pire", "meilleur",
        "déteste", "scandale", "honte", "impossible", "menteur", "nul", "contre",
        "personne", "aucun", "stop",
    ),
    "emotion": (
        "incroyable", "dingue", "furieux", "énorme", "choqué", "grave", "peur",
        "adore", "déteste", "folie", "pleuré", "colère", "gêné", "surpris",
    ),
    "pedagogie": (
        "parce que", "donc", "il faut", "voici", "concrètement", "exemple",
        "étape", "méthode", "astuce", "raison", "sinon", "objectif",
    ),
    "anecdote": ("un jour", "je me souviens", "quand j'étais", "il m'est arrivé", "une fois"),
    "humour": ("rire", "mdr", "blague", "drôle", "haha", "lol"),
}

CONNECTORS = (
    "et", "mais", "donc", "car", "parce", "puisque", "alors", "du coup", "par contre",
    "cependant", "pourtant", "ensuite", "enfin",
)


def _lower(text: str) -> str:
    return text.casefold().replace("’", "'")


def _hits(text: str) -> dict[str, list[str]]:
    low = _lower(text)
    found: dict[str, list[str]] = {}
    for family, markers in MARKERS.items():
        matched = [marker for marker in markers if marker in low]
        if matched:
            found[family] = matched
    return found


def _criteria(text: str) -> Criteria:
    low = _lower(text)
    found = _hits(text)
    words = max(1, len(re.findall(r"\w+", low)))
    density = {family: len(items) / words * 100 for family, items in found.items()}
    exclamations = min(4, low.count("!"))
    questions = min(4, low.count("?"))
    numbers = min(4, len(re.findall(r"\b\d+[\s.,]?\d*\b", low)))
    return Criteria(
        controverse=clamp(1.5 + density.get("controverse", 0) * 6 + questions * 0.4, 0, 10),
        emotion=clamp(2 + density.get("emotion", 0) * 7 + exclamations * 0.8, 0, 10),
        reaction=clamp(2 + density.get("controverse", 0) * 4 + exclamations * 0.7, 0, 10),
        originality=clamp(
            1.5
            + density.get("anecdote", 0) * 6
            + density.get("humour", 0) * 5
            + numbers * 0.3,
            0,
            10,
        ),
        autonomy=7.0 if text[:1].isupper() or text[:1] in "«\"" else 5.0,
        informative=clamp(2 + density.get("pedagogie", 0) * 7 + numbers * 0.4, 0, 10),
    )


def _category(criteria: Criteria) -> str:
    mapping = {
        "controverse": criteria.controverse,
        "emotion": criteria.emotion,
        "pedagogie": criteria.informative,
        "humour": criteria.originality * 0.8,
        "anecdote": criteria.originality,
        "reaction": criteria.reaction,
    }
    category = max(mapping, key=mapping.get)
    return category if mapping[category] >= 4 else "autre"


def _title(text: str, fallback: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    first = re.split(r"(?<=[.!?])\s+", cleaned)[0]
    if len(first) < 15:
        first = cleaned
    first = first.strip(" «»\"'")
    if len(first) > 58:
        cut = first[:58].rsplit(" ", 1)[0]
        first = f"{cut}…"
    return first[:1].upper() + first[1:] if first else fallback


def _justification(criteria: Criteria, found: dict[str, list[str]]) -> str:
    reasons: list[str] = []
    if found.get("controverse"):
        reasons.append(
            "affirmation tranchée (« " + " », « ".join(found["controverse"][:2]) + " »)"
        )
    if found.get("emotion"):
        reasons.append("charge émotionnelle nette (« " + found["emotion"][0] + " »)")
    if found.get("pedagogie"):
        reasons.append("explication concrète et réutilisable")
    if found.get("anecdote") or found.get("humour"):
        reasons.append("récit personnel ou touche d'humour, propice au partage")
    if not reasons:
        reasons.append("passage cohérent, facile à suivre hors contexte")
    if criteria.autonomy >= 7:
        reasons.append("compréhensible sans le reste de la vidéo")
    return "; ".join(reasons) + "."


def _starts_clean(text: str) -> bool:
    first = _lower(text).lstrip(" «\"'")
    return not any(first.startswith(connector + " ") for connector in CONNECTORS)


def propose(segments: list[Segment], *, max_moments: int = 6) -> list[MomentCandidate]:
    """Choisit des fenêtres de 2 à 4 segments autour des pics heuristiques."""
    if not segments:
        return []
    scored: list[tuple[float, int]] = []
    for index, segment in enumerate(segments):
        criteria = _criteria(segment.text)
        total = sum(
            getattr(criteria, key) / 10.0 * weight for key, weight in SCORE_WEIGHTS.items()
        )
        scored.append((total, index))
    scored.sort(reverse=True)

    chosen: list[int] = []
    for _, index in scored:
        if any(abs(index - other) <= 2 for other in chosen):
            continue
        chosen.append(index)
        if len(chosen) >= max_moments * 2:
            break
    chosen.sort()

    candidates: list[MomentCandidate] = []
    for index in chosen:
        end = index
        span = 0.0
        while (
            end + 1 < len(segments)
            and end - index < 3
            and span < 34
            and segments[end + 1].start - segments[end].end < 1.4
        ):
            end += 1
            span = segments[end].end - segments[index].start
        start = index
        if not _starts_clean(segments[start].text) and start > 0:
            start -= 1
        core = segments[start : end + 1]
        text = " ".join(segment.text for segment in core).strip()
        criteria = _criteria(text)
        found = _hits(text)
        candidates.append(
            MomentCandidate(
                title=_title(core[0].text, f"Passage {len(candidates) + 1}"),
                description="Passage repéré hors-ligne (heuristique de démonstration).",
                category=_category(criteria),  # type: ignore[arg-type]
                quote=text[:320],
                criteria=criteria,
                justification=_justification(criteria, found),
                standalone=_starts_clean(core[0].text),
                context_before=segments[start - 1].text if start > 0 else "",
                context_after=segments[end + 1].text if end + 1 < len(segments) else "",
            )
        )
    candidates.sort(key=lambda item: item.criteria.weighted_score(), reverse=True)
    return candidates[:max_moments]
