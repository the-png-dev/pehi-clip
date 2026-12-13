"""Schémas d'entrée de l'API (validation des corps JSON)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from .config import CATEGORIES

ASPECTS = ("9:16", "1:1", "16:9", "4:5")
REFRAMES = ("auto", "center", "blur")


class ClipCreate(BaseModel):
    moment_id: str
    aspect: str = "9:16"
    reframe: str = "auto"
    auto_render: bool = True
    style: dict[str, Any] = Field(default_factory=dict)

    @field_validator("aspect")
    @classmethod
    def _aspect(cls, value: str) -> str:
        if value not in ASPECTS:
            raise ValueError(f"format inconnu : {value}")
        return value

    @field_validator("reframe")
    @classmethod
    def _reframe(cls, value: str) -> str:
        if value not in REFRAMES:
            raise ValueError(f"cadrage inconnu : {value}")
        return value


class ClipPatch(BaseModel):
    title: str | None = None
    start_time: float | None = None
    end_time: float | None = None
    aspect: str | None = None
    reframe: str | None = None
    style: dict[str, Any] | None = None

    @field_validator("aspect")
    @classmethod
    def _aspect(cls, value: str | None) -> str | None:
        if value is not None and value not in ASPECTS:
            raise ValueError(f"format inconnu : {value}")
        return value

    @field_validator("reframe")
    @classmethod
    def _reframe(cls, value: str | None) -> str | None:
        if value is not None and value not in REFRAMES:
            raise ValueError(f"cadrage inconnu : {value}")
        return value

    @field_validator("end_time")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value < 0:
            raise ValueError("timecode négatif")
        return value


class MomentPatch(BaseModel):
    selected: bool | None = None
    title: str | None = None
    start_time: float | None = None
    end_time: float | None = None
    category: str | None = None

    @field_validator("category")
    @classmethod
    def _category(cls, value: str | None) -> str | None:
        if value is not None and value not in CATEGORIES:
            raise ValueError(f"catégorie inconnue : {value}")
        return value


class AiSettingsPatch(BaseModel):
    """Formulaire IA. `api_key` absent = conserver la clé existante."""

    provider: str = ""
    model: str = ""
    base_url: str = ""
    api_key: str | None = None
    clear_api_key: bool = False
