"""Per-project voice settings that are not a voice choice (Phase 8). Plain dicts in, plain dicts out."""
import json
from datetime import datetime, timezone

from app.voice_engine.emotion_model import DEFAULT_MODEL, EMOTION_MODELS


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_emotion_model(conn, project_id: str) -> str:
    """The project's emotion model; a missing row, or a stored name that no longer exists, means the default."""
    row = conn.execute("SELECT settings_json FROM voice_settings WHERE project_id = ?", (project_id,)).fetchone()
    if row is None:
        return DEFAULT_MODEL
    try:
        value = json.loads(row["settings_json"]).get("emotion_model")
    except (ValueError, AttributeError):
        return DEFAULT_MODEL
    return value if value in EMOTION_MODELS else DEFAULT_MODEL


def save_emotion_model(conn, project_id: str, model: str) -> None:
    conn.execute(
        "INSERT INTO voice_settings (project_id, settings_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(project_id) DO UPDATE SET settings_json = excluded.settings_json, updated_at = excluded.updated_at",
        (project_id, json.dumps({"emotion_model": model}), _now()))
    conn.commit()
