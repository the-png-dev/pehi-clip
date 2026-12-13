"""Modèles du domaine et objets échangés avec le modèle de langage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .config import CATEGORIES, SCORE_WEIGHTS
from .util import clamp

Category = Literal[
    "controverse", "emotion", "pedagogie", "anecdote", "humour", "reaction", "autre"
]


class Word(BaseModel):
    w: str
    start: float
    end: float


class Segment(BaseModel):
    idx: int
    start: float
    end: float
    text: str
    words: list[Word] = Field(default_factory=list)
    speaker_id: str = ""

    @property
    def clock_start(self) -> str:
        from .util import fmt_timecode_ms

        return fmt_timecode_ms(self.start)


class Criteria(BaseModel):
    """Notes 0-10 par critère — le total pondéré est calculé côté serveur."""

    controverse: float = 0.0
    emotion: float = 0.0
    reaction: float = 0.0
    originality: float = 0.0
    autonomy: float = 0.0
    informative: float = 0.0

    @field_validator("*")
    @classmethod
    def _clamp(cls, value: float) -> float:
        return clamp(float(value), 0.0, 10.0)

    def weighted_score(self) -> float:
        total = sum(
            getattr(self, key) / 10.0 * weight for key, weight in SCORE_WEIGHTS.items()
        )
        return round(clamp(total, 0.0, 100.0), 1)


class MomentCandidate(BaseModel):
    """Un passage proposé par le modèle, avant ancrage sur la transcription."""

    title: str
    description: str = ""
    category: Category = "autre"
    quote: str
    criteria: Criteria = Field(default_factory=Criteria)
    justification: str = ""
    standalone: bool = True
    context_before: str = ""
    context_after: str = ""
    start_hint: float | None = None
    end_hint: float | None = None

    @field_validator("title", "quote")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise ValueError("champ vide")
        return value

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: object) -> str:
        raw = str(value or "").strip().lower()
        aliases = {
            "controversé": "controverse",
            "controverse": "controverse",
            "émotion": "emotion",
            "emotion": "emotion",
            "émotionnel": "emotion",
            "pédagogie": "pedagogie",
            "pedagogie": "pedagogie",
            "pédagogique": "pedagogie",
            "anecdote": "anecdote",
            "humour": "humour",
            "réaction": "reaction",
            "reaction": "reaction",
        }
        normalized = aliases.get(raw, raw if raw in CATEGORIES else "autre")
        return normalized


class ResolvedMoment(BaseModel):
    """Passage ancré sur des segments réels : timecodes fiables."""

    title: str
    description: str = ""
    category: Category = "autre"
    quote: str
    text: str = ""
    criteria: Criteria
    score: float
    justification: str = ""
    standalone: bool = True
    context_before: str = ""
    context_after: str = ""
    start_time: float
    end_time: float
    first_segment: int
    last_segment: int
    # Bloc d'analyse d'origine (non persisté) : sert à la passe globale pour
    # éviter de vider un bloc entier au profit d'un autre.
    window_index: int = -1
