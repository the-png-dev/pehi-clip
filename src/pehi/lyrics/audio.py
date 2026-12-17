"""Préparation audio du Studio Lyrics : piste de travail, sondes et waveform."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from ..errors import MediaError
from ..i18n import tr
from ..motion.cinetic import rhythm as rhythm_mod
from ..pipeline.ingest import ffprobe

MIN_DURATION_S = 0.8


def _audio_duration(info: dict) -> float:
    streams = info.get("streams") or []
    audio = next(
        (stream for stream in streams if stream.get("codec_type") == "audio"), None
    )
    if audio is None:
        raise MediaError(tr("lyric.audio_invalid"))
    candidates = [
        audio.get("duration"),
        (info.get("format") or {}).get("duration"),
    ]
    for raw in candidates:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return 0.0


def source_duration(path: Path) -> float:
    """Durée de la source et vérification qu'une piste audio est lisible."""
    if not path.is_file():
        raise MediaError(tr("lyric.audio_invalid"))
    try:
        info = ffprobe(path)
    except Exception as exc:
        raise MediaError(tr("lyric.audio_invalid")) from exc
    return _audio_duration(info)


def resolve_window(
    total: float, *, start_s: float = 0.0, end_s: float = 0.0, max_duration: float = 240.0
) -> tuple[float, float]:
    """Fenêtre [start, end] bornée à la durée de la source et au maximum autorisé."""
    total = max(0.0, float(total))
    start = max(0.0, float(start_s or 0.0))
    if start >= total:
        start = 0.0
    limit = min(total, start + max(0.5, float(max_duration)))
    end = float(end_s or 0.0)
    if end <= start:
        end = limit
    end = min(end, total, start + max(0.5, float(max_duration)))
    if end - start < MIN_DURATION_S:
        if total >= MIN_DURATION_S:
            start = max(0.0, min(start, total - MIN_DURATION_S))
            end = min(total, start + max(MIN_DURATION_S, end - start))
        else:
            raise MediaError(tr("api.lyric_too_short", min=f"{MIN_DURATION_S:g}"))
    return round(start, 3), round(end, 3)


def prepare_audio(
    source: Path,
    destination: Path,
    *,
    start_s: float = 0.0,
    duration: float | None = None,
) -> float:
    """Extrait et normalise la piste de travail (AAC 48 kHz stéréo) et renvoie sa durée."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start_s > 0:
        command += ["-ss", f"{start_s:.3f}"]
    command += ["-i", str(source)]
    if duration is not None and duration > 0:
        command += ["-t", f"{duration:.3f}"]
    command += [
        "-vn",
        "-map",
        "0:a:0",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=900)
    except FileNotFoundError as exc:
        raise MediaError(tr("ingest.binary_missing", what="ffmpeg", cmd="ffmpeg")) from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(tr("lyric.audio_failed", detail="timeout")) from exc
    if result.returncode != 0 or not destination.is_file() or destination.stat().st_size < 512:
        detail = (result.stderr or "").strip().splitlines()[-1:] or ["ffmpeg"]
        destination.unlink(missing_ok=True)
        raise MediaError(tr("lyric.audio_failed", detail=detail[0][:200]))
    return source_duration(destination)


def waveform_peaks(path: Path, *, points: int = 320) -> list[float]:
    """Enveloppe RMS normalisée (0..1) pour la waveform du studio."""
    points = max(40, min(1200, int(points)))
    try:
        samples = rhythm_mod.decode(str(path), rate=16000)
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    except Exception:
        return [0.0] * points
    total = len(samples)
    if total == 0:
        return [0.0] * points
    width = total / points
    peaks = np.zeros(points, dtype=np.float32)
    for index in range(points):
        start = int(index * width)
        end = max(start + 1, int((index + 1) * width))
        chunk = samples[start:end]
        if len(chunk):
            peaks[index] = float(np.sqrt(np.mean(chunk * chunk)))
    ceiling = float(np.percentile(peaks, 96))
    if ceiling <= 1e-9:
        return [0.0] * points
    shaped = np.clip(peaks / ceiling, 0.0, 1.0) ** 0.7
    return [round(float(value), 3) for value in shaped]
