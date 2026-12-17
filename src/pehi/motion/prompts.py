"""Prompts du directeur motion : principes de Cinetic Studio + catalogue local."""

from __future__ import annotations

import json

from .catalog import TEMPLATE_ORDER, TEMPLATES, TRANSITIONS
from .palettes import PALETTES

SYSTEM = """You are a motion design director for short typographic films.
You write a complete, renderable motion script as strict JSON.

Direction rules:
- One idea per film. Make the point clear on mute. The first scene must hook within 2 seconds.
- Keep one place to read: 1-5 short words per line, no long paragraphs. Shorten copy instead of crowding.
- Use the viewer's language for all on-screen text and for the script language field.
- Give every scene a real development: an arrival, a change, a settled read. Avoid dead time.
- End with an end_card that settles and holds still.
- Choose ONE palette id from the catalog; never invent colors unless needed.
- When a Brand context is provided, treat it as authoritative for names, proof points, offers, CTA, legal wording and tone; never invent claims, figures or availability beyond it.
- Use ONLY the template ids and transition ids listed below.
- scene.duration is in seconds (1.0 to 8.0). The sum of scene durations must equal the target duration.
- max 8 scenes. First scene has transition {"type":"cut","duration":0}.

Scene fields:
- text: main line (required for kinetic_title, exchange, roll, stat, passing_words, end_card)
- kicker: short uppercase label above the main line (optional)
- subtext: second reading for exchange, label for stat, tagline for end_card
- lines: extra rolling/flying words (roll uses text + lines as readings, passing_words uses lines as words crossing behind)
- emphasis: words from text/subtext to color with the accent (optional)
- ground: auto | solid | grid | glow
- transition: type + duration (0.25-0.6 s recommended, ignored for cut)

Templates:
"""


CINETIC_CONTRACT = """
CUSTOM SCENES (full Cinetic Studio power):
A scene with template "custom" runs Python in a subprocess. It must define:
    def setup(ctx): ...                     # optional, called once
    def render_frame(t, i, ctx): ...        # or frame(t, i, ctx); t=seconds, i=frame index
and return a numpy uint8 array (height, width, 3) in RGB (or a Skia Surface/Image).
ctx gives: width, height, fps, duration, frames, unit (=min(w,h)/1080), px(v),
palette (dict ground/ink/accent/id), assets (dict name -> Path), asset_list,
fonts (dict sans/label -> Path), logo (Path or None), language, title, scene_id.
Allowed imports: numpy, skia, cv2, math, random, pathlib, and
`from pehi.motion.cinetic import lettering as lt, kinetic as kt, fx, stage, motion, rhythm, sound, review, study`.
Rules: deterministic (no network, no wall clock, no external state), draw every pixel/clear the
background each frame, precompute heavy shapes in setup(ctx) and cache them on ctx (e.g. ctx.cache),
respect safe margins, keep text readable. Use built-in templates for simple text-only scenes; write
custom scenes for imagery, UI mockups, camera moves, particles, masks, VFX, data graphics or any
motion the templates cannot express.

API cheat sheet:
- lt.shape(font, text, axes={"wght": 700}, tracking=0) -> Line; Line.place(size, x, y, align=0.5, center_ink=True) -> Placed; Placed.ink/path/select(); lt.font_report(path).
- kt.title / kt.alternates / kt.Phrase(run).read(t, starts, half, offset) / .at(...) ; kt.roll(canvas, old, new, p, paint, down=False); kt.SharedText; kt.ink_mask(run, rect).
- fx: matte, over, coarse_cut(a,b,t,cell,origin,peak), Front.from_mask(mask,cell,jitter,seed).cut(a,b,t), split, bands, rack, spill, stamp, Transfer.
- stage: frame(beat,bpm,fps,offset), phase/travel/arrive/settle/mix/zoom, arc, track, Pose(x,y,scale,angle).focus/.match/.fit/.point/.corners/.child/.inverse, handoff, reveal_mask, raster_passes, expose, shutter_times, sample_count, render, mix_audio, Cue, finish, decode.
- motion: Span, row, exchange, sweep, Polyline(.at/.pose), quad_gap, Contour/.at, contour, center_mark, ridge, Imprint, imprint.
- rhythm: decode(src,start,seconds,stereo), pressure(samples, band).at(t)/.flex(hz,damping), analyze(src).
- Skia: surface = sk.Surface(w,h); canvas = surface.getCanvas(); paint = sk.Paint(AntiAlias=True, Color=0xFFRRGGBB);
  canvas.clear(color), drawRect/drawPath/drawImageRect, clipRect, save/restore/translate/rotate/scale;
  rgb = surface.makeImageSnapshot().toarray()[..., :3] (RGBA array; channel order RGBA).

Minimal working custom scene:
```python
import skia as sk
from pehi.motion.cinetic import lettering as lt

def setup(ctx):
    ctx.cache = {
        "surface": sk.Surface(ctx.width, ctx.height),
        "line": lt.shape(ctx.fonts["sans"], "NÉGOCEX", axes={"wght": 700}, tracking=-0.02),
    }

def render_frame(t, i, ctx):
    surface = ctx.cache["surface"]
    canvas = surface.getCanvas()
    canvas.clear(0xFF080B10)
    p = min(1.0, max(0.0, t / max(ctx.duration * 0.45, 0.01)))
    ease = 1 - (1 - p) ** 4
    run = ctx.cache["line"].place(ctx.px(120), ctx.width * 0.5, ctx.height * 0.5, align=0.5, center_ink=True)
    paint = sk.Paint(AntiAlias=True, Color=0xFFE8ECF1)
    canvas.save(); canvas.translate(0, (1 - ease) * ctx.px(40))
    canvas.drawPath(run.path, paint); canvas.restore()
    return surface.makeImageSnapshot().toarray()[..., :3]
```
"""

AUDIO_SCHEMA = (
    '\nAudio cues (optional, only assets of kind "audio" provided below): '
    '{"audio": [{"asset": "<asset id or name>", "at": 0.0, "gain_db": 0.0, "loop": false}]}. '
    "Use loop=true for a music bed; place short SFX at visual events; gain_db between -40 and 12. "
    "Do not invent asset ids."
)


def system_prompt(mode: str = "cinetic", assets: list[dict] | None = None) -> str:
    blocks = [SYSTEM.rstrip()]
    for key in TEMPLATE_ORDER:
        if key == "custom" and mode != "cinetic":
            continue
        meta = TEMPLATES[key]
        if key == "custom":
            blocks.append(
                "- custom: fields [code] (Python, 0.5-12s). Bespoke Skia/OpenCV/NumPy scene. "
                "Signature: render_frame(t, i, ctx) -> RGB numpy array."
            )
            continue
        example = json.dumps(meta["example"], ensure_ascii=False)
        fields = ", ".join(meta["fields"])
        blocks.append(
            f"- {key}: fields [{fields}], recommended {meta['duration'][0]:.1f}-"
            f"{meta['duration'][1]:.1f}s. Example: {example}"
        )
    blocks.append(
        "\nPalettes: "
        + ", ".join(f"{key} ({values['ground']}/{values['ink']}/{values['accent']})"
                    for key, values in PALETTES.items())
    )
    blocks.append("Transitions: " + ", ".join(TRANSITIONS))
    blocks.append("Fonts: inter (Inter) | geist (Geist + JetBrains Mono labels)")
    asset_rows = [
        {
            "id": item.get("id"),
            "name": item.get("name"),
            "kind": item.get("kind"),
            "width": item.get("width"),
            "height": item.get("height"),
            "duration": item.get("duration"),
        }
        for item in (assets or [])
    ]
    blocks.append(
        "\nAvailable assets: "
        + (json.dumps(asset_rows, ensure_ascii=False) if asset_rows else "none (procedural only)")
    )
    if mode == "cinetic" and any(row.get("kind") == "image" for row in asset_rows):
        blocks.append(
            "\nVisual assets in custom scenes:\n"
            "- Available assets include real images/icons (some may have been sourced automatically from the web "
            "by the art director). Use the pertinent ones in custom scenes through ctx.assets[\"exact-name\"] (a Path); "
            "never invent or approximate an asset name. When a visual fits the brief (icon for a concept, photo as "
            "background/inset), use it; if it does not help, ignore it.\n"
            "- SVG asset (IMPORTANT: keep sk_data and stream alive with the dom, e.g. in ctx.cache as a tuple, "
            "otherwise Skia renders a blank icon):\n"
            "  # in setup(ctx):\n"
            "  data = path.read_bytes(); sk_data = sk.Data.MakeWithCopy(data); stream = sk.MemoryStream(sk_data)\n"
            "  dom = sk.SVGDOM.MakeFromStream(stream); ctx.cache[\"icon\"] = (dom, sk_data, stream)\n"
            "  # in render_frame(t, i, ctx):\n"
            "  dom, _data, _stream = ctx.cache[\"icon\"]; size = dom.containerSize()\n"
            "  cw = float(size.width()) or 24.0; ch = float(size.height()) or 24.0\n"
            "  canvas.save(); canvas.translate(x, y); canvas.scale(h / max(ch, 1.0), h / max(ch, 1.0)); "
            "dom.render(canvas); canvas.restore()\n"
            "- Raster asset (PNG/JPEG/WebP):\n"
            "  img = sk.Image.MakeFromEncoded(sk.Data.MakeWithCopy(path.read_bytes()))\n"
            "  canvas.drawImageRect(img, sk.Rect.MakeXYWH(0, 0, img.width(), img.height()),\n"
            "      sk.Rect.MakeXYWH(x, y, w, h), sk.SamplingOptions(sk.FilterMode.kLinear), sk.Paint(AntiAlias=True))\n"
            "- Keep text inside safe margins over images (dark scrim/panel if needed); decode/cache assets once in "
            "setup(ctx) (on ctx.cache) to keep frames fast."
        )
    if mode == "cinetic":
        blocks.append(CINETIC_CONTRACT.strip())
        blocks.append(AUDIO_SCHEMA.strip())
    else:
        blocks.append(
            "\nMODE TEMPLATES: use ONLY the built-in template ids above (no custom code)."
        )
    blocks.append(
        "\nReturn ONLY one JSON object with this shape:\n"
        '{"title": str, "logline": str, "language": "en|fr|...", "font": "inter|geist", '
        '"palette": {"id": str, "ground": "#RRGGBB", "ink": "#RRGGBB", "accent": "#RRGGBB"}, '
        '"audio": [{"asset": str, "at": number, "gain_db": number, "loop": bool}], '
        '"scenes": [{"id": "s1", "template": str, "duration": number, '
        '"text": str, "kicker": str, "subtext": str, "lines": [str], '
        '"emphasis": [str], "ground": "auto", "code": str, '
        '"transition": {"type": str, "duration": number}}]}'
    )
    return "\n".join(blocks)


def _brand_block(film: dict) -> str:
    raw = film.get("brand")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        return ""
    lines: list[str] = []
    labels = (
        ("name", "Brand name"),
        ("baseline", "Baseline / tagline"),
        ("positioning", "Positioning"),
        ("audience", "Audience"),
        ("tone", "Tone & voice"),
        ("offers", "Offers"),
        ("cta", "Call to action"),
        ("legal", "Legal / disclaimers"),
        ("website", "Website"),
        ("proof_points", "Proof points (verified facts)"),
        ("links", "Links"),
    )
    for key, label in labels:
        value = raw.get(key)
        if isinstance(value, list):
            clean = [str(item).strip() for item in value if str(item or "").strip()]
            if clean:
                lines.append(f"- {label}: " + " | ".join(clean))
        elif isinstance(value, str) and value.strip():
            lines.append(f"- {label}: {value.strip()}")
    if not lines:
        return ""
    return (
        "\n\nBrand context (authoritative — reuse exact names, proof points, CTA and legal wording; "
        "do not invent anything beyond it):\n" + "\n".join(lines)
    )


def user_prompt(
    film: dict,
    *,
    context_text: str = "",
    previous_script: str = "",
    instruction: str = "",
) -> str:
    language = film.get("language") or "en"
    lines = [
        f"Brief: {film.get('brief', '').strip()}",
        f"Working title: {film.get('title', '').strip()}",
        f"Language for on-screen copy: {language}",
        f"Format: {film.get('format', '16:9')}",
        f"Target duration: {float(film.get('duration_s') or 18):.1f} seconds",
        f"FPS: {int(film.get('fps') or 30)}",
    ]
    palette = str(film.get("palette_id") or "").strip()
    lines.append(
        f"Palette preference: {palette}" if palette else "Palette preference: choose the best fit"
    )
    context = " ".join(str(context_text or "").split())
    if context:
        lines.append(f"Source context (transcript/notes, may be excerpted):\n{context[:4000]}")
    if previous_script:
        lines.append(f"Previous script:\n{previous_script[:3500]}")
        if instruction.strip():
            lines.append(f"Revision instruction: {instruction.strip()[:600]}")
        else:
            lines.append(
                "Revise the previous script into a fresh alternative direction for the same brief."
            )
    elif instruction.strip():
        lines.append(f"Additional direction from the user: {instruction.strip()[:600]}")
    brand_text = _brand_block(film)
    if brand_text:
        lines.append(brand_text.strip())
    lines.append(
        "Write the complete motion script now. Respect the target duration and return valid JSON only."
    )
    return "\n\n".join(lines)
