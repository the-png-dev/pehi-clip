"""Construction des lignes lyrics à partir des mots horodatés par Whisper.

Whisper découpe la parole en mots avec des instants fiables mais parfois
incohérents (apostrophes isolées, ponctuation orpheline, durées nulles). Ce
module recolle les jetons, regroupe les mots en lignes lisibles (4-5 mots),
puis sait retemporiser une ligne éditée à la main sans perdre les timings des
mots inchangés.
"""

from __future__ import annotations

import math
import re
from typing import Any

from ..models import Segment
from .models import LyricLine, LyricsScript, LyricWord, _distribute_words
from .presets import DEFAULT_STYLE, STYLE_PRESETS, style_preset

_ATTACH_LEFT = set("'’.,;:!?…)]}»\"%")
_SENTENCE_END = ".!?…"
_COMMA_END = ",;:"
_TRIM_CHARS = "\"'»”’)]}"


def _word_fields(item: Any) -> tuple[str, float, float]:
    if isinstance(item, dict):
        text = item.get("text") or item.get("w") or item.get("word") or ""
        start = float(item.get("start") or 0.0)
        end = float(item.get("end") or 0.0)
    else:
        text = getattr(item, "text", None) or getattr(item, "w", "") or ""
        start = float(getattr(item, "start", 0.0) or 0.0)
        end = float(getattr(item, "end", 0.0) or 0.0)
    clean = " ".join(str(text).split())
    return clean, max(0.0, start), max(0.0, end)


def normalize_words(items: list[Any]) -> list[dict]:
    """Recolle apostrophes, traits d'union et ponctuation orpheline de Whisper."""
    out: list[dict] = []
    for item in items:
        text, start, end = _word_fields(item)
        if not text:
            continue
        if end <= start:
            end = start + 0.12
        if out:
            previous = out[-1]
            attaches_left = text[0] in _ATTACH_LEFT
            attaches_right = previous["text"].endswith(("'", "’", "-"))
            if attaches_left or attaches_right:
                previous["text"] += text
                previous["end"] = max(previous["end"], end)
                previous["start"] = min(previous["start"], start)
                continue
        out.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
    out.sort(key=lambda word: (word["start"], word["end"]))
    for word in out:
        if word["end"] <= word["start"]:
            word["end"] = round(word["start"] + 0.08, 3)
    return out


def join_words(words: list[dict]) -> str:
    out = ""
    for word in words:
        token = str(word.get("text") or "").strip()
        if not token:
            continue
        if not out or token[0] in _ATTACH_LEFT:
            out += token
        elif out.endswith(("'", "’", "-")):
            out += token
        else:
            out += " " + token
    return out


def _ends_with(text: str, marks: str) -> bool:
    return bool(text) and text.rstrip(_TRIM_CHARS)[-1:] in marks


def segments_to_lines(
    segments: list[Segment],
    *,
    max_words: int = 4,
    max_chars: int = 22,
    gap_s: float = 0.9,
) -> list[LyricLine]:
    """Regroupe les mots en lignes courtes, en coupant sur les silences et la ponctuation."""
    raw: list[Any] = []
    for segment in segments:
        words = list(getattr(segment, "words", None) or [])
        if words:
            raw.extend(words)
        else:
            text = " ".join(str(getattr(segment, "text", "") or "").split())
            if text:
                span_start = float(getattr(segment, "start", 0.0) or 0.0)
                span_end = float(getattr(segment, "end", span_start + 0.5) or 0.0)
                if span_end <= span_start:
                    span_end = span_start + 0.5
                raw.extend(_distribute_words(text.split(), span_start, span_end))
    words = normalize_words(raw)
    if not words:
        return []

    max_words = max(1, int(max_words))
    max_chars = max(6, int(max_chars))
    lines: list[LyricLine] = []
    current: list[dict] = []

    def flush() -> None:
        nonlocal current
        if not current:
            return
        text = join_words(current)
        start = current[0]["start"]
        end = max(word["end"] for word in current)
        if end <= start:
            end = start + 0.2
        try:
            lines.append(
                LyricLine(
                    text=text,
                    start=round(start, 3),
                    end=round(end, 3),
                    words=[
                        LyricWord(text=word["text"], start=word["start"], end=word["end"])
                        for word in current
                    ],
                )
            )
        except ValueError:
            pass
        current = []

    for word in words:
        if current:
            last = current[-1]
            current_text = join_words(current)
            gap_break = word["start"] - last["end"] >= gap_s
            sentence_break = _ends_with(last["text"], _SENTENCE_END)
            comma_break = _ends_with(last["text"], _COMMA_END) and len(current) >= 3
            too_many = len(current) >= max_words
            too_long = len(current_text) + 1 + len(word["text"]) > max_chars
            if gap_break or sentence_break or comma_break or too_many or too_long:
                flush()
        current.append(word)
    flush()
    return lines


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def lines_from_inputs(
    inputs: list[dict[str, Any]],
    *,
    previous: list[LyricLine] | None = None,
    duration: float = 0.0,
) -> list[LyricLine]:
    """Reconstruit les lignes éditées en gardant les timings de mots si le texte n'a pas changé."""
    old_lines = list(previous or [])
    out: list[LyricLine] = []
    for item in sorted(inputs, key=lambda entry: float(entry.get("start") or 0.0)):
        text = " ".join(str(item.get("text") or "").split())
        if not text:
            continue
        start = max(0.0, float(item.get("start") or 0.0))
        end = max(start + 0.05, float(item.get("end") or start + 0.5))
        if duration > 0:
            start = min(start, max(0.0, duration - 0.05))
            end = min(max(end, start + 0.05), duration)
        tokens = text.split()
        words: list[LyricWord] = []
        matched = None
        if old_lines:
            best_score = -1.0
            for old in old_lines:
                overlap = _overlap(start, end, old.start, old.end)
                same_text = _norm_text(old.text) == _norm_text(text)
                score = overlap + (100.0 if same_text else 0.0)
                if score > best_score:
                    best_score = score
                    matched = old
        if (
            matched is not None
            and _norm_text(matched.text) == _norm_text(text)
            and len(matched.words) == len(tokens)
        ):
            old_span = max(1e-3, matched.end - matched.start)
            new_span = max(1e-3, end - start)
            for token, old_word in zip(tokens, matched.words, strict=False):
                f_start = min(1.0, max(0.0, (old_word.start - matched.start) / old_span))
                f_end = min(1.0, max(0.0, (old_word.end - matched.start) / old_span))
                if f_end <= f_start:
                    f_end = min(1.0, f_start + 0.06)
                words.append(
                    LyricWord(
                        text=token,
                        start=round(start + f_start * new_span, 3),
                        end=round(start + f_end * new_span, 3),
                    )
                )
        else:
            words = [
                LyricWord.model_validate(entry)
                for entry in _distribute_words(tokens, start, end)
            ]
        try:
            out.append(LyricLine(text=text, start=start, end=end, words=words))
        except ValueError:
            continue
    return out


def build_script(
    segments: list[Segment],
    *,
    title: str,
    style: str = DEFAULT_STYLE,
    language: str = "",
    duration: float = 0.0,
) -> LyricsScript:
    style = str(style or DEFAULT_STYLE).strip().lower()
    if style not in STYLE_PRESETS:
        style = DEFAULT_STYLE
    preset = style_preset(style)
    lines = segments_to_lines(
        segments,
        max_words=int(preset.get("max_words") or 4),
        max_chars=int(preset.get("max_chars") or 22),
    )
    return LyricsScript(
        title=title,
        language=language,
        style=style,
        duration=round(max(0.0, duration), 3),
        lines=lines,
    )


def retime_script(
    script: LyricsScript | None,
    inputs: list[dict[str, Any]],
    *,
    title: str,
    style: str,
    language: str = "",
    duration: float = 0.0,
) -> LyricsScript:
    previous = script.lines if script is not None else []
    lines = lines_from_inputs(inputs, previous=previous, duration=duration)
    base = script.model_dump() if script is not None else {}
    base.update(
        {
            "title": title,
            "style": style,
            "language": language or (script.language if script is not None else ""),
            "duration": round(max(0.0, duration or (script.duration if script else 0.0)), 3),
            "lines": [line.model_dump() for line in lines],
        }
    )
    return LyricsScript.model_validate(base)


# --------------------------------------------------------------- séquences gardées
def normalize_sequences(raw: Any, duration: float) -> list[dict]:
    """Trie, borne et fusionne les séquences gardées ; renvoie ``[]`` pour tout garder.

    Une liste vide signifie « tout le son ». Toute sélection qui couvre l'audio
    entier est donc ramenée à cette valeur canonique.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    total = max(0.0, float(duration or 0.0))
    cleaned: list[tuple[float, float]] = []
    for item in raw:
        if isinstance(item, dict):
            raw_start, raw_end = item.get("start"), item.get("end")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            raw_start, raw_end = item[0], item[1]
        else:
            continue
        try:
            start = float(raw_start)
            end = float(raw_end)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(start) and math.isfinite(end)):
            continue
        if total > 0:
            start = max(0.0, min(total, start))
            end = max(0.0, min(total, end))
        else:
            start = max(0.0, start)
            end = max(0.0, end)
        if end - start < 0.2:
            continue
        cleaned.append((round(start, 3), round(end, 3)))
    if not cleaned:
        return []
    cleaned.sort()
    merged: list[tuple[float, float]] = []
    for start, end in cleaned:
        if merged and start <= merged[-1][1] + 0.05:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if total > 0 and len(merged) == 1 and merged[0][0] <= 0.05 and merged[0][1] >= total - 0.05:
        return []
    return [{"start": round(start, 3), "end": round(end, 3)} for start, end in merged]


def sequences_duration(sequences: list[dict], duration: float) -> float:
    """Durée finale après application des séquences (tout le son si la liste est vide)."""
    if not sequences:
        return round(max(0.0, float(duration or 0.0)), 3)
    return round(sum(float(seq["end"]) - float(seq["start"]) for seq in sequences), 3)


def apply_sequences(
    script: LyricsScript,
    sequences: Any,
    total_duration: float | None = None,
) -> LyricsScript:
    """Recale les paroles sur la sortie concaténée des séquences gardées.

    Les lignes et les mots qui débordent d'une coupe sont tronqués proprement,
    puis décalés sur la timeline de sortie (les séquences sont mises bout à bout).
    """
    total = float(total_duration or script.duration or 0.0)
    if total <= 0:
        total = max((line.end for line in script.lines), default=0.0)
    selected = normalize_sequences(sequences, total)
    if not selected:
        data = script.model_dump()
        data["duration"] = round(max(0.0, total), 3)
        return LyricsScript.model_validate(data)

    output_lines: list[LyricLine] = []
    offset = 0.0
    for sequence in selected:
        seq_start = float(sequence["start"])
        seq_end = float(sequence["end"])
        length = seq_end - seq_start
        if length <= 0:
            continue
        for line in script.lines:
            clipped: list[LyricWord] = []
            for word in line.words:
                word_start = max(word.start, seq_start)
                word_end = min(word.end, seq_end)
                if word_end - word_start < 0.03:
                    continue
                mapped_start = round(offset + word_start - seq_start, 3)
                mapped_end = round(offset + max(word_start + 0.02, word_end) - seq_start, 3)
                clipped.append(LyricWord(text=word.text, start=mapped_start, end=mapped_end))
            if not clipped:
                continue
            text = join_words([{"text": word.text} for word in clipped])
            if not text.strip():
                continue
            line_start = clipped[0].start
            line_end = max(word.end for word in clipped)
            try:
                output_lines.append(
                    LyricLine(text=text, start=line_start, end=line_end, words=clipped)
                )
            except ValueError:
                continue
        offset += length

    data = script.model_dump()
    data["duration"] = round(offset, 3)
    data["lines"] = [line.model_dump() for line in output_lines]
    return LyricsScript.model_validate(data)
