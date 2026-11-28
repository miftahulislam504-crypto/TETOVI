"""Persistence for the cast: which voice speaks each character. Plain dicts in, plain dicts out."""
from datetime import datetime, timezone
from typing import Dict


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_cast(conn, project_id: str) -> Dict[str, str]:
    """Character id to voice id, for the characters that have their own voice."""
    rows = conn.execute(
        "SELECT character_id, voice_id FROM character_voices WHERE project_id = ?", (project_id,)
    ).fetchall()
    return {row["character_id"]: row["voice_id"] for row in rows}


def replace_cast(conn, project_id: str, assignments: Dict[str, str]) -> None:
    """Make `assignments` the whole cast of the project."""
    now = _now()
    conn.execute("DELETE FROM character_voices WHERE project_id = ?", (project_id,))
    conn.executemany(
        "INSERT INTO character_voices (project_id, character_id, voice_id, updated_at) VALUES (?, ?, ?, ?)",
        [(project_id, character_id, voice_id, now) for character_id, voice_id in sorted(assignments.items())],
    )
    conn.commit()
