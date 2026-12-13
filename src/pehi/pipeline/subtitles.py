"""Sous-titres ASS : mot prononcé animé, accroche, watermark, progression.

Le rendu se fait en une seule passe ffmpeg grâce à libass : pas de fichier
intermédiaire vidéo, pas de perte de qualité.

Le style est décrit par un preset (``impact``, ``hormozi``, ``karaoke``…) puis
surchargé par le clip. Les animations sont des balises ASS ``\\t`` appliquées au
seul mot actif : le reste de la ligne reste stable. Le mode karaoké utilise le
remplissage natif de libass (``\\kf``), plus fluide qu'un changement de couleur.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from typing import Any

from ..i18n import tr

ANIMATIONS = ("none", "pop", "bounce", "zoom", "shake", "karaoke")
HIGHLIGHTS = ("color", "halo", "underline", "none")
POSITIONS = ("bottom", "middle", "top")

_HEX_COLOR = re.compile(r"^#?([0-9a-fA-F]{6})$")

# Valeurs de repli. Les presets ne redéfinissent que ce qui change.
DEFAULT_STYLE: dict[str, Any] = {
    "size": 74,
    "active": "#FFC24B",
    "primary": "#FFFFFF",
    "outline": "#08080A",
    "outline_w": 4,
    "shadow": 2,
    "uppercase": True,
    "max_words": 3,
    "max_chars": 20,
    "bold": True,
    "margin_v": 260,
    "position": "bottom",
    "animation": "pop",
    "highlight": "color",
    "halo": "",
    "halo_w": 11,
    "active_scale": 1.06,
    "emphasis": False,
    "spacing": 0,
    "palette": [],
}

PRESETS: dict[str, dict] = {
    "impact": {
        "size": 74,
        "active": "#FFC24B",
        "primary": "#FFFFFF",
        "outline": "#08080A",
        "outline_w": 4,
        "shadow": 2,
        "uppercase": True,
        "max_words": 3,
        "max_chars": 20,
        "bold": True,
        "margin_v": 260,
        "animation": "pop",
        "highlight": "color",
    },
    "clean": {
        "size": 60,
        "active": "#9BE7C4",
        "primary": "#F7F7F5",
        "outline": "#0B0B0C",
        "outline_w": 3,
        "shadow": 1,
        "uppercase": False,
        "max_words": 4,
        "max_chars": 26,
        "bold": False,
        "margin_v": 220,
        "animation": "zoom",
        "highlight": "color",
        "active_scale": 1.0,
        "emphasis": True,
        "spacing": 1,
    },
    "punch": {
        "size": 86,
        "active": "#FF5A3C",
        "primary": "#FFFDF6",
        "outline": "#050506",
        "outline_w": 6,
        "shadow": 0,
        "uppercase": True,
        "max_words": 2,
        "max_chars": 15,
        "bold": True,
        "margin_v": 300,
        "animation": "shake",
        "highlight": "color",
        "active_scale": 1.12,
        "emphasis": True,
    },
    # Le look « Hormozi » : capitales, contour épais, mot actif surligné.
    "hormozi": {
        "size": 80,
        "active": "#FFE24B",
        "primary": "#FFFFFF",
        "outline": "#050506",
        "outline_w": 6,
        "shadow": 0,
        "uppercase": True,
        "max_words": 2,
        "max_chars": 16,
        "bold": True,
        "margin_v": 280,
        "animation": "pop",
        "highlight": "halo",
        "halo": "#0A0A0B",
        "halo_w": 14,
        "active_scale": 1.08,
        "emphasis": True,
    },
    # Remplissage progressif natif : la ligne reste lisible, le mot se colore.
    "karaoke": {
        "size": 64,
        "active": "#FFD84D",
        "primary": "#FFFFFF",
        "outline": "#08080A",
        "outline_w": 4,
        "shadow": 1,
        "uppercase": False,
        "max_words": 4,
        "max_chars": 26,
        "bold": True,
        "margin_v": 240,
        "animation": "karaoke",
        "highlight": "color",
        "active_scale": 1.0,
    },
    "neon": {
        "size": 70,
        "active": "#38F2FF",
        "primary": "#F4FDFF",
        "outline": "#04141F",
        "outline_w": 3,
        "shadow": 0,
        "uppercase": True,
        "max_words": 3,
        "max_chars": 20,
        "bold": True,
        "margin_v": 260,
        "animation": "zoom",
        "highlight": "halo",
        "halo": "#38F2FF",
        "halo_w": 4,
        "active_scale": 1.08,
    },
    "bounce": {
        "size": 78,
        "active": "#FF5DA2",
        "primary": "#FFFFFF",
        "outline": "#140814",
        "outline_w": 5,
        "shadow": 0,
        "uppercase": True,
        "max_words": 3,
        "max_chars": 18,
        "bold": True,
        "margin_v": 270,
        "animation": "bounce",
        "highlight": "color",
        "active_scale": 1.1,
        "emphasis": True,
    },
    "cinema": {
        "size": 54,
        "active": "#F2D06B",
        "primary": "#F5F2EA",
        "outline": "#000000",
        "outline_w": 2,
        "shadow": 1,
        "uppercase": False,
        "max_words": 5,
        "max_chars": 34,
        "bold": False,
        "margin_v": 200,
        "animation": "none",
        "highlight": "underline",
        "active_scale": 1.0,
        "spacing": 2,
    },
    # Couleurs alternées : chaque mot prononcé change de teinte.
    "vivid": {
        "size": 76,
        "active": "#FFE24B",
        "primary": "#FFFFFF",
        "outline": "#07070A",
        "outline_w": 4,
        "shadow": 0,
        "uppercase": True,
        "max_words": 3,
        "max_chars": 19,
        "bold": True,
        "margin_v": 260,
        "animation": "pop",
        "highlight": "color",
        "palette": ["#FFE24B", "#7BE0C1", "#7FB8FF", "#FF8BC7"],
        "active_scale": 1.07,
    },
}

PRESET_ORDER = (
    "impact",
    "clean",
    "punch",
    "hormozi",
    "karaoke",
    "neon",
    "bounce",
    "cinema",
    "vivid",
)

PRESET_META: dict[str, dict[str, str]] = {
    "impact": {"label": "Impact", "description": "Capitales, mot actif ambre"},
    "clean": {"label": "Net", "description": "Bas de casse, vert d'eau"},
    "punch": {"label": "Punch", "description": "2 mots, rouge corail"},
    "hormozi": {"label": "Hormozi", "description": "Halo jaune, contours épais"},
    "karaoke": {"label": "Karaoké", "description": "Remplissage mot par mot"},
    "neon": {"label": "Néon", "description": "Halo cyan, zoom lumineux"},
    "bounce": {"label": "Rebond", "description": "Écrasement et détente"},
    "cinema": {"label": "Cinéma", "description": "Sobre, souligné, bas de casse"},
    "vivid": {"label": "Vivid", "description": "Couleurs alternées"},
}

FUNCTION_WORDS = {
    "il", "elle", "ils", "elles", "je", "tu", "on", "nous", "vous",
    "le", "la", "les", "un", "une", "de", "des", "du", "que", "qui",
    "et", "mais", "donc", "car", "est", "a", "avait", "c'est", "ce",
}


def _hex_to_ass(color: str, *, alpha: float = 1.0) -> str:
    color = (color or "#FFFFFF").lstrip("#")
    if len(color) != 6:
        color = "FFFFFF"
    red, green, blue = color[0:2], color[2:4], color[4:6]
    alpha_byte = int(round((1.0 - max(0.0, min(1.0, alpha))) * 255))
    return f"&H{alpha_byte:02X}{blue}{green}{red}".upper()


def _color(value: object, fallback: str) -> str:
    match = _HEX_COLOR.fullmatch(str(value or "").strip())
    if match is None:
        return fallback
    return f"#{match.group(1).upper()}"


def _number(value: object, fallback: float, low: float, high: float) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(number):
        return fallback
    return max(low, min(high, number))


def _integer(value: object, fallback: int, low: int, high: int) -> int:
    return int(round(_number(value, float(fallback), float(low), float(high))))


def _boolean(value: object, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "oui", "yes", "on"}
    return fallback


def _choice(value: object, allowed: tuple[str, ...], fallback: str) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else fallback


def _luminance(color: str) -> float:
    raw = _color(color, "#FFFFFF").lstrip("#")
    red, green, blue = (int(raw[index : index + 2], 16) / 255 for index in (0, 2, 4))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def resolve_style(
    preset: str, overrides: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Fusionne preset + surcharges du clip, puis borne toutes les valeurs.

    Les surcharges viennent de l'API : elles ne sont pas dignes de confiance.
    Une valeur invalide retombe sur le preset, jamais sur une exception ffmpeg.
    """
    style: dict[str, Any] = dict(DEFAULT_STYLE)
    style.update(PRESETS.get(str(preset), PRESETS["impact"]))
    base = dict(style)  # preset de référence : repli des surcharges invalides
    for key, value in (overrides or {}).items():
        if key in DEFAULT_STYLE:
            style[key] = value

    style["size"] = _integer(style.get("size"), int(base["size"]), 24, 150)
    style["active"] = _color(style.get("active"), str(base["active"]))
    style["primary"] = _color(style.get("primary"), str(base["primary"]))
    style["outline"] = _color(style.get("outline"), str(base["outline"]))
    style["outline_w"] = _integer(style.get("outline_w"), int(base["outline_w"]), 0, 20)
    style["shadow"] = _integer(style.get("shadow"), int(base["shadow"]), 0, 20)
    style["uppercase"] = _boolean(style.get("uppercase"), bool(base["uppercase"]))
    style["max_words"] = _integer(style.get("max_words"), int(base["max_words"]), 1, 6)
    style["max_chars"] = _integer(style.get("max_chars"), int(base["max_chars"]), 6, 60)
    style["bold"] = _boolean(style.get("bold"), bool(base["bold"]))
    style["margin_v"] = _integer(style.get("margin_v"), int(base["margin_v"]), 0, 900)
    style["position"] = _choice(style.get("position"), POSITIONS, str(base["position"]))
    style["animation"] = _choice(style.get("animation"), ANIMATIONS, str(base["animation"]))
    style["highlight"] = _choice(style.get("highlight"), HIGHLIGHTS, str(base["highlight"]))
    style["halo"] = _color(style.get("halo"), str(base["halo"]))
    style["halo_w"] = _integer(style.get("halo_w"), int(base["halo_w"]), 0, 30)
    style["active_scale"] = _number(
        style.get("active_scale"), float(base["active_scale"]), 0.8, 1.6
    )
    style["emphasis"] = _boolean(style.get("emphasis"), bool(base["emphasis"]))
    style["spacing"] = _integer(style.get("spacing"), int(base["spacing"]), 0, 12)
    raw_palette = style.get("palette")
    palette: list[str] = []
    if isinstance(raw_palette, (list, tuple)):
        for item in list(raw_palette)[:8]:
            color = _color(item, "")
            if color:
                palette.append(color)
    if not palette and isinstance(base.get("palette"), (list, tuple)):
        palette = [color for color in base["palette"] if _color(color, "")]
    style["palette"] = palette
    return style


def preset_catalog() -> list[dict[str, Any]]:
    """Description sérialisable des presets, pour l'interface."""
    order = [name for name in PRESET_ORDER if name in PRESETS]
    order += [name for name in sorted(PRESETS) if name not in order]
    catalog: list[dict[str, Any]] = []
    for name in order:
        style = resolve_style(name)
        meta = PRESET_META.get(name, {})
        label_key = f"preset.{name}.label"
        description_key = f"preset.{name}.description"
        label = tr(label_key)
        description = tr(description_key)
        catalog.append(
            {
                "id": name,
                "label": meta.get("label", name.title()) if label == label_key else label,
                "description": meta.get("description", "")
                if description == description_key
                else description,
                "animation": style["animation"],
                "highlight": style["highlight"],
                "position": style["position"],
                "uppercase": style["uppercase"],
                "bold": style["bold"],
                "max_words": style["max_words"],
                "max_chars": style["max_chars"],
                "size": style["size"],
                "emphasis": style["emphasis"],
                "colors": {
                    "primary": style["primary"],
                    "active": style["active"],
                    "outline": style["outline"],
                    "halo": style["halo"] or style["active"],
                },
                "palette": list(style["palette"]),
            }
        )
    return catalog


def ass_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    centis = int(round(seconds * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\n", " ")
        .strip()
    )


def join_tokens(tokens: list[str]) -> str:
    """Recolle les mots en respectant l'apostrophe française.

    Whisper découpe parfois « c'est » en `C` + `'est` : une jointure naïve
    produirait « C 'EST ». On colle aussi la ponctuation orpheline.
    """
    out = ""
    for raw in tokens:
        token = raw.strip()
        if not token:
            continue
        if not out:
            out = token
        elif token[0] in "'’,.;:!?»":
            out += token
        else:
            out += " " + token
    return out


def _wrap(text: str, width: int, max_lines: int = 2) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines[:max_lines]


def _style_line(
    name: str,
    *,
    font: str,
    size: int,
    bold: bool,
    primary: str,
    secondary: str | None = None,
    outline: str,
    outline_w: int,
    shadow: int,
    alignment: int,
    margin_v: int,
    alpha: float = 1.0,
    spacing: int = 0,
) -> str:
    bold_flag = -1 if bold else 0
    secondary = secondary or primary
    return (
        f"Style: {name},{font},{size},{_hex_to_ass(primary, alpha=alpha)},"
        f"{_hex_to_ass(secondary, alpha=alpha)},{_hex_to_ass(outline)},"
        f"{_hex_to_ass('#000000', alpha=0.55)},{bold_flag},0,0,0,100,100,"
        f"{spacing},0,1,{outline_w},{shadow},{alignment},70,70,{margin_v},1"
    )


def group_words(words: list[dict], *, max_words: int, max_chars: int) -> list[dict]:
    """Regroupe les mots en lignes courtes, en respectant les pauses."""
    lines: list[dict] = []
    current: list[dict] = []
    length = 0

    def flush() -> None:
        nonlocal current, length
        if current:
            lines.append(
                {
                    "start": current[0]["start"],
                    "end": current[-1]["end"],
                    "words": current,
                }
            )
        current = []
        length = 0

    for word in words:
        token = str(word.get("w") or "").strip()
        if not token:
            continue
        bare = token.casefold().strip(".,!?…'’")
        if current:
            previous = str(current[-1]["w"]).casefold().strip(".,!?…'’")
            if bare == previous and bare in FUNCTION_WORDS:
                continue
        if current and (
            len(current) >= max_words
            or length + len(token) + 1 > max_chars
            or float(word["start"]) - float(current[-1]["end"]) > 0.7
        ):
            flush()
        current.append(word)
        length += len(token) + 1
        if re.search(r"[.!?…]$", token):
            flush()
    flush()
    return lines


def _emphatic_token(token: str) -> bool:
    """Un mot déjà fort (capitales, nombre, ponctuation) mérite un peu plus."""
    bare = token.strip(" .,;:!?…'’\"«»()[]")
    if not bare:
        return False
    if any(char.isdigit() for char in bare):
        return True
    if len(bare) >= 9:
        return True
    if bare.isupper() and len(bare) >= 3:
        return True
    return token.rstrip().endswith(("!", "?", "…"))


def _active_tags(style: dict[str, Any], color: str, *, emphasized: bool) -> str:
    """Balises inline du mot actif : couleur, halo/souligné et animation."""
    scale = float(style["active_scale"])
    if emphasized and bool(style["emphasis"]):
        scale = min(1.6, scale * 1.07)
    settle = int(round(scale * 100))
    highlight = str(style["highlight"])
    animation = str(style["animation"])

    parts: list[str] = []
    if highlight != "none":
        parts.append(f"\\c{_hex_to_ass(color)}&")
    if highlight == "halo":
        halo = str(style["halo"]) or color
        parts.append(
            f"\\bord{style['halo_w']}\\3c{_hex_to_ass(halo)}&\\shad0"
        )
    elif highlight == "underline":
        parts.append("\\u1")

    if animation == "pop":
        start = int(round(scale * 1.06 * 100))
        parts.append(
            f"\\fscx{start}\\fscy{start}\\t(0,110,\\fscx{settle}\\fscy{settle})"
        )
    elif animation == "bounce":
        wide = int(round(scale * 1.14 * 100))
        flat = int(round(scale * 0.86 * 100))
        rebound = int(round(scale * 0.94 * 100))
        stretch = int(round(scale * 1.10 * 100))
        parts.append(
            f"\\fscx{wide}\\fscy{flat}"
            f"\\t(0,90,\\fscx{rebound}\\fscy{stretch})"
            f"\\t(90,190,\\fscx{settle}\\fscy{settle})"
        )
    elif animation == "zoom":
        small = int(round(scale * 0.78 * 100))
        parts.append(
            f"\\fscx{small}\\fscy{small}\\alpha&H78&"
            f"\\t(0,150,\\fscx{settle}\\fscy{settle}\\alpha&H00&)"
        )
    elif animation == "shake":
        parts.append(
            f"\\fscx{settle}\\fscy{settle}\\frz-2"
            f"\\t(0,70,\\frz2)\\t(70,140,\\frz-1)\\t(140,210,\\frz0)"
        )
    else:
        parts.append(f"\\fscx{settle}\\fscy{settle}")
    return "".join(parts)


def _karaoke_text(words: list[dict], *, uppercase: bool) -> str:
    """Une seule ligne ASS avec un ``\\kf`` par mot.

    La durée de chaque mot court jusqu'au début du suivant : le remplissage
    reste synchrone même si Whisper laisse un petit trou entre deux mots.
    """
    chunks: list[str] = []
    for index, entry in enumerate(words):
        token = str(entry["w"]).strip()
        if uppercase:
            token = token.upper()
        token = _escape(token)
        if index + 1 < len(words):
            following = str(words[index + 1]["w"]).strip()
            separator = "" if following[:1] in ("'", "’") else " "
            duration = float(words[index + 1]["start"]) - float(entry["start"])
        else:
            separator = ""
            duration = float(entry["end"]) - float(entry["start"])
        centis = max(1, int(round(max(0.06, duration) * 100)))
        chunks.append(f"{{\\kf{centis}}}{token}{separator}")
    return "".join(chunks)


def build_ass(
    words: list[dict],
    *,
    duration: float,
    output_w: int,
    output_h: int,
    font: str = "Helvetica Neue",
    preset: str = "impact",
    hook: str = "",
    watermark: str = "",
    progress_bar: bool = True,
    style_overrides: dict | None = None,
) -> tuple[str, list[dict]]:
    style = resolve_style(preset, style_overrides)
    scale = output_h / 1920
    base_size = max(12, int(style["size"] * scale))
    hub = max(1, int(output_h * 0.055))
    position = str(style["position"])
    if position == "middle":
        alignment, margin_v = 5, 0
    else:
        alignment = 8 if position == "top" else 2
        margin_v = int(style["margin_v"] * scale)

    # Si les sous-titres occupent le haut, l'accroche passe en bas.
    hook_alignment = 2 if position == "top" else 8
    hook_margin = int((150 if position == "top" else 120) * scale)
    active_color = str(style["active"])
    hook_color = active_color if _luminance(active_color) >= 0.45 else "#FFFDF6"

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {output_w}",
        f"PlayResY: {output_h}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        _style_line(
            "Base",
            font=font,
            size=base_size,
            bold=bool(style["bold"]),
            primary=str(style["primary"]),
            secondary=active_color,
            outline=str(style["outline"]),
            outline_w=int(style["outline_w"]),
            shadow=int(style["shadow"]),
            alignment=alignment,
            margin_v=margin_v,
            spacing=int(style["spacing"]),
        ),
        # Karaoké : le texte non chanté est secondaire, le remplissage primaire.
        _style_line(
            "Karaoke",
            font=font,
            size=base_size,
            bold=bool(style["bold"]),
            primary=active_color,
            secondary=str(style["primary"]),
            outline=str(style["outline"]),
            outline_w=int(style["outline_w"]),
            shadow=int(style["shadow"]),
            alignment=alignment,
            margin_v=margin_v,
            spacing=int(style["spacing"]),
        ),
        _style_line(
            "Hook",
            font=font,
            size=int(56 * scale),
            bold=True,
            primary=hook_color,
            outline="#08080A",
            outline_w=3,
            shadow=0,
            alignment=hook_alignment,
            margin_v=hook_margin,
        ),
        _style_line(
            "Watermark",
            font=font,
            size=hub,
            bold=True,
            primary="#FFFFFF",
            outline="#000000",
            outline_w=0,
            shadow=0,
            alignment=3,
            margin_v=int(36 * scale),
            alpha=0.55,
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text",
    ]

    events: list[str] = []
    lines = group_words(
        words,
        max_words=int(style["max_words"]),
        max_chars=int(style["max_chars"]),
    )

    if hook:
        hook_lines = _wrap(hook.upper(), max(18, int(output_w / 40)), max_lines=3)
        text = "\\N".join(_escape(line) for line in hook_lines)
        events.append(
            f"Dialogue: 1,{ass_time(0.12)},{ass_time(min(duration, 4.0))},Hook,,0,0,0,,"
            f"{{\\fad(160,260)\\fscx94\\fscy94\\t(0,220,\\fscx100\\fscy100)}}{text}"
        )

    if watermark:
        events.append(
            f"Dialogue: 2,{ass_time(0)},{ass_time(duration)},Watermark,,0,0,0,,"
            f"{_escape(watermark)}"
        )

    if str(style["animation"]) == "karaoke":
        for line in lines:
            start = max(0.0, float(line["start"]))
            end = min(duration, float(line["end"]))
            if end <= start:
                continue
            text = _karaoke_text(line["words"], uppercase=bool(style["uppercase"]))
            events.append(
                f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Karaoke,,0,0,0,,{text}"
            )
    else:
        palette = list(style["palette"])
        word_index = 0
        for line in lines:
            words_line = line["words"]
            for position_in_line, word in enumerate(words_line):
                if position_in_line == 0:
                    start = max(0.0, line["start"])
                else:
                    start = max(0.0, float(word["start"]))
                if position_in_line + 1 < len(words_line):
                    end = min(duration, float(words_line[position_in_line + 1]["start"]))
                else:
                    end = min(duration, max(float(word["end"]), line["end"]))
                if end <= start:
                    end = start + 0.12

                color = palette[word_index % len(palette)] if palette else active_color
                word_index += 1
                raw_token = str(word["w"]).strip()
                # L'emphase se juge sur le texte source : en capitales forcées,
                # tous les mots paraîtraient « forts ».
                emphasized = _emphatic_token(raw_token)
                active_tags = _active_tags(style, color, emphasized=emphasized)

                chunks: list[str] = []
                for index, entry in enumerate(words_line):
                    entry_token = str(entry["w"]).strip()
                    if bool(style["uppercase"]):
                        entry_token = entry_token.upper()
                    entry_token = _escape(entry_token)
                    separator = (
                        "" if index == 0 or entry_token[:1] in ("'", "’") else " "
                    )
                    if index == position_in_line:
                        chunks.append(
                            f"{separator}{{{active_tags}}}{entry_token}{{\\r}}"
                        )
                    else:
                        chunks.append(f"{separator}{entry_token}")
                text = "".join(chunks)
                events.append(
                    f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Base,,0,0,0,,{text}"
                )

    if progress_bar and duration > 0:
        bar_h = max(4, int(output_h * 0.004))
        bar_color = _hex_to_ass(active_color)
        steps = min(int(math.ceil(duration)), 180)
        for step in range(steps):
            start = step * duration / steps
            end = min(duration, (step + 1) * duration / steps)
            width = max(2, int(output_w * (step + 1) / steps))
            drawing = f"m 0 0 l {width} 0 l {width} {bar_h} l 0 {bar_h}"
            events.append(
                f"Dialogue: 3,{ass_time(start)},{ass_time(end)},Base,,0,0,0,,"
                f"{{\\an7\\pos(0,{output_h - bar_h})\\bord0\\shad0\\p1\\c{bar_color}&}}"
                f"{drawing}{{\\p0}}"
            )

    subtitle_lines = [
        {
            "start": round(line["start"], 3),
            "end": round(line["end"], 3),
            "text": join_tokens([str(entry["w"]).strip() for entry in line["words"]]),
        }
        for line in lines
    ]
    return "\n".join([*header, *events, ""]), subtitle_lines


def words_for_range(segments: list, start: float, end: float) -> list[dict]:
    """Mots du clip, ramenés à zéro, avec repli si Whisper n'a pas donné de mots."""
    words: list[dict] = []
    for segment in segments:
        if segment.end <= start or segment.start >= end:
            continue
        if segment.words:
            for word in segment.words:
                if word.end <= start or word.start >= end:
                    continue
                words.append(
                    {
                        "w": word.w,
                        "start": max(0.0, word.start - start),
                        "end": max(0.0, word.end - start),
                    }
                )
        else:
            tokens = load_tokens(segment.text)
            span = max(0.05, (segment.end - segment.start) / max(1, len(tokens)))
            for index, token in enumerate(tokens):
                word_start = max(0.0, segment.start + index * span - start)
                words.append(
                    {
                        "w": token,
                        "start": word_start,
                        "end": word_start + span * 0.92,
                    }
                )
    words = [word for word in words if word["end"] > 0.0]
    for word in words:
        word["end"] = min(word["end"], end - start)
    return words


def load_tokens(text: str) -> list[str]:
    return [token for token in re.split(r"\s+", text.strip()) if token]


def _edit_bounds(edit: dict) -> tuple[float, float]:
    start = edit.get("start_time", edit.get("start", 0.0))
    end = edit.get("end_time", edit.get("end", 0.0))
    return float(start), float(end)


def apply_edits(
    words: list[dict],
    edits: list[dict] | None,
    *,
    clip_start: float,
    duration: float,
) -> list[dict]:
    """Applique les corrections manuelles avant le découpage en lignes.

    Une correction porte sur des timecodes absolus de la source : les mots dont
    le milieu tombe dans l'intervalle sont retirés, puis le texte corrigé est
    réparti uniformément sur cette durée. Le découpage en lignes reste ensuite
    celui du style courant (nombre de mots par ligne, ponctuation), donc une
    correction ne fige pas la mise en page.
    """
    if not edits:
        return words
    result = list(words)
    for edit in sorted(edits, key=lambda item: _edit_bounds(item)[0]):
        abs_start, abs_end = _edit_bounds(edit)
        start = max(0.0, abs_start - clip_start)
        end = min(duration, abs_end - clip_start)
        tokens = load_tokens(str(edit.get("text") or ""))
        result = [
            word
            for word in result
            if not (start <= (float(word["start"]) + float(word["end"])) / 2 < end)
        ]
        if not tokens or end <= start:
            continue
        step = (end - start) / len(tokens)
        for index, token in enumerate(tokens):
            word_start = start + index * step
            word_end = min(end, start + (index + 0.92) * step)
            result.append(
                {
                    "w": token,
                    "start": round(word_start, 4),
                    "end": round(max(word_start + 0.01, word_end), 4),
                }
            )
    result.sort(key=lambda word: (float(word["start"]), float(word["end"])))
    return result


def normalize_for_title(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()
