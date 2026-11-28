"""Project and generation-job persistence. Plain dicts in, plain dicts out."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional

SUMMARY_COLUMNS = "id, title, language, aspect_ratio, status, created_at, updated_at"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex


def _to_project(row: sqlite3.Row) -> dict:
    data = dict(row)
    raw = data.pop("storyboard_json")
    data["storyboard"] = json.loads(raw) if raw else None
    return data


def create_project(conn, *, title, story_text, language, aspect_ratio,
                   target_duration_seconds=None, voice_id=None) -> dict:
    project_id, now = _new_id(), _now()
    conn.execute(
        "INSERT INTO projects (id, title, story_text, language, aspect_ratio, "
        "target_duration_seconds, voice_id, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
        (project_id, title, story_text, language, aspect_ratio,
         target_duration_seconds, voice_id, now, now),
    )
    conn.commit()
    return get_project(conn, project_id)


def list_projects(conn) -> list:
    rows = conn.execute(
        f"SELECT {SUMMARY_COLUMNS} FROM projects ORDER BY updated_at DESC, created_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_project(conn, project_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _to_project(row) if row else None


def update_project(conn, project_id: str, *, title, story_text, language, aspect_ratio,
                   target_duration_seconds=None, voice_id=None) -> Optional[dict]:
    """Replace a project's settings.

    The storyboard is derived from the story text and language, so changing either
    one discards the storyboard and returns the project to 'draft'.
    """
    existing = get_project(conn, project_id)
    if existing is None:
        return None
    story_changed = story_text != existing["story_text"] or language != existing["language"]
    if story_changed or existing["storyboard"] is None:
        storyboard_json, status = None, "draft"
    else:
        storyboard_json = json.dumps(existing["storyboard"], ensure_ascii=False)
        status = existing["status"]
    conn.execute(
        "UPDATE projects SET title = ?, story_text = ?, language = ?, aspect_ratio = ?, "
        "target_duration_seconds = ?, voice_id = ?, storyboard_json = ?, status = ?, "
        "updated_at = ? WHERE id = ?",
        (title, story_text, language, aspect_ratio, target_duration_seconds, voice_id,
         storyboard_json, status, _now(), project_id),
    )
    conn.commit()
    return get_project(conn, project_id)


def delete_project(conn, project_id: str) -> bool:
    cursor = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    conn.commit()
    return cursor.rowcount > 0


def save_storyboard(conn, project_id: str, storyboard: dict) -> None:
    conn.execute(
        "UPDATE projects SET storyboard_json = ?, status = 'analyzed', updated_at = ? WHERE id = ?",
        (json.dumps(storyboard, ensure_ascii=False), _now(), project_id),
    )
    conn.commit()


def set_status(conn, project_id: str, status: str) -> None:
    conn.execute(
        "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
        (status, _now(), project_id),
    )
    conn.commit()


def create_job(conn, project_id: str, kind: str) -> dict:
    job_id = _new_id()
    conn.execute(
        "INSERT INTO generation_jobs (id, project_id, kind, status, attempts, created_at) "
        "VALUES (?, ?, ?, 'running', 0, ?)",
        (job_id, project_id, kind, _now()),
    )
    conn.commit()
    return get_job(conn, job_id)


def finish_job(conn, job_id: str, *, status: str, attempts: int, error: Optional[str] = None) -> dict:
    conn.execute(
        "UPDATE generation_jobs SET status = ?, attempts = ?, error = ?, finished_at = ? WHERE id = ?",
        (status, attempts, error, _now(), job_id),
    )
    conn.commit()
    return get_job(conn, job_id)


def get_job(conn, job_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None
