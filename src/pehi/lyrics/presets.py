"""Formats, styles et palettes du Studio Lyrics.

Chaque style est une grammaire visuelle complète : typographie, animation du
mot actif, fond procédural, visualiseur et réaction au tempo. Les presets sont
volontairement contrastés pour couvrir les codes des vidéos lyrics virales
(vertical, texte plein cadre, mot actif mis en avant, fond en mouvement).
"""

from __future__ import annotations

from ..i18n import tr

LYRIC_FORMATS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}
LYRIC_FPS = (30, 60)
DEFAULT_STYLE = "viral"
DEFAULT_FORMAT = "9:16"

STYLE_ORDER = ("viral", "neon", "aura", "punch", "cinema", "karaoke", "retro")

STYLE_PRESETS: dict[str, dict] = {
    "viral": {
        "label": "Viral",
        "description": "Bold capitals, yellow active word, beat bars",
        "font": "inter",
        "weight": 880,
        "uppercase": True,
        "tracking": -0.005,
        "max_words": 4,
        "max_chars": 22,
        "animation": "pop",
        "active_scale": 1.16,
        "outline_w": 14,
        "beat": 0.06,
        "bg": "bars",
        "visualizer": True,
        "particles": 0,
        "grain": 0.05,
        "vignette": 0.35,
        "colors": {
            "ground": "#09060F",
            "ink": "#FFFFFF",
            "accent": "#FFE14D",
            "accent2": "#FF3D7F",
            "outline": "#07050B",
        },
    },
    "neon": {
        "label": "Neon",
        "description": "Cyan glow, magenta halo, electric night",
        "font": "geist",
        "weight": 780,
        "uppercase": True,
        "tracking": 0.01,
        "max_words": 4,
        "max_chars": 22,
        "animation": "neon",
        "active_scale": 1.08,
        "outline_w": 4,
        "beat": 0.05,
        "bg": "aurora",
        "visualizer": True,
        "particles": 12,
        "grain": 0.05,
        "vignette": 0.4,
        "colors": {
            "ground": "#04070F",
            "ink": "#E9FBFF",
            "accent": "#38F2FF",
            "accent2": "#FF4FF2",
            "outline": "#04141F",
        },
    },
    "aura": {
        "label": "Aura",
        "description": "Pastel glow, soft blobs, floating words",
        "font": "inter",
        "weight": 700,
        "uppercase": False,
        "tracking": 0.0,
        "max_words": 5,
        "max_chars": 26,
        "animation": "float",
        "active_scale": 1.06,
        "outline_w": 0,
        "beat": 0.05,
        "bg": "blobs",
        "visualizer": False,
        "particles": 26,
        "grain": 0.04,
        "vignette": 0.3,
        "colors": {
            "ground": "#150A28",
            "ink": "#FFF6FB",
            "accent": "#FF9BD2",
            "accent2": "#8B7BFF",
            "outline": "#1A0B2E",
        },
    },
    "punch": {
        "label": "Punch",
        "description": "Cream and coral, slammed caps, hard beat",
        "font": "inter",
        "weight": 900,
        "uppercase": True,
        "tracking": -0.015,
        "max_words": 3,
        "max_chars": 18,
        "animation": "slam",
        "active_scale": 1.24,
        "outline_w": 10,
        "beat": 0.08,
        "bg": "grid",
        "visualizer": True,
        "particles": 0,
        "grain": 0.05,
        "vignette": 0.18,
        "colors": {
            "ground": "#F4EDE0",
            "ink": "#111111",
            "accent": "#FF4A2A",
            "accent2": "#111111",
            "outline": "#F4EDE0",
        },
    },
    "cinema": {
        "label": "Cinema",
        "description": "Light serif-like caps, wide tracking, quiet elegance",
        "font": "inter",
        "weight": 360,
        "uppercase": False,
        "tracking": 0.045,
        "max_words": 6,
        "max_chars": 32,
        "animation": "fade",
        "active_scale": 1.0,
        "outline_w": 0,
        "beat": 0.02,
        "bg": "solid",
        "visualizer": False,
        "particles": 8,
        "grain": 0.08,
        "vignette": 0.55,
        "colors": {
            "ground": "#0A0A0C",
            "ink": "#F4EFE4",
            "accent": "#E6C47A",
            "accent2": "#F4EFE4",
            "outline": "#000000",
        },
    },
    "karaoke": {
        "label": "Karaoke",
        "description": "Progressive fill word by word, amber in the night",
        "font": "inter",
        "weight": 760,
        "uppercase": False,
        "tracking": 0.0,
        "max_words": 5,
        "max_chars": 28,
        "animation": "karaoke",
        "active_scale": 1.0,
        "outline_w": 0,
        "beat": 0.05,
        "bg": "blobs",
        "visualizer": True,
        "particles": 0,
        "grain": 0.04,
        "vignette": 0.35,
        "colors": {
            "ground": "#0D1018",
            "ink": "#F3F5FB",
            "accent": "#FFC24B",
            "accent2": "#FF6B4A",
            "outline": "#070910",
        },
    },
    "retro": {
        "label": "Retro",
        "description": "VHS scanlines, chromatic split, neon-pink night",
        "font": "geist",
        "weight": 800,
        "uppercase": True,
        "tracking": 0.02,
        "max_words": 4,
        "max_chars": 22,
        "animation": "glitch",
        "active_scale": 1.06,
        "outline_w": 6,
        "beat": 0.06,
        "bg": "scan",
        "visualizer": False,
        "particles": 0,
        "grain": 0.13,
        "vignette": 0.5,
        "colors": {
            "ground": "#130720",
            "ink": "#FAF2FF",
            "accent": "#FF3FA4",
            "accent2": "#33F0FF",
            "outline": "#050208",
        },
    },
}


def style_preset(style: str) -> dict:
    """Preset résolu (repli sur le style viral si l'identifiant est inconnu)."""
    return STYLE_PRESETS.get(str(style or ""), STYLE_PRESETS[DEFAULT_STYLE])


def style_colors(style: str) -> dict[str, str]:
    return dict(style_preset(style)["colors"])


def style_catalog() -> list[dict]:
    catalog: list[dict] = []
    for key in STYLE_ORDER:
        meta = STYLE_PRESETS[key]
        label_key = f"lyric.style.{key}.label"
        description_key = f"lyric.style.{key}.description"
        label = tr(label_key)
        description = tr(description_key)
        catalog.append(
            {
                "id": key,
                "label": meta["label"] if label == label_key else label,
                "description": (
                    meta["description"] if description == description_key else description
                ),
                "colors": dict(meta["colors"]),
                "animation": meta["animation"],
                "uppercase": meta["uppercase"],
                "font": meta["font"],
                "max_words": meta["max_words"],
                "max_chars": meta["max_chars"],
            }
        )
    return catalog


def format_catalog() -> list[dict]:
    return [
        {
            "id": key,
            "width": dims[0],
            "height": dims[1],
            "label": tr(f"lyric.format.{key}.label"),
        }
        for key, dims in LYRIC_FORMATS.items()
    ]
