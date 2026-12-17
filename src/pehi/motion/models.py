"""Modèle de script motion : scènes, transitions, palette, validation."""

from __future__ import annotations

import ast
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..i18n import tr

TemplateId = Literal[
    "kinetic_title",
    "brand",
    "exchange",
    "roll",
    "stat",
    "passing_words",
    "end_card",
    "custom",
]
FontId = Literal["inter", "geist"]
TransitionId = Literal["cut", "resolution_cut", "bands", "seam", "matte", "rack"]
GroundId = Literal["auto", "solid", "grid", "glow"]

HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_DURATION_S = 60.0
MIN_TOTAL_S = 2.0
MAX_SCENES = 12
MIN_SCENE_S = 0.5
MAX_SCENE_S = 12.0
MAX_CODE_CHARS = 60000


def validate_scene_code(code: str) -> str:
    """Valide la syntaxe et le point d'entrée d'une scène Cinetic custom."""
    clean = str(code or "").strip()
    if not clean:
        raise ValueError(tr("schema.motion_code_required"))
    if len(clean) > MAX_CODE_CHARS:
        raise ValueError(tr("schema.motion_code_too_long", max=MAX_CODE_CHARS))
    try:
        tree = ast.parse(clean)
    except SyntaxError as exc:
        raise ValueError(
            tr("schema.motion_code_syntax", line=exc.lineno or 0, error=exc.msg)
        ) from exc
    names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if not names & {"render_frame", "frame"}:
        raise ValueError(tr("schema.motion_code_entry"))
    return clean


def _clean(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _clean_list(values: object, *, max_items: int, max_len: int) -> list[str]:
    if not isinstance(values, list):
        values = [values] if values else []
    cleaned: list[str] = []
    for raw in values:
        item = _clean(raw)
        if not item:
            continue
        if len(item) > max_len:
            raise ValueError(tr("schema.motion_item_too_long", max=max_len, value=item[:30]))
        if item not in cleaned:
            cleaned.append(item)
    if len(cleaned) > max_items:
        raise ValueError(tr("schema.motion_too_many_items", max=max_items))
    return cleaned


def _hex_or(value: object, fallback: str) -> str:
    raw = str(value or "").strip()
    return raw.upper() if HEX_COLOR.match(raw) else fallback


class MotionPalette(BaseModel):
    """Palette effective du film (couleurs éditables)."""

    id: str = "midnight"
    ground: str = "#0A0E1A"
    ink: str = "#F5F2EA"
    accent: str = "#4C7DFF"

    @field_validator("id")
    @classmethod
    def _palette_id(cls, value: str) -> str:
        clean = _clean(value).lower() or "midnight"
        return clean[:24]

    @field_validator("ground", "ink", "accent")
    @classmethod
    def _color(cls, value: str) -> str:
        raw = str(value or "").strip()
        if not HEX_COLOR.match(raw):
            raise ValueError(tr("schema.motion_bad_color", value=raw[:16]))
        return raw.upper()


class Transition(BaseModel):
    type: TransitionId = "cut"
    duration: float = Field(default=0.0, ge=0.0, le=0.9)


class AudioCue(BaseModel):
    """Cue audio d'un film : asset audio placé à un instant, avec gain optionnel."""

    asset: str = Field(min_length=1, max_length=120)
    at: float = Field(default=0.0, ge=0.0, le=MAX_DURATION_S)
    gain_db: float = Field(default=0.0, ge=-40.0, le=12.0)
    loop: bool = False

    @field_validator("asset")
    @classmethod
    def _asset(cls, value: str) -> str:
        clean = _clean(value)
        if not clean:
            raise ValueError(tr("schema.motion_audio_asset_required"))
        return clean


class Scene(BaseModel):
    id: str = Field(default_factory=lambda: f"s{uuid.uuid4().hex[:6]}")
    template: TemplateId = "kinetic_title"
    duration: float = Field(default=3.0, ge=MIN_SCENE_S, le=MAX_SCENE_S)
    text: str = ""
    kicker: str = ""
    subtext: str = ""
    lines: list[str] = Field(default_factory=list, max_length=6)
    emphasis: list[str] = Field(default_factory=list, max_length=6)
    transition: Transition = Field(default_factory=Transition)
    ground: GroundId = "auto"
    code: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "", _clean(value))[:24]
        return clean or f"s{uuid.uuid4().hex[:6]}"

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        clean = _clean(value)
        if len(clean) > 120:
            raise ValueError(tr("schema.motion_text_too_long", max=120))
        return clean

    @field_validator("kicker")
    @classmethod
    def _kicker(cls, value: str) -> str:
        clean = _clean(value)
        if len(clean) > 40:
            raise ValueError(tr("schema.motion_text_too_long", max=40))
        return clean

    @field_validator("subtext")
    @classmethod
    def _subtext(cls, value: str) -> str:
        clean = _clean(value)
        if len(clean) > 160:
            raise ValueError(tr("schema.motion_text_too_long", max=160))
        return clean

    @field_validator("lines")
    @classmethod
    def _lines(cls, value: list[str]) -> list[str]:
        return _clean_list(value, max_items=6, max_len=60)

    @field_validator("emphasis")
    @classmethod
    def _emphasis(cls, value: list[str]) -> list[str]:
        return _clean_list(value, max_items=6, max_len=40)

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        raw = str(value or "").strip()
        if len(raw) > MAX_CODE_CHARS:
            raise ValueError(tr("schema.motion_code_too_long", max=MAX_CODE_CHARS))
        return raw

    @model_validator(mode="after")
    def _template_requirements(self) -> Scene:
        if self.template == "custom":
            self.code = validate_scene_code(self.code)
            return self
        if self.template in ("kinetic_title", "brand", "end_card") and not self.text:
            raise ValueError(tr("schema.motion_text_required", template=self.template))
        if self.template == "exchange" and not (self.text and self.subtext):
            raise ValueError(tr("schema.motion_exchange_required"))
        if self.template == "stat" and not (self.text and self.subtext):
            raise ValueError(tr("schema.motion_stat_required"))
        if self.template == "roll":
            readings = self.lines or [s for s in (self.text, self.subtext) if s]
            if len(readings) < 2:
                raise ValueError(tr("schema.motion_roll_required"))
        if self.template == "passing_words" and not self.text:
            raise ValueError(tr("schema.motion_text_required", template=self.template))
        return self


class BrandContext(BaseModel):
    """Éléments de marque fournis par l'utilisateur (source de vérité pour l'IA)."""

    name: str = ""
    baseline: str = ""
    positioning: str = ""
    audience: str = ""
    tone: str = ""
    proof_points: list[str] = Field(default_factory=list, max_length=10)
    offers: list[str] = Field(default_factory=list, max_length=8)
    cta: str = ""
    legal: str = ""
    website: str = ""
    links: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("name", "cta")
    @classmethod
    def _name_cta(cls, value: str) -> str:
        return _clean(value)[:120]

    @field_validator("baseline", "website")
    @classmethod
    def _baseline_site(cls, value: str) -> str:
        return _clean(value)[:200]

    @field_validator("positioning", "audience", "tone", "legal")
    @classmethod
    def _long(cls, value: str) -> str:
        return _clean(value)[:800]

    @field_validator("proof_points")
    @classmethod
    def _proofs(cls, value: list[str]) -> list[str]:
        return _clean_list(value, max_items=10, max_len=220)

    @field_validator("offers")
    @classmethod
    def _offers(cls, value: list[str]) -> list[str]:
        return _clean_list(value, max_items=8, max_len=160)

    @field_validator("links")
    @classmethod
    def _links(cls, value: list[str]) -> list[str]:
        return _clean_list(value, max_items=8, max_len=300)


class MotionScript(BaseModel):
    """Script complet d'un film motion, éditable dans l'interface."""

    title: str = Field(min_length=1, max_length=120)
    logline: str = ""
    language: str = "en"
    font: FontId = "inter"
    palette: MotionPalette = Field(default_factory=MotionPalette)
    audio: list[AudioCue] = Field(default_factory=list, max_length=24)
    scenes: list[Scene] = Field(min_length=1, max_length=MAX_SCENES)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        clean = _clean(value)
        if not clean:
            raise ValueError(tr("schema.title_required"))
        if len(clean) > 120:
            raise ValueError(tr("schema.motion_text_too_long", max=120))
        return clean

    @field_validator("logline")
    @classmethod
    def _logline(cls, value: str) -> str:
        clean = _clean(value)
        if len(clean) > 240:
            raise ValueError(tr("schema.motion_text_too_long", max=240))
        return clean

    @field_validator("language")
    @classmethod
    def _language(cls, value: str) -> str:
        clean = _clean(value).lower().replace("_", "-")
        if "-" in clean:
            clean = clean.split("-", 1)[0]
        if not re.fullmatch(r"[a-z]{2,8}", clean or ""):
            return "en"
        return clean

    @model_validator(mode="after")
    def _script_checks(self) -> MotionScript:
        ids = [scene.id for scene in self.scenes]
        if len(set(ids)) != len(ids):
            raise ValueError(tr("schema.motion_duplicate_scene"))
        total = self.total_duration
        if total < MIN_TOTAL_S:
            raise ValueError(tr("schema.motion_total_too_short", min=MIN_TOTAL_S))
        if total > MAX_DURATION_S:
            raise ValueError(tr("schema.motion_total_too_long", max=MAX_DURATION_S))
        return self

    @property
    def total_duration(self) -> float:
        return round(sum(scene.duration for scene in self.scenes), 3)

    def starts(self) -> list[float]:
        """Instant de départ de chaque scène (durées séquentielles)."""
        out: list[float] = []
        cursor = 0.0
        for scene in self.scenes:
            out.append(cursor)
            cursor += scene.duration
        return out
