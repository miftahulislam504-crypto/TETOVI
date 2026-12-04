"""Persistence for render settings and render jobs. Plain dicts in, plain dicts out."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import List, Optional

LOG_LIMIT = 20000  # characters kept per job; the oldest lines go first

ACTIVE = ("queued", "running")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_settings(conn, project_id: str) -> Optional[dict]:
    row = conn.execute("SELECT settings_json FROM render_settings WHERE project_id = ?", (project_id,)).fetchone()
    return json.loads(row["settings_json"]) if row else None


def save_settings(conn, project_id: str, settings: dict) -> None:
    conn.execute(
        "INSERT INTO render_settings (project_id, settings_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(project_id) DO UPDATE SET settings_json = excluded.settings_json, updated_at = excluded.updated_at",
        (project_id, json.dumps(settings), _now()))
    conn.commit()


def _to_job(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["settings"] = json.loads(data.pop("settings_json") or "{}")
    raw = data.pop("result_json")
    data["result"] = json.loads(raw) if raw else None
    data["cancel_requested"] = bool(data["cancel_requested"])
    return data


def create_job(conn, project_id: str, quality: str, render_hash: str, settings: dict, executor: str = "local") -> dict:
    job_id = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO render_jobs (id, project_id, quality, render_hash, settings_json, executor, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (job_id, project_id, quality, render_hash, json.dumps(settings), executor, _now()))
    conn.commit()
    return get_job(conn, job_id)


def get_job(conn, job_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    return _to_job(row) if row else None


def list_jobs(conn, project_id: str, limit: int = 20) -> List[dict]:
    rows = conn.execute("SELECT * FROM render_jobs WHERE project_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                        (project_id, limit)).fetchall()
    return [_to_job(r) for r in rows]


def active_job(conn, project_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM render_jobs WHERE project_id = ? AND status IN ('queued', 'running') "
                       "ORDER BY created_at LIMIT 1", (project_id,)).fetchone()
    return _to_job(row) if row else None


def latest_success(conn, project_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM render_jobs WHERE project_id = ? AND status = 'succeeded' "
                       "ORDER BY finished_at DESC, rowid DESC LIMIT 1", (project_id,)).fetchone()
    return _to_job(row) if row else None


def mark_running(conn, job_id: str) -> bool:
    """Queued to running. False when the job is no longer queued (Stop got there first)."""
    cursor = conn.execute("UPDATE render_jobs SET status = 'running', stage = 'check', started_at = ? "
                          "WHERE id = ? AND status = 'queued'", (_now(), job_id))
    conn.commit()
    return cursor.rowcount > 0


def cancel_queued(conn, job_id: str, error: str) -> bool:
    """Cancel a job that has not started. The check is in the update itself: a worker may have
    started the job a moment ago, and that job must stay running so its worker can stop it."""
    cursor = conn.execute(
        "UPDATE render_jobs SET status = 'cancelled', stage = 'cancelled', error = ?, finished_at = ? "
        "WHERE id = ? AND status = 'queued'", (error, _now(), job_id))
    conn.commit()
    return cursor.rowcount > 0


def update_progress(conn, job_id: str, stage: str, progress: float) -> None:
    conn.execute("UPDATE render_jobs SET stage = ?, progress = ? WHERE id = ? AND status = 'running'",
                 (stage, progress, job_id))
    conn.commit()


def raise_progress(conn, job_id: str, stage: str, progress: float) -> None:
    """Like update_progress, but the bar never moves backwards (a late or repeated message cannot undo it)."""
    conn.execute("UPDATE render_jobs SET stage = ?, progress = MAX(progress, ?) WHERE id = ? AND status = 'running'",
                 (stage, progress, job_id))
    conn.commit()


def set_remote(conn, job_id: str, external_id: str, remote: dict) -> None:
    """Remember where a GitHub job runs. `remote` is kept in the job's result until it finishes."""
    conn.execute("UPDATE render_jobs SET external_id = ?, result_json = ? WHERE id = ?",
                 (external_id, json.dumps({"github": remote}), job_id))
    conn.commit()


def append_log(conn, job_id: str, line: str) -> None:
    row = conn.execute("SELECT log FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return
    text = (row["log"] + line.rstrip("\n") + "\n")[-LOG_LIMIT:]
    conn.execute("UPDATE render_jobs SET log = ? WHERE id = ?", (text, job_id))
    conn.commit()


def set_output_dir(conn, job_id: str, output_dir: str) -> None:
    conn.execute("UPDATE render_jobs SET output_dir = ? WHERE id = ?", (output_dir, job_id))
    conn.commit()


def finish(conn, job_id: str, status: str, *, error: Optional[str] = None, result: Optional[dict] = None) -> None:
    conn.execute(
        "UPDATE render_jobs SET status = ?, stage = ?, progress = CASE WHEN ? = 'succeeded' THEN 1 ELSE progress END, "
        "error = ?, result_json = ?, finished_at = ? WHERE id = ?",
        (status, status, status, error, json.dumps(result) if result is not None else None, _now(), job_id))
    conn.commit()


def request_cancel(conn, job_id: str) -> bool:
    cursor = conn.execute("UPDATE render_jobs SET cancel_requested = 1 WHERE id = ? AND status IN ('queued', 'running')",
                          (job_id,))
    conn.commit()
    return cursor.rowcount > 0


def cancel_requested(conn, job_id: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    return bool(row and row["cancel_requested"])


def interrupt_active(conn, keep_remote: bool = False) -> int:
    """A restart kills a running render. Mark such jobs failed instead of leaving them 'running' forever.

    With `keep_remote`, a GitHub job that was already started there is left alone: its render goes on
    without this machine, so the API can pick it up again (see `remote_jobs`).
    """
    keep = " AND NOT (executor = 'github' AND status = 'running' AND external_id IS NOT NULL)" if keep_remote else ""
    cursor = conn.execute(
        "UPDATE render_jobs SET status = 'failed', stage = 'failed', error = ?, finished_at = ? "
        "WHERE status IN ('queued', 'running')" + keep, ("The API restarted while this render was in progress.", _now()))
    conn.commit()
    return cursor.rowcount


def lost_on_restart(conn) -> List[dict]:
    """Renders that a restart would end: what `interrupt_active(keep_remote=True)` marks failed.

    A render that is already running on GitHub is not one of them: it goes on without this machine.
    """
    rows = conn.execute("SELECT * FROM render_jobs WHERE status IN ('queued', 'running') "
                        "AND NOT (executor = 'github' AND status = 'running' AND external_id IS NOT NULL) "
                        "ORDER BY created_at").fetchall()
    return [_to_job(r) for r in rows]


def remote_jobs(conn) -> List[dict]:
    """GitHub jobs that were started on GitHub and have not finished."""
    rows = conn.execute("SELECT * FROM render_jobs WHERE executor = 'github' AND status = 'running' "
                        "AND external_id IS NOT NULL ORDER BY created_at").fetchall()
    return [_to_job(r) for r in rows]


def delete_jobs_for_project(conn, project_id: str) -> None:
    conn.execute("DELETE FROM render_jobs WHERE project_id = ?", (project_id,))
    conn.commit()
