"""Plan motion hors-ligne déterministe (démo, tests, dépannage sans IA)."""

from __future__ import annotations

import re
from copy import deepcopy

from .palettes import DEFAULT_PALETTE, PALETTES


def _snippet(text: str, limit: int = 34) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit(" ", 1)[0]
    return (cut or clean[:limit]).rstrip(" ,.;:") + "…"


def _keyword(text: str) -> str:
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ']{4,}", text or "")]
    if not words:
        return ""
    return max(words, key=len).capitalize()


def mock_plan(film: dict, context_text: str = "") -> dict:
    """Script multiscène à partir du brief, dans la langue du film."""
    brief = str(film.get("brief") or "").strip()
    title = str(film.get("title") or "").strip() or _snippet(brief, 60)
    language = str(film.get("language") or "en").lower()
    french = language.startswith("fr")
    target = float(film.get("duration_s") or 18.0)
    palette_id = str(film.get("palette_id") or "")
    if palette_id not in PALETTES:
        palette_id = DEFAULT_PALETTE
    colors = PALETTES[palette_id]

    headline = _snippet(brief, 30) if brief else ("Une idée claire." if french else "One clear idea.")
    if not french:
        headline = headline if brief else "One clear idea."
    accent_word = _keyword(brief) or (title.split()[0] if title else "")
    emphasis = [accent_word] if accent_word and accent_word.lower() in headline.lower() else []

    if french:
        copy = {
            "kicker": "NOUVEAU",
            "sub": "En moins de vingt secondes.",
            "exchange_a": "Vous avez le temps ?",
            "exchange_b": "T'as le temps ?",
            "exchange_kicker": "Même idée",
            "stat_kicker": "LE RÉSULTAT",
            "stat_text": "×3",
            "stat_label": "plus vite à publier",
            "pass_text": "Une seule ligne.",
            "pass_kicker": "TOUT RESTE LISIBLE",
            "pass_words": ["idée", "preuve", "rythme", "silence", "retour"],
            "end_sub": "Fait avec Pehi-Clip.",
        }
    else:
        copy = {
            "kicker": "NEW",
            "sub": "In under twenty seconds.",
            "exchange_a": "Do you have time?",
            "exchange_b": "Got a minute?",
            "exchange_kicker": "Same idea",
            "stat_kicker": "THE RESULT",
            "stat_text": "×3",
            "stat_label": "faster to publish",
            "pass_text": "One clear line.",
            "pass_kicker": "STILL READABLE",
            "pass_words": ["idea", "proof", "rhythm", "silence", "return"],
            "end_sub": "Made with Pehi-Clip.",
        }

    first = {
        "template": "kinetic_title",
        "duration": 3.0,
        "kicker": copy["kicker"],
        "text": headline,
        "subtext": copy["sub"],
        "emphasis": emphasis,
        "ground": "auto",
        "transition": {"type": "cut", "duration": 0.0},
    }
    end = {
        "template": "end_card",
        "duration": 2.6,
        "kicker": copy["kicker"],
        "text": _snippet(title, 40),
        "subtext": copy["end_sub"],
        "ground": "auto",
        "transition": {"type": "seam", "duration": 0.45},
    }
    middle = [
        {
            "template": "exchange",
            "duration": 3.4,
            "kicker": copy["exchange_kicker"],
            "text": copy["exchange_a"],
            "subtext": copy["exchange_b"],
            "ground": "auto",
            "transition": {"type": "resolution_cut", "duration": 0.4},
        },
        {
            "template": "stat",
            "duration": 2.6,
            "kicker": copy["stat_kicker"],
            "text": copy["stat_text"],
            "subtext": copy["stat_label"],
            "ground": "auto",
            "transition": {"type": "bands", "duration": 0.35},
        },
        {
            "template": "passing_words",
            "duration": 3.0,
            "kicker": copy["pass_kicker"],
            "text": copy["pass_text"],
            "lines": copy["pass_words"],
            "ground": "auto",
            "transition": {"type": "matte", "duration": 0.4},
        },
    ]

    if target < 8.0:
        scenes = [first, end]
    elif target < 12.0:
        scenes = [first, middle[1], middle[2], end]
    elif target <= 40.0:
        scenes = [first, *middle, end]
    else:
        # Au-delà de 5 × 8 s, il faut plus de scènes pour tenir la durée cible.
        scenes = [
            first,
            deepcopy(middle[0]),
            deepcopy(middle[1]),
            deepcopy(middle[2]),
            deepcopy(middle[0]),
            deepcopy(middle[1]),
            deepcopy(middle[2]),
            end,
        ]

    # Répartit exactement la durée cible entre les scènes retenues.
    weights = [1.0] * len(scenes)
    raw = [target * w / sum(weights) for w in weights]
    durations = [round(max(1.0, min(8.0, value)), 1) for value in raw]
    for _ in range(100):
        diff = round(target - sum(durations), 1)
        if abs(diff) < 0.05:
            break
        moved = False
        for index in range(len(durations)):
            if diff > 0:
                room = round(8.0 - durations[index], 1)
                if room <= 0:
                    continue
                step = min(room, diff)
                durations[index] = round(durations[index] + step, 1)
                diff = round(diff - step, 1)
            else:
                room = round(durations[index] - 1.0, 1)
                if room <= 0:
                    continue
                step = min(room, -diff)
                durations[index] = round(durations[index] - step, 1)
                diff = round(diff + step, 1)
            moved = True
            if abs(diff) < 0.05:
                break
        if not moved:
            break
    for scene, duration in zip(scenes, durations, strict=True):
        scene["duration"] = duration

    return {
        "title": title,
        "logline": _snippet(brief, 120),
        "language": language or "en",
        "palette": {"id": palette_id, **colors},
        "scenes": scenes,
    }
