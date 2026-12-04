"""Persistence for render batches (Phase 8). Plain dicts in, plain dicts out.

A batch's status is not stored: it is worked out from its items (see render_engine/batch.py).
"""
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Sequence

ITEM_FIELDS = ("status", "job_id", "error", "started_at", "finished_at")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _item(row: sqlite3.Row) -> dict:
    return dict(row)


def _batch(conn, row: sqlite3.Row) -> dict:
    data = dict(row)
    data["cancel_requested"] = bool(data["cancel_requested"])
    data["items"] = [_item(r) for r in conn.execute(
        "SELECT * FROM render_batch_items WHERE batch_id = ? ORDER BY position", (data["id"],))]
    return data


def create_batch(conn, *, name: str, quality: str, executor: str, items: Sequence[dict]) -> dict:
    """`items`: dicts with project_id, project_title, status ('queued' or 'skipped') and error."""
    batch_id = uuid.uuid4().hex[:12]
    now = _now()
    conn.execute("INSERT INTO render_batches (id, name, quality, executor, created_at) VALUES (?, ?, ?, ?, ?)",
                 (batch_id, name, quality, executor, now))
    for position, item in enumerate(items, start=1):
        skipped = item["status"] == "skipped"
        conn.execute(
            "INSERT INTO render_batch_items (batch_id, position, project_id, project_title, status, error, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (batch_id, position, item["project_id"], item["project_title"], item["status"], item.get("error"),
             now if skipped else None))
    conn.commit()
    return get_batch(conn, batch_id)


def get_batch(conn, batch_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM render_batches WHERE id = ?", (batch_id,)).fetchone()
    return _batch(conn, row) if row else None


def list_batches(conn, limit: int = 20) -> List[dict]:
    rows = conn.execute("SELECT * FROM render_batches ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
    return [_batch(conn, r) for r in rows]


def set_item(conn, batch_id: str, position: int, **fields) -> None:
    unknown = set(fields) - set(ITEM_FIELDS)
    if unknown:
        raise ValueError(f"Unknown batch item field: {', '.join(sorted(unknown))}")
    if not fields:
        return
    assignments = ", ".join(f"{name} = ?" for name in fields)
    conn.execute(f"UPDATE render_batch_items SET {assignments} WHERE batch_id = ? AND position = ?",
                 (*fields.values(), batch_id, position))
    conn.commit()


def start_item(conn, batch_id: str, position: int, started_at: str) -> bool:
    """Move an item from 'queued' to 'running'. False when it is no longer queued.

    Stop can cancel a queued item between the driver reading it and starting it; a plain
    update would then turn the cancelled item back into a running one.
    """
    cursor = conn.execute(
        "UPDATE render_batch_items SET status = 'running', started_at = ? "
        "WHERE batch_id = ? AND position = ? AND status = 'queued'", (started_at, batch_id, position))
    conn.commit()
    return cursor.rowcount > 0


def request_cancel(conn, batch_id: str) -> None:
    conn.execute("UPDATE render_batches SET cancel_requested = 1 WHERE id = ?", (batch_id,))
    conn.commit()


def cancel_requested(conn, batch_id: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM render_batches WHERE id = ?", (batch_id,)).fetchone()
    return bool(row and row["cancel_requested"])


def cancel_queued_items(conn, batch_id: str, reason: str) -> int:
    cursor = conn.execute(
        "UPDATE render_batch_items SET status = 'cancelled', error = ?, finished_at = ? "
        "WHERE batch_id = ? AND status = 'queued'", (reason, _now(), batch_id))
    conn.commit()
    return cursor.rowcount


def interrupt_unstarted(conn) -> int:
    """After a restart no batch is being driven. Items that never started are cancelled, and an item
    that was about to get its job is failed. An item with a job follows that job (see batch.sync)."""
    now = _now()
    first = conn.execute(
        "UPDATE render_batch_items SET status = 'cancelled', error = ?, finished_at = ? WHERE status = 'queued'",
        ("The API restarted before this item started.", now)).rowcount
    second = conn.execute(
        "UPDATE render_batch_items SET status = 'failed', error = ?, finished_at = ? "
        "WHERE status = 'running' AND job_id IS NULL",
        ("The API restarted before this item started rendering.", now)).rowcount
    conn.commit()
    return first + second


def waiting_items(conn) -> List[dict]:
    """Items that a restart would cancel or fail: not started yet, or about to get their job (see `interrupt_unstarted`)."""
    rows = conn.execute(
        "SELECT * FROM render_batch_items WHERE status = 'queued' OR (status = 'running' AND job_id IS NULL) "
        "ORDER BY batch_id, position").fetchall()
    return [_item(r) for r in rows]
