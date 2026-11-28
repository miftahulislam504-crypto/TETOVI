"""LLM adapter contract. Swapping the model backend must not touch the rest of the system."""
from dataclasses import dataclass
from typing import Optional, Protocol, TypedDict


class ChatMessage(TypedDict):
    role: str  # "system" | "user" | "assistant"
    content: str


class LLMUnavailableError(Exception):
    """The LLM server cannot be reached (not running, wrong URL, timeout)."""


class LLMResponseError(Exception):
    """The LLM server answered, but with an error or an unusable response."""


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
