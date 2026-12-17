"""Templates de scènes motion design : typographie animée et fonds procéduraux.

Chaque template prépare ses formes une fois (``__init__``) puis dessine une
image pour un instant local donné (``draw(canvas, t)``). Les briques de
shaping et d'animation viennent du noyau Cinetic adapté dans ``cinetic/``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import skia as sk

from .cinetic import kinetic as kt
from .cinetic import lettering as lt
from .ease import arrive, clamp01, mix, phase, settle
from .models import MotionPalette, Scene

LIGHT_WEIGHT = {"wght": 460}
MEDIUM_WEIGHT = {"wght": 560}
BOLD_WEIGHT = {"wght": 700}
BLACK_WEIGHT = {"wght": 820}
PUNCT = ".,!?;:«»\"'()[]{}…—–-·"


@dataclass(frozen=True)
class RenderContext:
    width: int
    height: int
    fps: int
    font: Path
    palette: MotionPalette
    language: str = "en"
    label_font: Path | None = None
    logo: object | None = None

    @property
    def unit(self) -> float:
        """Échelle relative au petit côté (1.0 en 1080p, 0.166 en 320×180)."""
        return min(self.width, self.height) / 1080.0

    def px(self, value: float) -> float:
        return value * self.unit

    @property
    def kicker_font(self) -> Path:
        """Police des libellés (mono pour Geist + JetBrains Mono)."""
        return self.label_font or self.font

    @property
    def has_logo(self) -> bool:
        image = self.logo
        if image is None:
            return False
        width = getattr(image, "width", None)
        height = getattr(image, "height", None)
        return callable(width) and callable(height) and width() > 0 and height() > 0

    @property
    def logo_ratio(self) -> float:
        image = self.logo
        if image is None:
            return 1.0
        height = image.height()
        return image.width() / height if height else 1.0


def argb(value: str, alpha: float = 1.0) -> int:
    raw = value.lstrip("#")
    r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    a = round(clamp01(alpha) * 255)
    return (a << 24) | (r << 16) | (g << 8) | b


def _luminance(value: str) -> float:
    raw = value.lstrip("#")
    r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


# --------------------------------------------------------------------- mesure
def _plain(word: str) -> str:
    return word.strip(PUNCT).lower()


def emphasis_flags(words: list[str], phrases: list[str]) -> list[bool]:
    """Marque les mots couverts par une expression mise en avant (insensible à la casse)."""
    flags = [False] * len(words)
    normalized = [_plain(word) for word in words]
    for phrase in phrases or []:
        target = [_plain(part) for part in str(phrase).split() if _plain(part)]
        if not target:
            continue
        for index in range(len(words) - len(target) + 1):
            if normalized[index : index + len(target)] == target:
                for offset in range(len(target)):
                    flags[index + offset] = True
    return flags


@dataclass
class TextLine:
    line: lt.Line
    text: str
    size: float
    width: float
    height: float


@dataclass
class Stack:
    """Bloc de lignes centré, mesuré une fois pour un cadrage donné."""

    lines: list[TextLine]
    width: float
    height: float
    gap: float
    size: float = 0.0

    def __bool__(self) -> bool:
        return bool(self.lines)

    def place(self, cx: float, cy: float) -> list[tuple[lt.Placed, str]]:
        out: list[tuple[lt.Placed, str]] = []
        cursor = cy - self.height / 2.0
        for item in self.lines:
            center_y = cursor + item.height / 2.0
            out.append(
                (
                    item.line.place(
                        item.size, cx, center_y, align=0.5, center_ink=True
                    ),
                    item.text,
                )
            )
            cursor += item.height + self.gap
        return out


def _split_lines(text: str, max_lines: int) -> list[list[str]]:
    """Toutes les césures possibles (1 ou 2 lignes) ; ``fit_stack`` garde la plus lisible."""
    words = text.split()
    candidates: list[list[str]] = [[text]]
    if max_lines >= 2 and len(words) > 1:
        # Au-delà de 24 mots on limite les essais aux coupures proches du milieu.
        splits = range(1, len(words))
        if len(words) > 24:
            middle = len(words) // 2
            splits = range(max(1, middle - 6), min(len(words), middle + 7))
        for index in splits:
            candidates.append([" ".join(words[:index]), " ".join(words[index:])])
    return candidates


def fit_stack(
    font: Path,
    text: str,
    *,
    max_width: float,
    max_height: float,
    base_size: float,
    axes: dict | None = None,
    max_lines: int = 1,
    tracking: float = 0.0,
) -> Stack:
    """Met en forme puis ajuste une ou deux lignes pour tenir dans le cadre.

    Contrairement au noyau Cinetic (qui refuse silencieusement de réduire),
    on rétrécit borné puis on retient la meilleure des mises en page candidates.
    """
    clean = " ".join(str(text or "").split())
    if not clean:
        return Stack([], 0.0, 0.0, 0.0, 0.0)
    best: Stack | None = None
    for parts in _split_lines(clean, max_lines):
        shaped: list[tuple[lt.Line, str]] = []
        widest = 0.0
        try:
            for part in parts:
                line = lt.shape(font, part, axes=axes, tracking=tracking)
                widest = max(widest, line.width(1.0))
                shaped.append((line, part))
        except ValueError:
            continue
        if not shaped:
            continue
        size = base_size
        if widest > 0:
            size = min(size, max_width / widest)
        size = max(size, 1.0)
        for _ in range(4):
            placed = [line.place(size, 0, 0, center_ink=True) for line, _ in shaped]
            heights = [p.ink[3] - p.ink[1] for p in placed]
            widths = [p.ink[2] - p.ink[0] for p in placed]
            gap = size * 0.16
            total_h = sum(heights) + gap * max(0, len(shaped) - 1)
            scale = 1.0
            if total_h > max_height > 0:
                scale = min(scale, max_height / total_h)
            if widths and max(widths) > max_width > 0:
                scale = min(scale, max_width / max(widths))
            if scale >= 0.999:
                break
            size *= scale * 0.999
        placed = [line.place(size, 0, 0, center_ink=True) for line, _ in shaped]
        heights = [p.ink[3] - p.ink[1] for p in placed]
        widths = [p.ink[2] - p.ink[0] for p in placed]
        gap = size * 0.16
        stack = Stack(
            [
                TextLine(line, part, size, width, height)
                for (line, part), width, height in zip(shaped, widths, heights, strict=True)
            ],
            max(widths) if widths else 0.0,
            sum(heights) + gap * max(0, len(shaped) - 1),
            gap,
            size,
        )
        if best is None or stack.size > best.size + 0.5:
            best = stack
    if best is None:
        raise ValueError(f"Texte impossible à mettre en forme : {clean[:40]!r}")
    return best


def _common_size(
    font: Path,
    texts: list[str],
    *,
    max_width: float,
    base_size: float,
    axes: dict | None,
    tracking: float = 0.0,
) -> tuple[list[lt.Line], float]:
    lines: list[lt.Line] = []
    widest = 0.0
    for text in texts:
        line = lt.shape(font, text, axes=axes, tracking=tracking)
        widest = max(widest, line.width(1.0))
        lines.append(line)
    size = min(base_size, max_width / widest) if widest > 0 else base_size
    return lines, max(1.0, size)


# ----------------------------------------------------------------------- fond
def draw_ground(canvas: sk.Canvas, ctx: RenderContext, scene: Scene, t: float) -> None:
    palette = ctx.palette
    canvas.clear(argb(palette.ground))
    mode = scene.ground
    if mode == "auto":
        mode = "grid" if _luminance(palette.ground) < 0.35 else "glow"
    width, height = ctx.width, ctx.height
    if mode == "grid":
        spacing = max(18.0, ctx.px(88))
        drift = (t * ctx.px(5)) % spacing
        paint = sk.Paint(AntiAlias=False, Color=argb(palette.ink, 0.065))
        paint.setStrokeWidth(max(1.0, ctx.px(1)))
        x = -spacing + drift
        while x < width + spacing:
            canvas.drawLine(x, 0, x, height, paint)
            x += spacing
        y = -spacing + drift
        while y < height + spacing:
            canvas.drawLine(0, y, width, y, paint)
            y += spacing
    elif mode == "glow":
        cx = width * (0.5 + 0.05 * math.sin(t * 0.6))
        cy = height * (0.42 + 0.04 * math.cos(t * 0.45))
        radius = max(width, height) * 0.78
        shader = sk.GradientShader.MakeRadial(
            sk.Point(cx, cy),
            radius,
            [argb(palette.accent, 0.20), argb(palette.accent, 0.0)],
        )
        paint = sk.Paint(AntiAlias=True)
        paint.setShader(shader)
        canvas.drawRect(sk.Rect.MakeXYWH(0, 0, width, height), paint)


def _draw_runs(
    canvas: sk.Canvas,
    runs: list[tuple[lt.Placed, str]],
    color: int,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
) -> None:
    paint = sk.Paint(AntiAlias=True, Color=color)
    canvas.save()
    if dx or dy:
        canvas.translate(dx, dy)
    for run, _ in runs:
        canvas.drawPath(run.path, paint)
    canvas.restore()


def _draw_bar(
    canvas: sk.Canvas,
    cx: float,
    cy: float,
    width: float,
    height: float,
    color: int,
) -> None:
    if width <= 0.2:
        return
    rect = sk.Rect.MakeXYWH(cx - width / 2.0, cy - height / 2.0, width, height)
    rrect = sk.RRect.MakeRectXY(rect, height / 2.0, height / 2.0)
    canvas.drawRRect(rrect, sk.Paint(AntiAlias=True, Color=color))


def _draw_logo(
    canvas: sk.Canvas,
    ctx: RenderContext,
    cx: float,
    cy: float,
    height: float,
    *,
    alpha: float = 1.0,
) -> tuple[float, float] | None:
    """Dessine le logo du film centré en (cx, cy) pour une hauteur donnée."""
    if not ctx.has_logo or height <= 0 or alpha <= 0:
        return None
    image = ctx.logo
    width = image.width()
    source_h = image.height()
    scale = height / source_h
    width_px = width * scale
    paint = sk.Paint(AntiAlias=True)
    if alpha < 0.999:
        paint.setAlphaf(clamp01(alpha))
    canvas.drawImageRect(
        image,
        sk.Rect.MakeXYWH(0, 0, width, source_h),
        sk.Rect.MakeXYWH(cx - width_px / 2.0, cy - height / 2.0, width_px, height),
        sk.SamplingOptions(sk.FilterMode.kLinear),
        paint,
    )
    return width_px, height


def _draw_glow(
    canvas: sk.Canvas,
    ctx: RenderContext,
    cx: float,
    cy: float,
    radius: float,
    alpha: float,
) -> None:
    if radius <= 0 or alpha <= 0:
        return
    shader = sk.GradientShader.MakeRadial(
        sk.Point(cx, cy),
        radius,
        [argb(ctx.palette.accent, alpha), argb(ctx.palette.accent, 0.0)],
    )
    paint = sk.Paint(AntiAlias=True)
    paint.setShader(shader)
    canvas.drawCircle(cx, cy, radius, paint)


def _place_vertical(
    blocks: list[tuple[Stack, float]],
    center_y: float,
) -> list[float]:
    """Centres verticaux de blocs séparés par un espace fixe (en px)."""
    total = sum(stack.height for stack, _ in blocks)
    total += sum(gap for _, gap in blocks[:-1]) if blocks else 0.0
    cursor = center_y - total / 2.0
    centers: list[float] = []
    for index, (stack, _) in enumerate(blocks):
        centers.append(cursor + stack.height / 2.0)
        cursor += stack.height
        if index < len(blocks) - 1:
            cursor += blocks[index][1]
    return centers


# -------------------------------------------------------------------- gabarits
class _Base:
    def __init__(self, scene: Scene, ctx: RenderContext):
        self.scene = scene
        self.ctx = ctx
        self.palette = ctx.palette

    def _word_colors(self, words: list[str], emphasis: list[str]) -> list[int]:
        flags = emphasis_flags(words, emphasis)
        ink = argb(self.palette.ink)
        accent = argb(self.palette.accent)
        return [accent if flag else ink for flag in flags]

    def _phrases(
        self,
        runs: list[tuple[lt.Placed, str]],
        emphasis: list[str],
    ) -> list[tuple[kt.Phrase, list[str], list[int]]]:
        all_words: list[str] = []
        split_runs: list[tuple[kt.Phrase, list[str]]] = []
        for run, _ in runs:
            words = run.text.split()
            all_words.extend(words)
            split_runs.append((kt.Phrase(run), words))
        colors = self._word_colors(all_words, emphasis)
        out: list[tuple[kt.Phrase, list[str], list[int]]] = []
        offset = 0
        for phrase, words in split_runs:
            out.append((phrase, words, colors[offset : offset + len(words)]))
            offset += len(words)
        return out

    def _read_phrases(
        self,
        canvas: sk.Canvas,
        phrases: list[tuple[kt.Phrase, list[str], list[int]]],
        t: float,
        start: float,
        stagger: float,
        half: float,
        offset_y: float,
        *,
        accent_start: bool = False,
    ) -> None:
        index = 0
        for phrase, words, colors in phrases:
            starts = [start + (index + j) * stagger for j in range(len(words))]
            readings = phrase.read(t, starts, half=half, offset=(0.0, offset_y))
            for reading, color in zip(readings, colors, strict=False):
                start_color = (
                    argb(self.palette.accent, 0.42)
                    if accent_start and color == argb(self.palette.accent)
                    else argb(self.palette.ink, 0.38)
                )
                reading.draw(
                    canvas,
                    color,
                    start_color=start_color,
                    blur=self.ctx.px(1.1),
                )
            index += len(words)

    def _kicker(
        self,
        canvas: sk.Canvas,
        stack: Stack,
        run: list[tuple[lt.Placed, str]],
        center_x: float,
        center_y: float,
        t: float,
        start: float,
        end: float,
        *,
        bar: bool = True,
    ) -> None:
        p = phase(t, start, end)
        if p <= 0:
            return
        a = arrive(p)
        dx = (1.0 - a) * self.ctx.px(-18)
        _draw_runs(
            canvas,
            run,
            argb(self.palette.ink, 0.82 * a),
            dx=dx,
        )
        if not bar:
            return
        # Petit trait d'accent au-dessus du kicker.
        bar_w = self.ctx.px(38) * arrive(phase(t, start + 0.06, end + 0.12))
        _draw_bar(
            canvas,
            center_x,
            center_y - stack.height / 2.0 - self.ctx.px(20),
            bar_w,
            max(2.0, self.ctx.px(4)),
            argb(self.palette.accent, 0.95),
        )


class KineticTitle(_Base):
    """Accroche : kicker + titre mot à mot + sous-texte."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        self.head_stack = fit_stack(
            ctx.font,
            scene.text,
            max_width=width * 0.82,
            max_height=height * 0.38,
            base_size=ctx.px(132),
            axes=BOLD_WEIGHT,
            max_lines=2,
            tracking=-0.022,
        )
        self.sub_stack = (
            fit_stack(
                ctx.font,
                scene.subtext,
                max_width=width * 0.70,
                max_height=height * 0.16,
                base_size=ctx.px(40),
                axes=LIGHT_WEIGHT,
                max_lines=2,
                tracking=0.0,
            )
            if scene.subtext
            else Stack([], 0, 0, 0, 0)
        )
        blocks: list[tuple[Stack, float]] = []
        if self.kicker_stack:
            blocks.append((self.kicker_stack, ctx.px(34)))
        blocks.append((self.head_stack, ctx.px(40)))
        if self.sub_stack:
            blocks.append((self.sub_stack, 0.0))
        centers = _place_vertical(blocks, height * 0.5)
        cx = width / 2.0
        cursor = 0
        self.kicker_run: list[tuple[lt.Placed, str]] = []
        self.kicker_center = (cx, 0.0)
        if self.kicker_stack:
            self.kicker_run = self.kicker_stack.place(cx, centers[cursor])
            self.kicker_center = (cx, centers[cursor])
            cursor += 1
        head_run = self.head_stack.place(cx, centers[cursor])
        cursor += 1
        self.head_phrases = self._phrases(head_run, scene.emphasis)
        self.sub_run: list[tuple[lt.Placed, str]] = []
        self.sub_center = (cx, 0.0)
        if self.sub_stack:
            self.sub_run = self.sub_stack.place(cx, centers[cursor])
            self.sub_center = (cx, centers[cursor])

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.05,
                0.45,
            )
        self._read_phrases(
            canvas,
            self.head_phrases,
            t,
            start=0.18,
            stagger=0.085,
            half=0.22,
            offset_y=ctx.px(28),
            accent_start=True,
        )
        if self.sub_run:
            p = phase(t, 0.62, 1.15)
            if p > 0:
                a = arrive(p)
                _draw_runs(
                    canvas,
                    self.sub_run,
                    argb(self.palette.ink, 0.80 * a),
                    dy=(1.0 - a) * ctx.px(18),
                )


class Brand(_Base):
    """Ouverture de marque : logo + nom + libellé, tenue stationnaire à la fin."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        has_logo = ctx.has_logo
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.76,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        self.sub_stack = (
            fit_stack(
                ctx.font,
                scene.subtext,
                max_width=width * 0.68,
                max_height=height * 0.14,
                base_size=ctx.px(38),
                axes=LIGHT_WEIGHT,
                max_lines=2,
            )
            if scene.subtext
            else Stack([], 0, 0, 0, 0)
        )
        self.name_stack = fit_stack(
            ctx.font,
            scene.text,
            max_width=width * (0.60 if has_logo else 0.82),
            max_height=height * 0.30,
            base_size=ctx.px(144),
            axes=BOLD_WEIGHT,
            max_lines=1,
            tracking=-0.02,
        )
        name_w = self.name_stack.width
        self.logo_h = 0.0
        self.logo_w = 0.0
        gap = 0.0
        if has_logo:
            size = self.name_stack.size
            self.logo_h = size * 0.90
            self.logo_w = self.logo_h * ctx.logo_ratio
            gap = size * 0.24
            total_w = self.logo_w + gap + name_w
            available = width * 0.84
            if total_w > available:
                factor = available / total_w
                self.logo_h *= factor
                self.logo_w *= factor
                gap *= factor
                total_w = available
        else:
            total_w = name_w
        lockup_h = max(self.name_stack.height, self.logo_h)
        total_h = lockup_h
        if self.kicker_stack:
            total_h += ctx.px(38) + self.kicker_stack.height
        if self.sub_stack:
            total_h += ctx.px(42) + self.sub_stack.height
        cursor = height * 0.5 - total_h / 2.0
        lockup_cy = cursor + lockup_h / 2.0
        cursor += lockup_h
        kicker_cy = 0.0
        if self.kicker_stack:
            cursor += ctx.px(38)
            kicker_cy = cursor + self.kicker_stack.height / 2.0
            cursor += self.kicker_stack.height
        sub_cy = 0.0
        if self.sub_stack:
            cursor += ctx.px(42)
            sub_cy = cursor + self.sub_stack.height / 2.0
        cx = width / 2.0
        block_left = cx - total_w / 2.0
        if has_logo:
            self.logo_center = (block_left + self.logo_w / 2.0, lockup_cy)
            name_cx = block_left + self.logo_w + gap + name_w / 2.0
        else:
            self.logo_center = (cx, lockup_cy)
            name_cx = cx
        self.name_center = (name_cx, lockup_cy)
        self.kicker_run = (
            self.kicker_stack.place(cx, kicker_cy) if self.kicker_stack else []
        )
        self.kicker_center = (cx, kicker_cy)
        name_run = self.name_stack.place(name_cx, lockup_cy)
        self.name_phrases = self._phrases(name_run, scene.emphasis)
        self.sub_run = self.sub_stack.place(cx, sub_cy) if self.sub_stack else []
        self.sub_center = (cx, sub_cy)
        self.anim_end = min(1.15, max(0.55, scene.duration - 0.95))
        self.word_count = sum(len(words) for _, words, _ in self.name_phrases)

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        anim = self.anim_end
        if ctx.has_logo:
            glow = arrive(phase(t, 0.0, anim * 0.65))
            if glow > 0:
                lx, ly = self.logo_center
                _draw_glow(canvas, ctx, lx, ly, ctx.px(240) * glow, 0.24 * glow)
            p = phase(t, 0.04, anim * 0.5)
            if p > 0:
                scale = mix(0.72, 1.0, settle(p))
                lx, ly = self.logo_center
                canvas.save()
                canvas.translate(lx, ly)
                canvas.scale(scale, scale)
                canvas.translate(-lx, -ly)
                _draw_logo(canvas, ctx, lx, ly, self.logo_h, alpha=arrive(p))
                canvas.restore()
        words = max(1, self.word_count)
        stagger = min(0.075, (anim * 0.42) / words)
        start = anim * 0.10
        last_start = start + (words - 1) * stagger
        half = max(0.07, min(0.2, (max(0.2, anim - last_start)) / 7.0))
        self._read_phrases(
            canvas,
            self.name_phrases,
            t,
            start=start,
            stagger=stagger,
            half=half,
            offset_y=ctx.px(18),
            accent_start=True,
        )
        if self.kicker_run:
            p = phase(t, anim * 0.36, anim * 0.86)
            if p > 0:
                a = arrive(p)
                _draw_runs(
                    canvas,
                    self.kicker_run,
                    argb(self.palette.ink, 0.80 * a),
                    dy=(1.0 - a) * ctx.px(12),
                )
        if self.sub_run:
            p = phase(t, anim * 0.5, anim * 0.97)
            if p > 0:
                a = arrive(p)
                _draw_runs(
                    canvas,
                    self.sub_run,
                    argb(self.palette.ink, 0.74 * a),
                    dy=(1.0 - a) * ctx.px(10),
                )


class Exchange(_Base):
    """Deux lectures échangent leur place sur un même emplacement."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        lines, size = _common_size(
            ctx.font,
            [scene.text, scene.subtext],
            max_width=width * 0.82,
            base_size=ctx.px(104),
            axes=BOLD_WEIGHT,
            tracking=-0.022,
        )
        line_a = lines[0].place(size, width / 2.0, height * 0.5, align=0.5, center_ink=True)
        line_b = lines[1].place(size, width / 2.0, height * 0.5, align=0.5, center_ink=True)
        self.a_placed, self.b_placed = line_a, line_b
        # Les deux lignes partagent le même emplacement ; on garde le plus large.
        self.max_width = max(
            line_a.ink[2] - line_a.ink[0], line_b.ink[2] - line_b.ink[0]
        )
        self.max_height = max(line_a.ink[3] - line_a.ink[1], line_b.ink[3] - line_b.ink[1])
        self.phrase_a = kt.Phrase(line_a)
        self.kicker_run: list[tuple[lt.Placed, str]] = []
        self.kicker_center = (width / 2.0, 0.0)
        if self.kicker_stack:
            kc = height * 0.5 - self.max_height / 2.0 - ctx.px(74)
            self.kicker_run = self.kicker_stack.place(width / 2.0, kc)
            self.kicker_center = (width / 2.0, kc)
        self.swap_start = max(0.95, scene.duration * 0.5)
        self.swap_duration = min(0.4, max(0.24, scene.duration * 0.16))

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.05,
                0.45,
            )
        ink = argb(self.palette.ink)
        accent = argb(self.palette.accent)
        paint = sk.Paint(AntiAlias=True, Color=ink)
        p_swap = arrive(phase(t, self.swap_start, self.swap_start + self.swap_duration))
        if t < self.swap_start:
            words = self.phrase_a.run.text.split()
            starts = [0.15 + i * 0.08 for i in range(len(words))]
            readings = self.phrase_a.read(
                t, starts, half=0.22, offset=(0.0, ctx.px(24))
            )
            flags = emphasis_flags(words, self.scene.emphasis)
            for reading, flag in zip(readings, flags, strict=False):
                reading.draw(
                    canvas,
                    accent if flag else ink,
                    start_color=argb(self.palette.ink, 0.36),
                    blur=ctx.px(1.0),
                )
        elif p_swap < 1.0:
            kt.roll(canvas, self.a_placed, self.b_placed, p_swap, paint, down=False)
        else:
            canvas.drawPath(self.b_placed.path, sk.Paint(AntiAlias=True, Color=argb(self.palette.ink)))
        # Souldigne d'accent qui se déploie pendant l'échange.
        bar_w = self.max_width * 0.52 * p_swap
        _draw_bar(
            canvas,
            ctx.width / 2.0,
            ctx.height * 0.5 + self.max_height / 2.0 + ctx.px(46),
            bar_w,
            max(2.0, ctx.px(5)),
            accent,
        )


class Roll(_Base):
    """Liséré de lectures qui défilent verticalement dans un même emplacement."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        readings = (
            ([scene.text] if scene.text else []) + list(scene.lines)
            if scene.lines
            else [scene.text, scene.subtext]
        )
        self.readings = [r for r in readings if r]
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        lines, size = _common_size(
            ctx.font,
            self.readings,
            max_width=width * 0.84,
            base_size=ctx.px(92),
            axes=BOLD_WEIGHT,
            tracking=-0.02,
        )
        cy = height * 0.5 + (ctx.px(20) if self.kicker_stack else 0.0)
        self.placed = [
            line.place(size, width / 2.0, cy, align=0.5, center_ink=True)
            for line in lines
        ]
        self.slot = scene.duration / max(1, len(self.placed))
        self.roll_half = min(0.19, self.slot * 0.22)
        self.kicker_run: list[tuple[lt.Placed, str]] = []
        self.kicker_center = (width / 2.0, 0.0)
        if self.kicker_stack:
            kc = cy - size * 0.92 - ctx.px(46)
            self.kicker_run = self.kicker_stack.place(width / 2.0, kc)
            self.kicker_center = (width / 2.0, kc)

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.05,
                0.45,
            )
        ink = argb(self.palette.ink)
        paint = sk.Paint(AntiAlias=True, Color=ink)
        displayed = min(len(self.placed) - 1, int(t / self.slot))
        rolling = False
        for index in range(len(self.placed) - 1):
            boundary = (index + 1) * self.slot
            start = boundary - self.roll_half
            end = boundary + self.roll_half
            if start <= t < end:
                exact = t - start
                p = arrive(min(1.0, exact / (end - start)))
                kt.roll(
                    canvas,
                    self.placed[index],
                    self.placed[index + 1],
                    p,
                    paint,
                    down=False,
                )
                displayed = index + 1 if t >= boundary else index
                rolling = True
                break
        if not rolling:
            placed = self.placed[displayed]
            if displayed == 0:
                a = arrive(phase(t, 0.0, 0.36))
                canvas.save()
                canvas.translate(0, (1.0 - a) * ctx.px(22))
                canvas.drawPath(placed.path, sk.Paint(AntiAlias=True, Color=argb(self.palette.ink, a)))
                canvas.restore()
            else:
                canvas.drawPath(placed.path, paint)
        # Repères de progression : une barre par lecture, active en accent.
        count = len(self.placed)
        if count > 1:
            bar_w = ctx.px(34)
            gap = ctx.px(12)
            total = count * bar_w + (count - 1) * gap
            x = ctx.width / 2.0 - total / 2.0
            y = ctx.height * 0.5 + ctx.px(150) + (ctx.px(20) if self.kicker_stack else 0.0)
            for index in range(count):
                color = argb(
                    self.palette.accent if index == displayed else self.palette.ink,
                    1.0 if index == displayed else 0.24,
                )
                _draw_bar(
                    canvas,
                    x + bar_w / 2.0,
                    y,
                    bar_w,
                    max(2.0, ctx.px(5)),
                    color,
                )
                x += bar_w + gap


class Stat(_Base):
    """Chiffre XXL + libellé, balayage d'accent."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        self.figure_stack = fit_stack(
            ctx.font,
            scene.text,
            max_width=width * 0.82,
            max_height=height * 0.40,
            base_size=ctx.px(300),
            axes=BLACK_WEIGHT,
            max_lines=1,
            tracking=-0.03,
        )
        self.label_stack = fit_stack(
            ctx.font,
            scene.subtext,
            max_width=width * 0.72,
            max_height=height * 0.18,
            base_size=ctx.px(44),
            axes=MEDIUM_WEIGHT,
            max_lines=2,
            tracking=0.0,
        )
        blocks: list[tuple[Stack, float]] = []
        if self.kicker_stack:
            blocks.append((self.kicker_stack, ctx.px(26)))
        blocks.append((self.figure_stack, ctx.px(34)))
        blocks.append((self.label_stack, 0.0))
        centers = _place_vertical(blocks, height * 0.5)
        cx = width / 2.0
        cursor = 0
        self.kicker_run: list[tuple[lt.Placed, str]] = []
        self.kicker_center = (cx, 0.0)
        if self.kicker_stack:
            self.kicker_run = self.kicker_stack.place(cx, centers[cursor])
            self.kicker_center = (cx, centers[cursor])
            cursor += 1
        self.figure_run = self.figure_stack.place(cx, centers[cursor])
        self.figure_center = (cx, centers[cursor])
        cursor += 1
        self.label_run = self.label_stack.place(cx, centers[cursor])
        self.label_center = (cx, centers[cursor])

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.04,
                0.4,
            )
        fig_p = phase(t, 0.05, 0.62)
        scale = mix(0.84, 1.0, settle(fig_p))
        alpha = arrive(phase(t, 0.05, 0.38))
        cx, cy = self.figure_center
        canvas.save()
        canvas.translate(cx, cy)
        canvas.scale(scale, scale)
        canvas.translate(-cx, -cy)
        _draw_runs(canvas, self.figure_run, argb(self.palette.ink, alpha))
        canvas.restore()
        # Balayage d'accent sous le chiffre.
        bar_w = self.figure_stack.width * 0.62 * arrive(phase(t, 0.28, 0.82))
        _draw_bar(
            canvas,
            cx,
            cy + self.figure_stack.height / 2.0 + ctx.px(18),
            bar_w,
            max(2.0, ctx.px(6)),
            argb(self.palette.accent),
        )
        label_p = phase(t, 0.42, 0.96)
        if label_p > 0:
            a = arrive(label_p)
            _draw_runs(
                canvas,
                self.label_run,
                argb(self.palette.ink, 0.86 * a),
                dy=(1.0 - a) * ctx.px(18),
            )


class PassingWords(_Base):
    """Titre ancré et protégé, mots qui traversent derrière."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        self.head_stack = fit_stack(
            ctx.font,
            scene.text,
            max_width=width * 0.76,
            max_height=height * 0.34,
            base_size=ctx.px(96),
            axes=BOLD_WEIGHT,
            max_lines=2,
            tracking=-0.022,
        )
        head_cy = height * 0.5 + (ctx.px(24) if self.kicker_stack else 0.0)
        self.head_run = self.head_stack.place(width / 2.0, head_cy)
        self.head_phrases = self._phrases(self.head_run, scene.emphasis)
        left = min(r.ink[0] for r, _ in self.head_run)
        top = min(r.ink[1] for r, _ in self.head_run)
        right = max(r.ink[2] for r, _ in self.head_run)
        bottom = max(r.ink[3] for r, _ in self.head_run)
        self.head_box = (left, top, right, bottom)
        self.kicker_run: list[tuple[lt.Placed, str]] = []
        self.kicker_center = (width / 2.0, 0.0)
        if self.kicker_stack:
            kc = top - self.kicker_stack.height / 2.0 - ctx.px(54)
            self.kicker_run = self.kicker_stack.place(width / 2.0, kc)
            self.kicker_center = (width / 2.0, kc)
        words = list(scene.lines) or (scene.subtext.split() if scene.subtext else [])
        if not words:
            words = ["idée", "preuve", "rythme", "silence", "retour"]
        lanes = (0.18, 0.80, 0.30, 0.70, 0.12, 0.88, 0.40, 0.60)
        self.flyers: list[tuple[lt.Placed, float, float, float, float, float]] = []
        for index, word in enumerate(words[:8]):
            try:
                line = lt.shape(ctx.font, word, axes=MEDIUM_WEIGHT, tracking=-0.01)
            except ValueError:
                continue
            w1 = line.width(1.0)
            size = ctx.px(112)
            if w1 > 0:
                size = min(size, width * 0.56 / w1)
            placed = line.place(size, 0.0, 0.0, align=0.0, center_ink=True)
            width_word = placed.ink[2] - placed.ink[0]
            lane_y = height * lanes[index % len(lanes)]
            direction = 1.0 if index % 2 == 0 else -1.0
            speed = ctx.px(165) + (index % 4) * ctx.px(34)
            phase_offset = (index * 0.37) % 1.0
            self.flyers.append(
                (placed, width_word, lane_y, direction, speed, phase_offset)
            )

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        width = ctx.width
        # Mots qui défilent derrière le titre.
        for index, (placed, word_w, lane_y, direction, speed, offset) in enumerate(
            self.flyers
        ):
            span = width + word_w + ctx.px(120)
            travel = (t * speed + offset * span) % span
            if direction > 0:
                x = -word_w - ctx.px(60) + travel
            else:
                x = width + ctx.px(60) - travel
            left, top, right, bottom = placed.ink
            paint = sk.Paint(
                AntiAlias=True,
                Color=argb(
                    self.palette.accent if index % 3 == 0 else self.palette.ink,
                    0.20 if index % 3 == 0 else 0.11,
                ),
            )
            canvas.save()
            canvas.translate(x - left, lane_y - (top + bottom) / 2.0)
            canvas.drawPath(placed.path, paint)
            canvas.restore()
        # Plaque de fond derrière le titre pour garder une zone de lecture nette.
        left, top, right, bottom = self.head_box
        pad_x, pad_y = ctx.px(38), ctx.px(24)
        rect = sk.Rect.MakeXYWH(
            left - pad_x,
            top - pad_y,
            (right - left) + 2 * pad_x,
            (bottom - top) + 2 * pad_y,
        )
        radius = ctx.px(22)
        canvas.drawRRect(
            sk.RRect.MakeRectXY(rect, radius, radius),
            sk.Paint(AntiAlias=True, Color=argb(self.palette.ground, 0.90)),
        )
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.05,
                0.45,
            )
        self._read_phrases(
            canvas,
            self.head_phrases,
            t,
            start=0.14,
            stagger=0.085,
            half=0.22,
            offset_y=ctx.px(24),
            accent_start=True,
        )


class EndCard(_Base):
    """Signature finale : marque + baseline, tenue parfaitement fixe à la fin."""

    def __init__(self, scene: Scene, ctx: RenderContext):
        super().__init__(scene, ctx)
        width, height = ctx.width, ctx.height
        has_logo = ctx.has_logo
        self.kicker_stack = (
            fit_stack(
                ctx.kicker_font,
                scene.kicker.upper(),
                max_width=width * 0.72,
                max_height=height * 0.08,
                base_size=ctx.px(28),
                axes=MEDIUM_WEIGHT,
                max_lines=1,
                tracking=0.16,
            )
            if scene.kicker
            else Stack([], 0, 0, 0, 0)
        )
        self.name_stack = fit_stack(
            ctx.font,
            scene.text,
            max_width=width * (0.64 if has_logo else 0.82),
            max_height=height * 0.32,
            base_size=ctx.px(138),
            axes=BOLD_WEIGHT,
            max_lines=2,
            tracking=-0.024,
        )
        self.tag_stack = (
            fit_stack(
                ctx.font,
                scene.subtext,
                max_width=width * 0.70,
                max_height=height * 0.16,
                base_size=ctx.px(40),
                axes=LIGHT_WEIGHT,
                max_lines=2,
            )
            if scene.subtext
            else Stack([], 0, 0, 0, 0)
        )
        name_w = self.name_stack.width
        self.logo_h = 0.0
        self.logo_w = 0.0
        gap = 0.0
        if has_logo:
            size = self.name_stack.size
            self.logo_h = size * 0.88
            self.logo_w = self.logo_h * ctx.logo_ratio
            gap = size * 0.22
            total_w = self.logo_w + gap + name_w
            available = width * 0.86
            if total_w > available:
                factor = available / total_w
                self.logo_h *= factor
                self.logo_w *= factor
                gap *= factor
                total_w = available
        else:
            total_w = name_w
        lockup_h = max(self.name_stack.height, self.logo_h)
        total_h = lockup_h
        if self.kicker_stack:
            total_h += ctx.px(44) + self.kicker_stack.height
        if self.tag_stack:
            total_h += ctx.px(42) + self.tag_stack.height
        cursor = height * 0.5 - total_h / 2.0
        cx = width / 2.0
        kicker_cy = 0.0
        if self.kicker_stack:
            kicker_cy = cursor + self.kicker_stack.height / 2.0
            cursor += self.kicker_stack.height + ctx.px(44)
        lockup_cy = cursor + lockup_h / 2.0
        cursor += lockup_h
        tag_cy = 0.0
        if self.tag_stack:
            cursor += ctx.px(42)
            tag_cy = cursor + self.tag_stack.height / 2.0
        block_left = cx - total_w / 2.0
        if has_logo:
            self.logo_center = (block_left + self.logo_w / 2.0, lockup_cy)
            name_cx = block_left + self.logo_w + gap + name_w / 2.0
        else:
            self.logo_center = (cx, lockup_cy)
            name_cx = cx
        self.name_center = (name_cx, lockup_cy)
        self.kicker_run = (
            self.kicker_stack.place(cx, kicker_cy) if self.kicker_stack else []
        )
        self.kicker_center = (cx, kicker_cy)
        name_run = self.name_stack.place(name_cx, lockup_cy)
        self.name_phrases = self._phrases(name_run, scene.emphasis)
        self.tag_run = self.tag_stack.place(cx, tag_cy) if self.tag_stack else []
        self.tag_center = (cx, tag_cy)
        # Tout le mouvement est fini avant la fin : tenue stationnaire propre.
        self.anim_end = min(1.15, max(0.55, scene.duration - 0.95))
        self.word_count = sum(len(words) for _, words, _ in self.name_phrases)

    def draw(self, canvas: sk.Canvas, t: float) -> None:
        draw_ground(canvas, self.ctx, self.scene, t)
        ctx = self.ctx
        anim = self.anim_end
        if self.kicker_run:
            self._kicker(
                canvas,
                self.kicker_stack,
                self.kicker_run,
                self.kicker_center[0],
                self.kicker_center[1],
                t,
                0.02,
                anim * 0.5,
                bar=False,
            )
        if ctx.has_logo:
            glow = arrive(phase(t, anim * 0.08, anim * 0.68))
            if glow > 0:
                lx, ly = self.logo_center
                _draw_glow(canvas, ctx, lx, ly, ctx.px(150) * glow, 0.20 * glow)
            p = phase(t, anim * 0.08, anim * 0.56)
            if p > 0:
                scale = mix(0.75, 1.0, settle(p))
                lx, ly = self.logo_center
                canvas.save()
                canvas.translate(lx, ly)
                canvas.scale(scale, scale)
                canvas.translate(-lx, -ly)
                _draw_logo(canvas, ctx, lx, ly, self.logo_h, alpha=arrive(p))
                canvas.restore()
        else:
            # Trait d'accent au-dessus du nom quand aucun logo n'est fourni.
            bar_w = ctx.px(58) * arrive(phase(t, anim * 0.08, anim * 0.62))
            _draw_bar(
                canvas,
                ctx.width / 2.0,
                self.name_center[1] - self.name_stack.height / 2.0 - ctx.px(22),
                bar_w,
                max(2.0, ctx.px(5)),
                argb(self.palette.accent),
            )
        words = max(1, self.word_count)
        stagger = min(0.075, (anim * 0.42) / words)
        start = anim * 0.12
        last_start = start + (words - 1) * stagger
        half = max(0.07, min(0.2, (max(0.2, anim - last_start)) / 7.0))
        self._read_phrases(
            canvas,
            self.name_phrases,
            t,
            start=start,
            stagger=stagger,
            half=half,
            offset_y=ctx.px(20),
            accent_start=True,
        )
        if self.tag_run:
            p = phase(t, anim * 0.42, anim * 0.95)
            if p > 0:
                a = arrive(p)
                _draw_runs(
                    canvas,
                    self.tag_run,
                    argb(self.palette.ink, 0.80 * a),
                    dy=(1.0 - a) * ctx.px(14),
                )


_TEMPLATES = {
    "kinetic_title": KineticTitle,
    "brand": Brand,
    "exchange": Exchange,
    "roll": Roll,
    "stat": Stat,
    "passing_words": PassingWords,
    "end_card": EndCard,
}


def compile_scene(scene: Scene, ctx: RenderContext):
    """Instancie le renderer d'une scène (formes et mises en page mises en cache)."""
    cls = _TEMPLATES.get(scene.template)
    if cls is None:
        raise ValueError(f"Template motion inconnu : {scene.template!r}")
    return cls(scene, ctx)
