"""Try one provider, and when it cannot be used, carry on with another (update plan v2, 10.8).

The chain is Groq, then local Ollama. It switches only when Groq's limit is reached or Groq cannot be reached.
A wrong key or a retired model is not hidden by a quiet switch: that is an error the person must fix.
Once switched, the rest of that job uses the second provider, and the reason is kept in `notes` to be shown.
"""
from typing import Callable, List, Optional

from app.llm.base import (
    LLMClient, LLMHealth, LLMRateLimitError, LLMUnavailableError, accept_last, bind_hooks, with_limits,
)


class _State:
    def __init__(self):
        self.on_secondary = False
        self.notes: List[str] = []
        self.last_used = None


class FallbackLLM:
    def __init__(self, primary: LLMClient, secondary: LLMClient, _state: Optional[_State] = None):
        self.primary = primary
        self.secondary = secondary
        self._state = _state or _State()

    @property
    def model(self) -> str:
        return self.primary.model

    @property
    def provider(self) -> str:
        return getattr(self.primary, "provider", "ollama")

    @property
    def cloud(self) -> bool:
        return bool(getattr(self.primary, "cloud", False))

    @property
    def notes(self) -> List[str]:
        return list(self._state.notes)

    @property
    def switched(self) -> bool:
        return self._state.on_secondary

    def bind(self, *, cancel=None, on_stream=None) -> "FallbackLLM":
        return FallbackLLM(bind_hooks(self.primary, cancel=cancel, on_stream=on_stream),
                           bind_hooks(self.secondary, cancel=cancel, on_stream=on_stream), self._state)

    def with_limits(self, *, max_tokens: Optional[int] = None) -> "FallbackLLM":
        return FallbackLLM(with_limits(self.primary, max_tokens=max_tokens),
                           with_limits(self.secondary, max_tokens=max_tokens), self._state)

    def chat_json(self, messages: list, json_schema: Optional[dict] = None) -> str:
        state = self._state
        if not state.on_secondary:
            try:
                state.last_used = self.primary
                return self.primary.chat_json(messages, json_schema)
            except (LLMRateLimitError, LLMUnavailableError) as exc:
                state.on_secondary = True
                state.notes.append(f"{getattr(self.primary, 'provider', 'The first provider')} could not be used ({exc}). "
                                   f"The rest of this job used local {getattr(self.secondary, 'provider', 'fallback')}.")
        state.last_used = self.secondary
        return self.secondary.chat_json(messages, json_schema)

    def accept_last(self) -> None:
        if self._state.last_used is not None:
            accept_last(self._state.last_used)

    def health(self) -> LLMHealth:
        main = self.primary.health()
        if main.reachable and main.model_available:
            return main
        backup = self.secondary.health()
        if backup.reachable and backup.model_available:
            detail = f"{main.detail} Local {getattr(self.secondary, 'provider', 'fallback')} is ready and will be used instead.".strip()
            return LLMHealth(main.reachable, main.model, main.model_available, detail)
        return main
