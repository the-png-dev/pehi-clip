"""File de travaux en SQLite.

Le worker ramasse un travail par `claim()` : `BEGIN IMMEDIATE` garantit qu'un
seul processus peut le réserver, même si l'API et le worker tournent séparément.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from .db import row_to_dict
from .i18n import tr
from .util import now_iso

ACTIVE = ("queued", "running")


def _id() -> str:
    return f"j_{uuid.uuid4().hex[:12]}"


def enqueue(
    conn,
    *,
    kind: str,
    project_id: str | None = None,
    motion_id: str = "",
    lyric_id: str = "",
    clip_id: str = "",
    payload: dict[str, Any] | None = None,
) -> dict:
    job_id = _id()
    conn.execute(
        """INSERT INTO jobs
           (id, kind, project_id, motion_id, lyric_id, clip_id, status, stage, message,
            payload, created_at)
           VALUES (?, ?, ?, ?, ?, ?, 'queued', 'En attente', ?, ?, ?)""",
        (
            job_id,
            kind,
            project_id or None,
            motion_id or None,
            lyric_id or None,
            clip_id,
            "Travail en file d'attente",
            json.dumps(payload or {}, ensure_ascii=False),
            now_iso(),
        ),
    )
    return get_job(conn, job_id)  # type: ignore[return-value]


def get_job(conn, job_id: str) -> dict | None:
    job = row_to_dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def active_job(conn, project_id: str) -> dict | None:
    row = conn.execute(
        """SELECT * FROM jobs
           WHERE project_id = ? AND status IN ('queued', 'running')
           ORDER BY created_at DESC LIMIT 1""",
        (project_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def latest_job(conn, project_id: str) -> dict | None:
    row = conn.execute(
        """SELECT * FROM jobs WHERE project_id = ?
           ORDER BY created_at DESC LIMIT 1""",
        (project_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def active_motion_job(conn, motion_id: str) -> dict | None:
    row = conn.execute(
        """SELECT * FROM jobs
           WHERE motion_id = ? AND status IN ('queued', 'running')
           ORDER BY created_at DESC LIMIT 1""",
        (motion_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def latest_motion_job(conn, motion_id: str) -> dict | None:
    row = conn.execute(
        """SELECT * FROM jobs WHERE motion_id = ?
           ORDER BY created_at DESC LIMIT 1""",
        (motion_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def cancel_for_motion(conn, motion_id: str, *, kind: str | None = None) -> None:
    """Annule les travaux en file d'un film motion (tous types ou un seul)."""
    if kind is None:
        conn.execute(
            """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
               WHERE motion_id = ? AND status = 'queued'""",
            (now_iso(), motion_id),
        )
        return
    conn.execute(
        """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
           WHERE motion_id = ? AND status = 'queued' AND kind = ?""",
        (now_iso(), motion_id, kind),
    )


def active_lyric_job(conn, lyric_id: str) -> dict | None:
    row = conn.execute(
        """SELECT * FROM jobs
           WHERE lyric_id = ? AND status IN ('queued', 'running')
           ORDER BY created_at DESC LIMIT 1""",
        (lyric_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def latest_lyric_job(conn, lyric_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM jobs WHERE lyric_id = ? ORDER BY created_at DESC LIMIT 1",
        (lyric_id,),
    ).fetchone()
    job = row_to_dict(row)
    if job:
        job["payload"] = json.loads(job.get("payload") or "{}")
    return job


def cancel_for_lyric(conn, lyric_id: str, *, kind: str | None = None) -> None:
    """Annule les travaux en file d'une vidéo lyrics (tous types ou un seul)."""
    if kind is None:
        conn.execute(
            """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
               WHERE lyric_id = ? AND status = 'queued'""",
            (now_iso(), lyric_id),
        )
        return
    conn.execute(
        """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
           WHERE lyric_id = ? AND status = 'queued' AND kind = ?""",
        (now_iso(), lyric_id, kind),
    )


def claim_by_id(conn, job_id: str) -> dict | None:
    """Réservation ciblée (CLI/tests) — mêmes garanties que `claim`."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND status = 'queued'", (job_id,)
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        conn.execute(
            """UPDATE jobs SET status = 'running', started_at = ?, attempts = attempts + 1,
                              stage = 'Démarrage', progress = 0
               WHERE id = ?""",
            (now_iso(), job_id),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return get_job(conn, job_id)


def claim(conn) -> dict | None:
    """Réserve le plus ancien travail en attente, atomiquement."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            """SELECT * FROM jobs WHERE status = 'queued'
               ORDER BY created_at LIMIT 1"""
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        job_id = row["id"]
        conn.execute(
            """UPDATE jobs
               SET status = 'running', started_at = ?, attempts = attempts + 1,
                   stage = 'Démarrage', progress = 0
               WHERE id = ?""",
            (now_iso(), job_id),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return get_job(conn, job_id)


def update(
    conn,
    job_id: str,
    *,
    stage: str | None = None,
    progress: float | None = None,
    message: str | None = None,
) -> None:
    fields: dict[str, Any] = {}
    if stage is not None:
        fields["stage"] = stage
    if progress is not None:
        fields["progress"] = max(0.0, min(1.0, float(progress)))
    if message is not None:
        fields["message"] = message
    if not fields:
        return
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), job_id))


def finish(conn, job_id: str, *, status: str = "done", error: str = "") -> None:
    conn.execute(
        """UPDATE jobs SET status = ?, progress = 1, finished_at = ?, error = ?,
                          stage = ? WHERE id = ?""",
        (
            status,
            now_iso(),
            error,
            tr("worker.done") if status == "done" else tr("worker.failed"),
            job_id,
        ),
    )


def fail_stale(conn, older_than_hours: int = 6) -> int:
    """Un worker tué laisse un travail `running` : on le remet en file."""
    rows = conn.execute(
        """SELECT id FROM jobs
           WHERE status = 'running'
             AND julianday('now') - julianday(started_at) > ?""",
        (older_than_hours / 24.0,),
    ).fetchall()
    for row in rows:
        conn.execute(
            """UPDATE jobs SET status = 'queued', stage = 'Reprise',
                               started_at = '', error = '' WHERE id = ?""",
            (row["id"],),
        )
    return len(rows)


def cancel_pending(conn, project_id: str, *, keep: str = "") -> None:
    conn.execute(
        """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
           WHERE project_id = ? AND status = 'queued' AND id != ?""",
        (now_iso(), project_id, keep),
    )


def cancel_for_clip(conn, clip_id: str, *, kind: str | None = None) -> None:
    """Annule les travaux en file d'un clip, éventuellement d'un seul type.

    Le rendu annule ses propres travaux sans toucher à une publication déjà
    programmée : `kind='render'`.
    """
    if kind is None:
        conn.execute(
            """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
               WHERE clip_id = ? AND status = 'queued'""",
            (now_iso(), clip_id),
        )
        return
    conn.execute(
        """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
           WHERE clip_id = ? AND status = 'queued' AND kind = ?""",
        (now_iso(), clip_id, kind),
    )


def cancel_publication_jobs(conn, publication_id: str) -> int:
    """Annule le travail d'envoi en attente d'une publication précise."""
    rows = conn.execute(
        "SELECT id, payload FROM jobs WHERE kind = 'publish' AND status = 'queued'"
    ).fetchall()
    count = 0
    for row in rows:
        try:
            payload = json.loads(row["payload"] or "{}")
        except (TypeError, ValueError):
            continue
        if payload.get("publication_id") != publication_id:
            continue
        conn.execute(
            """UPDATE jobs SET status = 'cancelled', finished_at = ?, stage = 'Annulé'
               WHERE id = ?""",
            (now_iso(), row["id"]),
        )
        count += 1
    return count
