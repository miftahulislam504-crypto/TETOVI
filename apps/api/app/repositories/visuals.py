"""Persistence for scene visual choices, written frames and uploaded images."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _scene_row(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["overrides"] = json.loads(data.pop("overrides_json") or "{}")
    return data


def get_rows(conn, project_id: str) -> Dict[str, dict]:
    rows = conn.execute("SELECT * FROM scene_visuals WHERE project_id = ?", (project_id,)).fetchall()
    return {row["scene_id"]: _scene_row(row) for row in rows}


def set_overrides(conn, project_id: str, scene_id: str, overrides: dict) -> None:
    """Replace a scene's choices. An empty dict returns the scene to automatic."""
    conn.execute(
        "INSERT INTO scene_visuals (project_id, scene_id, overrides_json, updated_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(project_id, scene_id) DO UPDATE SET overrides_json = excluded.overrides_json, "
        "status = CASE WHEN status = 'failed' THEN 'pending' ELSE status END, "
        "error = CASE WHEN status = 'failed' THEN NULL ELSE error END, updated_at = excluded.updated_at",
        (project_id, scene_id, json.dumps(overrides, ensure_ascii=False), _now()),
    )
    conn.commit()


def delete_scene(conn, project_id: str, scene_id: str) -> None:
    """Forget a deleted scene's choices and its stored frame row."""
    conn.execute("DELETE FROM scene_visuals WHERE project_id = ? AND scene_id = ?", (project_id, scene_id))
    conn.commit()


def save_frame(conn, project_id: str, scene_id: str, *, visual_hash: str, svg_path: str,
               png_path: Optional[str]) -> None:
    conn.execute(
        "INSERT INTO scene_visuals (project_id, scene_id, status, visual_hash, svg_path, png_path, error, updated_at) "
        "VALUES (?, ?, 'ready', ?, ?, ?, NULL, ?) "
        "ON CONFLICT(project_id, scene_id) DO UPDATE SET status = 'ready', visual_hash = excluded.visual_hash, "
        "svg_path = excluded.svg_path, png_path = excluded.png_path, error = NULL, updated_at = excluded.updated_at",
        (project_id, scene_id, visual_hash, svg_path, png_path, _now()),
    )
    conn.commit()


def save_failure(conn, project_id: str, scene_id: str, error: str) -> None:
    conn.execute(
        "INSERT INTO scene_visuals (project_id, scene_id, status, error, updated_at) VALUES (?, ?, 'failed', ?, ?) "
        "ON CONFLICT(project_id, scene_id) DO UPDATE SET status = 'failed', error = excluded.error, "
        "updated_at = excluded.updated_at",
        (project_id, scene_id, error, _now()),
    )
    conn.commit()


def list_assets(conn, project_id: str) -> List[dict]:
    rows = conn.execute("SELECT * FROM visual_assets WHERE project_id = ? ORDER BY created_at, id",
                        (project_id,)).fetchall()
    return [dict(r) for r in rows]


def get_asset(conn, project_id: str, asset_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM visual_assets WHERE project_id = ? AND id = ?",
                       (project_id, asset_id)).fetchone()
    return dict(row) if row else None


def add_asset(conn, project_id: str, *, kind: str, filename: str, mime: str, size: int, sha256: str,
              path: str) -> dict:
    asset_id = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO visual_assets (id, project_id, kind, filename, mime, bytes, sha256, path, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (asset_id, project_id, kind, filename, mime, size, sha256, path, _now()),
    )
    conn.commit()
    return get_asset(conn, project_id, asset_id)


def delete_asset(conn, project_id: str, asset_id: str) -> bool:
    cursor = conn.execute("DELETE FROM visual_assets WHERE project_id = ? AND id = ?", (project_id, asset_id))
    conn.commit()
    return cursor.rowcount > 0
