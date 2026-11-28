"""Signing for the callback a GitHub runner sends to this API while it renders.

The runner posts progress to a public URL, so anyone could try the same. Each request carries
a timestamp and an HMAC-SHA256 of `timestamp + "." + body` made with a secret that only the
repository (as an Actions secret) and this API know. The secret is never sent.

A callback can only move a progress bar and add a log line. Whether a render succeeded is
always decided by asking GitHub, never by what a callback says.
"""
import hashlib
import hmac
import time
from typing import Optional

SIGNATURE_HEADER = "X-Stvas-Signature"
TIMESTAMP_HEADER = "X-Stvas-Timestamp"
TOLERANCE_SECONDS = 600


class CallbackError(Exception):
    """The callback is not authentic. The message is safe to show; it never says which part failed."""


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify(secret: str, timestamp: Optional[str], signature: Optional[str], body: bytes, *,
           now: Optional[float] = None, tolerance: int = TOLERANCE_SECONDS) -> None:
    if not secret:
        raise CallbackError("Callbacks are not enabled.")
    try:
        sent = int(timestamp or "")
    except ValueError:
        raise CallbackError("The callback is not authentic.") from None
    current = time.time() if now is None else now
    if abs(current - sent) > tolerance:
        raise CallbackError("The callback is not authentic.")
    expected = sign(secret, str(sent), body)
    if not signature or not hmac.compare_digest(expected, signature):
        raise CallbackError("The callback is not authentic.")
