"""Courbes et horloges du mouvement.

Courbes inspirées de ``stage.py`` de Cinetic Studio
(https://github.com/Leonxlnx/cinetic, MIT © 2026 Leonxlnx), réécrites pour
le Studio Motion de Pehi-Clip.
"""

from __future__ import annotations

import math


def clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def phase(t: float, start: float, end: float) -> float:
    """Progression normalisée entre deux instants (bornée)."""
    if end <= start:
        return 1.0 if t >= end else 0.0
    return clamp01((t - start) / (end - start))


def arrive(p: float) -> float:
    """Arrivée rapide, longue décélération."""
    x = clamp01(p)
    return 1.0 - (1.0 - x) ** 4


def settle(p: float) -> float:
    """Arrivée avec léger dépassement amorti."""
    x = clamp01(p)
    return 1.0 - (1.0 - x) ** 3 * math.cos(5.1 * x)


def smooth(p: float) -> float:
    x = clamp01(p)
    return x * x * (3.0 - 2.0 * x)


def travel(p: float, power: float = 2.15) -> float:
    x = clamp01(p)
    return x**power


def mix(start: float, end: float, p: float) -> float:
    return start + (end - start) * clamp01(p)


def leave(p: float) -> float:
    """Départ net, accélération vers la sortie."""
    x = clamp01(p)
    return x**3
