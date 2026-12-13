"""Vue éditable des sous-titres d'un clip.

Le rendu et l'écran d'édition doivent voir exactement les mêmes lignes :
les corrections manuelles sont appliquées au niveau des mots (avant le
découpage en lignes), puis regroupées avec le style courant. Une correction
reste donc valable quand on change le nombre de mots par ligne.
"""

from __future__ import annotations

from typing import Any

from .models import Segment
from .pipeline import subtitles


def _round(value: float) -> float:
    return round(float(value), 3)


def clip_subtitles(
    segments: list[Segment],
    *,
    start: float,
    end: float,
    preset: str,
    style_overrides: dict[str, Any] | None = None,
    edits: list[dict] | None = None,
) -> dict:
    """Lignes affichées, corrections et texte d'origine, pour l'édition.

    Les temps renvoyés sont relatifs au début du clip. Les corrections sont
    stockées en absolu dans la base ; on les reprojette ici.
    """
    duration = max(0.0, end - start)
    style = subtitles.resolve_style(preset, style_overrides)
    max_words = int(style["max_words"])
    max_chars = int(style["max_chars"])

    base_words = subtitles.words_for_range(segments, start, end)
    effective_words = subtitles.apply_edits(
        base_words,
        edits,
        clip_start=start,
        duration=duration,
    )
    grouped = subtitles.group_words(
        effective_words,
        max_words=max_words,
        max_chars=max_chars,
    )

    relative_edits = [
        {
            "start": _round(max(0.0, float(edit["start_time"]) - start)),
            "end": _round(min(duration, float(edit["end_time"]) - start)),
            "text": str(edit.get("text") or ""),
        }
        for edit in sorted(edits or [], key=lambda item: float(item["start_time"]))
    ]
    relative_edits = [
        edit for edit in relative_edits if edit["end"] > edit["start"]
    ]

    lines: list[dict] = []
    for line in grouped:
        line_start = float(line["start"])
        line_end = float(line["end"])
        source = subtitles.join_tokens(
            [
                str(word["w"]).strip()
                for word in base_words
                if line_start
                <= (float(word["start"]) + float(word["end"])) / 2
                < line_end
            ]
        )
        lines.append(
            {
                "start": _round(line_start),
                "end": _round(line_end),
                "text": subtitles.join_tokens(
                    [str(word["w"]).strip() for word in line["words"]]
                ),
                "source_text": source,
                "edited": any(
                    line_start < edit["end"] and line_end > edit["start"]
                    for edit in relative_edits
                ),
            }
        )

    return {
        "lines": lines,
        "edits": relative_edits,
        "edited": bool(relative_edits),
    }
