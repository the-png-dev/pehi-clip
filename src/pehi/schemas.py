"""Schémas d'entrée de l'API (validation des corps JSON)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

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


class YoutubeSettingsPatch(BaseModel):
    """Formulaire OAuth YouTube. Un secret vide conserve celui déjà enregistré."""

    client_id: str = ""
    client_secret: str | None = None
    clear_client_secret: bool = False


class TiktokSettingsPatch(BaseModel):
    """Formulaire OAuth TikTok. Un secret vide conserve celui déjà enregistré."""

    client_key: str = ""
    client_secret: str | None = None
    clear_client_secret: bool = False


class PublicationCreate(BaseModel):
    """Programmation d'un clip sur YouTube ou TikTok.

    YouTube (`mode=schedule`) envoie la vidéo en privé avec `publishAt` et
    laisse la plateforme publier à l'heure dite. TikTok n'a pas d'équivalent :
    Pehi-Clip déclenche l'envoi à l'échéance, en direct (`delivery=direct`) ou
    vers la boîte de réception (`delivery=draft`).
    """

    clip_id: str
    platform: Literal["youtube", "tiktok"] = "youtube"
    title: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    mode: Literal["now", "schedule"] = "schedule"
    publish_at: datetime | None = None
    privacy: Literal["public", "unlisted", "private", "friends"] = "public"
    delivery: Literal["direct", "draft"] = "direct"

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise ValueError("titre requis")
        if len(value) > 2200:
            raise ValueError("titre limité à 2 200 caractères")
        return value

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        value = (value or "").strip()
        if len(value) > 4900:
            raise ValueError("description limitée à 4 900 caractères")
        return value

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            tag = (raw or "").strip().lstrip("#").strip()
            if not tag:
                continue
            if len(tag) > 40:
                raise ValueError("un mot-clé dépasse 40 caractères")
            if tag not in cleaned:
                cleaned.append(tag)
        if len(cleaned) > 15:
            raise ValueError("15 mots-clés maximum")
        if sum(len(tag) + 1 for tag in cleaned) > 450:
            raise ValueError("mots-clés trop longs au total")
        return cleaned

    @model_validator(mode="after")
    def _platform_rules(self) -> PublicationCreate:
        if self.platform == "youtube":
            if len(self.title) > 100:
                raise ValueError("titre YouTube limité à 100 caractères")
            if "<" in self.title or ">" in self.title:
                raise ValueError("les chevrons sont interdits dans un titre YouTube")
            if self.privacy == "friends":
                raise ValueError("la visibilité « amis » est réservée à TikTok")
            self.delivery = "direct"
        else:
            if self.privacy == "unlisted":
                raise ValueError("TikTok ne propose pas de visibilité « non répertoriée »")

        if self.mode == "schedule":
            if self.publish_at is None:
                raise ValueError("date de publication requise")
            moment = self.publish_at
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            if moment <= datetime.now(UTC) + timedelta(minutes=1):
                raise ValueError(
                    "la date de publication doit être au moins une minute dans le futur"
                )
            self.publish_at = moment
        else:
            self.publish_at = None
        return self
