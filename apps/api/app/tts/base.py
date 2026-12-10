"""TTS adapter contract. Swapping a voice model must not touch the rest of the system.

An engine is bound to one voice. It turns one short piece of text into WAV bytes in
whatever sample rate and channel layout the model produces; the voice engine
normalizes the audio afterwards.
"""
from dataclasses import dataclass
from typing import Optional, Protocol


class TTSUnavailableError(Exception):
    """The engine cannot run: binary or package missing, or the model file is absent."""


class TTSSynthesisError(Exception):
    """The engine ran but did not produce usable audio."""


class TTSQuotaError(TTSSynthesisError):
    """A metered engine has no credits left for this request. Other voices are not affected."""


@dataclass(frozen=True)
class TTSHealth:
    available: bool
    detail: str = ""


@dataclass(frozen=True)
class Direction:
    """How a line should be performed, for an engine that acts emotion itself (Phase 8).

    `emotion` is one of the Story JSON emotions; `intensity` scales it (1.0 is the normal
    strength, 0 is neutral, 2 is twice as strong).
    """

    emotion: str = "neutral"
    intensity: float = 1.0


@dataclass(frozen=True)
class VoiceSpec:
    """One selectable voice, as described in models/voices.json."""

    id: str
    label: str
    engine: str  # "placeholder" | "piper" | "mms" | "elevenlabs"
    language: str  # "bn" | "en"
    model: str = ""  # piper: .onnx path; mms: Hugging Face model id; elevenlabs: model id (eleven_v3 ...)
    config: str = ""  # piper: optional .onnx.json path
    speaker: Optional[int] = None  # piper: speaker index of a multi-speaker model
    provider_voice_id: str = ""  # elevenlabs: the voice id on the provider's side
    # True only after the voice passed the benchmark in docs/voice-engine.md.
    verified: bool = False
    license: str = ""
    # Phase 12 (all optional). `chars_per_second`: letters this voice speaks per second at normal speed, measured with
    # tools.benchmark_tts; it is the yardstick of the audio check. `gender` and `age` describe the voice so that the
    # cast can be suggested ("female" | "male" | "neutral"; "child" | "young" | "adult" | "older").
    chars_per_second: Optional[float] = None
    gender: str = ""
    age: str = ""


class TTSEngine(Protocol):
    voice: VoiceSpec
    # Longest text, in characters, that one synthesize() call should receive.
    max_chars: int

    def synthesize(self, text: str) -> bytes:
        """Return a complete WAV file for `text`.

        An engine with `native_emotion = True` also accepts `direction=Direction(...)` and acts
        the emotion itself. The others are shaped afterwards by the prosody filters.
        """
        ...

    def health(self) -> TTSHealth: ...
