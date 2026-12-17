"""SQLite : schéma idempotent, WAL, accès concurrent API/worker.

Même approche que les autres outils du dossier : sqlite3 brut, pas d'ORM.
Les lignes sortent en `dict` pour être sérialisées telles quelles par l'API.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id            TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    source_kind   TEXT NOT NULL DEFAULT 'file',
    source_url    TEXT NOT NULL DEFAULT '',
    source_path   TEXT NOT NULL DEFAULT '',
    audio_path    TEXT NOT NULL DEFAULT '',
    poster_path   TEXT NOT NULL DEFAULT '',
    duration      REAL NOT NULL DEFAULT 0,
    width         INTEGER NOT NULL DEFAULT 0,
    height        INTEGER NOT NULL DEFAULT 0,
    fps           REAL NOT NULL DEFAULT 0,
    language      TEXT NOT NULL DEFAULT 'fr',
    transcript_lang TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'queued',
    stage         TEXT NOT NULL DEFAULT '',
    progress      REAL NOT NULL DEFAULT 0,
    error         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

-- Studio Motion : films motion design autonomes (brief → script IA → rendu).
CREATE TABLE IF NOT EXISTS motion_films (
    id                TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    brief             TEXT NOT NULL DEFAULT '',
    context           TEXT NOT NULL DEFAULT '',
    language          TEXT NOT NULL DEFAULT 'en',
    format            TEXT NOT NULL DEFAULT '16:9',
    duration_s        REAL NOT NULL DEFAULT 18,
    fps               INTEGER NOT NULL DEFAULT 30,
    palette_id        TEXT NOT NULL DEFAULT '',
    source_project_id TEXT NOT NULL DEFAULT '',
    mode              TEXT NOT NULL DEFAULT 'cinetic',
    brand             TEXT NOT NULL DEFAULT '{}',
    brand_kit_id      TEXT NOT NULL DEFAULT '',
    script            TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL DEFAULT 'draft',
    stage             TEXT NOT NULL DEFAULT '',
    progress          REAL NOT NULL DEFAULT 0,
    error             TEXT NOT NULL DEFAULT '',
    audio_path        TEXT NOT NULL DEFAULT '',
    output_path       TEXT NOT NULL DEFAULT '',
    poster_path       TEXT NOT NULL DEFAULT '',
    logo_path         TEXT NOT NULL DEFAULT '',
    duration          REAL NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    rendered_at       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_motion_films_created
    ON motion_films(created_at);

-- Médias d'un film motion (images, vidéos, pistes audio/SFX).
CREATE TABLE IF NOT EXISTS motion_assets (
    id         TEXT PRIMARY KEY,
    motion_id  TEXT NOT NULL,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'file',
    filename   TEXT NOT NULL DEFAULT '',
    path       TEXT NOT NULL DEFAULT '',
    mime       TEXT NOT NULL DEFAULT '',
    width      INTEGER NOT NULL DEFAULT 0,
    height     INTEGER NOT NULL DEFAULT 0,
    duration   REAL NOT NULL DEFAULT 0,
    size         INTEGER NOT NULL DEFAULT 0,
    source       TEXT NOT NULL DEFAULT '',
    source_url   TEXT NOT NULL DEFAULT '',
    license      TEXT NOT NULL DEFAULT '',
    license_url  TEXT NOT NULL DEFAULT '',
    author       TEXT NOT NULL DEFAULT '',
    attribution  TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    FOREIGN KEY (motion_id) REFERENCES motion_films(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_motion_assets_name
    ON motion_assets(motion_id, name);
CREATE INDEX IF NOT EXISTS idx_motion_assets_motion
    ON motion_assets(motion_id, created_at);

-- Kits de marque réutilisables (contexte + palette + police + logo).
CREATE TABLE IF NOT EXISTS motion_brand_kits (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    brand      TEXT NOT NULL DEFAULT '{}',
    palette    TEXT NOT NULL DEFAULT '{}',
    font       TEXT NOT NULL DEFAULT 'inter',
    logo_path  TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Studio Lyrics : vidéos lyrics virales (audio → Whisper → rendu cinétique).
CREATE TABLE IF NOT EXISTS lyric_videos (
    id                TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    language          TEXT NOT NULL DEFAULT '',
    detected_language TEXT NOT NULL DEFAULT '',
    format            TEXT NOT NULL DEFAULT '9:16',
    fps               INTEGER NOT NULL DEFAULT 30,
    style             TEXT NOT NULL DEFAULT 'viral',
    start_s           REAL NOT NULL DEFAULT 0,
    end_s             REAL NOT NULL DEFAULT 0,
    duration_s        REAL NOT NULL DEFAULT 0,
    sequences         TEXT NOT NULL DEFAULT '[]',
    source_path       TEXT NOT NULL DEFAULT '',
    audio_path        TEXT NOT NULL DEFAULT '',
    script            TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL DEFAULT 'queued',
    stage             TEXT NOT NULL DEFAULT '',
    progress          REAL NOT NULL DEFAULT 0,
    error             TEXT NOT NULL DEFAULT '',
    output_path       TEXT NOT NULL DEFAULT '',
    poster_path       TEXT NOT NULL DEFAULT '',
    duration          REAL NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    rendered_at       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_lyric_videos_created
    ON lyric_videos(created_at);

CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    project_id  TEXT,
    motion_id   TEXT,
    lyric_id    TEXT,
    clip_id     TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'queued',
    stage       TEXT NOT NULL DEFAULT '',
    progress    REAL NOT NULL DEFAULT 0,
    message     TEXT NOT NULL DEFAULT '',
    payload     TEXT NOT NULL DEFAULT '{}',
    attempts    INTEGER NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    started_at  TEXT NOT NULL DEFAULT '',
    finished_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (motion_id) REFERENCES motion_films(id) ON DELETE CASCADE,
    FOREIGN KEY (lyric_id) REFERENCES lyric_videos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS transcript_segments (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL,
    idx         INTEGER NOT NULL,
    start_time  REAL NOT NULL,
    end_time    REAL NOT NULL,
    text        TEXT NOT NULL,
    words       TEXT NOT NULL DEFAULT '[]',
    speaker_id  TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segments_project ON transcript_segments(project_id, idx);

CREATE TABLE IF NOT EXISTS moments (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL,
    position       INTEGER NOT NULL DEFAULT 0,
    title          TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    category       TEXT NOT NULL DEFAULT 'autre',
    start_time     REAL NOT NULL,
    end_time       REAL NOT NULL,
    score          REAL NOT NULL DEFAULT 0,
    criteria       TEXT NOT NULL DEFAULT '{}',
    justification  TEXT NOT NULL DEFAULT '',
    quote          TEXT NOT NULL DEFAULT '',
    context_before TEXT NOT NULL DEFAULT '',
    context_after  TEXT NOT NULL DEFAULT '',
    standalone     INTEGER NOT NULL DEFAULT 1,
    selected       INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_moments_project ON moments(project_id, position);

CREATE TABLE IF NOT EXISTS clips (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL,
    moment_id   TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL,
    start_time  REAL NOT NULL,
    end_time    REAL NOT NULL,
    aspect      TEXT NOT NULL DEFAULT '9:16',
    reframe     TEXT NOT NULL DEFAULT 'auto',
    style       TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL DEFAULT 'draft',
    output_path TEXT NOT NULL DEFAULT '',
    poster_path TEXT NOT NULL DEFAULT '',
    duration    REAL NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    rendered_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_clips_project ON clips(project_id, created_at);

CREATE TABLE IF NOT EXISTS subtitles (
    id         TEXT PRIMARY KEY,
    clip_id    TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time   REAL NOT NULL,
    text       TEXT NOT NULL,
    FOREIGN KEY (clip_id) REFERENCES clips(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_subtitles_clip ON subtitles(clip_id, start_time);

-- Corrections manuelles des sous-titres. Chaque correction remplace les mots
-- dont le milieu tombe dans [start_time, end_time] (timecodes absolus de la
-- source, pas du clip) : déplacer les bornes du clip ne perd pas la correction.
CREATE TABLE IF NOT EXISTS subtitle_edits (
    id         TEXT PRIMARY KEY,
    clip_id    TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time   REAL NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (clip_id) REFERENCES clips(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_subtitle_edits_clip
    ON subtitle_edits(clip_id, start_time);

-- Publications planifiées (YouTube pour l'instant). `publish_at` est vide
-- pour une publication immédiate ; sinon il est stocké en UTC ISO et comparé
-- lexicographiquement à `now_iso()`.
CREATE TABLE IF NOT EXISTS publications (
    id          TEXT PRIMARY KEY,
    clip_id     TEXT NOT NULL,
    platform    TEXT NOT NULL DEFAULT 'youtube',
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    tags        TEXT NOT NULL DEFAULT '[]',
    privacy     TEXT NOT NULL DEFAULT 'public',
    mode        TEXT NOT NULL DEFAULT 'schedule',
    delivery    TEXT NOT NULL DEFAULT 'direct',
    publish_at  TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'queued',
    video_id    TEXT NOT NULL DEFAULT '',
    video_url   TEXT NOT NULL DEFAULT '',
    channel     TEXT NOT NULL DEFAULT '',
    error       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    uploaded_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (clip_id) REFERENCES clips(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_publications_clip ON publications(clip_id, created_at);
CREATE INDEX IF NOT EXISTS idx_publications_status ON publications(status, publish_at);

-- Réglages modifiables à chaud depuis l'interface (configuration IA…).
CREATE TABLE IF NOT EXISTS app_settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT ''
);
"""

# Colonnes ajoutées après la première version du schéma. `CREATE TABLE IF NOT
# EXISTS` ne touche pas une table existante : ces ALTER sont la migration.
MIGRATIONS: dict[str, dict[str, str]] = {
    "publications": {
        "delivery": "TEXT NOT NULL DEFAULT 'direct'",
    },
    "motion_films": {
        "logo_path": "TEXT NOT NULL DEFAULT ''",
        "mode": "TEXT NOT NULL DEFAULT 'cinetic'",
        "brand": "TEXT NOT NULL DEFAULT '{}'",
        "brand_kit_id": "TEXT NOT NULL DEFAULT ''",
    },
    "motion_assets": {
        "source": "TEXT NOT NULL DEFAULT ''",
        "source_url": "TEXT NOT NULL DEFAULT ''",
        "license": "TEXT NOT NULL DEFAULT ''",
        "license_url": "TEXT NOT NULL DEFAULT ''",
        "author": "TEXT NOT NULL DEFAULT ''",
        "attribution": "TEXT NOT NULL DEFAULT ''",
    },
    "lyric_videos": {
        "sequences": "TEXT NOT NULL DEFAULT '[]'",
    },
    "jobs": {
        "lyric_id": "TEXT REFERENCES lyric_videos(id) ON DELETE CASCADE",
    },
}


JOBS_TABLE = """
CREATE TABLE jobs_new (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    project_id  TEXT,
    motion_id   TEXT,
    lyric_id    TEXT,
    clip_id     TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'queued',
    stage       TEXT NOT NULL DEFAULT '',
    progress    REAL NOT NULL DEFAULT 0,
    message     TEXT NOT NULL DEFAULT '',
    payload     TEXT NOT NULL DEFAULT '{}',
    attempts    INTEGER NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    started_at  TEXT NOT NULL DEFAULT '',
    finished_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (motion_id) REFERENCES motion_films(id) ON DELETE CASCADE,
    FOREIGN KEY (lyric_id) REFERENCES lyric_videos(id) ON DELETE CASCADE
)
"""


def _migrate_jobs(conn: sqlite3.Connection) -> None:
    """Rend `project_id` nullable et ajoute `motion_id`/`lyric_id` aux bases existantes."""
    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(jobs)")}
    if "motion_id" in columns and columns["project_id"]["notnull"] == 0:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_jobs_motion ON jobs(motion_id, created_at)"
        )
        if "lyric_id" in columns:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_lyric ON jobs(lyric_id, created_at)"
            )
        return
    shared = [
        "id", "kind", "project_id", "motion_id", "lyric_id", "clip_id", "status",
        "stage", "progress", "message", "payload", "attempts", "error",
        "created_at", "started_at", "finished_at",
    ]
    present = [name for name in shared if name in columns]
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS jobs_new")
        conn.execute(JOBS_TABLE)
        names = ", ".join(present)
        conn.execute(f"INSERT INTO jobs_new ({names}) SELECT {names} FROM jobs")
        conn.execute("DROP TABLE jobs")
        conn.execute("ALTER TABLE jobs_new RENAME TO jobs")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_jobs_motion ON jobs(motion_id, created_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_jobs_lyric ON jobs(lyric_id, created_at)"
        )
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _migrate(conn: sqlite3.Connection) -> None:
    for table, columns in MIGRATIONS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    _migrate_jobs(conn)


def connect(path: Path | str, *, check_same_thread: bool = True) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=check_same_thread, timeout=30)
    conn.row_factory = sqlite3.Row
    # Autocommit : les transactions sont explicites (BEGIN IMMEDIATE/COMMIT)
    # dans les rares endroits qui en ont besoin (file de travaux, imports en lot).
    conn.isolation_level = None
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    return conn


def init_db(path: Path | str) -> None:
    conn = connect(path)
    conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]
