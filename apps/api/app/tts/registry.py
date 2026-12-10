"""Voice registry: reads models/voices.json and builds one engine per voice on demand."""
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.tts.base import TTSEngine, VoiceSpec
from app.tts.elevenlabs import DEFAULT_MODEL, PROVIDER as ELEVENLABS, ElevenLabsEngine, ElevenLabsSettings
from app.tts.mms import MmsEngine
from app.tts.piper import PiperEngine
from app.tts.placeholder import PlaceholderEngine
from app.tts.usage import UsageLedger

LANGUAGES = ("bn", "en")
ENGINES = ("placeholder", "piper", "mms", "elevenlabs")
VOICE_GENDERS = ("female", "male", "neutral")
VOICE_AGES = ("child", "young", "adult", "older")
# Engines that act the emotion themselves. The voice engine does not also bend their speed and pitch.
NATIVE_EMOTION_ENGINES = ("elevenlabs",)

# Always present, so the pipeline can be tried before any real model is installed.
BUILTIN_VOICES = (
    VoiceSpec(id="placeholder-bn", label="Placeholder tone, Bengali (development only)",
              engine="placeholder", language="bn", license="not applicable"),
    VoiceSpec(id="placeholder-en", label="Placeholder tone, English (development only)",
              engine="placeholder", language="en", license="not applicable"),
)


class VoiceConfigError(ValueError):
    """models/voices.json is unreadable or invalid."""


class UnknownVoiceError(KeyError):
    """No voice with this id is registered."""


def _parse_voice(raw: dict, base_dir: Path, index: int) -> VoiceSpec:
    where = f"voices[{index}]"
    if not isinstance(raw, dict):
        raise VoiceConfigError(f"{where} must be an object.")
    for key in ("id", "label", "engine", "language"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise VoiceConfigError(f"{where}: '{key}' is required.")
    engine, language = raw["engine"], raw["language"]
    if engine not in ENGINES:
        raise VoiceConfigError(f"{where}: engine must be one of {', '.join(ENGINES)}.")
    if language not in LANGUAGES:
        raise VoiceConfigError(f"{where}: language must be one of {', '.join(LANGUAGES)}.")
    model = str(raw.get("model", "")).strip()
    config = str(raw.get("config", "")).strip()
    if engine in ("piper", "mms") and not model:
        raise VoiceConfigError(f"{where}: '{engine}' voices need a 'model'.")
    provider_voice_id = str(raw.get("provider_voice_id", "")).strip()
    if engine == "elevenlabs":
        if not provider_voice_id:
            raise VoiceConfigError(f"{where}: 'elevenlabs' voices need a 'provider_voice_id'.")
        model = model or DEFAULT_MODEL
    if engine == "piper":
        model = str(_resolve(model, base_dir))
        if config:
            config = str(_resolve(config, base_dir))
    pace = raw.get("chars_per_second")
    if pace is not None and (isinstance(pace, bool) or not isinstance(pace, (int, float)) or not 3 <= pace <= 40):
        raise VoiceConfigError(f"{where}: 'chars_per_second' must be a number from 3 to 40 (letters per second).")
    gender, age = str(raw.get("gender", "")).strip(), str(raw.get("age", "")).strip()
    if gender not in ("", *VOICE_GENDERS):
        raise VoiceConfigError(f"{where}: 'gender' must be one of {', '.join(VOICE_GENDERS)}.")
    if age not in ("", *VOICE_AGES):
        raise VoiceConfigError(f"{where}: 'age' must be one of {', '.join(VOICE_AGES)}.")
    speaker = raw.get("speaker")
    if speaker is not None and (not isinstance(speaker, int) or isinstance(speaker, bool) or speaker < 0):
        raise VoiceConfigError(f"{where}: 'speaker' must be a whole number, 0 or more.")
    return VoiceSpec(
        id=raw["id"].strip(), label=raw["label"].strip(), engine=engine, language=language,
        model=model, config=config, speaker=speaker, provider_voice_id=provider_voice_id,
        verified=bool(raw.get("verified", False)), license=str(raw.get("license", "")).strip(),
        chars_per_second=float(pace) if pace is not None else None, gender=gender, age=age,
    )


def _resolve(value: str, base_dir: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path


def load_voice_specs(path: Optional[Path]) -> List[VoiceSpec]:
    """Built-in voices plus those in `path`. A missing file just means no extra voices."""
    specs = list(BUILTIN_VOICES)
    if path is None or not Path(path).is_file():
        return specs
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise VoiceConfigError(f"{path} could not be read: {exc}") from exc
    voices = data.get("voices") if isinstance(data, dict) else None
    if not isinstance(voices, list):
        raise VoiceConfigError(f"{path} must contain an object with a 'voices' list.")
    seen = {spec.id for spec in specs}
    for index, raw in enumerate(voices):
        spec = _parse_voice(raw, Path(path).parent, index)
        if spec.id in seen:
            raise VoiceConfigError(f"Voice id '{spec.id}' is used more than once.")
        seen.add(spec.id)
        specs.append(spec)
    return specs


class VoiceRegistry:
    def __init__(self, specs: List[VoiceSpec], *, piper_binary: str = "piper",
                 tts_timeout: float = 120.0, mms_local_files_only: bool = False,
                 elevenlabs: Optional[ElevenLabsSettings] = None,
                 factories: Optional[Dict[str, Callable[[VoiceSpec], TTSEngine]]] = None):
        self._elevenlabs = elevenlabs
        self._specs = {spec.id: spec for spec in specs}
        self._order = [spec.id for spec in specs]
        self._engines: Dict[str, TTSEngine] = {}
        self._factories: Dict[str, Callable[[VoiceSpec], TTSEngine]] = {
            "placeholder": PlaceholderEngine,
            "piper": lambda voice: PiperEngine(voice, binary=piper_binary, timeout=tts_timeout),
            "mms": lambda voice: MmsEngine(voice, local_files_only=mms_local_files_only),
            "elevenlabs": lambda voice: ElevenLabsEngine(voice, elevenlabs or ElevenLabsSettings()),
        }
        if factories:
            self._factories.update(factories)

    def voices(self) -> List[VoiceSpec]:
        return [self._specs[voice_id] for voice_id in self._order]

    def get(self, voice_id: str) -> Optional[VoiceSpec]:
        return self._specs.get(voice_id)

    def engine(self, voice_id: str) -> TTSEngine:
        """The engine for a voice. It is created once, so a loaded model is reused."""
        if voice_id not in self._specs:
            raise UnknownVoiceError(voice_id)
        if voice_id not in self._engines:
            spec = self._specs[voice_id]
            self._engines[voice_id] = self._factories[spec.engine](spec)
        return self._engines[voice_id]

    def is_native(self, voice_id: str) -> bool:
        """Does this voice act emotion itself? Decided from its engine name, so no engine is built."""
        spec = self._specs.get(voice_id)
        return spec is not None and spec.engine in NATIVE_EMOTION_ENGINES

    def _ledger(self) -> Optional[UsageLedger]:
        cfg = self._elevenlabs
        if cfg is None or cfg.database_path is None:
            return None
        return UsageLedger(cfg.database_path, ELEVENLABS, cfg.reset_day)

    def credits(self) -> dict:
        """The metered service's credit count: what is used and what is left in this period."""
        cfg = self._elevenlabs or ElevenLabsSettings()
        ledger = self._ledger()
        data = {"provider": ELEVENLABS, "configured": bool(cfg.api_key), "tracked": ledger is not None,
                "limit": cfg.monthly_credits, "used": None, "remaining": None, "period_start": None}
        if ledger is not None:
            data.update(ledger.snapshot(cfg.monthly_credits))
        return data

    def set_credits_used(self, used: float) -> bool:
        """Copy the provider's own count into the ledger. False when no count is kept."""
        ledger = self._ledger()
        if ledger is None:
            return False
        ledger.set_used(used)
        return True

    def describe(self) -> List[dict]:
        """Every voice with its current availability, for the voice picker."""
        described = []
        for spec in self.voices():
            health = self.engine(spec.id).health()
            described.append({
                "id": spec.id, "label": spec.label, "engine": spec.engine,
                "language": spec.language, "verified": spec.verified, "license": spec.license,
                "available": health.available, "detail": health.detail,
                "native_emotion": spec.engine in NATIVE_EMOTION_ENGINES,
                "chars_per_second": spec.chars_per_second, "gender": spec.gender, "age": spec.age,
            })
        return described
