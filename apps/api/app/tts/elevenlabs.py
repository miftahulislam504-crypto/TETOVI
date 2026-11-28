"""ElevenLabs text-to-speech: a voice that acts the emotion itself (Phase 8).

This is the only engine that needs the network and the only one that costs anything. The free
plan gives 10,000 credits a month, and text-to-speech costs one credit per character sent
(some models are cheaper per character). So the adapter:

* counts every request in a local ledger and refuses to pass the monthly limit;
* caches audio on disk, so asking for the same line again costs nothing;
* sends as little extra text as it can, because an audio tag is part of the text and is billed.

Two families of model are handled:

* `eleven_v3` understands audio tags such as "[sad]" in the text. The emotion becomes a tag, and
  the only voice setting it takes is `stability`.
* Every other model takes `voice_settings` (stability, similarity, style) instead of tags.

Nothing here has been run against the real service from the development environment (no network);
the tests use a local stand-in server. See docs/voice-engine.md.
"""
import hashlib
import io
import json
import os
import socket
import time
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from app.tts.base import Direction, TTSHealth, TTSQuotaError, TTSSynthesisError, TTSUnavailableError, VoiceSpec
from app.tts.usage import UsageLedger

DEFAULT_API_URL = "https://api.elevenlabs.io"
PROVIDER = "elevenlabs"
DEFAULT_MODEL = "eleven_v3"  # the model whose language list includes Bengali
OUTPUT_FORMAT = "pcm_24000"  # raw 16-bit mono at 24 kHz: the pipeline's own rate, and no decoder needed
SAMPLE_RATE = 24000
CACHE_VERSION = 1

# Credits per character, by model. The provider's reply says what a request really cost, and
# that number replaces this estimate when it is present.
CREDITS_PER_CHAR: Dict[str, float] = {"eleven_flash_v2_5": 0.5, "eleven_turbo_v2_5": 0.5}

# Audio tags for eleven_v3. "sad", "angry" and "happily" are the ones the provider documents;
# v3 reads any short description in brackets, so the rest are reasonable guesses, not tested by ear.
V3_TAGS: Dict[str, str] = {
    "happy": "happily", "sad": "sad", "angry": "angry", "fearful": "scared", "surprised": "surprised",
    "tense": "nervous", "calm": "calmly", "hopeful": "hopeful", "determined": "determined",
}
MIN_TAG_INTENSITY = 0.4  # below this the emotion is too faint to be worth the credits of a tag


@dataclass(frozen=True)
class ElevenLabsSettings:
    api_key: str = ""
    api_url: str = DEFAULT_API_URL
    timeout_seconds: float = 120.0
    monthly_credits: float = 10000.0  # the free plan; raise it on a paid plan
    reset_day: int = 1  # day of the month the provider resets credits (see the provider's account page)
    cache_dir: Optional[Path] = None
    database_path: Optional[Path] = None  # where the ledger lives; None means no credit count is kept
    retries: int = 2


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def pcm_to_wav(raw: bytes) -> bytes:
    if raw[:4] == b"RIFF":  # already a WAV file
        return raw
    if len(raw) < 2 or len(raw) % 2:
        raise TTSSynthesisError("ElevenLabs returned no usable audio.")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(raw)
    return buffer.getvalue()


def _error_message(body: bytes) -> Tuple[str, str]:
    """(status code word, readable message) from an error reply."""
    try:
        detail = json.loads(body.decode("utf-8", "replace")).get("detail")
    except (ValueError, AttributeError):
        return "", body.decode("utf-8", "replace").strip()[:200]
    if isinstance(detail, dict):
        return str(detail.get("status", "")), str(detail.get("message", "")) or str(detail)
    if isinstance(detail, list) and detail:
        return "", "; ".join(str(item.get("msg", item)) if isinstance(item, dict) else str(item) for item in detail)[:300]
    return "", str(detail or "")[:300]


class ElevenLabsEngine:
    native_emotion = True
    # One request is one sentence (the pipeline splits sentences first), so this is only a ceiling.
    max_chars = 1000

    def __init__(self, voice: VoiceSpec, settings: Optional[ElevenLabsSettings] = None, *,
                 ledger: Optional[UsageLedger] = None, sleep: Callable[[float], None] = time.sleep):
        self.voice = voice
        self.settings = settings or ElevenLabsSettings()
        if ledger is None and self.settings.database_path is not None:
            ledger = UsageLedger(self.settings.database_path, PROVIDER, self.settings.reset_day)
        self.ledger = ledger
        self._sleep = sleep

    # ---- what would be sent, and what it costs --------------------------------------------

    @property
    def is_v3(self) -> bool:
        return self.voice.model.startswith("eleven_v3")

    @property
    def credits_per_char(self) -> float:
        return CREDITS_PER_CHAR.get(self.voice.model, 1.0)

    def prepare(self, text: str, direction: Optional[Direction]) -> Tuple[str, dict]:
        """The text to send (with an audio tag for v3) and the voice settings for the model."""
        emotion = direction.emotion if direction else "neutral"
        intensity = _clamp(direction.intensity if direction else 1.0, 0.0, 2.0)
        acting = emotion != "neutral" and intensity > 0
        if self.is_v3:
            tag = V3_TAGS.get(emotion) if acting and intensity >= MIN_TAG_INTENSITY else None
            # Stability is the only v3 setting that matters here: 0.0 is "Creative" (most expressive),
            # 0.5 is "Natural". "Robust" (1.0) would flatten the tags, so it is never used.
            stability = 0.0 if acting and intensity >= 1.25 else 0.5
            return (f"[{tag}] {text}" if tag else text), {"stability": stability}
        strength = intensity if acting else 0.0
        return text, {"stability": round(_clamp(0.65 - 0.2 * strength, 0.2, 1.0), 2),
                      "similarity_boost": 0.75, "style": round(_clamp(0.3 * strength, 0.0, 0.8), 2),
                      "use_speaker_boost": True}

    def estimate_credits(self, text: str, direction: Optional[Direction] = None) -> float:
        sent, _ = self.prepare(text, direction)
        return round(len(sent) * self.credits_per_char, 2)

    def health(self) -> TTSHealth:
        if not self.settings.api_key:
            return TTSHealth(False, "Set ELEVENLABS_API_KEY to use this voice.")
        if not self.voice.provider_voice_id:
            return TTSHealth(False, "This voice has no provider_voice_id in models/voices.json.")
        if self.ledger is None:
            return TTSHealth(True, "Ready. No credit count is kept.")
        left = self.settings.monthly_credits - self.ledger.used()
        if left <= 0:
            return TTSHealth(False, f"This period's {self.settings.monthly_credits:.0f} credits are used up.")
        return TTSHealth(True, f"{left:.0f} of {self.settings.monthly_credits:.0f} credits left this period.")

    # ---- synthesis -------------------------------------------------------------------------

    def synthesize(self, text: str, direction: Optional[Direction] = None) -> bytes:
        if not self.settings.api_key:
            raise TTSUnavailableError("ELEVENLABS_API_KEY is not set (see docs/voice-engine.md).")
        if not self.voice.provider_voice_id:
            raise TTSUnavailableError(f"The voice '{self.voice.id}' has no provider_voice_id.")
        if not text.strip():
            raise TTSSynthesisError("There is no text to speak.")
        sent, voice_settings = self.prepare(text, direction)
        body = {"text": sent, "model_id": self.voice.model, "voice_settings": voice_settings}

        key = self._cache_key(body)
        cached = self._cache_read(key)
        if cached is not None:
            return cached

        cost = round(len(sent) * self.credits_per_char, 2)
        if self.ledger is not None and not self.ledger.try_charge(cost, self.settings.monthly_credits):
            used = self.ledger.used()
            raise TTSQuotaError(
                f"Not enough ElevenLabs credits: this line needs {cost:g}, and {used:g} of "
                f"{self.settings.monthly_credits:g} are used. Use another voice, or wait for the reset.")
        try:
            raw, real_cost = self._post(body)
        except TTSQuotaError:
            if self.ledger is not None:  # the provider says it is out: trust that over our own count
                self.ledger.set_used(self.settings.monthly_credits)
            raise
        except BaseException:
            if self.ledger is not None:
                self.ledger.adjust(-cost)
            raise
        if self.ledger is not None and real_cost is not None and abs(real_cost - cost) > 1e-9:
            self.ledger.adjust(real_cost - cost)
        wav = pcm_to_wav(raw)
        self._cache_write(key, wav)
        return wav

    def _post(self, body: dict) -> Tuple[bytes, Optional[float]]:
        url = (f"{self.settings.api_url.rstrip('/')}/v1/text-to-speech/{self.voice.provider_voice_id}"
               f"?output_format={OUTPUT_FORMAT}")
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"xi-api-key": self.settings.api_key, "Content-Type": "application/json", "Accept": "audio/*"}
        last = "unknown error"
        for attempt in range(self.settings.retries + 1):
            request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            wait = 2.0 * (attempt + 1)
            try:
                with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as reply:
                    raw = reply.read()
                    cost = reply.headers.get("character-cost")
                try:
                    return raw, (float(cost) if cost is not None else None)
                except ValueError:
                    return raw, None
            except urllib.error.HTTPError as exc:
                status, message = _error_message(exc.read())
                if exc.code == 401:
                    raise TTSUnavailableError("ElevenLabs did not accept the API key.") from exc
                if status in ("quota_exceeded", "insufficient_credits") or "quota" in message.lower():
                    raise TTSQuotaError(f"ElevenLabs says the credits are used up. {message}".strip()) from exc
                if exc.code == 429 or exc.code >= 500:
                    last = f"HTTP {exc.code}. {message}".strip()
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        wait = float(retry_after) if retry_after else wait
                    except ValueError:
                        pass
                else:
                    raise TTSSynthesisError(f"ElevenLabs refused the request (HTTP {exc.code}). {message}".strip()) from exc
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
                reason = getattr(exc, "reason", exc)
                last = f"could not be reached: {reason}"
                if attempt == self.settings.retries:
                    raise TTSUnavailableError(f"ElevenLabs {last}") from exc
            if attempt < self.settings.retries:
                self._sleep(min(wait, 30.0))
        raise TTSSynthesisError(f"ElevenLabs failed after {self.settings.retries + 1} tries: {last}")

    # ---- cache -----------------------------------------------------------------------------

    def _cache_key(self, body: dict) -> str:
        payload = {"v": CACHE_VERSION, "voice": self.voice.provider_voice_id, "format": OUTPUT_FORMAT, "body": body}
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]

    def _cache_path(self, key: str) -> Optional[Path]:
        return None if self.settings.cache_dir is None else Path(self.settings.cache_dir) / PROVIDER / f"{key}.wav"

    def _cache_read(self, key: str) -> Optional[bytes]:
        path = self._cache_path(key)
        if path is None or not path.is_file():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def _cache_write(self, key: str, wav: bytes) -> None:
        path = self._cache_path(key)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(wav)
            os.replace(temporary, path)
        except OSError:
            pass  # a cache that cannot be written costs credits later, but never fails the line
