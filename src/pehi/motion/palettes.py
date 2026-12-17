"""Palettes curatées du Studio Motion."""

from __future__ import annotations

PALETTES: dict[str, dict[str, str]] = {
    "midnight": {"ground": "#0A0E1A", "ink": "#F5F2EA", "accent": "#4C7DFF"},
    "coral": {"ground": "#F6F1E7", "ink": "#171512", "accent": "#FF5A3C"},
    "sage": {"ground": "#E8EEE4", "ink": "#15201A", "accent": "#2E6B4F"},
    "amber": {"ground": "#241A0E", "ink": "#FFF4DF", "accent": "#FFB03A"},
    "ink": {"ground": "#0C0C0D", "ink": "#F7F7F5", "accent": "#D7FF3F"},
    "plum": {"ground": "#1B1324", "ink": "#F7F0FA", "accent": "#C998FF"},
}

DEFAULT_PALETTE = "midnight"


def palette_colors(palette_id: str) -> dict[str, str]:
    """Couleurs d'une palette, repli sur la palette par défaut si l'identifiant est inconnu."""
    colors = PALETTES.get(palette_id) or PALETTES[DEFAULT_PALETTE]
    return {"id": palette_id if palette_id in PALETTES else DEFAULT_PALETTE, **colors}


def palette_catalog() -> list[dict[str, str]]:
    return [{"id": key, **colors} for key, colors in PALETTES.items()]
