"""Reconnaissance vocale avec faster-whisper, horodatage mot par mot.

Le cache évite de retranscrire deux fois le même fichier avec le même modèle.
La progression est calculée sur la position audio du dernier segment produit.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

from ..config import Settings
from ..errors import TranscribeError
from ..i18n import tr
from ..models import Segment, Word
from ..util import media_fingerprint
from .subtitles import FUNCTION_WORDS

log = logging.getLogger("pehi.transcribe")

Progress = Callable[[float, str], None]

# Whisper répète parfois un mot-outil en début de segment (« Il il avait
# raison »). On corrige uniquement les répétitions immédiates de mots-outils :
# « très très » reste intact.
_STUTTER_RE = re.compile(
    r"\b(" + "|".join(sorted(FUNCTION_WORDS, key=len, reverse=True)) + r")\s+\1\b",
    re.IGNORECASE,
)


def clean_stutters(text: str) -> str:
    return _STUTTER_RE.sub(r"\1", text)


def _cache_path(settings: Settings, audio: Path, language: str | None) -> Path:
    model = re.sub(r"[^A-Za-z0-9._-]+", "-", settings.whisper_model).strip("-") or "model"
    key = f"{media_fingerprint(audio)}-{model}-{language or 'auto'}"
    return settings.transcripts_cache_dir / f"{key}.json"


def load_cached(settings: Settings, audio: Path, language: str | None) -> tuple[list[Segment], str] | None:
    path = _cache_path(settings, audio, language)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text("utf-8"))
        segments = [Segment.model_validate(item) for item in data["segments"]]
    except (OSError, ValueError, KeyError) as exc:
        log.warning("cache de transcription illisible, on ignore : %s", exc)
        return None
    return segments, str(data.get("language") or "")


def _save_cache(
    settings: Settings, audio: Path, language: str | None, segments: list[Segment], detected: str
) -> None:
    path = _cache_path(settings, audio, language)
    payload = {
        "language": detected,
        "model": settings.whisper_model,
        "segments": [segment.model_dump() for segment in segments],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _build_model(settings: Settings):
    from faster_whisper import WhisperModel  # import lourd, uniquement dans le worker

    return WhisperModel(
        settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        download_root=str(settings.models_dir),
    )


def transcribe(
    settings: Settings,
    audio: Path,
    *,
    duration: float,
    language: str | None = None,
    on_progress: Progress | None = None,
) -> tuple[list[Segment], str]:
    language = language if language is not None else settings.language_or_none()
    cached = load_cached(settings, audio, language)
    if cached is not None:
        if on_progress:
            on_progress(1.0, tr("progress.transcript_cache"))
        return cached

    if on_progress:
        on_progress(0.0, tr("progress.model_loading", model=settings.whisper_model))
    try:
        model = _build_model(settings)
    except Exception as exc:  # téléchargement, mémoire, binaire…
        raise TranscribeError(tr("transcribe.model_unavailable", error=exc)) from exc

    if on_progress:
        on_progress(0.0, tr("progress.transcribing"))
    try:
        stream, info = model.transcribe(
            str(audio),
            language=language,
            vad_filter=True,
            word_timestamps=True,
            beam_size=5,
            condition_on_previous_text=False,
        )
        segments: list[Segment] = []
        for index, chunk in enumerate(stream):
            text = clean_stutters((chunk.text or "").strip())
            if not text:
                continue
            words = [
                Word(
                    w=(word.word or "").strip(),
                    start=float(word.start or 0.0),
                    end=float(word.end or 0.0),
                )
                for word in (chunk.words or [])
                if (word.word or "").strip()
            ]
            segments.append(
                Segment(
                    idx=index,
                    start=float(chunk.start or 0.0),
                    end=float(chunk.end or 0.0),
                    text=text,
                    words=words,
                )
            )
            if on_progress and duration > 0:
                ratio = min(0.99, float(chunk.end or 0.0) / duration)
                on_progress(ratio, tr("progress.transcribing_percent", percent=f"{ratio * 100:.0f}"))
    except Exception as exc:
        raise TranscribeError(tr("transcribe.failed", error=exc)) from exc

    detected = str(getattr(info, "language", "") or language or "")
    if not segments:
        raise TranscribeError(tr("transcribe.no_speech"))

    _save_cache(settings, audio, language, segments, detected)
    if on_progress:
        on_progress(1.0, tr("progress.transcript_done", n=len(segments)))
    return segments, detected


def probe_model(settings: Settings) -> dict:
    """État du modèle, sans le charger : utile pour `pehi doctor`."""
    # Les snapshots Hugging Face réutilisent les blobs par lien (dur ou symbolique) :
    # on déduplique par inode pour ne pas compter deux fois le même poids.
    files: dict[tuple[int, int], tuple[Path, int]] = {}
    for path in settings.models_dir.rglob("*"):
        if path.is_file():
            stat = path.stat()
            files[(stat.st_dev, stat.st_ino)] = (path, stat.st_size)
    weights = [
        path for path, size in files.values() if path.name == "model.bin" and size > 40 * 1024**2
    ]
    size_mb = sum(size for _, size in files.values()) / 1024**2
    return {
        "model": settings.whisper_model,
        "device": settings.whisper_device,
        "compute_type": settings.whisper_compute_type,
        "downloaded": bool(weights),
        "size_mb": round(size_mb, 1),
    }
