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


# ------------------------------------------------------------------ studio motion
def create_motion_film(
    conn,
    *,
    title: str,
    brief: str,
    context: str = "",
    language: str = "en",
    format: str = "16:9",
    duration_s: float = 18.0,
    fps: int = 30,
    palette_id: str = "",
    source_project_id: str = "",
    mode: str = "cinetic",
    brand: Any = "",
    brand_kit_id: str = "",
) -> dict:
    motion_id = _id("mf")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO motion_films
           (id, title, brief, context, language, format, duration_s, fps, palette_id,
            source_project_id, mode, brand, brand_kit_id, status, stage, progress,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', '', 0, ?, ?)""",
        (
            motion_id,
            title,
            brief,
            context,
            language,
            format,
            duration_s,
            fps,
            palette_id,
            source_project_id,
            mode if mode in ("templates", "cinetic") else "cinetic",
            brand if isinstance(brand, str) else _json(brand or {}),
            brand_kit_id,
            stamp,
            stamp,
        ),
    )
    return get_motion_film(conn, motion_id)  # type: ignore[return-value]


def get_motion_film(conn, motion_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM motion_films WHERE id = ?", (motion_id,)).fetchone()
    return dict(row) if row else None


def list_motion_films(conn, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM motion_films ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return rows_to_dicts(rows)


MOTION_FIELDS = {
    "title", "brief", "context", "language", "format", "duration_s", "fps",
    "palette_id", "source_project_id", "mode", "script", "status", "stage",
    "progress", "error", "audio_path", "output_path", "poster_path", "logo_path",
    "duration", "rendered_at", "brand", "brand_kit_id",
}


def update_motion_film(conn, motion_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in MOTION_FIELDS}
    if "script" in clean and not isinstance(clean["script"], str):
        clean["script"] = _json(clean["script"])
    if "brand" in clean and not isinstance(clean["brand"], str):
        clean["brand"] = _json(clean["brand"])
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE motion_films SET {assignments} WHERE id = ?",
        (*clean.values(), motion_id),
    )


def delete_motion_film(conn, motion_id: str) -> None:
    conn.execute("DELETE FROM motion_films WHERE id = ?", (motion_id,))


# ------------------------------------------------------------------ studio lyrics
def create_lyric_video(
    conn,
    *,
    title: str,
    language: str = "",
    format: str = "9:16",
    fps: int = 30,
    style: str = "viral",
    start_s: float = 0.0,
    end_s: float = 0.0,
    duration_s: float = 0.0,
    source_path: str = "",
    audio_path: str = "",
    sequences: Any = "",
) -> dict:
    lyric_id = _id("lv")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO lyric_videos
           (id, title, language, format, fps, style, start_s, end_s, duration_s,
            sequences, source_path, audio_path, status, stage, progress,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', '', 0, ?, ?)""",
        (
            lyric_id,
            title,
            language,
            format,
            fps,
            style,
            start_s,
            end_s,
            duration_s,
            _json(sequences or []),
            source_path,
            audio_path,
            stamp,
            stamp,
        ),
    )
    return get_lyric_video(conn, lyric_id)  # type: ignore[return-value]


def get_lyric_video(conn, lyric_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM lyric_videos WHERE id = ?", (lyric_id,)).fetchone()
    return dict(row) if row else None


def list_lyric_videos(conn, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM lyric_videos ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return rows_to_dicts(rows)


LYRIC_FIELDS = {
    "title", "language", "detected_language", "format", "fps", "style", "start_s",
    "end_s", "duration_s", "sequences", "source_path", "audio_path", "script",
    "status", "stage", "progress", "error", "output_path", "poster_path",
    "duration", "rendered_at",
}


def update_lyric_video(conn, lyric_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in LYRIC_FIELDS}
    if "script" in clean and not isinstance(clean["script"], str):
        clean["script"] = _json(clean["script"])
    if "sequences" in clean and not isinstance(clean["sequences"], str):
        clean["sequences"] = _json(clean["sequences"] or [])
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE lyric_videos SET {assignments} WHERE id = ?",
        (*clean.values(), lyric_id),
    )


def delete_lyric_video(conn, lyric_id: str) -> None:
    conn.execute("DELETE FROM lyric_videos WHERE id = ?", (lyric_id,))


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


def list_subtitle_edits(conn, clip_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT start_time, end_time, text
           FROM subtitle_edits WHERE clip_id = ? ORDER BY start_time""",
        (clip_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def replace_subtitle_edits(conn, clip_id: str, edits: list[dict]) -> None:
    """Remplace toutes les corrections d'un clip (transaction unique)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM subtitle_edits WHERE clip_id = ?", (clip_id,))
        stamp = now_iso()
        conn.executemany(
            """INSERT INTO subtitle_edits
               (id, clip_id, start_time, end_time, text, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    _id("e"),
                    clip_id,
                    float(edit["start_time"]),
                    float(edit["end_time"]),
                    str(edit.get("text") or ""),
                    stamp,
                    stamp,
                )
                for edit in edits
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def delete_subtitle_edits(conn, clip_id: str) -> None:
    conn.execute("DELETE FROM subtitle_edits WHERE clip_id = ?", (clip_id,))


# ------------------------------------------------------------------ publications
def _publication_dict(row) -> dict:
    publication = dict(row)
    publication["tags"] = json.loads(publication.get("tags") or "[]")
    return publication


def create_publication(
    conn,
    *,
    clip_id: str,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    privacy: str = "public",
    mode: str = "schedule",
    delivery: str = "direct",
    publish_at: str = "",
    status: str = "queued",
    platform: str = "youtube",
) -> dict:
    publication_id = _id("pub")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO publications
           (id, clip_id, platform, title, description, tags, privacy, mode,
            delivery, publish_at, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            publication_id,
            clip_id,
            platform,
            title,
            description,
            _json(tags or []),
            privacy,
            mode,
            delivery,
            publish_at,
            status,
            stamp,
            stamp,
        ),
    )
    return get_publication(conn, publication_id)  # type: ignore[return-value]


def get_publication(conn, publication_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM publications WHERE id = ?", (publication_id,)
    ).fetchone()
    return _publication_dict(row) if row else None


def list_publications(
    conn,
    *,
    clip_id: str = "",
    project_id: str = "",
    limit: int = 200,
) -> list[dict]:
    clauses: list[str] = []
    values: list[Any] = []
    if clip_id:
        clauses.append("p.clip_id = ?")
        values.append(clip_id)
    if project_id:
        clauses.append("c.project_id = ?")
        values.append(project_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""SELECT p.*, c.title AS clip_title, c.project_id AS project_id,
                   pr.title AS project_title
            FROM publications p
            JOIN clips c ON c.id = p.clip_id
            JOIN projects pr ON pr.id = c.project_id
            {where}
            ORDER BY p.created_at DESC
            LIMIT ?""",
        (*values, max(1, min(500, limit))),
    ).fetchall()
    return [_publication_dict(row) for row in rows]


def has_active_publication(conn, clip_id: str, platform: str = "youtube") -> bool:
    row = conn.execute(
        """SELECT 1 FROM publications
           WHERE clip_id = ? AND platform = ?
             AND status IN ('queued', 'uploading', 'processing', 'scheduled')
           LIMIT 1""",
        (clip_id, platform),
    ).fetchone()
    return row is not None


PUBLICATION_FIELDS = {
    "title", "description", "tags", "privacy", "mode", "delivery", "publish_at",
    "status", "video_id", "video_url", "channel", "error", "uploaded_at",
}


def update_publication(conn, publication_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in PUBLICATION_FIELDS}
    if "tags" in clean and not isinstance(clean["tags"], str):
        clean["tags"] = _json(clean["tags"])
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE publications SET {assignments} WHERE id = ?",
        (*clean.values(), publication_id),
    )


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


# ------------------------------------------------------------------ médias motion
def create_motion_asset(
    conn,
    *,
    motion_id: str,
    name: str,
    kind: str,
    filename: str,
    path: str,
    mime: str = "",
    width: int = 0,
    height: int = 0,
    duration: float = 0.0,
    size: int = 0,
    source: str = "",
    source_url: str = "",
    license: str = "",
    license_url: str = "",
    author: str = "",
    attribution: str = "",
) -> dict:
    asset_id = _id("ma")
    conn.execute(
        """INSERT INTO motion_assets
           (id, motion_id, name, kind, filename, path, mime, width, height,
            duration, size, source, source_url, license, license_url, author,
            attribution, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            asset_id,
            motion_id,
            name,
            kind,
            filename,
            path,
            mime,
            int(width),
            int(height),
            float(duration),
            int(size),
            source,
            source_url,
            license,
            license_url,
            author,
            attribution,
            now_iso(),
        ),
    )
    return get_motion_asset(conn, asset_id)  # type: ignore[return-value]


def get_motion_asset(conn, asset_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM motion_assets WHERE id = ?", (asset_id,)).fetchone()
    return dict(row) if row else None


def list_motion_assets(conn, motion_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM motion_assets WHERE motion_id = ? ORDER BY created_at, id",
        (motion_id,),
    ).fetchall()
    return rows_to_dicts(rows)


def find_motion_asset_by_name(conn, motion_id: str, name: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM motion_assets WHERE motion_id = ? AND name = ?",
        (motion_id, name),
    ).fetchone()
    return dict(row) if row else None


def delete_motion_asset(conn, asset_id: str) -> None:
    conn.execute("DELETE FROM motion_assets WHERE id = ?", (asset_id,))


# ------------------------------------------------------------- kits de marque
def create_brand_kit(
    conn,
    *,
    name: str,
    brand: Any = None,
    palette: Any = None,
    font: str = "inter",
    logo_path: str = "",
) -> dict:
    kit_id = _id("bk")
    stamp = now_iso()
    conn.execute(
        """INSERT INTO motion_brand_kits
           (id, name, brand, palette, font, logo_path, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            kit_id,
            name,
            brand if isinstance(brand, str) else _json(brand or {}),
            palette if isinstance(palette, str) else _json(palette or {}),
            font if font in ("inter", "geist") else "inter",
            logo_path,
            stamp,
            stamp,
        ),
    )
    return get_brand_kit(conn, kit_id)  # type: ignore[return-value]


def get_brand_kit(conn, kit_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM motion_brand_kits WHERE id = ?", (kit_id,)
    ).fetchone()
    return dict(row) if row else None


def list_brand_kits(conn, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM motion_brand_kits ORDER BY updated_at DESC, created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return rows_to_dicts(rows)


KIT_FIELDS = {"name", "brand", "palette", "font", "logo_path"}


def update_brand_kit(conn, kit_id: str, **fields: Any) -> None:
    clean = {key: value for key, value in fields.items() if key in KIT_FIELDS}
    for json_key in ("brand", "palette"):
        if json_key in clean and not isinstance(clean[json_key], str):
            clean[json_key] = _json(clean[json_key] or {})
    if "font" in clean and clean["font"] not in ("inter", "geist"):
        clean["font"] = "inter"
    if not clean:
        return
    clean["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    conn.execute(
        f"UPDATE motion_brand_kits SET {assignments} WHERE id = ?",
        (*clean.values(), kit_id),
    )


def delete_brand_kit(conn, kit_id: str) -> None:
    conn.execute("DELETE FROM motion_brand_kits WHERE id = ?", (kit_id,))
