"""Accès aux données : une fonction par besoin, aucune logique métier."""

from __future__ import annotations

import json
import uuid
from typing import Any

from .db import rows_to_dicts
from .models import ResolvedMoment, Segment
from .util import now_iso


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


# --------------------------------------------------------------------- projets
def create_project(
    conn,
    *,
    title: str,
    source_kind: str,
    source_url: str = "",
    source_path: str = "",
    language: str = "fr",
) -> dict:
    project_id = _id("p")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO projects
           (id, title, source_kind, source_url, source_path, language,
            status, stage, progress, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, 'queued', 'En attente', 0, ?, ?)""",
        (project_id, title, source_kind, source_url, source_path, language, stamp, stamp),
    )
    return get_project(conn, project_id)  # type: ignore[return-value]


def get_project(conn, project_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return dict(row) if row else None


def list_projects(conn, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        """SELECT p.*,
                  (SELECT COUNT(*) FROM moments m WHERE m.project_id = p.id) AS moments_count,
                  (SELECT COUNT(*) FROM clips c WHERE c.project_id = p.id) AS clips_count,
                  (SELECT COUNT(*) FROM clips c
                    WHERE c.project_id = p.id AND c.status = 'ready') AS clips_ready
           FROM projects p
           ORDER BY p.created_at DESC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    return rows_to_dicts(rows)


PROJECT_FIELDS = {
    "title", "source_kind", "source_url", "source_path", "audio_path", "poster_path",
    "duration", "width", "height", "fps", "language", "transcript_lang", "status",
    "stage", "progress", "error",
}


def update_project(conn, project_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in PROJECT_FIELDS}
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE projects SET {assignments} WHERE id = ?",
        (*clean.values(), project_id),
    )


def set_progress(
    conn,
    project_id: str,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress: float | None = None,
    error: str | None = None,
) -> None:
    fields: dict[str, Any] = {}
    if status is not None:
        fields["status"] = status
    if stage is not None:
        fields["stage"] = stage
    if progress is not None:
        fields["progress"] = max(0.0, min(1.0, float(progress)))
    if error is not None:
        fields["error"] = error
    update_project(conn, project_id, **fields)


def delete_project(conn, project_id: str) -> None:
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))


# ---------------------------------------------------------------- transcription
def insert_segments(conn, project_id: str, segments: list[Segment]) -> None:
    conn.execute("DELETE FROM transcript_segments WHERE project_id = ?", (project_id,))
    conn.execute("BEGIN")
    try:
        conn.executemany(
            """INSERT INTO transcript_segments
               (id, project_id, idx, start_time, end_time, text, words, speaker_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    _id("s"),
                    project_id,
                    segment.idx,
                    segment.start,
                    segment.end,
                    segment.text,
                    _json([word.model_dump() for word in segment.words]),
                    segment.speaker_id,
                )
                for segment in segments
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def get_segments(conn, project_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM transcript_segments WHERE project_id = ? ORDER BY idx",
        (project_id,),
    ).fetchall()
    segments = rows_to_dicts(rows)
    for segment in segments:
        segment["words"] = json.loads(segment.get("words") or "[]")
    return segments


# -------------------------------------------------------------------- moments
def replace_moments(conn, project_id: str, moments: list[ResolvedMoment]) -> None:
    conn.execute("DELETE FROM moments WHERE project_id = ?", (project_id,))
    stamp = now_iso()
    conn.execute("BEGIN")
    try:
        for position, moment in enumerate(moments):
            conn.execute(
                """INSERT INTO moments
                   (id, project_id, position, title, description, category,
                    start_time, end_time, score, criteria, justification, quote,
                    context_before, context_after, standalone, selected, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (
                    _id("m"),
                    project_id,
                    position,
                    moment.title,
                    moment.description,
                    moment.category,
                    moment.start_time,
                    moment.end_time,
                    moment.score,
                    _json(moment.criteria.model_dump()),
                    moment.justification,
                    moment.quote,
                    moment.context_before,
                    moment.context_after,
                    int(moment.standalone),
                    stamp,
                ),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def list_moments(conn, project_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM moments WHERE project_id = ? ORDER BY position", (project_id,)
    ).fetchall()
    moments = rows_to_dicts(rows)
    for moment in moments:
        moment["criteria"] = json.loads(moment.get("criteria") or "{}")
        moment["standalone"] = bool(moment["standalone"])
        moment["selected"] = bool(moment["selected"])
    return moments


def get_moment(conn, moment_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM moments WHERE id = ?", (moment_id,)).fetchone()
    if row is None:
        return None
    moment = dict(row)
    moment["criteria"] = json.loads(moment.get("criteria") or "{}")
    moment["standalone"] = bool(moment["standalone"])
    moment["selected"] = bool(moment["selected"])
    return moment


MOMENT_FIELDS = {"title", "selected", "start_time", "end_time", "category"}


def update_moment(conn, moment_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in MOMENT_FIELDS}
    if not clean:
        return
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE moments SET {assignments} WHERE id = ?",
        (*clean.values(), moment_id),
    )


# ----------------------------------------------------------------------- clips
def create_clip(
    conn,
    *,
    project_id: str,
    moment_id: str,
    title: str,
    start_time: float,
    end_time: float,
    aspect: str = "9:16",
    reframe: str = "auto",
    style: dict | None = None,
) -> dict:
    clip_id = _id("c")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO clips
           (id, project_id, moment_id, title, start_time, end_time, aspect,
            reframe, style, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)""",
        (
            clip_id,
            project_id,
            moment_id,
            title,
            start_time,
            end_time,
            aspect,
            reframe,
            _json(style or {}),
            stamp,
            stamp,
        ),
    )
    return get_clip(conn, clip_id)  # type: ignore[return-value]


def get_clip(conn, clip_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if row is None:
        return None
    clip = dict(row)
    clip["style"] = json.loads(clip.get("style") or "{}")
    return clip


def list_clips(conn, project_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM clips WHERE project_id = ? ORDER BY created_at", (project_id,)
    ).fetchall()
    clips = rows_to_dicts(rows)
    for clip in clips:
        clip["style"] = json.loads(clip.get("style") or "{}")
    return clips


def list_all_clips(conn, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM clips ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    clips = rows_to_dicts(rows)
    for clip in clips:
        clip["style"] = json.loads(clip.get("style") or "{}")
    return clips


CLIP_FIELDS = {
    "title", "start_time", "end_time", "aspect", "reframe", "style", "status",
    "output_path", "poster_path", "duration", "error", "rendered_at",
}


def update_clip(conn, clip_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in CLIP_FIELDS}
    if "style" in clean and not isinstance(clean["style"], str):
        clean["style"] = _json(clean["style"])
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE clips SET {assignments} WHERE id = ?",
        (*clean.values(), clip_id),
    )


def delete_clip(conn, clip_id: str) -> None:
    conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))


def insert_subtitles(conn, clip_id: str, lines: list[dict]) -> None:
    conn.execute("DELETE FROM subtitles WHERE clip_id = ?", (clip_id,))
    conn.execute("BEGIN")
    try:
        conn.executemany(
            """INSERT INTO subtitles (id, clip_id, start_time, end_time, text)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (_id("u"), clip_id, line["start"], line["end"], line["text"])
                for line in lines
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def get_subtitles(conn, clip_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT start_time, end_time, text FROM subtitles WHERE clip_id = ? ORDER BY start_time",
        (clip_id,),
    ).fetchall()
    return rows_to_dicts(rows)


# ------------------------------------------------------------------ statistiques
def stats(conn) -> dict:
    row = conn.execute(
        """SELECT
             (SELECT COUNT(*) FROM projects) AS projects,
             (SELECT COALESCE(SUM(duration), 0) FROM projects) AS total_duration,
             (SELECT COUNT(*) FROM moments) AS moments,
             (SELECT COUNT(*) FROM clips) AS clips,
             (SELECT COUNT(*) FROM clips WHERE status = 'ready') AS clips_ready,
             (SELECT COUNT(*) FROM projects WHERE status = 'processing') AS processing
        """
    ).fetchone()
    return dict(row)
