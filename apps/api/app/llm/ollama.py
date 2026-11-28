"""Ollama adapter. Local inference only; uses the standard library for HTTP."""
import json
import urllib.error
import urllib.request
from typing import Optional

from app.llm.base import LLMHealth, LLMResponseError, LLMUnavailableError


class OllamaClient:
    def __init__(self, base_url: str, model: str, timeout: float = 300.0,
                 num_ctx: int = 8192, temperature: float = 0.2):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.temperature = temperature

    def _request(self, method: str, path: str, payload: Optional[dict] = None,
                 timeout: Optional[float] = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise LLMResponseError(f"Ollama returned HTTP {exc.code}: {self._error_text(exc)}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMUnavailableError(f"Cannot reach Ollama at {self.base_url}: {exc}") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise LLMResponseError("Ollama returned a response that is not valid JSON.") from exc

    @staticmethod
    def _error_text(exc: urllib.error.HTTPError) -> str:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            return str(body.get("error", body))
        except Exception:
            return exc.reason if isinstance(exc.reason, str) else "unknown error"

    def chat_json(self, messages: list, json_schema: Optional[dict] = None) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "format": json_schema if json_schema else "json",
            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx},
        }
        data = self._request("POST", "/api/chat", payload)
        content = (data.get("message") or {}).get("content")
        if not isinstance(content, str):
            raise LLMResponseError("Ollama response has no message content.")
        return content

    def health(self) -> LLMHealth:
        try:
            data = self._request("GET", "/api/tags", timeout=min(self.timeout, 5.0))
        except LLMUnavailableError as exc:
            return LLMHealth(reachable=False, model=self.model, model_available=False, detail=str(exc))
        except LLMResponseError as exc:
            return LLMHealth(reachable=True, model=self.model, model_available=False, detail=str(exc))
        names = {m.get("name") for m in data.get("models", []) if isinstance(m, dict)}
        available = self.model in names or f"{self.model}:latest" in names
        detail = "" if available else f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"
        return LLMHealth(reachable=True, model=self.model, model_available=available, detail=detail)
