"""Groq adapter (update plan v2, 10.8): an optional cloud provider through its OpenAI-compatible API.

Free tier needs no credit card but has rate limits that differ by account and model; read yours on the
Groq console limits page. The adapter therefore waits when told to (`retry-after`), gives up with a clear
message when the wait is long (a daily limit), and caches accepted answers so a second run costs nothing.

The model name is configuration (`GROQ_MODEL`), with no default in code: Groq retires models. JSON is
asked for with `response_format: json_object` (supported by every model); a strict JSON schema is supported
only by some, so the schema is also written into the prompt and the story engine checks every answer itself.
Privacy: the text of the story is sent to Groq.
"""
import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from app.llm.base import (
    LLMAuthError, LLMCancelledError, LLMHealth, LLMInvalidOutputError, LLMRateLimitError, LLMResponseError,
    LLMTimeoutError, LLMUnavailableError,
)
from app.llm.cache import LLMCache

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
MODELS_URL = "https://console.groq.com/docs/models"
KEYS_URL = "https://console.groq.com/keys"
_MAX_SCHEMA_CHARS = 6000


@dataclass(frozen=True)
class GroqSettings:
    """Not usable until both an API key and a model are set."""
    api_key: str = ""
    model: str = ""
    base_url: str = DEFAULT_BASE_URL
    timeout_seconds: float = 60.0
    total_timeout_seconds: float = 300.0
    max_rate_limit_wait_seconds: float = 60.0
    max_attempts: int = 4
    reasoning_effort: str = ""     # "" = not sent. Some models reason first and accept this; check the model's page.

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model)


class GroqClient:
    provider = "groq"
    cloud = True

    def __init__(self, api_key: str, model: str, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 60.0,
                 total_timeout: float = 300.0, temperature: float = 0.2, max_attempts: int = 4,
                 max_wait: float = 60.0, reasoning_effort: str = "", cache: Optional[LLMCache] = None,
                 cancel=None, on_stream: Optional[Callable[[int], None]] = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.total_timeout = total_timeout
        self.temperature = temperature
        self.max_attempts = max(1, max_attempts)
        self.max_wait = max_wait
        self.reasoning_effort = reasoning_effort
        self.cache = cache
        self._cancel = cancel
        self._on_stream = on_stream
        self._sleep = sleep
        self._pending: Optional[tuple] = None  # (cache key, answer) waiting for accept_last()

    def _copy(self, **changes) -> "GroqClient":
        values = dict(api_key=self.api_key, model=self.model, base_url=self.base_url, timeout=self.timeout,
                      total_timeout=self.total_timeout, temperature=self.temperature, max_attempts=self.max_attempts,
                      max_wait=self.max_wait, reasoning_effort=self.reasoning_effort, cache=self.cache,
                      cancel=self._cancel, on_stream=self._on_stream, sleep=self._sleep)
        values.update(changes)
        return GroqClient(**values)

    def bind(self, *, cancel=None, on_stream: Optional[Callable[[int], None]] = None) -> "GroqClient":
        return self._copy(cancel=cancel, on_stream=on_stream)

    def with_limits(self, *, max_tokens: Optional[int] = None) -> "GroqClient":
        # Not applied: a model that reasons first spends tokens before it answers, so a small cap would cut the answer.
        return self

    def accept_last(self) -> None:
        if self.cache is not None and self._pending is not None:
            self.cache.put(*self._pending)
        self._pending = None

    # --- requests -------------------------------------------------------------------------------------------

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                "Accept": "application/json", "User-Agent": "story-to-video/1.0"}

    @staticmethod
    def _error_message(exc: urllib.error.HTTPError) -> tuple:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            error = body.get("error", body) if isinstance(body, dict) else {}
            if isinstance(error, dict):
                return str(error.get("message") or error), str(error.get("code") or error.get("type") or "")
            return str(error), ""
        except Exception:
            return str(getattr(exc, "reason", "") or "unknown error"), ""

    def _check_cancel(self) -> None:
        if self._cancel is not None and self._cancel.is_set():
            raise LLMCancelledError("The call to Groq was stopped.")

    def _wait(self, seconds: float) -> None:
        """Wait in short steps so a Cancel is noticed within a fraction of a second."""
        left = seconds
        while True:
            self._check_cancel()
            if left <= 0:
                return
            step = min(0.25, left)
            self._sleep(step)
            left -= step

    @staticmethod
    def _retry_after(exc: urllib.error.HTTPError) -> Optional[float]:
        value = exc.headers.get("retry-after") if exc.headers else None
        try:
            return float(value) if value is not None else None
        except ValueError:
            return None

    def _prepare(self, messages: list, json_schema: Optional[dict]) -> list:
        prepared = [dict(m) for m in messages]
        if json_schema:
            compact = json.dumps(json_schema, ensure_ascii=False, separators=(",", ":"))
            if len(compact) <= _MAX_SCHEMA_CHARS:
                hint = "\n\nThe JSON answer must match this JSON schema exactly: " + compact
                if prepared and prepared[0]["role"] == "system":
                    prepared[0]["content"] += hint
                else:
                    prepared.insert(0, {"role": "system", "content": "Reply with JSON only." + hint})
        if not any("json" in m["content"].lower() for m in prepared):  # JSON mode refuses a request that never says JSON
            prepared.append({"role": "user", "content": "Reply with one JSON object only."})
        return prepared

    def chat_json(self, messages: list, json_schema: Optional[dict] = None) -> str:
        if not self.api_key:
            raise LLMAuthError(f"GROQ_API_KEY is not set. Create a key at {KEYS_URL} and put it in .env or a Codespaces secret.")
        prepared = self._prepare(messages, json_schema)
        key = LLMCache.key("groq", self.model, prepared, self.temperature, self.reasoning_effort)
        self._pending = None
        if self.cache is not None:
            cached = self.cache.get(key)
            if cached:
                return cached
        payload = {"model": self.model, "messages": prepared, "temperature": self.temperature, "stream": True,
                   "response_format": {"type": "json_object"}}
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        body = json.dumps(payload).encode("utf-8")
        answer = self._send_with_retries(body)
        self._pending = (key, answer)
        return answer

    def _send_with_retries(self, body: bytes) -> str:
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            self._check_cancel()
            request = urllib.request.Request(f"{self.base_url}/chat/completions", data=body, method="POST",
                                             headers=self._headers())
            try:
                response = urllib.request.urlopen(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                message, code = self._error_message(exc)
                if exc.code in (401, 403):
                    raise LLMAuthError(f"Groq did not accept the API key (HTTP {exc.code}). Create a new key at {KEYS_URL}.") from exc
                if exc.code in (404, 410) or code in ("model_not_found", "model_decommissioned", "model_terms_required"):
                    raise LLMResponseError(
                        f"Groq does not offer the model '{self.model}' ({message}). Models are retired from time to time: "
                        f"choose another in GROQ_MODEL from {MODELS_URL}.") from exc
                if exc.code == 429:
                    wait = self._retry_after(exc)
                    last_error = LLMRateLimitError(
                        f"Groq's rate limit was reached ({message}). Free-tier limits differ by account and model; "
                        "see the limits page of the Groq console.", retry_after=wait)
                    if attempt >= self.max_attempts or (wait is not None and wait > self.max_wait):
                        raise last_error from exc
                    self._wait(wait if wait is not None else min(self.max_wait, 2.0 * 2 ** (attempt - 1)))
                    continue
                if exc.code >= 500:
                    last_error = LLMResponseError(f"Groq returned HTTP {exc.code}: {message}")
                    if attempt >= self.max_attempts:
                        raise last_error from exc
                    self._wait(min(self.max_wait, 2.0 * 2 ** (attempt - 1)))
                    continue
                if code == "json_validate_failed":
                    raise LLMInvalidOutputError(f"Groq could not make valid JSON: {message}") from exc
                raise LLMResponseError(f"Groq returned HTTP {exc.code}: {message}") from exc
            except (urllib.error.URLError, OSError) as exc:
                reason = getattr(exc, "reason", exc)
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    raise LLMTimeoutError(f"Groq did not answer within {self.timeout:.0f} s.") from exc
                raise LLMUnavailableError(f"Cannot reach Groq at {self.base_url}: {exc}") from exc
            return self._read_stream(response)
        raise last_error or LLMResponseError("Groq did not answer.")

    def _read_stream(self, response) -> str:
        parts: list = []
        size = 0
        started = time.monotonic()
        try:
            with response:
                for raw in response:
                    self._check_cancel()
                    if time.monotonic() - started > self.total_timeout:
                        raise LLMTimeoutError(f"Groq was still answering after {self.total_timeout:.0f} s, so the call was stopped.")
                    line = raw.strip()
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        break
                    try:
                        chunk = json.loads(data.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise LLMResponseError("Groq returned a response that is not valid JSON.") from exc
                    if isinstance(chunk, dict) and chunk.get("error"):
                        error = chunk["error"]
                        raise LLMResponseError(f"Groq returned an error: {error.get('message', error) if isinstance(error, dict) else error}")
                    choices = chunk.get("choices") if isinstance(chunk, dict) else None
                    delta = (choices[0].get("delta") or {}) if choices else {}
                    piece = delta.get("content")
                    if isinstance(piece, str) and piece:
                        parts.append(piece)
                        size += len(piece)
                        if self._on_stream is not None:
                            self._on_stream(size)
        except (socket.timeout, TimeoutError) as exc:
            raise LLMTimeoutError(f"Groq stopped answering for {self.timeout:.0f} s after {size} characters.") from exc
        except OSError as exc:
            raise LLMUnavailableError(f"The connection to Groq broke: {exc}") from exc
        answer = "".join(parts)
        if not answer:
            raise LLMResponseError("Groq response has no message content.")
        return answer

    def health(self) -> LLMHealth:
        if not self.api_key:
            return LLMHealth(False, self.model, False, f"GROQ_API_KEY is not set. Create a key at {KEYS_URL}.")
        if not self.model:
            return LLMHealth(True, "", False, f"GROQ_MODEL is not set. Choose a model from {MODELS_URL}.")
        request = urllib.request.Request(f"{self.base_url}/models", headers=self._headers(), method="GET")
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 8.0)) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return LLMHealth(True, self.model, False, f"Groq did not accept the API key. Create a new one at {KEYS_URL}.")
            return LLMHealth(True, self.model, False, f"Groq returned HTTP {exc.code}: {self._error_message(exc)[0]}")
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            return LLMHealth(False, self.model, False, f"Cannot reach Groq at {self.base_url}: {exc}")
        ids = {m.get("id") for m in (data.get("data") or []) if isinstance(m, dict)}
        if self.model in ids:
            return LLMHealth(True, self.model, True, "")
        return LLMHealth(True, self.model, False,
                         f"Groq does not list the model '{self.model}'. Models are retired from time to time: choose another "
                         f"in GROQ_MODEL from {MODELS_URL}.")
