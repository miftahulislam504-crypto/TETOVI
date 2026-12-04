"""LLM adapter contract. Swapping the model backend must not touch the rest of the system."""
from dataclasses import dataclass
from typing import Optional, Protocol, TypedDict


class ChatMessage(TypedDict):
    role: str  # "system" | "user" | "assistant"
    content: str


class LLMUnavailableError(Exception):
    """The LLM server cannot be reached (not running, wrong URL, timeout)."""


class LLMTimeoutError(LLMUnavailableError):
    """The LLM server was reached but said nothing for too long (a model still loading, a slow machine)."""


class LLMResponseError(Exception):
    """The LLM server answered, but with an error or an unusable response."""


class LLMInvalidOutputError(LLMResponseError):
    """The provider could not produce valid JSON for this request. Asking again, with the reason, may fix it,
    so the story engine treats it as a bad answer and not as a service that is down."""


class LLMRateLimitError(LLMResponseError):
    """The provider refused because a limit was reached (requests or tokens per minute or day).
    `retry_after` is how many seconds it asked us to wait, when it said."""

    def __init__(self, message: str, retry_after: Optional[float] = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLMAuthError(LLMResponseError):
    """The provider did not accept the API key (missing, wrong or revoked)."""


class LLMCancelledError(Exception):
    """The caller asked for the call to stop, and it stopped."""


@dataclass(frozen=True)
class LLMHealth:
    reachable: bool
    model: str
    model_available: bool
    detail: str = ""


class LLMClient(Protocol):
    model: str

    def chat_json(self, messages: list, json_schema: Optional[dict] = None) -> str:
        """Return the model's raw text answer, constrained to JSON where supported."""
        ...

    def health(self) -> LLMHealth: ...


def bind_hooks(llm, *, cancel=None, on_stream=None):
    """A copy of `llm` that stops when `cancel` (a threading.Event) is set and reports its progress
    to `on_stream(characters_so_far)`. A client that has no such hooks is returned unchanged."""
    binder = getattr(llm, "bind", None)
    return binder(cancel=cancel, on_stream=on_stream) if callable(binder) else llm


def with_limits(llm, *, max_tokens: Optional[int] = None):
    """A copy of `llm` that may write at most `max_tokens` tokens per answer (a small tagging call needs far fewer
    than a whole story). A client without this option is returned unchanged."""
    limiter = getattr(llm, "with_limits", None)
    return limiter(max_tokens=max_tokens) if callable(limiter) else llm


def accept_last(llm) -> None:
    """Tell `llm` that the answer it gave last was good. A client that keeps answers for reuse (the cache of a
    cloud provider) stores only accepted ones, so a rejected answer is never replayed. Others ignore this."""
    accept = getattr(llm, "accept_last", None)
    if callable(accept):
        accept()


def provider_of(llm) -> str:
    return getattr(llm, "provider", "ollama")
