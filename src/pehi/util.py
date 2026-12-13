"""Petits utilitaires partagés : temps, empreintes, disque."""

from __future__ import annotations

import hashlib
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path


def utcnow() -> datetime:
    return datetime.now(UTC)


def now_iso() -> str:
    return utcnow().isoformat(timespec="seconds")


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def to_utc_iso(value: datetime) -> str:
    """Normalise une date pour la base et l'API YouTube (UTC, sans microseconde).

    Une date naïve est considérée comme UTC : l'interface envoie toujours de
    l'ISO avec fuseau (`toISOString`).
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).replace(microsecond=0).isoformat()


def fmt_timecode(seconds: float) -> str:
    """`00:12:35` (ou `00:12:35.200` si `millis`)."""
    seconds = max(0.0, float(seconds))
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def fmt_timecode_ms(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis == 1000:
        return fmt_timecode_ms(int(seconds) + 1)
    return f"{fmt_timecode(seconds)}.{millis:03d}"


def friendly_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.0f} s"
    minutes, secs = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes} min {secs:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def parse_clock(text: object) -> float | None:
    """Accepte `754.2`, `12:35`, `00:12:35.200` — renvoie des secondes."""
    if isinstance(text, int | float):
        return float(text)
    if not isinstance(text, str):
        return None
    raw = text.strip().replace(",", ".")
    if not raw:
        return None
    if ":" not in raw:
        try:
            return float(raw)
        except ValueError:
            return None
    parts = raw.split(":")
    try:
        values = [float(part) for part in parts]
    except ValueError:
        return None
    total = 0.0
    for value in values:
        total = total * 60 + value
    return total


def media_fingerprint(path: Path) -> str:
    """Empreinte rapide et stable d'un média (taille + début + fin).

    Hasher 4 Go à chaque transcription serait absurde ; ces trois éléments
    suffisent à distinguer deux fichiers sans relire tout le contenu.
    """
    stat = path.stat()
    digest = hashlib.sha1(f"{stat.st_size}:{int(stat.st_mtime)}".encode())
    with path.open("rb") as handle:
        digest.update(handle.read(2 * 1024 * 1024))
        if stat.st_size > 4 * 1024 * 1024:
            handle.seek(-2 * 1024 * 1024, 2)
            digest.update(handle.read(2 * 1024 * 1024))
    return digest.hexdigest()[:20]


def free_disk_gb(path: Path) -> float:
    target = path if path.exists() else path.parent
    return shutil.disk_usage(target).free / 1024**3


def slugify(text: str, *, max_len: int = 60) -> str:
    ascii_text = (
        text.replace("œ", "oe").replace("æ", "ae").replace("’", "'").replace("'", " ")
    )
    ascii_text = re.sub(r"[^\w\s-]", "", ascii_text, flags=re.UNICODE)
    ascii_text = re.sub(r"[\s_]+", "-", ascii_text.strip()).strip("-").lower()
    return ascii_text[:max_len] or "clip"


def normalize_text(text: str) -> str:
    """Normalisation pour comparer citations et transcription.

    Casse, espaces et ponctuation sont neutralisés ; les accents restent
    (les retirer changerait la longueur et casserait l'indexation des
    caractères vers les segments).
    """
    text = text.casefold().replace("’", "'").replace("«", " ").replace("»", " ")
    text = re.sub(r"[^\w\s'-]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()
