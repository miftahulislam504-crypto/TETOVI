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


ACTIVE_JOB_STATUSES = ("queued", "running")


def create_job(conn, project_id: str, kind: str, status: str = "running") -> dict:
    job_id = _new_id()
    conn.execute(
        "INSERT INTO generation_jobs (id, project_id, kind, status, attempts, created_at) "
        "VALUES (?, ?, ?, ?, 0, ?)",
        (job_id, project_id, kind, status, _now()),
    )
    conn.commit()
    return get_job(conn, job_id)


def finish_job(conn, job_id: str, *, status: str, attempts: int, error: Optional[str] = None,
               warnings: Optional[list] = None, message: Optional[str] = None) -> dict:
    conn.execute(
        "UPDATE generation_jobs SET status = ?, attempts = ?, error = ?, finished_at = ?, "
        "stage = ?, progress = CASE WHEN ? = 'succeeded' THEN 1 ELSE progress END, "
        "message = COALESCE(?, message), warnings_json = COALESCE(?, warnings_json) WHERE id = ?",
        (status, attempts, error, _now(), status, status, message,
         json.dumps(warnings, ensure_ascii=False) if warnings is not None else None, job_id),
    )
    conn.commit()
    return get_job(conn, job_id)


def get_job(conn, job_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    job = dict(row)
    raw = job.pop("warnings_json", None)
    job["warnings"] = json.loads(raw) if raw else []
    job["cancel_requested"] = bool(job["cancel_requested"])
    return job


def claim_job(conn, job_id: str) -> bool:
    """Queued to running. False when the job is no longer queued (it was cancelled while it waited)."""
    cursor = conn.execute(
        "UPDATE generation_jobs SET status = 'running', stage = 'reading' WHERE id = ? AND status = 'queued'",
        (job_id,))
    conn.commit()
    return cursor.rowcount > 0


def update_job(conn, job_id: str, *, stage: Optional[str] = None, progress: Optional[float] = None,
               message: Optional[str] = None, attempts: Optional[int] = None) -> None:
    """Report how far a running job has got. Does nothing once the job has finished."""
    conn.execute(
        "UPDATE generation_jobs SET stage = COALESCE(?, stage), progress = COALESCE(?, progress), "
        "message = COALESCE(?, message), attempts = COALESCE(?, attempts) "
        "WHERE id = ? AND status IN ('queued', 'running')",
        (stage, None if progress is None else max(0.0, min(1.0, progress)), message, attempts, job_id),
    )
    conn.commit()


def active_jobs(conn, project_id: str, kind: Optional[str] = None) -> list:
    query = "SELECT id FROM generation_jobs WHERE project_id = ? AND status IN ('queued', 'running')"
    params: list = [project_id]
    if kind:
        query += " AND kind = ?"
        params.append(kind)
    rows = conn.execute(query + " ORDER BY created_at DESC, rowid DESC", params).fetchall()
    return [get_job(conn, row["id"]) for row in rows]


def unfinished_jobs(conn) -> list:
    """Every story analysis (or other generation job) that a restart would mark failed."""
    rows = conn.execute("SELECT id FROM generation_jobs WHERE status IN ('queued', 'running') "
                        "ORDER BY created_at, rowid").fetchall()
    return [get_job(conn, row["id"]) for row in rows]


def request_job_cancel(conn, job_id: str) -> bool:
    cursor = conn.execute(
        "UPDATE generation_jobs SET cancel_requested = 1 WHERE id = ? AND status IN ('queued', 'running')",
        (job_id,))
    conn.commit()
    return cursor.rowcount > 0


def job_cancel_requested(conn, job_id: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
    return bool(row and row["cancel_requested"])


def cancel_queued_job(conn, job_id: str, message: str) -> bool:
    """Cancel a job that has not started. The check is in the update itself, so a worker that
    claimed the job a moment ago keeps it and stops it at its next check."""
    cursor = conn.execute(
        "UPDATE generation_jobs SET status = 'cancelled', stage = 'cancelled', message = ?, finished_at = ? "
        "WHERE id = ? AND status = 'queued'", (message, _now(), job_id))
    conn.commit()
    return cursor.rowcount > 0


def interrupt_jobs(conn) -> int:
    """After a restart no job is running any more: what was unfinished is marked failed."""
    cursor = conn.execute(
        "UPDATE generation_jobs SET status = 'failed', stage = 'failed', finished_at = ?, "
        "error = 'The API restarted while this was running. Start it again.' "
        "WHERE status IN ('queued', 'running')", (_now(),))
    conn.commit()
    return cursor.rowcount
