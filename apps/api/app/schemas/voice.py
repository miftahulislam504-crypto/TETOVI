"""Request and response models for the voice endpoints."""
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.project import JobOut
from app.schemas.story import SceneId


class VoiceOut(BaseModel):
    id: str
    label: str
    engine: str
    language: str
    # True only after the voice passed the benchmark described in docs/voice-engine.md.
    verified: bool
    license: str
    available: bool
    detail: str = ""
    native_emotion: bool = False  # the voice acts the emotion itself, so speed and pitch are not bent
    chars_per_second: Optional[float] = None  # letters per second at normal speed, when measured (Phase 12.4)
    gender: str = ""  # female | male | neutral, when known (Phase 12.3)
    age: str = ""     # child | young | adult | older, when known
    # Phase 12.2: a voice becomes verified by the config flag or by a listening rating of 4 or more.
    verified_by: str = ""  # "config" | "listening test" | "" (not verified)
    rating: Optional[int] = None
    rating_note: str = ""
    rating_outdated: bool = False  # the voice's model or settings changed after it was rated


class VoiceTestLineOut(BaseModel):
    number: int
    text: str
    ready: bool  # the sample for this line has been made with the voice as it is now


class VoiceTestOut(BaseModel):
    voice_id: str
    label: str
    lines: List[VoiceTestLineOut]
    can_verify: bool  # false for development placeholder tones
    rating: Optional[int] = None
    note: str = ""
    rating_outdated: bool = False
    verified_score: int = 4
    verified: bool = False


class VoiceTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allow_credits: bool = False  # a metered voice (ElevenLabs) is only tested when this is true


class VoiceRatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=1, le=5)
    note: str = Field(default="", max_length=300)


class VoiceListOut(BaseModel):
    voices: List[VoiceOut]
    ffmpeg_available: bool


class ProsodyOut(BaseModel):
    speed: float
    pitch: float
    gain_db: float
    pause_before: float
    pause_after: float
    sentence_gap: float


class ChunkOut(BaseModel):
    text: str
    start: float
    end: float


class SegmentOut(BaseModel):
    id: str
    scene_id: str
    position: int
    kind: str
    speaker_id: str
    text: str
    emotion: str
    voice_id: str
    status: str  # pending | ready | stale | failed
    error: Optional[str] = None
    duration_seconds: Optional[float] = None
    start_seconds: Optional[float] = None  # inside the scene track, when the scene is ready
    end_seconds: Optional[float] = None
    audio_version: Optional[str] = None
    prosody: ProsodyOut
    overrides: dict = Field(default_factory=dict)
    chunks: List[ChunkOut] = Field(default_factory=list)
    spoken: Optional[str] = None  # the text the voice was given, when it differs from `text` (Phase 12.1)
    qa: Optional[dict] = None     # the audio check of a ready line (Phase 12.4)


class SceneVoiceOut(BaseModel):
    scene_id: str
    title: str
    status: str  # pending | partial | stale | ready | failed
    duration_seconds: Optional[float] = None
    segments: List[SegmentOut]


class CastMemberOut(BaseModel):
    character_id: str
    name: str
    lines: int  # lines of dialogue this character speaks in the storyboard
    voice_id: Optional[str] = None  # the voice chosen for this character, if any
    effective_voice_id: Optional[str] = None  # the voice that really speaks: the choice, else the project's
    gender: str = "unknown"      # male | female | unknown, from the story (Phase 12.3)
    age_group: str = "unknown"   # child | teen | adult | elder | unknown


class CastSuggestionOut(BaseModel):
    """A proposed voice for one character (Phase 12.3). Nothing is saved until the person saves the cast."""
    character_id: str
    name: str
    voice_id: Optional[str] = None  # null: no voice could be matched, `reason` says why
    reason: str
    shared_with: List[str] = Field(default_factory=list)  # who else has the same voice, when voices ran out


class VoiceStateOut(BaseModel):
    voice_id: Optional[str] = None  # the narrator's voice, and the default for every character
    ready: bool
    total_duration_seconds: Optional[float] = None
    scenes: List[SceneVoiceOut]
    cast: List[CastMemberOut] = Field(default_factory=list)
    emotion_model: str = "basic"  # basic | contextual (see docs/voice-engine.md)
    english_words: str = "phonetic"  # phonetic | as_is (Phase 12.1)
    qa_summary: Dict[str, int] = Field(default_factory=dict)  # ok / warn / fail / unchecked lines (Phase 12.4)


class GenerateVoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: Optional[SceneId] = None  # omit to generate every scene
    force: bool = False  # regenerate even segments that are current


class SegmentFailureOut(BaseModel):
    segment_id: str
    error: str


class GenerateVoiceResponse(BaseModel):
    state: VoiceStateOut
    job: JobOut
    attempted: int
    generated: int
    failures: List[SegmentFailureOut] = Field(default_factory=list)


class SegmentOverridesIn(BaseModel):
    """Replaces all of a segment's overrides; an omitted or null field uses the emotion preset."""

    model_config = ConfigDict(extra="forbid")

    intensity: Optional[float] = Field(default=None, ge=0, le=2)
    speed: Optional[float] = Field(default=None, ge=0.6, le=1.5)
    pitch: Optional[float] = Field(default=None, ge=-4, le=4)
    pause_before: Optional[float] = Field(default=None, ge=0, le=3)
    pause_after: Optional[float] = Field(default=None, ge=0, le=3)


class SetCastRequest(BaseModel):
    """Replaces the whole cast. A character that is missing, or has a null voice, uses the project's voice."""

    model_config = ConfigDict(extra="forbid")

    voices: Dict[str, Optional[str]] = Field(default_factory=dict, max_length=200)


class SetEmotionModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    emotion_model: str = Field(min_length=1, max_length=20)


class SetEnglishWordsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    english_words: str = Field(min_length=1, max_length=20)


class PronunciationIn(BaseModel):
    """The whole dictionary: written word or phrase -> how it is spelled so the voice says it right."""

    model_config = ConfigDict(extra="forbid")

    entries: Dict[str, str] = Field(default_factory=dict, max_length=2000)


class PronunciationOut(BaseModel):
    entries: Dict[str, str]


class CreditsOut(BaseModel):
    """Credits on the metered voice service (ElevenLabs): this machine's own count for the current period."""

    provider: str
    configured: bool  # is an API key set
    tracked: bool  # does this machine keep a count
    limit: float
    used: Optional[float] = None
    remaining: Optional[float] = None
    period_start: Optional[str] = None


class VoiceCreditsOut(CreditsOut):
    pending_segments: int = 0  # lines that would be sent to a metered voice
    pending_credits: float = 0.0  # at most what they cost; lines already made or cached cost nothing
    by_voice: Dict[str, float] = Field(default_factory=dict)
    enough: bool = True


class SetCreditsUsedRequest(BaseModel):
    """Copy the number from the provider's dashboard, when it differs from this machine's count."""

    model_config = ConfigDict(extra="forbid")

    used: float = Field(ge=0, le=100000000)
