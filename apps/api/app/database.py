"""SQLite access (standard library only). Media files never live in the database."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    story_text TEXT NOT NULL,
    language TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    target_duration_seconds INTEGER,
    voice_id TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    storyboard_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS generation_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    -- Phase 9: a job runs in the background and the page reads how far it got.
    stage TEXT NOT NULL DEFAULT '',
    progress REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_generation_jobs_project
    ON generation_jobs (project_id, created_at);

-- Generated voice segments. The text, emotion and pauses are not stored: they are derived
-- from the storyboard each time, so they cannot go stale. A row keeps only the user's
-- overrides and a reference to the audio file, with the hash it was generated from.
CREATE TABLE IF NOT EXISTS audio_segments (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    scene_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    overrides_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    audio_hash TEXT,
    audio_path TEXT,
    duration_seconds REAL,
    chunks_json TEXT,
    start_seconds REAL,
    end_seconds REAL,
    error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, id)
);

-- Phase 4. A scene's frame is derived from the storyboard each time; a row keeps only the
-- user's visual choices (overrides) and the hash of the frame last written to disk.
CREATE TABLE IF NOT EXISTS scene_visuals (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scene_id TEXT NOT NULL,
    overrides_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    visual_hash TEXT,
    svg_path TEXT,
    png_path TEXT,
    error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, scene_id)
);

-- Images the user uploaded to replace a background or a character. The bytes live on disk.
CREATE TABLE IF NOT EXISTS visual_assets (
    id TEXT NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, id)
);

-- Phase 5. The user's choices for the finished video (subtitles, music, ambient sound).
CREATE TABLE IF NOT EXISTS render_settings (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- One row per render. `executor` and `external_id` are for Phase 6, when a job may run on
-- GitHub Actions instead of this machine. Files live on disk under `output_dir`.
CREATE TABLE IF NOT EXISTS render_jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT NOT NULL DEFAULT 'queued',
    progress REAL NOT NULL DEFAULT 0,
    quality TEXT NOT NULL,
    render_hash TEXT NOT NULL,
    settings_json TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    log TEXT NOT NULL DEFAULT '',
    output_dir TEXT,
    result_json TEXT,
    executor TEXT NOT NULL DEFAULT 'local',
    external_id TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_render_jobs_project ON render_jobs(project_id, created_at);

-- Phase 7. Which voice speaks each character's dialogue. The narrator, and any character
-- without a row, uses the project's own voice (`projects.voice_id`).
CREATE TABLE IF NOT EXISTS character_voices (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    character_id TEXT NOT NULL,
    voice_id TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, character_id)
);

-- Phase 8. Per-project voice choices that are not a voice: how emotion is performed ('basic' or 'contextual').
CREATE TABLE IF NOT EXISTS voice_settings (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Phase 12.2. How a voice sounded to the person who listened to its test lines (1 to 5). The fingerprint
-- is the voice as configured then; a different model or speaker makes the rating outdated.
CREATE TABLE IF NOT EXISTS voice_ratings (
    voice_id TEXT PRIMARY KEY,
    score INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL,
    rated_at TEXT NOT NULL
);

-- Phase 8. Credits spent on a metered speech service in one credit period (this machine's own count).
CREATE TABLE IF NOT EXISTS tts_usage (
    period TEXT NOT NULL,
    provider TEXT NOT NULL,
    credits REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (period, provider)
);

-- Phase 8. A batch renders several projects one after another. Its status is not stored: it is
-- worked out from its items. An item gets its render job only when its turn comes.
CREATE TABLE IF NOT EXISTS render_batches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    quality TEXT NOT NULL,
    executor TEXT NOT NULL DEFAULT 'local',
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS render_batch_items (
    batch_id TEXT NOT NULL REFERENCES render_batches(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    project_id TEXT NOT NULL,
    project_title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    job_id TEXT,
    error TEXT,
    started_at TEXT,
    finished_at TEXT,
    PRIMARY KEY (batch_id, position)
);

-- Phase 8. Saved project setups. The built-in templates live in code, not here.
CREATE TABLE IF NOT EXISTS project_templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    template_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def connect(path) -> sqlite3.Connection:
    # check_same_thread=False: FastAPI may run a dependency and its endpoint on
    # different worker threads. A connection is only used by one request at a time.
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# Columns added to a table after its first release. `CREATE TABLE IF NOT EXISTS` leaves an existing
# table alone, so a database made by an older version gets them from here.
ADDED_COLUMNS = {
    "generation_jobs": (
        ("stage", "TEXT NOT NULL DEFAULT ''"),
        ("progress", "REAL NOT NULL DEFAULT 0"),
        ("message", "TEXT NOT NULL DEFAULT ''"),
        ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
        ("warnings_json", "TEXT"),
    ),
    "audio_segments": (
        ("qa_json", "TEXT"),  # Phase 12.4: the audio check of the line, as JSON
    ),
}


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, columns in ADDED_COLUMNS.items():
        present = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, definition in columns:
            if name not in present:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db(path) -> None:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _add_missing_columns(conn)
        conn.commit()
    finally:
        conn.close()
