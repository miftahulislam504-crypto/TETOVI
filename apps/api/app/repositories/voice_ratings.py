"""Persistence for listening ratings of voices (Phase 12.2). Plain dicts in, plain dicts out."""
from datetime import datetime, timezone
from typing import Dict, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_all(conn) -> Dict[str, dict]:
    rows = conn.execute("SELECT voice_id, score, note, fingerprint, rated_at FROM voice_ratings").fetchall()
    return {r["voice_id"]: {"score": r["score"], "note": r["note"], "fingerprint": r["fingerprint"],
                            "rated_at": r["rated_at"]} for r in rows}


def get(conn, voice_id: str) -> Optional[dict]:
    return get_all(conn).get(voice_id)


def save(conn, voice_id: str, score: int, note: str, fingerprint: str) -> None:
    conn.execute(
        "INSERT INTO voice_ratings (voice_id, score, note, fingerprint, rated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(voice_id) DO UPDATE SET score = excluded.score, note = excluded.note, "
        "fingerprint = excluded.fingerprint, rated_at = excluded.rated_at",
        (voice_id, score, note, fingerprint, _now()))
    conn.commit()


def delete(conn, voice_id: str) -> None:
    conn.execute("DELETE FROM voice_ratings WHERE voice_id = ?", (voice_id,))
    conn.commit()
