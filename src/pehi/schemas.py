"""Schémas d'entrée de l'API (validation des corps JSON)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import CATEGORIES
from .i18n import tr

ASPECTS = ("9:16", "1:1", "16:9", "4:5")
REFRAMES = ("auto", "center", "blur")


class LanguagePatch(BaseModel):
    """Langue de l'interface (en/fr), utilisée aussi par le worker et la CLI."""

    language: str = "en"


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
            raise ValueError(tr("schema.unknown_format", value=value))
        return value

    @field_validator("reframe")
    @classmethod
    def _reframe(cls, value: str) -> str:
        if value not in REFRAMES:
            raise ValueError(tr("schema.unknown_reframe", value=value))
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
            raise ValueError(tr("schema.unknown_format", value=value))
        return value

    @field_validator("reframe")
    @classmethod
    def _reframe(cls, value: str | None) -> str | None:
        if value is not None and value not in REFRAMES:
            raise ValueError(tr("schema.unknown_reframe", value=value))
        return value

    @field_validator("end_time")
    @classmethod
    def _positive(cls, value: float | None) -> float | None:
        if value is not None and value < 0:
            raise ValueError(tr("schema.negative_timecode"))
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
            raise ValueError(tr("schema.unknown_category", value=value))
        return value


class SubtitleEdit(BaseModel):
    """Correction d'une ligne de sous-titre (temps relatifs au clip)."""

    start: float
    end: float
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError(tr("schema.subtitle_text_required"))
        return clean


class SubtitlesPatch(BaseModel):
    edits: list[SubtitleEdit] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def _ordered(self) -> SubtitlesPatch:
        previous = 0.0
        for edit in sorted(self.edits, key=lambda item: item.start):
            if edit.start < 0 or edit.end <= edit.start:
                raise ValueError(tr("schema.subtitle_span"))
            if edit.start < previous - 1e-6:
                raise ValueError(tr("schema.subtitle_overlap"))
            previous = edit.end
        return self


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
            raise ValueError(tr("schema.title_required"))
        if len(value) > 2200:
            raise ValueError(tr("schema.title_too_long"))
        return value

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        value = (value or "").strip()
        if len(value) > 4900:
            raise ValueError(tr("schema.description_too_long"))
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
                raise ValueError(tr("schema.tag_too_long"))
            if tag not in cleaned:
                cleaned.append(tag)
        if len(cleaned) > 15:
            raise ValueError(tr("schema.too_many_tags"))
        if sum(len(tag) + 1 for tag in cleaned) > 450:
            raise ValueError(tr("schema.tags_total_too_long"))
        return cleaned

    @model_validator(mode="after")
    def _platform_rules(self) -> PublicationCreate:
        if self.platform == "youtube":
            if len(self.title) > 100:
                raise ValueError(tr("schema.youtube_title_100"))
            if "<" in self.title or ">" in self.title:
                raise ValueError(tr("schema.youtube_brackets"))
            if self.privacy == "friends":
                raise ValueError(tr("schema.friends_tiktok_only"))
            self.delivery = "direct"
        else:
            if self.privacy == "unlisted":
                raise ValueError(tr("schema.tiktok_no_unlisted"))

        if self.mode == "schedule":
            if self.publish_at is None:
                raise ValueError(tr("schema.publish_date_required"))
            moment = self.publish_at
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            if moment <= datetime.now(UTC) + timedelta(minutes=1):
                raise ValueError(tr("schema.publish_date_future"))
            self.publish_at = moment
        else:
            self.publish_at = None
        return self
