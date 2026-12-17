"""Rendu d'une vidéo lyrics : images Skia/Cinetic → ffmpeg (H.264 + AAC).

Le lettrage vient de ``cinetic.lettering`` (shaping HarfBuzz + Skia), le tempo
et l'enveloppe audio de ``cinetic.rhythm``. Chaque mot est dessiné
séparément pour être animé (pop, slam, néon, karaoké, glitch…) pendant que le
fond procédural et le visualiseur suivent la pulsation de la musique.
"""

from __future__ import annotations

import bisect
import io
import logging
import math
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import skia as sk

from ..config import Settings
from ..errors import RenderError
from ..i18n import tr
from ..motion.cinetic import lettering as lt
from ..motion.cinetic import rhythm as rhythm_mod
from ..motion.fonts import font_paths
from ..pipeline.ingest import ffprobe, grab_poster
from . import timeline as lyric_timeline
from .models import LyricLine, LyricsScript
from .presets import LYRIC_FORMATS, style_preset

log = logging.getLogger("pehi.lyrics.render")

Progress = Callable[[float, str], None]

ELLIPSE = (1.0 - math.sqrt(5.0)) / 2.0


# --------------------------------------------------------------------- couleurs
def argb(value: str, alpha: float = 1.0) -> int:
    raw = str(value or "#FFFFFF").lstrip("#")
    if len(raw) != 6:
        raw = "FFFFFF"
    r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    a = round(max(0.0, min(1.0, alpha)) * 255)
    return (a << 24) | (r << 16) | (g << 8) | b


def mix_hex(first: str, second: str, amount: float) -> str:
    amount = max(0.0, min(1.0, float(amount)))
    a = str(first or "#000000").lstrip("#")
    b = str(second or "#000000").lstrip("#")
    if len(a) != 6:
        a = "000000"
    if len(b) != 6:
        b = "000000"
    out = []
    for index in (0, 2, 4):
        va = int(a[index : index + 2], 16)
        vb = int(b[index : index + 2], 16)
        out.append(f"{round(va + (vb - va) * amount):02X}")
    return "#" + "".join(out)


def _light(value: float) -> float:
    return max(0.0, min(1.0, value))


def _smooth(value: float) -> float:
    x = _light(value)
    return x * x * (3.0 - 2.0 * x)


def _ease_out(value: float) -> float:
    x = _light(value)
    return 1.0 - (1.0 - x) ** 3


def _ease_in(value: float) -> float:
    x = _light(value)
    return x * x * x


# --------------------------------------------------------------- enveloppe audio
@dataclass
class AudioEnvelope:
    """Énergie et spectre prélevés à la cadence du rendu."""

    fps: int
    duration: float
    rms: np.ndarray
    low: np.ndarray
    mid: np.ndarray
    high: np.ndarray
    bands: np.ndarray

    @property
    def frames(self) -> int:
        return int(len(self.rms))

    def index(self, t: float) -> int:
        if self.frames == 0:
            return 0
        return max(0, min(self.frames - 1, int(round(float(t) * self.fps))))

    def row(self, t: float) -> tuple[float, float, float, float]:
        index = self.index(t)
        return (
            float(self.rms[index]),
            float(self.low[index]),
            float(self.mid[index]),
            float(self.high[index]),
        )


def _empty_envelope(fps: int, duration: float, bars: int) -> AudioEnvelope:
    frames = max(1, int(round(duration * fps)))
    zeros = np.zeros(frames, dtype=np.float32)
    return AudioEnvelope(
        fps=fps,
        duration=duration,
        rms=zeros,
        low=zeros.copy(),
        mid=zeros.copy(),
        high=zeros.copy(),
        bands=np.zeros((frames, bars), dtype=np.float32),
    )


def _normalize_rows(values: np.ndarray, *, percentile: float = 99.0) -> np.ndarray:
    if values.size == 0:
        return values.astype(np.float32)
    ceiling = float(np.percentile(values, percentile))
    if ceiling <= 1e-9:
        return np.zeros_like(values, dtype=np.float32)
    return np.clip(values / ceiling, 0.0, 1.0).astype(np.float32)


def analyze_audio(
    audio_path: str | Path, duration: float, fps: int, *, bars: int = 28
) -> AudioEnvelope:
    """Décode l'audio (Cinetic rhythm.decode) et calcule énergie + bandes par image."""
    duration = max(0.1, float(duration))
    try:
        samples = rhythm_mod.decode(str(audio_path), seconds=duration, rate=16000)
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    except Exception as exc:  # audio illisible ou fichier trop court : fond neutre
        log.warning("enveloppe audio lyrics indisponible : %s", exc)
        return _empty_envelope(fps, duration, bars)
    frames = max(1, int(round(duration * fps)))
    hop = 16000.0 / max(1, fps)
    n_fft = 1024
    window = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / 16000.0)
    edges = np.geomspace(45.0, 7500.0, bars + 1)
    weights = np.zeros((bars, len(freqs)), dtype=np.float32)
    for index in range(bars):
        low = edges[index]
        high = edges[index + 1]
        bins = np.where((freqs >= low) & (freqs < high))[0]
        if len(bins) == 0:
            bins = np.array([int(np.argmin(np.abs(freqs - (low + high) / 2.0)))])
        weights[index, bins] = 1.0 / len(bins)

    def band_weights(low_hz: float, high_hz: float) -> np.ndarray:
        bins = np.where((freqs >= low_hz) & (freqs < high_hz))[0]
        vector = np.zeros(len(freqs), dtype=np.float32)
        if len(bins):
            vector[bins] = 1.0 / len(bins)
        return vector

    low_w = band_weights(35.0, 250.0)
    mid_w = band_weights(250.0, 2000.0)
    high_w = band_weights(2000.0, 7800.0)
    rms = np.zeros(frames, dtype=np.float32)
    low_e = np.zeros(frames, dtype=np.float32)
    mid_e = np.zeros(frames, dtype=np.float32)
    high_e = np.zeros(frames, dtype=np.float32)
    bands = np.zeros((frames, bars), dtype=np.float32)
    total = len(samples)
    for frame in range(frames):
        center = int(round((frame + 0.5) * hop))
        seg = np.zeros(n_fft, dtype=np.float32)
        start = center - n_fft // 2
        source_start = max(0, start)
        source_end = min(total, start + n_fft)
        if source_end > source_start:
            seg[source_start - start : source_end - start] = samples[source_start:source_end]
        rms[frame] = float(np.sqrt(np.mean(seg * seg)))
        spec = np.abs(np.fft.rfft(seg * window)).astype(np.float32)
        power = spec * spec
        bands[frame] = np.sqrt(weights @ power)
        low_e[frame] = float(np.sqrt(low_w @ power))
        mid_e[frame] = float(np.sqrt(mid_w @ power))
        high_e[frame] = float(np.sqrt(high_w @ power))

    rms = _normalize_rows(rms, percentile=98.0)
    low_e = _normalize_rows(low_e, percentile=98.0)
    mid_e = _normalize_rows(mid_e, percentile=98.0)
    high_e = _normalize_rows(high_e, percentile=98.0)
    bands = _normalize_rows(bands, percentile=99.0)
    # Traîne visuelle : les barres retombent doucement au lieu de clignoter.
    for frame in range(1, frames):
        bands[frame] = np.maximum(bands[frame], bands[frame - 1] * 0.72)
    return AudioEnvelope(
        fps=fps,
        duration=duration,
        rms=rms,
        low=low_e,
        mid=mid_e,
        high=high_e,
        bands=bands,
    )


def analyze_beats(
    audio_path: str | Path, duration: float, fps: int
) -> tuple[float, list[float]]:
    """Grille de pulsation Cinetic : (bpm, instants des temps en secondes)."""
    try:
        report = rhythm_mod.analyze(str(audio_path), seconds=duration, fps=fps)
    except Exception as exc:  # extrait court, silence, pas de pulsation : on continue
        log.warning("analyse du tempo lyrics indisponible : %s", exc)
        return 0.0, []
    beats: list[float] = []
    for row in report.get("rows") or []:
        try:
            value = float(row.get("edit_s"))
        except (TypeError, ValueError):
            continue
        if 0.0 <= value <= duration + 0.5:
            beats.append(round(value, 3))
    beats.sort()
    try:
        bpm = round(float(report.get("bpm") or 0.0), 2)
    except (TypeError, ValueError):
        bpm = 0.0
    return bpm, beats


# ------------------------------------------------------------------- mise en page
@dataclass
class Glyph:
    text: str
    path: sk.Path
    left: float
    top: float
    right: float
    bottom: float
    start: float
    end: float

    @property
    def cx(self) -> float:
        return (self.left + self.right) / 2.0

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2.0

    @property
    def width(self) -> float:
        return max(1.0, self.right - self.left)


@dataclass
class LineLayout:
    text: str
    start: float
    end: float
    visible_start: float = 0.0
    visible_end: float = 0.0
    size: float = 0.0
    glyphs: list[Glyph] = field(default_factory=list)


class LyricsRenderer:
    """Dessine une image RGB (H×W×3) pour un instant donné."""

    def __init__(
        self,
        *,
        script: LyricsScript,
        width: int,
        height: int,
        fps: int,
        font: Path,
        label_font: Path,
        envelope: AudioEnvelope,
        beats: list[float],
        bpm: float,
    ):
        self.script = script
        self.width = width
        self.height = height
        self.fps = fps
        self.font = font
        self.label_font = label_font
        self.envelope = envelope
        self.beats = beats
        self.bpm = bpm
        self.style_id = script.style
        self.style = style_preset(script.style)
        self.colors = self.style["colors"]
        self.unit = min(width, height) / 1080.0
        self.duration = max(0.1, float(script.duration))
        self.bg_w = max(2, width // 2)
        self.bg_h = max(2, height // 2)
        self.bg_surface = sk.Surface(self.bg_w, self.bg_h)
        self.surface = sk.Surface(width, height)
        self.noise = self._make_noise()
        self.dot = self._make_dot()
        rng = np.random.default_rng(20261217)
        count = int(self.style.get("particles") or 0)
        self.particles = [
            (
                float(rng.random()),
                float(rng.random()),
                float(0.012 + rng.random() * 0.03),
                float(-0.018 + rng.random() * 0.036),
                float(-0.012 + rng.random() * 0.024),
                float(rng.random() * math.tau),
                float(0.35 + rng.random() * 0.5),
            )
            for _ in range(count)
        ]
        self.grain_paint: sk.Paint | None = None
        if float(self.style.get("grain") or 0) > 0:
            paint = sk.Paint()
            paint.setShader(self.noise.makeShader(sk.TileMode.kRepeat, sk.TileMode.kRepeat))
            paint.setBlendMode(sk.BlendMode.kOverlay)
            paint.setAlphaf(min(1.0, 0.55 + float(self.style["grain"]) * 2.6))
            self.grain_paint = paint
        self.title_placed = None
        self.title_bar = (0.0, 0.0, 0.0)
        self._prepare_title()
        self.lines = [self._layout_line(line) for line in script.lines]
        for index, layout in enumerate(self.lines):
            next_start = self.lines[index + 1].start if index + 1 < len(self.lines) else None
            layout.visible_start = max(0.0, layout.start - 0.10)
            visible_end = layout.end + 0.55
            if next_start is not None and next_start < visible_end:
                visible_end = next_start
            layout.visible_end = max(layout.visible_start + 0.12, visible_end)
        self._line_index = 0
        self._viz_paint = self._make_visualizer_paint()

    # ------------------------------------------------------------ préparations
    def _make_noise(self) -> sk.Image:
        rng = np.random.default_rng(41)
        size = 96
        tile = np.zeros((size, size, 4), dtype=np.uint8)
        grey = rng.normal(128.0, 46.0, (size, size))
        grey = np.clip(grey, 0, 255).astype(np.uint8)
        tile[..., 0] = grey
        tile[..., 1] = grey
        tile[..., 2] = grey
        tile[..., 3] = 255
        return sk.Image.fromarray(tile)

    def _make_dot(self) -> sk.Image:
        size = 64
        surface = sk.Surface(size, size)
        canvas = surface.getCanvas()
        canvas.clear(0)
        center = size / 2.0
        shader = sk.GradientShader.MakeRadial(
            sk.Point(center, center),
            center,
            [0xFFFFFFFF, 0x66FFFFFF, 0x00FFFFFF],
            [0.0, 0.35, 1.0],
        )
        paint = sk.Paint(AntiAlias=True)
        paint.setShader(shader)
        canvas.drawCircle(center, center, center, paint)
        return surface.makeImageSnapshot()

    def _make_visualizer_paint(self) -> sk.Paint:
        paint = sk.Paint(AntiAlias=True)
        colors = self.colors
        shader = sk.GradientShader.MakeLinear(
            [sk.Point(0, self.height), sk.Point(self.width, self.height)],
            [argb(colors["accent"], 0.72), argb(colors["accent2"], 0.72)],
        )
        paint.setShader(shader)
        return paint

    def _prepare_title(self) -> None:
        title = " ".join((self.script.title or "").split())[:28].upper()
        if not title:
            return
        try:
            size = max(10.0, 25.0 * self.unit)
            shaped = lt.shape(self.label_font, title, tracking=0.16, axes={"wght": 600})
            width_px = shaped.width(size)
            if width_px > self.width * 0.72:
                size = max(8.0, size * (self.width * 0.72) / width_px)
            placed = shaped.place(
                size,
                self.width / 2.0,
                self.height * 0.072,
                align=0.5,
                center_ink=True,
            )
            self.title_placed = placed
            bar_w = max(16.0 * self.unit, placed.ink[2] - placed.ink[0])
            self.title_bar = (
                self.width / 2.0 - bar_w / 6.0,
                placed.ink[3] + 10.0 * self.unit,
                bar_w / 3.0,
            )
        except Exception:
            self.title_placed = None

    def _line_font_axes(self) -> dict[str, float]:
        return {"wght": float(self.style.get("weight") or 700)}

    def _layout_line(self, line: LyricLine) -> LineLayout:
        uppercase = bool(self.style.get("uppercase"))
        tracking = float(self.style.get("tracking") or 0.0)
        axes = self._line_font_axes()
        tokens: list[tuple[str, float, float]] = []
        for word in line.words:
            text = word.text.upper() if uppercase else word.text
            if text:
                tokens.append((text, word.start, word.end))
        if not tokens:
            tokens = [(line.text.upper() if uppercase else line.text, line.start, line.end)]
        try:
            shapes = [
                lt.shape(self.font, token, tracking=tracking, axes=axes)
                for token, _, _ in tokens
            ]
            space_shape = lt.shape(self.font, "x x", tracking=tracking, axes=axes)
            x_shape = lt.shape(self.font, "x", tracking=tracking, axes=axes)
            space_ratio = max(
                0.05, (space_shape.width(100) - 2.0 * x_shape.width(100)) / 100.0
            )
            ratios = [shape.width(100) / 100.0 for shape in shapes]
        except Exception as exc:
            log.warning("lettrage lyrics impossible (%s) : repli sur la ligne brute", exc)
            shapes = []
            ratios = []
            space_ratio = 0.28
        max_width = self.width * 0.86
        base_size = min(self.width, self.height) * 0.185
        if shapes:
            total_ratio = sum(ratios) + space_ratio * max(0, len(shapes) - 1)
            size = min(base_size, max_width / total_ratio) if total_ratio > 0 else base_size
        else:
            ratio = max(0.5, 0.56 * len(tokens[0][0]))
            size = min(base_size, max_width / ratio)
        size = max(18.0 * self.unit, size)
        center_y = self.height * (0.47 if self.height >= self.width else 0.5)
        baseline = center_y + size * 0.355
        glyphs: list[Glyph] = []
        if shapes:
            widths = [ratio * size for ratio in ratios]
            total_px = sum(widths) + space_ratio * size * max(0, len(shapes) - 1)
            x = (self.width - total_px) / 2.0
            for (text, start, end), shape, width_px in zip(
                tokens, shapes, widths, strict=False
            ):
                placed = shape.place(size, x, baseline, align=0.0)
                left, top, right, bottom = placed.ink
                glyphs.append(
                    Glyph(
                        text=text,
                        path=placed.path,
                        left=left,
                        top=top,
                        right=right,
                        bottom=bottom,
                        start=start,
                        end=end,
                    )
                )
                x += width_px + space_ratio * size
        return LineLayout(text=line.text, start=line.start, end=line.end, size=size, glyphs=glyphs)

    # ------------------------------------------------------------------ horloge
    def beat_pulse(self, t: float) -> float:
        if self.beats:
            index = bisect.bisect_right(self.beats, t) - 1
            if index >= 0:
                delta = t - self.beats[index]
                if 0.0 <= delta <= 0.75:
                    return math.exp(-delta / 0.16)
            return 0.0
        rms, low, _mid, _high = self.envelope.row(t)
        return max(0.0, min(1.0, 0.55 * rms + 0.45 * low))

    def _active_line(self, t: float) -> LineLayout | None:
        if not self.lines:
            return None
        index = self._line_index
        while index + 1 < len(self.lines) and self.lines[index + 1].visible_start <= t:
            index += 1
        while index > 0 and self.lines[index].visible_start > t:
            index -= 1
        self._line_index = index
        layout = self.lines[index]
        if layout.visible_start <= t < layout.visible_end:
            return layout
        return None

    # ----------------------------------------------------------------- dessin
    def draw(self, t: float) -> np.ndarray:
        pulse = self.beat_pulse(t)
        rms, low, _mid, _high = self.envelope.row(t)
        self._draw_background(t, pulse, rms, low)
        canvas = self.surface.getCanvas()
        snapshot = self.bg_surface.makeImageSnapshot()
        canvas.drawImageRect(
            snapshot,
            sk.Rect.MakeXYWH(0, 0, self.bg_w, self.bg_h),
            sk.Rect.MakeXYWH(0, 0, self.width, self.height),
            sk.SamplingOptions(sk.FilterMode.kLinear),
        )
        if self.grain_paint is not None:
            canvas.drawRect(
                sk.Rect.MakeXYWH(0, 0, self.width, self.height), self.grain_paint
            )
        if self.style.get("visualizer"):
            self._draw_visualizer(canvas, t, pulse)
        self._draw_title(canvas, t)
        layout = self._active_line(t)
        if layout is not None:
            self._draw_line(canvas, layout, t, pulse, rms, low)
        return np.ascontiguousarray(
            self.surface.makeImageSnapshot().toarray()[..., :3]
        )

    def _draw_background(self, t: float, pulse: float, rms: float, low: float) -> None:
        canvas = self.bg_surface.getCanvas()
        w, h = self.bg_w, self.bg_h
        ground = self.colors["ground"]
        accent = self.colors["accent"]
        accent2 = self.colors["accent2"]
        ink = self.colors["ink"]
        canvas.clear(argb(ground))
        light_ground = mix_hex(ground, "#FFFFFF", 0.075)
        dark_ground = mix_hex(ground, "#000000", 0.28)
        shader = sk.GradientShader.MakeLinear(
            [sk.Point(0, 0), sk.Point(w * 0.4, h)],
            [argb(light_ground), argb(ground), argb(dark_ground)],
            [0.0, 0.5, 1.0],
        )
        paint = sk.Paint(AntiAlias=True)
        paint.setShader(shader)
        canvas.drawRect(sk.Rect.MakeXYWH(0, 0, w, h), paint)
        bg = str(self.style.get("bg") or "blobs")
        beat_strength = float(self.style.get("beat") or 0.05)
        sway = 1.0 + pulse * beat_strength * 6.0 + rms * 0.04
        scale = max(w, h)
        if bg == "grid":
            spacing = max(16.0, 56.0 * self.unit)
            drift = (t * 9.0 * self.unit) % spacing
            line_paint = sk.Paint(AntiAlias=False, Color=argb(accent, 0.075))
            line_paint.setStrokeWidth(max(1.0, 1.4 * self.unit))
            x = -spacing + drift
            while x < w + spacing:
                canvas.drawLine(x, 0, x, h, line_paint)
                x += spacing
            y = -spacing + drift
            while y < h + spacing:
                canvas.drawLine(0, y, w, y, line_paint)
                y += spacing
            self._blob(canvas, w * 0.5, h * 0.45, scale * 0.55 * sway, accent, 0.1 + pulse * 0.05)
        elif bg == "solid":
            self._blob(
                canvas,
                w * (0.5 + 0.08 * math.sin(t * 0.21)),
                h * (0.46 + 0.05 * math.cos(t * 0.17)),
                scale * 0.48 * sway,
                accent,
                0.09 + pulse * 0.025,
            )
        elif bg == "scan":
            self._blob(
                canvas,
                w * (0.34 + 0.12 * math.sin(t * 0.4)),
                h * (0.36 + 0.08 * math.cos(t * 0.33)),
                scale * 0.55 * sway,
                accent,
                0.2 + pulse * 0.06,
            )
            self._blob(
                canvas,
                w * (0.68 + 0.1 * math.sin(t * 0.31 + 2.0)),
                h * (0.62 + 0.1 * math.cos(t * 0.37 + 1.0)),
                scale * 0.5 * sway,
                accent2,
                0.17 + pulse * 0.06,
            )
            scan_paint = sk.Paint(AntiAlias=False, Color=argb("#000000", 0.16))
            step = max(2.0, 4.0 * self.unit)
            y = 0.0
            while y < h:
                canvas.drawRect(sk.Rect.MakeXYWH(0, y, w, max(1.0, 1.3 * self.unit)), scan_paint)
                y += step
            for k in range(3):
                band_y = ((t * (0.11 + 0.03 * k) + k * 0.41) % 1.25 - 0.12) * h
                band_h = (10.0 + 18.0 * ((k * 7) % 3)) * self.unit
                band_paint = sk.Paint(
                    AntiAlias=False,
                    Color=argb(accent if k % 2 == 0 else accent2, 0.08 + 0.04 * pulse),
                )
                canvas.drawRect(sk.Rect.MakeXYWH(0, band_y, w, band_h), band_paint)
        else:
            # blobs / aurora / bars : grands halos colorés en mouvement lent.
            strength = 1.0 if bg == "blobs" else 0.78
            self._blob(
                canvas,
                w * (0.46 + 0.24 * math.sin(t * 0.29)),
                h * (0.36 + 0.16 * math.cos(t * 0.23)),
                scale * 0.48 * sway,
                accent,
                (0.26 if bg == "blobs" else 0.2) * strength + pulse * 0.06,
            )
            self._blob(
                canvas,
                w * (0.62 + 0.22 * math.sin(t * 0.24 + 2.1)),
                h * (0.58 + 0.16 * math.cos(t * 0.31 + 1.3)),
                scale * 0.46 * sway,
                accent2,
                (0.22 if bg == "blobs" else 0.17) * strength + pulse * 0.06,
            )
            self._blob(
                canvas,
                w * (0.5 + 0.2 * math.cos(t * 0.19 + 0.7)),
                h * (0.76 + 0.1 * math.sin(t * 0.27)),
                scale * 0.4 * sway,
                ink,
                0.05 + low * 0.035,
            )
        # Particules lumineuses (aura, néon, cinéma).
        for px, py, size_k, vx, vy, phase, alpha in self.particles:
            x = ((px + t * vx + 0.06) % 1.12 - 0.06) * w
            y = ((py + t * vy + 0.06) % 1.12 - 0.06) * h
            radius = size_k * min(w, h) * (0.85 + 0.25 * math.sin(t * 0.9 + phase))
            dst = sk.Rect.MakeXYWH(x - radius, y - radius, radius * 2.0, radius * 2.0)
            particle_paint = sk.Paint(AntiAlias=True)
            particle_paint.setAlphaf(
                _light((0.3 + 0.5 * (0.5 + 0.5 * math.sin(t * 0.7 + phase))) * alpha)
            )
            canvas.drawImageRect(
                self.dot,
                sk.Rect.MakeXYWH(0, 0, 64, 64),
                dst,
                sk.SamplingOptions(sk.FilterMode.kLinear),
                particle_paint,
            )
        # Vignette douce vers les coins.
        vignette = float(self.style.get("vignette") or 0.35)
        corner = math.hypot(w / 2.0, h / 2.0)
        vignette_shader = sk.GradientShader.MakeRadial(
            sk.Point(w / 2.0, h / 2.0),
            corner,
            [argb("#000000", 0.0), argb("#000000", 0.0), argb("#000000", vignette)],
            [0.0, 0.55, 1.0],
        )
        vp = sk.Paint(AntiAlias=True)
        vp.setShader(vignette_shader)
        canvas.drawRect(sk.Rect.MakeXYWH(0, 0, w, h), vp)
        if bg == "solid":
            # Bandeaux cinéma discrets.
            bar_h = h * 0.075
            canvas.drawRect(sk.Rect.MakeXYWH(0, 0, w, bar_h), sk.Paint(Color=0xFF000000))
            canvas.drawRect(
                sk.Rect.MakeXYWH(0, h - bar_h, w, bar_h), sk.Paint(Color=0xFF000000)
            )

    def _blob(
        self,
        canvas: sk.Canvas,
        cx: float,
        cy: float,
        radius: float,
        color: str,
        alpha: float,
    ) -> None:
        if radius <= 0 or alpha <= 0:
            return
        shader = sk.GradientShader.MakeRadial(
            sk.Point(cx, cy),
            radius,
            [argb(color, _light(alpha)), argb(color, _light(alpha) * 0.35), argb(color, 0.0)],
            [0.0, 0.45, 1.0],
        )
        paint = sk.Paint(AntiAlias=True)
        paint.setShader(shader)
        canvas.drawCircle(cx, cy, radius, paint)

    def _draw_visualizer(self, canvas: sk.Canvas, t: float, pulse: float) -> None:
        bands = self.envelope.bands
        if bands.size == 0:
            return
        row = bands[self.envelope.index(t)]
        count = len(row)
        if count == 0:
            return
        area_w = self.width * (0.7 if self.height >= self.width else 0.62)
        area_h = self.height * (0.115 if self.height >= self.width else 0.16)
        left = (self.width - area_w) / 2.0
        baseline = self.height - area_h - self.height * 0.055
        bar_w = area_w / (count * 1.55)
        gap = bar_w * 0.55
        canvas.save()
        for index in range(count):
            value = float(row[index])
            height = max(2.0 * self.unit, value * area_h * (0.82 + 0.18 * pulse))
            x = left + index * (bar_w + gap)
            rect = sk.Rect.MakeXYWH(x, baseline + area_h - height, bar_w, height)
            rrect = sk.RRect.MakeRectXY(rect, bar_w / 2.0, bar_w / 2.0)
            canvas.drawRRect(rrect, self._viz_paint)
        canvas.restore()

    def _draw_title(self, canvas: sk.Canvas, t: float) -> None:
        if self.title_placed is None:
            return
        alpha = _smooth((t - 0.15) / 0.5) * 0.58
        if alpha <= 0.01:
            return
        ink = self.colors["ink"]
        accent = self.colors["accent"]
        paint = sk.Paint(AntiAlias=True, Color=argb(ink, alpha))
        canvas.drawPath(self.title_placed.path, paint)
        x, y, width = self.title_bar
        if width > 1:
            bar = sk.RRect.MakeRectXY(
                sk.Rect.MakeXYWH(x, y, width, max(2.0, 3.6 * self.unit)),
                max(1.0, 2.0 * self.unit),
                max(1.0, 2.0 * self.unit),
            )
            canvas.drawRRect(bar, sk.Paint(AntiAlias=True, Color=argb(accent, alpha * 0.95)))

    # -------------------------------------------------------------- texte
    def _glyph_paint(
        self,
        color: str,
        alpha: float,
        *,
        stroke: bool = False,
        width: float = 0.0,
        blur: float = 0.0,
    ) -> sk.Paint:
        paint = sk.Paint(AntiAlias=True, Color=argb(color, alpha))
        if stroke:
            paint.setStyle(sk.Paint.kStroke_Style)
            paint.setStrokeWidth(max(0.5, width))
            paint.setStrokeJoin(sk.Paint.kRound_Join)
            paint.setStrokeCap(sk.Paint.kRound_Cap)
        if blur > 0:
            paint.setMaskFilter(sk.MaskFilter.MakeBlur(sk.BlurStyle.kNormal_BlurStyle, blur))
        return paint

    def _draw_glyph(
        self,
        canvas: sk.Canvas,
        glyph: Glyph,
        *,
        color: str | None = None,
        alpha: float = 1.0,
        dx: float = 0.0,
        dy: float = 0.0,
        scale: float = 1.0,
        rotation: float = 0.0,
        outline: bool = True,
        outline_alpha: float = 1.0,
        glow: str = "",
        glow_alpha: float = 0.0,
        clip_progress: float | None = None,
        fill_only: bool = False,
    ) -> None:
        if alpha <= 0.005:
            return
        ink = color or self.colors["ink"]
        outline_color = self.colors["outline"]
        outline_w = float(self.style.get("outline_w") or 0.0) * self.unit
        canvas.save()
        cx = glyph.cx + dx
        cy = glyph.cy + dy
        if scale != 1.0 or rotation:
            canvas.translate(cx, cy)
            if rotation:
                canvas.rotate(rotation)
            if scale != 1.0:
                canvas.scale(scale, scale)
            canvas.translate(-cx, -cy)
        if clip_progress is not None:
            width = glyph.width * max(0.0, min(1.0, clip_progress))
            canvas.clipRect(
                sk.Rect.MakeLTRB(
                    glyph.left - 2.0,
                    glyph.top - 6.0 * self.unit,
                    glyph.left + width,
                    glyph.bottom + 6.0 * self.unit,
                )
            )
        if glow and glow_alpha > 0:
            glow_paint = self._glyph_paint(
                glow, glow_alpha * alpha, stroke=True, width=6.0 * self.unit, blur=14.0 * self.unit
            )
            canvas.drawPath(glyph.path, glow_paint)
        if outline and outline_w > 0 and not fill_only:
            stroke_paint = self._glyph_paint(
                outline_color, alpha * outline_alpha, stroke=True, width=outline_w
            )
            canvas.drawPath(glyph.path, stroke_paint)
        canvas.drawPath(glyph.path, self._glyph_paint(ink, alpha))
        canvas.restore()

    def _word_states(
        self, layout: LineLayout, t: float
    ) -> tuple[int, list[float]]:
        active = -1
        last_sung = -1
        for index, glyph in enumerate(layout.glyphs):
            if glyph.start <= t < glyph.end:
                active = index
                break
            if t >= glyph.end:
                last_sung = index
        if active == -1 and last_sung >= 0:
            active = last_sung
        progress = [
            max(0.0, min(1.0, (t - glyph.start) / max(1e-3, glyph.end - glyph.start)))
            for glyph in layout.glyphs
        ]
        return active, progress

    def _draw_line(
        self,
        canvas: sk.Canvas,
        layout: LineLayout,
        t: float,
        pulse: float,
        rms: float,
        low: float,
    ) -> None:
        animation = str(self.style.get("animation") or "pop")
        colors = self.colors
        ink = colors["ink"]
        accent = colors["accent"]
        accent2 = colors["accent2"]
        active_scale = float(self.style.get("active_scale") or 1.1)
        beat_strength = float(self.style.get("beat") or 0.05)
        fade_in = _smooth((t - layout.visible_start) / 0.14)
        fade_out = _smooth((layout.visible_end - t) / 0.12)
        line_alpha = min(1.0, fade_in) * max(0.0, fade_out)
        if line_alpha <= 0.005:
            return
        active, progress = self._word_states(layout, t)
        # Entrée de ligne : léger zoom/glissement selon le style.
        entry = _ease_out((t - layout.visible_start) / 0.22)
        float_y = 0.0
        if animation == "float":
            float_y = math.sin(t * 0.75 + layout.start * 0.5) * 5.0 * self.unit
        glyphs = layout.glyphs
        if not glyphs:
            return

        # Rendu du mot actif en dernier pour qu'il passe devant les autres.
        order = [index for index in range(len(glyphs)) if index != active]
        if active >= 0:
            order.append(active)

        for index in order:
            glyph = glyphs[index]
            is_active = index == active
            p = progress[index]
            is_sung = t >= glyph.end
            alpha = line_alpha
            color = ink
            dx = 0.0
            dy = float_y
            scale = 1.0
            rotation = 0.0
            outline = True
            outline_alpha = 1.0
            glow = ""
            glow_alpha = 0.0
            clip_progress: float | None = None
            fill_only = False

            if animation == "pop":
                if animation:
                    # Entrée de ligne : tout le bloc arrive ensemble, l'actif ressort.
                    scale *= 0.94 + 0.06 * entry
                if is_active:
                    attack = _ease_out(min(1.0, p / 0.12))
                    decay = 1.0 - 0.35 * p
                    scale *= 1.0 + (active_scale - 1.0) * attack * (0.55 + 0.45 * decay)
                    scale *= 1.0 + pulse * beat_strength * 1.6
                    rotation = math.sin(p * math.pi) * 2.2 * (1 if index % 2 == 0 else -1)
                    color = accent
                elif is_sung:
                    alpha *= 0.86
                else:
                    alpha *= 0.92
            elif animation == "slam":
                # Les mots claquent un par un à leur instant de prononciation.
                appear = (t - (glyph.start - 0.04)) / 0.14
                if appear < 0:
                    continue
                if is_active:
                    burst = 1.0 + 0.3 * (1.0 - _ease_out(min(1.0, p / 0.2)))
                    scale *= burst * active_scale
                    shake = 5.0 * self.unit * math.sin(t * 62.0 + index * 2.1)
                    dx += shake
                    dy += 3.0 * self.unit * math.cos(t * 47.0 + index)
                    color = accent
                    rotation = math.sin(t * 31.0 + index) * 1.1
                else:
                    scale *= 0.96 + 0.04 * _ease_out(appear)
                    alpha *= 0.55 if not is_sung else 0.9
                scale *= 0.82 + 0.18 * _ease_out(min(1.0, appear))
            elif animation == "neon":
                scale *= 0.97 + 0.03 * entry
                if is_active:
                    color = accent
                    glow = accent
                    glow_alpha = 0.62 + 0.28 * pulse + 0.1 * math.sin(t * 9.0)
                    scale *= active_scale * (1.0 + pulse * beat_strength)
                    rotation = math.sin(p * math.pi) * 1.2
                else:
                    alpha *= 0.72 if not is_sung else 0.84
                    glow = accent2
                    glow_alpha = 0.12 if is_sung else 0.0
            elif animation == "float":
                scale *= 0.97 + 0.03 * entry
                if is_active:
                    color = accent
                    dy -= (4.0 + 2.5 * math.sin(p * math.pi)) * self.unit * (1 + pulse * 0.8)
                    scale *= active_scale * (1.0 + pulse * beat_strength * 0.8)
                    glow = accent
                    glow_alpha = 0.22
                else:
                    alpha *= 0.7 if not is_sung else 0.88
            elif animation == "fade":
                # Cinéma : pas de zoom, un léger glissement vertical et un accent souligné.
                dy += (1.0 - _ease_out((t - layout.visible_start) / 0.4)) * 10.0 * self.unit
                if is_active:
                    color = accent
                else:
                    alpha *= 0.6 if not is_sung else 0.86
                outline = False
            elif animation == "karaoke":
                scale *= 0.98 + 0.02 * entry
                color = ink
                fill_only = True
                outline = False
                if t >= glyph.end:
                    color = accent
                elif t >= glyph.start:
                    # Remplissage progressif mot par mot.
                    color = accent
                    clip_progress = None
                    scale *= 1.0 + 0.02 * math.sin(p * math.pi)
                else:
                    alpha *= 0.82
                if is_active:
                    scale *= active_scale * (1.0 + pulse * beat_strength * 0.4)
            elif animation == "glitch":
                step = int(t * 20.0)
                if is_active:
                    color = accent
                    dx += (math.sin(step * 12.9898 + index * 78.233) * 3.2) * self.unit
                    dy += (math.cos(step * 4.1414 + index) * 1.6) * self.unit
                    scale *= active_scale * (1.0 + pulse * beat_strength)
                    # Triple passe chromatique sur le mot actif.
                    self._draw_glyph(
                        canvas,
                        glyph,
                        color=accent2,
                        alpha=line_alpha * 0.62,
                        dx=dx - 4.0 * self.unit,
                        dy=dy,
                        scale=scale,
                        outline=False,
                        fill_only=True,
                    )
                    self._draw_glyph(
                        canvas,
                        glyph,
                        color=accent,
                        alpha=line_alpha * 0.55,
                        dx=dx + 4.0 * self.unit,
                        dy=dy,
                        scale=scale,
                        outline=False,
                        fill_only=True,
                    )
                    color = ink
                else:
                    alpha *= 0.7 if not is_sung else 0.88
                if int(t * 7.0) % 13 == 0 and not is_active:
                    dx += 2.0 * self.unit
            else:
                if is_active:
                    color = accent
                    scale *= active_scale

            # Karaoké : deux passes pour le remplissage partiel du mot en cours.
            if animation == "karaoke" and t >= glyph.start and t < glyph.end:
                base_color = ink
                self._draw_glyph(
                    canvas,
                    glyph,
                    color=base_color,
                    alpha=line_alpha * 0.78,
                    dx=dx,
                    dy=dy,
                    scale=scale,
                    fill_only=True,
                )
                self._draw_glyph(
                    canvas,
                    glyph,
                    color=accent,
                    alpha=line_alpha,
                    dx=dx,
                    dy=dy,
                    scale=scale,
                    clip_progress=p,
                    fill_only=True,
                )
                continue

            self._draw_glyph(
                canvas,
                glyph,
                color=color,
                alpha=alpha,
                dx=dx,
                dy=dy,
                scale=scale,
                rotation=rotation,
                outline=outline,
                outline_alpha=outline_alpha,
                glow=glow,
                glow_alpha=glow_alpha,
                clip_progress=clip_progress,
                fill_only=fill_only,
            )

        # Accent de ligne : soulignement cinéma, barre de progression karaoké.
        if animation == "fade" and glyphs:
            active_glyph = glyphs[active if active >= 0 else len(glyphs) - 1]
            p_line = _ease_out((t - layout.visible_start) / 0.5)
            width = active_glyph.width * (0.55 + 0.45 * p_line)
            underline = sk.RRect.MakeRectXY(
                sk.Rect.MakeXYWH(
                    active_glyph.cx - width / 2.0,
                    active_glyph.bottom + 18.0 * self.unit,
                    width,
                    max(2.0, 3.2 * self.unit),
                ),
                1.5 * self.unit,
                1.5 * self.unit,
            )
            canvas.drawRRect(
                underline,
                sk.Paint(AntiAlias=True, Color=argb(accent, line_alpha * 0.9)),
            )
        if animation == "karaoke" and glyphs:
            p_line = max(
                0.0,
                min(
                    1.0,
                    (t - layout.start) / max(0.05, layout.end - layout.start),
                ),
            )
            left = glyphs[0].left
            right = glyphs[-1].right
            y = max(glyph.bottom for glyph in glyphs) + 20.0 * self.unit
            track = sk.RRect.MakeRectXY(
                sk.Rect.MakeXYWH(left, y, right - left, max(2.0, 3.0 * self.unit)),
                1.5 * self.unit,
                1.5 * self.unit,
            )
            canvas.drawRRect(
                track, sk.Paint(AntiAlias=True, Color=argb(ink, line_alpha * 0.12))
            )
            filled = sk.RRect.MakeRectXY(
                sk.Rect.MakeXYWH(
                    left, y, max(2.0, (right - left) * p_line), max(2.0, 3.0 * self.unit)
                ),
                1.5 * self.unit,
                1.5 * self.unit,
            )
            canvas.drawRRect(
                filled, sk.Paint(AntiAlias=True, Color=argb(accent, line_alpha * 0.9))
            )


# ---------------------------------------------------------------------- ffmpeg
def _drain(stream, sink: deque) -> None:
    try:
        for line in iter(stream.readline, ""):
            sink.append(line.rstrip())
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _build_ffmpeg_command(
    settings: Settings,
    *,
    width: int,
    height: int,
    fps: int,
    duration: float,
    audio_path: Path,
    output: Path,
) -> list[str]:
    video_filter = "scale=in_range=full:out_color_matrix=bt709:out_range=tv,setsar=1"
    audio_filter = (
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
        f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
        f"apad=whole_dur={duration:.3f},"
        f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
    )
    return [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(audio_path),
        "-filter_complex",
        f"[0:v]{video_filter}[vout];{audio_filter}",
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        settings.render_preset,
        "-crf",
        str(min(int(settings.render_crf), 20)),
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-t",
        f"{duration:.3f}",
        "-movflags",
        "+faststart",
        "-max_muxing_queue_size",
        "1024",
        str(output),
    ]


def _write_sequence_audio(
    source: Path, sequences: list[dict], destination: Path
) -> None:
    """Concatène les séquences gardées dans un WAV de travail aligné sur la sortie."""
    count = len(sequences)
    if count == 1:
        start = float(sequences[0]["start"])
        end = float(sequences[0]["end"])
        graph = (
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[aout]"
        )
    else:
        labels = "".join(f"[a{index}]" for index in range(count))
        parts = [
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit={count}{labels}"
        ]
        for index, sequence in enumerate(sequences):
            start = float(sequence["start"])
            end = float(sequence["end"])
            parts.append(
                f"[a{index}]atrim=start={start:.3f}:end={end:.3f},"
                f"asetpts=PTS-STARTPTS[s{index}]"
            )
        outputs = "".join(f"[s{index}]" for index in range(count))
        parts.append(f"{outputs}concat=n={count}:v=0:a=1[aout]")
        graph = ";".join(parts)
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-i",
        str(source),
        "-filter_complex",
        graph,
        "-map",
        "[aout]",
        "-c:a",
        "pcm_s16le",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(destination),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=900)
    except OSError as exc:
        raise RenderError(tr("lyric.render_failed", detail=str(exc)[:200])) from exc
    if result.returncode != 0 or not destination.is_file():
        detail = (result.stderr or "").strip().splitlines()[-1:] or ["ffmpeg"]
        destination.unlink(missing_ok=True)
        raise RenderError(tr("lyric.render_failed", detail=detail[0][:240]))


def render_lyrics(
    settings: Settings,
    *,
    lyric: dict,
    script: LyricsScript,
    audio_path: str | Path,
    sequences: list[dict] | None = None,
    on_progress: Progress | None = None,
    size: tuple[int, int] | None = None,
    fps: int | None = None,
) -> dict:
    """Rend une vidéo lyrics en MP4 ; retourne ``{output_path, poster_path, duration, bpm}``.

    Si ``sequences`` est fourni (ou ``lyric["sequences"]``), seules ces plages
    audio sont conservées, concaténées et recalées avec leurs paroles.
    """
    if size is None:
        width, height = LYRIC_FORMATS.get(str(lyric.get("format") or "9:16"), LYRIC_FORMATS["9:16"])
    else:
        width, height = int(size[0]), int(size[1])
    if width < 16 or height < 16:
        raise RenderError(tr("lyric.render_failed", detail="invalid size"))
    render_fps = int(fps or lyric.get("fps") or settings.lyrics_fps or 30)
    if render_fps not in (30, 60):
        render_fps = 30
    audio = Path(str(audio_path or lyric.get("audio_path") or ""))
    if not audio.is_file():
        raise RenderError(tr("lyric.audio_invalid"))
    duration = float(script.duration or lyric.get("duration_s") or 0.0)
    if duration <= 0.2:
        try:
            info = ffprobe(audio)
            duration = float((info.get("format") or {}).get("duration") or 0.0)
        except Exception:
            duration = 0.0
    if duration <= 0.1:
        raise RenderError(tr("lyric.render_failed", detail="duration"))

    lyrics_dir = settings.lyrics_dir
    lyrics_dir.mkdir(parents=True, exist_ok=True)
    lyric_id = str(lyric.get("id") or "lyrics")
    raw_sequences = sequences if sequences is not None else lyric.get("sequences") or []
    selected = lyric_timeline.normalize_sequences(raw_sequences, duration)
    render_script = script
    render_audio = audio
    temp_audio: Path | None = None
    if selected:
        render_script = lyric_timeline.apply_sequences(script, selected, duration)
        duration = float(render_script.duration)
        temp_audio = lyrics_dir / f".{lyric_id}.render-audio.wav"
        _write_sequence_audio(audio, selected, temp_audio)
        render_audio = temp_audio
    elif abs(float(render_script.duration) - duration) > 0.01 or render_script.duration <= 0:
        data = render_script.model_dump()
        data["duration"] = round(duration, 3)
        render_script = LyricsScript.model_validate(data)

    style = style_preset(render_script.style)
    try:
        display_font, label_font = font_paths(settings, str(style.get("font") or "inter"))
    except RenderError:
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        raise
    try:
        envelope = analyze_audio(render_audio, duration, render_fps)
        bpm, beats = analyze_beats(render_audio, duration, render_fps)
        renderer = LyricsRenderer(
            script=render_script,
            width=width,
            height=height,
            fps=render_fps,
            font=display_font,
            label_font=label_font,
            envelope=envelope,
            beats=beats,
            bpm=bpm,
        )
    except Exception as exc:
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        raise RenderError(tr("lyric.render_failed", detail=str(exc)[:240])) from exc

    total_frames = max(1, round(duration * render_fps))
    render_duration = total_frames / render_fps
    output = lyrics_dir / f"{lyric_id}.mp4"
    temp = lyrics_dir / f"{lyric_id}.tmp.mp4"
    poster = lyrics_dir / f"{lyric_id}.jpg"
    command = _build_ffmpeg_command(
        settings,
        width=width,
        height=height,
        fps=render_fps,
        duration=render_duration,
        audio_path=render_audio,
        output=temp,
    )
    if on_progress:
        on_progress(0.01, tr("progress.lyric_rendering"))
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        raise RenderError(tr("lyric.render_failed", detail=str(exc)[:200])) from exc
    tail: deque = deque(maxlen=12)
    assert process.stderr is not None
    stderr_text = io.TextIOWrapper(process.stderr, encoding="utf-8", errors="replace")
    reader = threading.Thread(
        target=_drain, args=(stderr_text, tail), name="pehi-lyrics-stderr", daemon=True
    )
    reader.start()
    last_report = -1.0
    broken = False
    assert process.stdin is not None
    try:
        for frame_index in range(total_frames):
            t = frame_index / render_fps
            try:
                plate = renderer.draw(t)
            except Exception as exc:
                raise RenderError(tr("lyric.render_failed", detail=str(exc)[:240])) from exc
            try:
                process.stdin.write(plate.tobytes())
            except (BrokenPipeError, OSError):
                broken = True
                break
            ratio = (frame_index + 1) / total_frames
            if on_progress and (
                ratio - last_report >= 0.01 or frame_index == total_frames - 1
            ):
                last_report = ratio
                on_progress(0.02 + 0.95 * ratio, tr("progress.lyric_rendering"))
    except Exception:
        try:
            process.kill()
            process.wait(timeout=5)
        except Exception:
            pass
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        raise
    finally:
        try:
            process.stdin.close()
        except Exception:
            pass
    code = process.wait()
    reader.join(timeout=5)
    if code != 0 or broken:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        detail = " / ".join(list(tail)[-4:]) or f"code {code}"
        raise RenderError(tr("lyric.render_failed", detail=detail[:400]))
    if not temp.is_file() or temp.stat().st_size < 1024:
        if temp_audio is not None:
            temp_audio.unlink(missing_ok=True)
        raise RenderError(tr("render.no_output"))
    temp.replace(output)
    if temp_audio is not None:
        temp_audio.unlink(missing_ok=True)
    try:
        grab_poster(
            output,
            poster,
            at=min(max(render_duration * 0.45, 0.3), max(0.1, render_duration - 0.15)),
        )
    except Exception as exc:
        log.warning("poster lyrics non généré : %s", exc)
    if on_progress:
        on_progress(1.0, tr("progress.lyric_done"))
    return {
        "output_path": str(output),
        "poster_path": str(poster) if poster.is_file() else "",
        "duration": round(render_duration, 3),
        "bpm": bpm,
    }
