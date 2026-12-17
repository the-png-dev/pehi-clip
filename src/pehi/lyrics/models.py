"""Modèle d'un script lyrics : lignes, mots horodatés, validation."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..i18n import tr
from .presets import DEFAULT_STYLE, STYLE_PRESETS

MAX_LINES = 600
MAX_WORDS = 6000
MAX_LINE_CHARS = 400
MAX_WORD_CHARS = 64


def _clean(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _distribute_words(tokens: list[str], start: float, end: float) -> list[dict]:
    """Répartit les mots d'une ligne sur [start, end], proportionnellement à leur longueur."""
    cleaned = [token for token in tokens if token]
    if not cleaned:
        return []
    span = max(0.05, float(end) - float(start))
    weights = [max(1, len(token)) + 1 for token in cleaned]
    total = sum(weights)
    cursor = float(start)
    words: list[dict] = []
    for index, (token, weight) in enumerate(zip(cleaned, weights, strict=False)):
        share = span * weight / total
        word_start = cursor
        word_end = float(end) if index == len(cleaned) - 1 else cursor + share
        cursor = word_end
        words.append(
            {
                "text": token,
                "start": round(max(0.0, word_start), 3),
                "end": round(max(word_start + 0.02, word_end), 3),
            }
        )
    return words


class LyricWord(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_WORD_CHARS)
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        clean = _clean(value)
        if not clean:
            raise ValueError(tr("schema.lyric_word_required"))
        if len(clean) > MAX_WORD_CHARS:
            clean = clean[:MAX_WORD_CHARS]
        return clean

    @model_validator(mode="after")
    def _times(self) -> LyricWord:
        start = round(float(self.start), 3)
        end = round(float(self.end), 3)
        if end <= start:
            end = round(start + 0.06, 3)
        self.start = start
        self.end = end
        return self


class LyricLine(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_LINE_CHARS)
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    words: list[LyricWord] = Field(default_factory=list, max_length=32)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        clean = _clean(value)
        if not clean:
            raise ValueError(tr("schema.lyric_line_required"))
        if len(clean) > MAX_LINE_CHARS:
            raise ValueError(tr("schema.lyric_text_too_long", max=MAX_LINE_CHARS))
        return clean

    @model_validator(mode="after")
    def _sync(self) -> LyricLine:
        start = round(float(self.start), 3)
        end = round(float(self.end), 3)
        if end <= start:
            raise ValueError(tr("schema.lyric_line_span"))
        self.start = start
        self.end = end
        if self.words:
            ordered = sorted(self.words, key=lambda word: (word.start, word.end))
            clamped: list[LyricWord] = []
            for word in ordered:
                word_start = max(start, min(end - 0.02, word.start))
                word_end = max(word_start + 0.02, min(end, word.end))
                clamped.append(
                    LyricWord(text=word.text, start=word_start, end=word_end)
                )
            self.words = clamped
        else:
            self.words = [
                LyricWord.model_validate(item)
                for item in _distribute_words(self.text.split(), start, end)
            ]
        return self


class LyricsScript(BaseModel):
    """Paroles horodatées d'une vidéo lyrics (temps relatifs à l'audio travaillé)."""

    title: str = Field(default="Lyrics", max_length=120)
    language: str = ""
    style: str = DEFAULT_STYLE
    duration: float = Field(default=0.0, ge=0.0)
    bpm: float = Field(default=0.0, ge=0.0, le=400.0)
    lines: list[LyricLine] = Field(default_factory=list, max_length=MAX_LINES)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return _clean(value)[:120] or "Lyrics"

    @field_validator("language")
    @classmethod
    def _language(cls, value: str) -> str:
        clean = _clean(value).lower().replace("_", "-")
        if "-" in clean:
            clean = clean.split("-", 1)[0]
        return clean if re.fullmatch(r"[a-z]{2,8}", clean or "") else ""

    @field_validator("style")
    @classmethod
    def _style(cls, value: str) -> str:
        clean = _clean(value).lower()
        if clean not in STYLE_PRESETS:
            raise ValueError(tr("schema.lyric_unknown_style", value=clean[:24]))
        return clean

    @model_validator(mode="after")
    def _ordered(self) -> LyricsScript:
        self.lines = sorted(self.lines, key=lambda line: (line.start, line.end))
        total_words = sum(len(line.words) for line in self.lines)
        if total_words > MAX_WORDS:
            raise ValueError(tr("schema.lyric_too_many_words", max=MAX_WORDS))
        return self

    @property
    def total_words(self) -> int:
        return sum(len(line.words) for line in self.lines)

    @property
    def word_count(self) -> int:
        return self.total_words

    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


# Type littéral conservé pour les schémas externes.
LyricFormat = Literal["9:16", "1:1", "16:9"]
