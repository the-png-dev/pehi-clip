"""Schémas d'entrée de l'API (validation des corps JSON)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import CATEGORIES
from .i18n import tr
from .lyrics.presets import LYRIC_FORMATS, LYRIC_FPS, STYLE_PRESETS
from .motion.catalog import FORMATS, FPS_OPTIONS
from .motion.models import BrandContext, FontId, MotionPalette

ASPECTS = ("9:16", "1:1", "16:9", "4:5")
REFRAMES = ("auto", "center", "blur")
MOTION_FORMATS = tuple(FORMATS)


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


class MotionCreate(BaseModel):
    """Création d'un film motion : brief + cadrage, le plan IA suit en file."""

    brief: str = Field(max_length=4000)
    title: str = Field(default="", max_length=120)
    context: str = Field(default="", max_length=12000)
    language: str = ""
    format: str = "16:9"
    duration_s: float = 18.0
    fps: int = 30
    palette_id: str = ""
    source_project_id: str = ""
    mode: Literal["templates", "cinetic"] = "cinetic"
    brand_kit_id: str = ""
    brand: BrandContext | None = None
    auto_plan: bool = True

    @field_validator("brief")
    @classmethod
    def _brief(cls, value: str) -> str:
        clean = " ".join((value or "").split())
        if len(clean) < 20:
            raise ValueError(tr("schema.motion_brief_short", min=20))
        return clean

    @field_validator("title", "palette_id", "source_project_id", "language")
    @classmethod
    def _clean(cls, value: str) -> str:
        return (value or "").strip()

    @field_validator("format")
    @classmethod
    def _format(cls, value: str) -> str:
        if value not in FORMATS:
            raise ValueError(tr("schema.unknown_format", value=value))
        return value

    @field_validator("fps")
    @classmethod
    def _fps(cls, value: int) -> int:
        if value not in FPS_OPTIONS:
            raise ValueError(tr("schema.motion_bad_fps"))
        return value

    @field_validator("duration_s")
    @classmethod
    def _duration(cls, value: float) -> float:
        if not 2.0 <= float(value) <= 120.0:
            raise ValueError(tr("schema.motion_bad_duration"))
        return round(float(value), 2)


class MotionPatch(BaseModel):
    """Édition d'un film motion (paramètres ou script complet validé)."""

    title: str | None = Field(default=None, max_length=120)
    brief: str | None = Field(default=None, max_length=4000)
    context: str | None = Field(default=None, max_length=12000)
    format: str | None = None
    duration_s: float | None = None
    fps: int | None = None
    palette_id: str | None = Field(default=None, max_length=24)
    mode: Literal["templates", "cinetic"] | None = None
    brand: BrandContext | None = None
    script: dict[str, Any] | None = None

    @field_validator("title", "palette_id", "context")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split()).strip()

    @field_validator("brief")
    @classmethod
    def _brief(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = " ".join(value.split())
        if len(clean) < 20:
            raise ValueError(tr("schema.motion_brief_short", min=20))
        return clean

    @field_validator("format")
    @classmethod
    def _format(cls, value: str | None) -> str | None:
        if value is not None and value not in FORMATS:
            raise ValueError(tr("schema.unknown_format", value=value))
        return value

    @field_validator("fps")
    @classmethod
    def _fps(cls, value: int | None) -> int | None:
        if value is not None and value not in FPS_OPTIONS:
            raise ValueError(tr("schema.motion_bad_fps"))
        return value

    @field_validator("duration_s")
    @classmethod
    def _duration(cls, value: float | None) -> float | None:
        if value is not None and not 2.0 <= float(value) <= 120.0:
            raise ValueError(tr("schema.motion_bad_duration"))
        return round(float(value), 2) if value is not None else None


class MotionPlanRequest(BaseModel):
    """Instruction de révision facultative pour régénérer le plan motion."""

    instruction: str = Field(default="", max_length=600)

    @field_validator("instruction")
    @classmethod
    def _instruction(cls, value: str) -> str:
        return " ".join((value or "").split())


class AutoResourcesRequest(BaseModel):
    """Consigne facultative pour la recherche automatique de ressources web."""

    instruction: str = Field(default="", max_length=600)

    @field_validator("instruction")
    @classmethod
    def _instruction(cls, value: str) -> str:
        return " ".join((value or "").split())


class MotionProviderSettingsPatch(BaseModel):
    """Clé API Flaticon (facultative) pour la recherche de ressources web."""

    flaticon_api_key: str | None = Field(default=None, max_length=300)
    clear_flaticon_api_key: bool = False

    @field_validator("flaticon_api_key")
    @classmethod
    def _key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()


class ResourceImport(BaseModel):
    """Import d'une ressource web (icône ou image) dans les médias du film."""

    provider: Literal["iconify", "flaticon", "openverse", "wikimedia"]
    id: str = Field(min_length=1, max_length=240)
    color: str = Field(default="", max_length=7)
    name: str = Field(default="", max_length=160)

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        raw = (value or "").strip()
        if raw and not re.fullmatch(r"#[0-9a-fA-F]{6}", raw):
            raise ValueError(tr("schema.motion_bad_color", value=raw[:16]))
        return raw

    @field_validator("name", "id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return (value or "").strip()


class UrlAssetImport(BaseModel):
    """Import direct d'une URL d'image/vidéo/audio (droits à vérifier par l'utilisateur)."""

    url: str = Field(min_length=8, max_length=2000)
    name: str = Field(default="", max_length=160)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        return (value or "").strip()

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return (value or "").strip()


class BrandKitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    brand: BrandContext = Field(default_factory=BrandContext)
    palette: MotionPalette | None = None
    font: FontId = "inter"
    logo_from_motion_id: str = ""

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        clean = " ".join((value or "").split())
        if not clean:
            raise ValueError(tr("schema.title_required"))
        return clean


class BrandKitPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    brand: BrandContext | None = None
    palette: MotionPalette | None = None
    font: FontId | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = " ".join(value.split())
        if not clean:
            raise ValueError(tr("schema.title_required"))
        return clean


class BrandKitApply(BaseModel):
    kit_id: str = Field(min_length=1, max_length=80)


class LyricLineInput(BaseModel):
    """Ligne de paroles éditée dans l'interface."""

    text: str = Field(min_length=1, max_length=400)
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        clean = " ".join((value or "").split())
        if not clean:
            raise ValueError(tr("schema.lyric_line_required"))
        return clean

    @model_validator(mode="after")
    def _span(self) -> LyricLineInput:
        if self.end <= self.start:
            raise ValueError(tr("schema.lyric_line_span"))
        return self


class LyricSequenceInput(BaseModel):
    """Séquence audio à conserver dans le rendu final (secondes, temps source)."""

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _span(self) -> LyricSequenceInput:
        if self.end - self.start < 0.2:
            raise ValueError(tr("schema.lyric_line_span"))
        return self


class LyricPatch(BaseModel):
    """Édition d'une vidéo lyrics : métadonnées, style, séquences ou paroles."""

    title: str | None = Field(default=None, max_length=120)
    style: str | None = None
    format: str | None = None
    fps: int | None = None
    language: str | None = Field(default=None, max_length=8)
    sequences: list[LyricSequenceInput] | None = Field(default=None, max_length=64)
    lines: list[LyricLineInput] | None = Field(default=None, max_length=600)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = " ".join(value.split())[:120]
        if not clean:
            raise ValueError(tr("schema.title_required"))
        return clean

    @field_validator("style")
    @classmethod
    def _style(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip().lower()
        if clean not in STYLE_PRESETS:
            raise ValueError(tr("schema.lyric_unknown_style", value=clean[:24]))
        return clean

    @field_validator("format")
    @classmethod
    def _format(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in LYRIC_FORMATS:
            raise ValueError(tr("schema.lyric_bad_format", value=value[:12]))
        return value

    @field_validator("fps")
    @classmethod
    def _fps(cls, value: int | None) -> int | None:
        if value is None:
            return None
        if value not in LYRIC_FPS:
            raise ValueError(tr("schema.lyric_bad_fps"))
        return value

    @field_validator("language")
    @classmethod
    def _language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip().lower()[:8]
        return clean

    @model_validator(mode="after")
    def _window(self) -> LyricPatch:
        if self.lines is not None:
            previous_start = 0.0
            for line in sorted(self.lines, key=lambda item: item.start):
                if line.start < previous_start - 1e-6:
                    raise ValueError(tr("schema.subtitle_overlap"))
                previous_start = line.start
        return self
