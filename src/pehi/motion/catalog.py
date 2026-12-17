"""Catalogue sérialisable : formats, templates, transitions et fonds."""

from __future__ import annotations

from ..i18n import tr
from .i18n_keys import description_key, label_key

FORMATS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}

FPS_OPTIONS = (30, 60)
DEFAULT_FPS = 30

TRANSITIONS = ("cut", "resolution_cut", "bands", "seam", "matte", "rack")
GROUNDS = ("auto", "solid", "grid", "glow")

# Champs utilisés par chaque template, bornes de durée conseillées et exemple.
TEMPLATES: dict[str, dict] = {
    "kinetic_title": {
        "fields": ("kicker", "text", "subtext"),
        "duration": (1.6, 4.5),
        "min_scenes": 1,
        "example": {
            "template": "kinetic_title",
            "duration": 3.2,
            "kicker": "Version 2",
            "text": "Écrivez moins.",
            "subtext": "Dites mieux.",
            "emphasis": ["moins"],
        },
    },
    "brand": {
        "fields": ("kicker", "text", "subtext"),
        "duration": (1.8, 4.0),
        "min_scenes": 1,
        "example": {
            "template": "brand",
            "duration": 2.4,
            "kicker": "Terminal de négoce agro",
            "text": "NÉGOCEX",
            "subtext": "",
        },
    },
    "exchange": {
        "fields": ("kicker", "text", "subtext"),
        "duration": (2.2, 5.0),
        "min_scenes": 1,
        "example": {
            "template": "exchange",
            "duration": 3.8,
            "text": "Haben Sie Zeit?",
            "subtext": "Hast du Zeit?",
            "emphasis": ["Hast du"],
        },
    },
    "roll": {
        "fields": ("text", "lines"),
        "duration": (2.4, 6.0),
        "min_scenes": 1,
        "example": {
            "template": "roll",
            "duration": 4.0,
            "text": "Trois idées",
            "lines": ["Une seule scène.", "Un seul lieu de lecture.", "Un seul mouvement."],
        },
    },
    "stat": {
        "fields": ("kicker", "text", "subtext"),
        "duration": (1.8, 4.0),
        "min_scenes": 1,
        "example": {
            "template": "stat",
            "duration": 2.8,
            "kicker": "Le résultat",
            "text": "×3",
            "subtext": "plus vite à publier",
        },
    },
    "passing_words": {
        "fields": ("kicker", "text", "lines"),
        "duration": (2.0, 4.5),
        "min_scenes": 1,
        "example": {
            "template": "passing_words",
            "duration": 3.0,
            "kicker": "Tout reste lisible",
            "text": "Une seule ligne",
            "lines": ["idée", "preuve", "rythme", "silence", "retour"],
        },
    },
    "end_card": {
        "fields": ("kicker", "text", "subtext"),
        "duration": (1.8, 4.0),
        "min_scenes": 1,
        "example": {
            "template": "end_card",
            "duration": 2.4,
            "kicker": "Disponible maintenant",
            "text": "Pehi-Clip",
            "subtext": "Des clips qui tiennent debout.",
        },
    },
    "custom": {
        "fields": ("code",),
        "duration": (0.5, 12.0),
        "min_scenes": 1,
        "example": {
            "template": "custom",
            "duration": 3.0,
            "code": "import skia as sk\n\ndef render_frame(t, i, ctx):\n    surface = sk.Surface(ctx.width, ctx.height)\n    surface.getCanvas().clear(0xFF080B10)\n    return surface.makeImageSnapshot().toarray()[..., :3]",
        },
    },
}

TEMPLATE_ORDER = tuple(TEMPLATES)


FORMAT_LABEL_KEYS = {
    "16:9": "motion.format.wide.label",
    "9:16": "motion.format.portrait.label",
    "1:1": "motion.format.square.label",
}


def format_catalog() -> list[dict]:
    return [
        {
            "id": key,
            "width": dims[0],
            "height": dims[1],
            "label_key": FORMAT_LABEL_KEYS.get(key, key),
            "label": tr(FORMAT_LABEL_KEYS.get(key, key)),
        }
        for key, dims in FORMATS.items()
    ]


def template_catalog() -> list[dict]:
    return [
        {
            "id": key,
            "fields": list(meta["fields"]),
            "min_duration": meta["duration"][0],
            "max_duration": meta["duration"][1],
            "label_key": label_key(key, "template"),
            "description_key": description_key(key, "template"),
            "label": tr(label_key(key, "template")),
            "description": tr(description_key(key, "template")),
            "example": meta["example"],
        }
        for key, meta in TEMPLATES.items()
    ]


def transition_catalog() -> list[dict]:
    return [
        {
            "id": key,
            "label_key": label_key(key, "transition"),
            "label": tr(label_key(key, "transition")),
        }
        for key in TRANSITIONS
    ]


def ground_catalog() -> list[str]:
    return list(GROUNDS)
