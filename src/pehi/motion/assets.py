"""Helpers médias du Studio Motion : détection, validation, stockage, crédits."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

import skia as sk

from .. import repo
from ..config import Settings
from ..pipeline.ingest import ffprobe

ASSET_SUFFIXES: dict[str, tuple[str, str]] = {
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
    ".svg": ("image", "image/svg+xml"),
    ".mp4": ("video", "video/mp4"),
    ".m4v": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".webm": ("video", "video/webm"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
    ".wav": ("audio", "audio/wav"),
    ".aac": ("audio", "audio/aac"),
    ".ogg": ("audio", "audio/ogg"),
    ".flac": ("audio", "audio/flac"),
    ".opus": ("audio", "audio/opus"),
}

MIME_TO_SUFFIX = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "audio/flac": ".flac",
    "audio/opus": ".opus",
}


class AssetError(ValueError):
    """Média invalide (format, contenu, taille)."""


def detect_asset(filename: str) -> tuple[str, str] | None:
    return ASSET_SUFFIXES.get(Path(filename or "").suffix.lower())


def suffix_for_mime(mime: str, fallback: str = ".png") -> str:
    return MIME_TO_SUFFIX.get((mime or "").split(";")[0].strip().lower(), fallback)


def validate_image_bytes(data: bytes, *, suffix: str = "") -> tuple[int, int]:
    """Valide des octets image (PNG/JPEG/WebP ou SVG) et renvoie (largeur, hauteur)."""
    if not data:
        raise AssetError("empty image")
    if suffix.lower() == ".svg" or data.lstrip()[:4].lower() in (b"<svg", b"<?xm"):
        try:
            sk_data = sk.Data.MakeWithCopy(data)
            stream = sk.MemoryStream(sk_data)
            dom = sk.SVGDOM.MakeFromStream(stream)
        except Exception as exc:
            raise AssetError("invalid svg") from exc
        if dom is None:
            raise AssetError("invalid svg")
        size = dom.containerSize()
        width, height = int(round(size.width())), int(round(size.height()))
        if width <= 0 or height <= 0:
            # Beaucoup de SVG (Iconify, Flaticon) utilisent width="1em" ou
            # omettent width/height : on se rabat sur le viewBox.
            text = data.decode("utf-8", errors="replace")
            match = re.search(
                r"viewBox\s*=\s*[\"']\s*[-+0-9.eE]+\s+[-+0-9.eE]+\s+([0-9.]+)\s+([0-9.]+)\s*[\"']",
                text,
                re.IGNORECASE,
            )
            if match:
                width, height = int(round(float(match.group(1)))), int(
                    round(float(match.group(2)))
                )
        if width <= 0 or height <= 0:
            raise AssetError("invalid svg size")
        return width, height
    try:
        image = sk.Image.MakeFromEncoded(sk.Data.MakeWithCopy(data))
    except Exception as exc:
        raise AssetError("invalid image") from exc
    if image is None or image.width() <= 0 or image.height() <= 0:
        raise AssetError("invalid image")
    return int(image.width()), int(image.height())


def probe_media(path: Path, kind: str) -> tuple[int, int, float]:
    """Valide une vidéo/audio avec ffprobe et renvoie (largeur, hauteur, durée)."""
    try:
        probed = ffprobe(path)
    except Exception as exc:
        raise AssetError("unreadable media") from exc
    streams = probed.get("streams") or []
    stream = next(
        (item for item in streams if item.get("codec_type") == kind), None
    )
    if stream is None:
        raise AssetError("missing stream")
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    duration = float(
        (probed.get("format") or {}).get("duration")
        or stream.get("duration")
        or 0
    )
    return width, height, round(duration, 3)


def validate_temp_file(path: Path, kind: str, *, suffix: str = "") -> tuple[int, int, float]:
    if kind == "image":
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise AssetError("unreadable image") from exc
        width, height = validate_image_bytes(data, suffix=suffix or path.suffix)
        return width, height, 0.0
    return probe_media(path, kind)


def unique_asset_name(conn, motion_id: str, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    stem = re.sub(
        r"[^a-zA-Z0-9._-]+", "-", Path(filename).stem.strip()
    ).strip("-_.").lower()
    clean = (stem or "asset")[:44]
    name = f"{clean}{suffix}"
    counter = 2
    while repo.find_motion_asset_by_name(conn, motion_id, name):
        name = f"{clean}-{counter}{suffix}"
        counter += 1
    return name


def store_asset_bytes(
    conn,
    settings: Settings,
    film: dict,
    *,
    data: bytes,
    filename: str,
    meta: dict[str, Any] | None = None,
) -> dict:
    """Valide et stocke des octets dans la bibliothèque du film."""
    suffix = Path(filename).suffix.lower()
    detected = detect_asset(filename)
    if detected is None:
        raise AssetError(f"unsupported asset: {filename}")
    kind, mime = detected
    if not data:
        raise AssetError("empty media")
    limit = max(1, int(settings.motion_asset_max_mb)) * 1024 * 1024
    if len(data) > limit:
        raise AssetError("asset too large")
    motion_id = str(film["id"])
    folder = settings.motion_dir / motion_id / "assets"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / f"{uuid.uuid4().hex[:12]}{suffix}"
    try:
        destination.write_bytes(data)
        info = meta or {}
        if kind == "image":
            width, height = validate_image_bytes(data, suffix=suffix)
            duration = 0.0
        else:
            width, height, duration = probe_media(destination, kind)
        name = unique_asset_name(conn, motion_id, filename)
        asset = repo.create_motion_asset(
            conn,
            motion_id=motion_id,
            name=name,
            kind=kind,
            filename=filename[:160],
            path=str(destination),
            mime=str(info.get("mime") or mime),
            width=width,
            height=height,
            duration=duration,
            size=len(data),
            source=str(info.get("source") or "upload"),
            source_url=str(info.get("source_url") or ""),
            license=str(info.get("license") or ""),
            license_url=str(info.get("license_url") or ""),
            author=str(info.get("author") or ""),
            attribution=str(info.get("attribution") or ""),
        )
        if film.get("status") == "ready":
            repo.update_motion_film(
                conn,
                motion_id,
                status="planned",
                stage="",
                progress=0.0,
                error="",
            )
        return asset
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def store_asset_file(
    conn,
    settings: Settings,
    film: dict,
    *,
    path: Path,
    filename: str,
    meta: dict[str, Any] | None = None,
) -> dict:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise AssetError("unreadable file") from exc
    return store_asset_bytes(
        conn, settings, film, data=data, filename=filename, meta=meta
    )
