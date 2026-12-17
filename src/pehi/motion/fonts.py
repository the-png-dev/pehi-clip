"""Résolution des polices du Studio Motion."""

from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..errors import RenderError
from ..i18n import tr

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
BUNDLED_FONT = ASSETS_DIR / "Inter.ttf"
GEIST_FONT = ASSETS_DIR / "Geist.ttf"
JETBRAINS_FONT = ASSETS_DIR / "JetBrainsMono.ttf"

# familles proposées : (police display, police des libellés/kickers)
FAMILIES: dict[str, tuple[Path, Path]] = {
    "inter": (BUNDLED_FONT, BUNDLED_FONT),
    "geist": (GEIST_FONT, JETBRAINS_FONT),
}

DEFAULT_FAMILY = "inter"


def family_catalog() -> list[dict[str, str]]:
    return [
        {"id": key, "label": tr(f"motion.font.{key}.label")}
        for key in FAMILIES
    ]


def font_paths(settings: Settings, family: str = DEFAULT_FAMILY) -> tuple[Path, Path]:
    """Polices (display, libellés) d'un film.

    Un réglage explicite ``motion_font`` l'emporte sur la famille choisie.
    """
    configured = (settings.motion_font or "").strip()
    if configured:
        path = Path(configured).expanduser()
        if not path.is_file():
            raise RenderError(tr("motion.font_missing", path=str(path)))
        return path, path
    display, label = FAMILIES.get(family, FAMILIES[DEFAULT_FAMILY])
    for path in (display, label):
        if not path.is_file():
            raise RenderError(tr("motion.font_missing", path=str(path)))
    return display, label


def font_path(settings: Settings) -> Path:
    """Police display du rendu (compatibilité)."""
    return font_paths(settings)[0]
