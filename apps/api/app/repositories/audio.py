"""Persistence for generated voice segments. Plain dicts in, plain dicts out."""
import json
import sqlite3
from datetime import datetime, timezone
from typing import Dict, Iterable, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _to_row(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["overrides"] = json.loads(data.pop("overrides_json") or "{}")
    raw_chunks = data.pop("chunks_json")
    data["chunks"] = json.loads(raw_chunks) if raw_chunks else []
    raw_qa = data.pop("qa_json", None)
    data["qa"] = json.loads(raw_qa) if raw_qa else None
    return data


def get_rows(conn, project_id: str) -> Dict[str, dict]:
    rows = conn.execute("SELECT * FROM audio_segments WHERE project_id = ?", (project_id,)).fetchall()
    return {row["id"]: _to_row(row) for row in rows}


def get_row(conn, project_id: str, segment_id: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM audio_segments WHERE project_id = ? AND id = ?", (project_id, segment_id)
    ).fetchone()
    return _to_row(row) if row else None


def set_overrides(conn, project_id: str, segment_id: str, scene_id: str, position: int,
                  overrides: dict) -> None:
    conn.execute(
        "INSERT INTO audio_segments (project_id, id, scene_id, position, overrides_json, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(project_id, id) DO UPDATE SET scene_id = excluded.scene_id, "
        "position = excluded.position, overrides_json = excluded.overrides_json, "
        "error = CASE WHEN status = 'failed' THEN NULL ELSE error END, "
        "status = CASE WHEN status = 'failed' THEN 'pending' ELSE status END, "
        "updated_at = excluded.updated_at",
        (project_id, segment_id, scene_id, position, json.dumps(overrides), _now()),
    )
    conn.commit()


def save_audio(conn, project_id: str, segment_id: str, scene_id: str, position: int, *,
               audio_hash: str, audio_path: str, duration_seconds: float, chunks: list,
               qa: Optional[dict] = None) -> None:
    conn.execute(
        "INSERT INTO audio_segments (project_id, id, scene_id, position, status, audio_hash, "
        "audio_path, duration_seconds, chunks_json, qa_json, error, updated_at) "
        "VALUES (?, ?, ?, ?, 'ready', ?, ?, ?, ?, ?, NULL, ?) "
        "ON CONFLICT(project_id, id) DO UPDATE SET scene_id = excluded.scene_id, "
        "position = excluded.position, status = 'ready', audio_hash = excluded.audio_hash, "
        "audio_path = excluded.audio_path, duration_seconds = excluded.duration_seconds, "
        "chunks_json = excluded.chunks_json, qa_json = excluded.qa_json, error = NULL, start_seconds = NULL, "
        "end_seconds = NULL, updated_at = excluded.updated_at",
        (project_id, segment_id, scene_id, position, audio_hash, audio_path,
         duration_seconds, json.dumps(chunks, ensure_ascii=False),
         json.dumps(qa, ensure_ascii=False) if qa is not None else None, _now()),
    )
    conn.commit()


def save_failure(conn, project_id: str, segment_id: str, scene_id: str, position: int,
                 error: str) -> None:
    conn.execute(
        "INSERT INTO audio_segments (project_id, id, scene_id, position, status, error, updated_at) "
        "VALUES (?, ?, ?, ?, 'failed', ?, ?) "
        "ON CONFLICT(project_id, id) DO UPDATE SET status = 'failed', error = excluded.error, "
        "updated_at = excluded.updated_at",
        (project_id, segment_id, scene_id, position, error, _now()),
    )
    conn.commit()


def save_spans(conn, project_id: str, spans: Dict[str, tuple]) -> None:
    """Store each segment's (start, end) inside its scene mix."""
    for segment_id, (start, end) in spans.items():
        conn.execute(
            "UPDATE audio_segments SET start_seconds = ?, end_seconds = ? WHERE project_id = ? AND id = ?",
            (start, end, project_id, segment_id),
        )
    conn.commit()


def delete_rows(conn, project_id: str, segment_ids: Iterable[str]) -> None:
    for segment_id in segment_ids:
        conn.execute("DELETE FROM audio_segments WHERE project_id = ? AND id = ?", (project_id, segment_id))
    conn.commit()
