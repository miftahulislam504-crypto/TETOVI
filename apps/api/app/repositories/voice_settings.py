"""Per-project voice settings that are not a voice choice (Phase 8). Plain dicts in, plain dicts out."""
import json
from datetime import datetime, timezone

from app.voice_engine.emotion_model import DEFAULT_MODEL, EMOTION_MODELS
from app.voice_engine.speech import DEFAULT_ENGLISH_POLICY, ENGLISH_POLICIES


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(conn, project_id: str) -> dict:
    row = conn.execute("SELECT settings_json FROM voice_settings WHERE project_id = ?", (project_id,)).fetchone()
    if row is None:
        return {}
    try:
        data = json.loads(row["settings_json"])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _store(conn, project_id: str, data: dict) -> None:
    conn.execute(
        "INSERT INTO voice_settings (project_id, settings_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(project_id) DO UPDATE SET settings_json = excluded.settings_json, updated_at = excluded.updated_at",
        (project_id, json.dumps(data), _now()))
    conn.commit()


def get_emotion_model(conn, project_id: str) -> str:
    """The project's emotion model; a missing row, or a stored name that no longer exists, means the default."""
    value = _load(conn, project_id).get("emotion_model")
    return value if value in EMOTION_MODELS else DEFAULT_MODEL


def save_emotion_model(conn, project_id: str, model: str) -> None:
    data = _load(conn, project_id)  # other settings stay as they are
    data["emotion_model"] = model
    _store(conn, project_id, data)


def get_english_words(conn, project_id: str) -> str:
    """How English words inside Bengali text are spoken (Phase 12.1); the default when nothing valid is stored."""
    value = _load(conn, project_id).get("english_words")
    return value if value in ENGLISH_POLICIES else DEFAULT_ENGLISH_POLICY


def save_english_words(conn, project_id: str, policy: str) -> None:
    data = _load(conn, project_id)
    data["english_words"] = policy
    _store(conn, project_id, data)
