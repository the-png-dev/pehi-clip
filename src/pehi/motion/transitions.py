"""Transitions entre scènes, construites sur le compositeur ``fx`` de Cinetic."""

from __future__ import annotations

import numpy as np

from .cinetic import fx
from .ease import smooth
from .models import Transition
from .templates import RenderContext


class TransitionRunner:
    """Applique une transition sur deux plaques RGB uint8 (précédente → courante)."""

    def __init__(self, spec: Transition, ctx: RenderContext):
        self.spec = spec
        self.ctx = ctx
        self._front = None
        if spec.type == "matte":
            width, height = ctx.width, ctx.height
            y, x = np.mgrid[0:height, 0:width].astype(np.float32)
            dx = (x - width * 0.5) / max(width, 1)
            dy = (y - height * 0.5) / max(height, 1)
            # Ordre radial avec une légère diagonale : bord d'ouverture organique.
            order = np.sqrt(dx * dx + dy * dy) + 0.18 * (dx - dy)
            self._front = fx.Front(order, cell=1)

    def apply(
        self,
        previous: np.ndarray,
        current: np.ndarray,
        progress: float,
    ) -> np.ndarray:
        t = float(max(0.0, min(1.0, progress)))
        if t <= 0.0:
            return previous
        if t >= 1.0:
            return current
        width, height = self.ctx.width, self.ctx.height
        unit = self.ctx.unit
        kind = self.spec.type
        if kind == "cut":
            return current
        if kind == "resolution_cut":
            cell = max(8, int(round(48 * unit)))
            return fx.coarse_cut(
                previous,
                current,
                t,
                cell=cell,
                origin=(width // 2, height // 2),
                peak=0.42,
            )
        if kind == "bands":
            axis = "x" if width >= height else "y"
            length = height if axis == "x" else width
            cuts = sorted(
                {
                    int(length * fraction)
                    for fraction in (0.22, 0.48, 0.74)
                    if 0 < int(length * fraction) < length
                }
            )
            if not cuts:
                return current
            count = len(cuts) + 1
            order = [round((index * 0.37) % 1.0, 3) for index in range(count)]
            order[0] = 0.45
            order[-1] = 1.0
            direction = [1 if index % 2 == 0 else -1 for index in range(count)]
            blur = min(float(min(width, height)) * 0.5, max(0.0, 20 * unit))
            return fx.bands(
                previous,
                current,
                t,
                cuts=cuts,
                order=order,
                lag=0.42,
                direction=direction,
                axis=axis,
                blur=blur,
            )
        if kind == "seam":
            axis = "x" if width >= height else "y"
            return fx.split(
                previous, current, t, axis=axis, pivot=0.5, bend=0.24, roll=0.42
            )
        if kind == "matte":
            assert self._front is not None
            return self._front.cut(previous, current, t, softness=0.03, width=0.05)
        if kind == "rack":
            focused = fx.rack(
                current,
                t,
                shift=(0, 16 * unit),
                sigma=7 * unit,
                shutter=0.4,
                border="extend",
            )
            coverage = np.full(
                (height, width), smooth(min(1.0, t * 1.25)), dtype=np.float32
            )
            return fx.matte(previous, focused, coverage)
        return current
