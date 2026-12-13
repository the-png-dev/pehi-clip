"""Import des vidéos et préparation des fichiers de travail.

Tout passe par ffmpeg/ffprobe. Une URL est téléchargée avec yt-dlp ; on ne
garde que le fichier final, jamais de playlist.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import Settings
from ..errors import MediaError
from ..i18n import tr
from ..util import free_disk_gb, friendly_duration

MIN_FREE_GB = 0.6
Progress = Callable[[float, str], None]


def _run(cmd: list[str], *, what: str, timeout: float = 3600) -> str:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:  # pragma: no cover - dépend de la machine
        raise MediaError(tr("ingest.binary_missing", what=what, cmd=cmd[0])) from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(tr("ingest.timeout", what=what)) from exc
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-4:]
        raise MediaError(
            tr(
                "ingest.failed",
                what=what,
                detail=" / ".join(tail) or tr("ingest.ffmpeg_failed"),
            )
        )
    return result.stdout


def ffprobe(path: Path) -> dict[str, Any]:
    try:
        raw = _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            what="Analyse du fichier",
            timeout=120,
        )
    except MediaError:
        raise
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MediaError(tr("ingest.ffprobe_unreadable")) from exc
    return data


def probe_media(path: Path) -> dict[str, Any]:
    data = ffprobe(path)
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise MediaError(tr("ingest.no_video"))
    if audio is None:
        raise MediaError(tr("ingest.no_audio"))
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    fps_raw = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        num, den = (int(part) for part in str(fps_raw).split("/"))
        fps = num / den if den else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration": duration,
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": round(fps, 3),
        "has_audio": True,
        "codec": str(video.get("codec_name") or ""),
    }


def download_url(url: str, dest_dir: Path, on_progress: Progress | None = None) -> Path:
    """Télécharge la meilleure piste ≤ 1080p. Best-effort, pas de playlist."""
    import yt_dlp  # import paresseux : l'API n'en a pas besoin

    dest_dir.mkdir(parents=True, exist_ok=True)
    template = str(dest_dir / "source.%(ext)s")

    def hook(status: dict[str, Any]) -> None:
        if on_progress is None or status.get("status") != "downloading":
            return
        total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        downloaded = status.get("downloaded_bytes") or 0
        if total:
            on_progress(min(0.99, downloaded / total), tr("progress.downloading"))

    options = {
        "outtmpl": template,
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "restrictfilenames": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
    except Exception as exc:  # yt-dlp lève des familles d'exceptions très variées
        raise MediaError(tr("ingest.download_failed", error=exc)) from exc

    candidates = sorted(
        dest_dir.glob("source.*"),
        key=lambda path: path.stat().st_size,
        reverse=True,
    )
    if not candidates:
        raise MediaError(tr("ingest.download_no_file"))
    return candidates[0]


def extract_audio(video: Path, audio: Path) -> Path:
    audio.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(audio),
        ],
        what="Extraction audio",
    )
    return audio


def grab_poster(video: Path, poster: Path, at: float = 1.0) -> Path:
    poster.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, at):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            "scale=720:-2",
            "-q:v",
            "4",
            str(poster),
        ],
        what="Extraction de l'image",
        timeout=120,
    )
    return poster


def ingest(settings: Settings, project: dict, *, on_progress: Progress | None = None) -> dict:
    """Prépare le projet : fichier local, métadonnées, audio et poster."""
    if free_disk_gb(settings.data_dir) < MIN_FREE_GB:
        raise MediaError(tr("ingest.disk_low"))

    project_dir = settings.media_dir / project["id"]
    project_dir.mkdir(parents=True, exist_ok=True)
    video: Path

    if project["source_kind"] == "url":
        url = (project.get("source_url") or "").strip()
        if not url:
            raise MediaError(tr("ingest.empty_url"))
        video = download_url(url, project_dir, on_progress)
    else:
        raw = Path(project.get("source_path") or "").expanduser()
        if not raw.is_file():
            raise MediaError(tr("ingest.file_missing"))
        target = project_dir / f"source{raw.suffix.lower() or '.mp4'}"
        if raw.resolve() != target.resolve():
            # On ne déplace jamais le fichier de l'utilisateur : un lien suffit
            # et ne consomme pas d'espace disque.
            target.unlink(missing_ok=True)
            try:
                target.symlink_to(raw.resolve())
            except OSError:
                shutil.copy2(raw, target)
        video = target

    if on_progress:
        on_progress(0.0, tr("progress.inspecting"))
    meta = probe_media(video)
    if meta["duration"] <= 0:
        raise MediaError(tr("ingest.zero_duration"))

    audio = extract_audio(video, project_dir / "audio.wav")
    poster = grab_poster(video, project_dir / "poster.jpg", at=min(2.0, meta["duration"] / 2))

    if on_progress:
        on_progress(1.0, tr("progress.video_ready", duration=friendly_duration(meta["duration"])))
    return {
        "video_path": str(video),
        "audio_path": str(audio),
        "poster_path": str(poster),
        **meta,
    }
