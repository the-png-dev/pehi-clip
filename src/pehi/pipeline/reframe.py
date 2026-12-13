"""Cadrage : du 16:9 vers le 9:16 sans couper les visages.

On échantillonne la vidéo, on détecte les visages (OpenCV), on lisse la
trajectoire et on produit un plan de recadrage. Si aucun visage n'est trouvé,
on garde l'image entière sur un fond flou — préférable à un crop qui coupe
la moitié du plateau.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from pathlib import Path

from ..errors import RenderError
from ..util import clamp

log = logging.getLogger("pehi.reframe")

TARGETS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
    "4:5": (1080, 1350),
}


@dataclass
class CropPlan:
    mode: str  # crop | blur | fit
    out_w: int
    out_h: int
    crop_w: int = 0
    crop_h: int = 0
    start_x: int = 0
    end_x: int = 0
    source_w: int = 0
    source_h: int = 0

    @property
    def max_x(self) -> int:
        return max(0, self.source_w - self.crop_w)


def target_size(aspect: str) -> tuple[int, int]:
    if aspect not in TARGETS:
        raise RenderError(f"format de sortie inconnu : {aspect!r}")
    return TARGETS[aspect]


def _even(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


def _detect(
    video: Path, start: float, end: float, *, step: float = 0.75, samples: int = 220
) -> list[float]:
    """Centres horizontaux normalisés des visages détectés, échantillonnés."""
    try:
        import cv2  # import lourd, uniquement au rendu
    except ImportError as exc:  # pragma: no cover
        raise RenderError("OpenCV absent : impossible de détecter les visages") from exc

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RenderError("OpenCV n'arrive pas à ouvrir la vidéo")
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    cascade = cv2.CascadeClassifier(str(cascade_path))
    centers: list[float] = []
    try:
        times = []
        cursor = start
        while cursor < end and len(times) < samples:
            times.append(cursor)
            cursor += step
        for moment in times:
            capture.set(cv2.CAP_PROP_POS_MSEC, moment * 1000)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            height, width = frame.shape[:2]
            if width > 480:
                ratio = 480 / width
                frame = cv2.resize(frame, (480, max(2, int(height * ratio))))
                width = 480
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(
                gray, scaleFactor=1.12, minNeighbors=5, minSize=(24, 24)
            )
            if len(faces) == 0:
                continue
            x, _, w, _ = max(faces, key=lambda box: box[2] * box[3])
            centers.append(clamp((x + w / 2) / width, 0.0, 1.0))
    finally:
        capture.release()
    return centers


def _smooth(values: list[float], window: int = 5) -> list[float]:
    if len(values) <= 2:
        return values
    smoothed: list[float] = []
    radius = window // 2
    for index in range(len(values)):
        left = max(0, index - radius)
        right = min(len(values), index + radius + 1)
        smoothed.append(statistics.median(values[left:right]))
    return smoothed


def _robust_center(values: list[float]) -> float:
    if len(values) < 4:
        return statistics.median(values) if values else 0.5
    median = statistics.median(values)
    deviations = [abs(value - median) for value in values]
    mad = statistics.median(deviations) or 0.001
    filtered = [value for value in values if abs(value - median) <= 3 * mad]
    return statistics.median(filtered or values)


def plan_crop(
    video: Path,
    *,
    start: float,
    end: float,
    width: int,
    height: int,
    aspect: str,
    reframe: str = "auto",
) -> CropPlan:
    out_w, out_h = target_size(aspect)
    if width <= 0 or height <= 0:
        raise RenderError("dimensions vidéo inconnues")
    source_ratio = width / height
    target_ratio = out_w / out_h

    if abs(target_ratio - source_ratio) < 0.03:
        return CropPlan("fit", out_w, out_h, source_w=width, source_h=height)

    if target_ratio > source_ratio:
        # On ne peut pas élargir : fond flou, image entière centrée.
        return CropPlan("blur", out_w, out_h, source_w=width, source_h=height)

    crop_w = _even(height * target_ratio)
    if crop_w >= width - 2:
        return CropPlan("fit", out_w, out_h, source_w=width, source_h=height)

    if reframe == "blur":
        return CropPlan("blur", out_w, out_h, crop_w=crop_w, crop_h=height,
                        source_w=width, source_h=height)

    center_ratio = 0.5
    start_ratio = end_ratio = center_ratio
    if reframe == "auto":
        centers = _detect(video, start, end)
        expected = max(1, int((end - start) / 0.75))
        coverage = len(centers) / expected
        # Un visage détecté sur moins de 40 % des images ne permet pas de
        # suivre quelqu'un de façon fiable. Mieux vaut montrer l'image entière
        # sur fond flou que couper une tête en suivant un point aberrant.
        if len(centers) < 6 or coverage < 0.40:
            log.info(
                "visages trop rares (%d/%d images, %.0f %%) → fond flou",
                len(centers),
                expected,
                coverage * 100,
            )
            return CropPlan(
                "blur", out_w, out_h, crop_w=crop_w, crop_h=height,
                source_w=width, source_h=height,
            )
        smoothed = _smooth(centers)
        center_ratio = _robust_center(smoothed)
        third = max(1, len(smoothed) // 3)
        start_ratio = statistics.median(smoothed[:third])
        end_ratio = statistics.median(smoothed[-third:])
        middle = smoothed[third:-third] or smoothed
        middle_ratio = statistics.median(middle)
        low, high = sorted((start_ratio, end_ratio))
        # Une trajectoire A→B qui repasse par C hors de l'intervalle n'est pas
        # un déplacement : c'est du bruit de détection. On fige au centre.
        inconsistent = not (low - 0.10 <= middle_ratio <= high + 0.10)
        if abs(end_ratio - start_ratio) < 0.08 or inconsistent:
            start_ratio = end_ratio = center_ratio

    def to_x(ratio: float) -> int:
        return int(clamp(ratio * width - crop_w / 2, 0, width - crop_w))

    start_x = to_x(start_ratio)
    end_x = to_x(end_ratio)
    if abs(end_x - start_x) < 8:
        start_x = end_x = to_x(center_ratio)

    return CropPlan(
        "crop",
        out_w,
        out_h,
        crop_w=crop_w,
        crop_h=height,
        start_x=start_x,
        end_x=end_x,
        source_w=width,
        source_h=height,
    )
