"""Persistence for saved project templates (Phase 8). The built-in templates are in code."""
import json
import uuid
from datetime import datetime, timezone
from typing import List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _out(row) -> dict:
    data = json.loads(row["template_json"])
    return {"id": row["id"], "name": row["name"], "description": row["description"], "builtin": False,
            "created_at": row["created_at"], **data}


def create_template(conn, name: str, description: str, data: dict) -> dict:
    template_id = "t-" + uuid.uuid4().hex[:10]
    now = _now()
    conn.execute("INSERT INTO project_templates (id, name, description, template_json, created_at, updated_at) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (template_id, name, description, json.dumps(data), now, now))
    conn.commit()
    return get_template(conn, template_id)


def get_template(conn, template_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM project_templates WHERE id = ?", (template_id,)).fetchone()
    return _out(row) if row else None


def list_templates(conn) -> List[dict]:
    return [_out(r) for r in conn.execute("SELECT * FROM project_templates ORDER BY created_at DESC, rowid DESC")]


def update_template(conn, template_id: str, name: str, description: str) -> Optional[dict]:
    conn.execute("UPDATE project_templates SET name = ?, description = ?, updated_at = ? WHERE id = ?",
                 (name, description, _now(), template_id))
    conn.commit()
    return get_template(conn, template_id)


def delete_template(conn, template_id: str) -> bool:
    cursor = conn.execute("DELETE FROM project_templates WHERE id = ?", (template_id,))
    conn.commit()
    return cursor.rowcount > 0
