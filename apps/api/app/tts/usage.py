"""Credit ledger for a metered speech service (the ElevenLabs free plan gives 10,000 credits a month).

The ledger is this machine's own count. It cannot see credits spent elsewhere with the same key
(the provider's web page, another program), so `set_used` lets the user copy the number from the
provider's dashboard. A request is charged before it is sent and refunded if it fails, so two
renders running together can never spend the same credits twice.

It opens a short connection for every call, so it is safe to share between threads and needs
no request connection. The `tts_usage` table is created by `app.database.init_db`.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from app.database import connect


def period_key(now: datetime, reset_day: int = 1) -> str:
    """The credit period `now` falls in: the date of the most recent reset, like '2026-11-01'."""
    reset_day = max(1, min(28, int(reset_day)))
    year, month = now.year, now.month
    if now.day < reset_day:
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return f"{year:04d}-{month:02d}-{reset_day:02d}"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UsageLedger:
    def __init__(self, database_path, provider: str, reset_day: int = 1,
                 clock: Callable[[], datetime] = _utc_now):
        self.database_path = Path(database_path)
        self.provider = provider
        self.reset_day = reset_day
        self._clock = clock

    def period(self) -> str:
        return period_key(self._clock(), self.reset_day)

    def _open(self) -> sqlite3.Connection:
        return connect(self.database_path)

    def used(self) -> float:
        conn = self._open()
        try:
            row = conn.execute("SELECT credits FROM tts_usage WHERE period = ? AND provider = ?",
                               (self.period(), self.provider)).fetchone()
            return float(row["credits"]) if row else 0.0
        finally:
            conn.close()

    def try_charge(self, cost: float, limit: float) -> bool:
        """Add `cost` unless that would pass `limit`. One statement, so it is atomic."""
        conn = self._open()
        try:
            now = self._clock().isoformat(timespec="seconds")
            conn.execute("INSERT OR IGNORE INTO tts_usage (period, provider, credits, updated_at) VALUES (?, ?, 0, ?)",
                         (self.period(), self.provider, now))
            cursor = conn.execute(
                "UPDATE tts_usage SET credits = credits + ?, updated_at = ? "
                "WHERE period = ? AND provider = ? AND credits + ? <= ?",
                (cost, now, self.period(), self.provider, cost, limit + 1e-9))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def adjust(self, delta: float) -> None:
        """Add or take back credits (a refund, or the provider's real cost replacing an estimate)."""
        conn = self._open()
        try:
            now = self._clock().isoformat(timespec="seconds")
            conn.execute("INSERT OR IGNORE INTO tts_usage (period, provider, credits, updated_at) VALUES (?, ?, 0, ?)",
                         (self.period(), self.provider, now))
            conn.execute("UPDATE tts_usage SET credits = MAX(0, credits + ?), updated_at = ? "
                         "WHERE period = ? AND provider = ?", (delta, now, self.period(), self.provider))
            conn.commit()
        finally:
            conn.close()

    def set_used(self, value: float) -> None:
        conn = self._open()
        try:
            now = self._clock().isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO tts_usage (period, provider, credits, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(period, provider) DO UPDATE SET credits = excluded.credits, updated_at = excluded.updated_at",
                (self.period(), self.provider, max(0.0, float(value)), now))
            conn.commit()
        finally:
            conn.close()

    def snapshot(self, limit: float) -> dict:
        used = self.used()
        return {"period_start": self.period(), "used": round(used, 2), "limit": limit,
                "remaining": round(max(0.0, limit - used), 2)}


def remaining(ledger: Optional[UsageLedger], limit: float) -> Optional[float]:
    return None if ledger is None else max(0.0, limit - ledger.used())
