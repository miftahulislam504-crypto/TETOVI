"""Voice test (update plan v2, 12.2): hear three lines in a voice, give it 1 to 5, and at 4 or more it is `verified`.

Nothing here judges how a voice sounds. The person listens; a rating is the only thing that can make a voice
`verified` besides the `verified` flag the person set in models/voices.json. The rating belongs to the voice as
it was configured when it was heard: if its model or settings change, the old rating no longer counts.
"""
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from app.repositories import voice_ratings as ratings_repo
from app.tts.base import VoiceSpec
from app.tts.registry import VoiceRegistry
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.emotion import NEUTRAL
from app.voice_engine.pronunciation import PronunciationStore
from app.voice_engine.speech import SpeechPrep
from app.voice_engine.synth import synthesize_segment

VERIFIED_SCORE = 4

# Three lines that are hard in different ways: a question, a number in Bengali words, a long calm sentence.
# They are sample lines from the Golden Story plan, not the exact words of any story.
TEST_LINES: Dict[str, List[str]] = {
    "bn": [
        "তুই এত চিন্তা করিস কেন?",
        "রাত ২টা। শহর নীরব, কিন্তু মাথায় হাজারো চিন্তা।",
        "জানালার পাশে বসে সে আকাশের দিকে তাকিয়ে ভাবছিল, জীবনে সে আসলে কী চায়?",
    ],
    "en": [
        "Why do you worry so much?",
        "It was two in the morning. The city was quiet, but his head was full of thoughts.",
        "Sitting by the window, he looked at the sky and wondered what he really wanted from life.",
    ],
}


class VoiceTestError(ValueError):
    """The test cannot be done or the rating is not allowed; the message says what to do."""


def fingerprint(spec: VoiceSpec) -> str:
    """Identifies the voice as configured. A new model file or speaker is a different voice to listen to."""
    raw = "|".join(str(x) for x in (spec.engine, spec.model, spec.config, spec.speaker, spec.provider_voice_id))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def apply_ratings(voices: Iterable[dict], ratings: Dict[str, dict], registry: VoiceRegistry) -> List[dict]:
    """Add the listening rating to each voice of `VoiceRegistry.describe()` and set `verified` from it.

    `verified_by` says where the tick comes from: "config" (the flag in models/voices.json) or "listening test".
    """
    out = []
    for voice in voices:
        voice = dict(voice)
        spec = registry.get(voice["id"])
        rating = ratings.get(voice["id"])
        current = bool(rating and spec is not None and rating["fingerprint"] == fingerprint(spec))
        voice["rating"] = rating["score"] if current else None
        voice["rating_note"] = rating["note"] if current else ""
        voice["rating_outdated"] = bool(rating and not current)
        voice["verified_by"] = "config" if voice["verified"] else ""
        if not voice["verified"] and current and rating["score"] >= VERIFIED_SCORE and voice["engine"] != "placeholder":
            voice["verified"] = True
            voice["verified_by"] = "listening test"
        out.append(voice)
    return out


@dataclass
class VoiceTester:
    conn: object
    registry: VoiceRegistry
    processor: AudioProcessor
    audio_dir: Path
    pronunciation: Optional[PronunciationStore] = None

    # ---- paths --------------------------------------------------------------------------

    def _dir(self, voice_id: str) -> Path:
        # A hash, not the id: ids come from a config file and are not promised to be safe in a path.
        return self.audio_dir / "_voice_test" / hashlib.sha1(voice_id.encode("utf-8")).hexdigest()[:16]

    def sample_path(self, voice_id: str, number: int) -> Path:
        return self._dir(voice_id) / f"{number}.wav"

    def _spec(self, voice_id: str) -> VoiceSpec:
        spec = self.registry.get(voice_id)
        if spec is None:
            raise VoiceTestError(f"The voice '{voice_id}' is not registered.")
        return spec

    def _lines(self, spec: VoiceSpec) -> List[str]:
        lines = TEST_LINES.get(spec.language)
        if not lines:
            raise VoiceTestError(f"There are no test lines for the language '{spec.language}'.")
        return lines

    # ---- state ----------------------------------------------------------------------------

    def state(self, voice_id: str) -> dict:
        spec = self._spec(voice_id)
        rating = ratings_repo.get(self.conn, voice_id)
        current = bool(rating and rating["fingerprint"] == fingerprint(spec))
        lines = [{"number": n, "text": text, "ready": self._sample_current(spec, n)}
                 for n, text in enumerate(self._lines(spec), start=1)]
        return {
            "voice_id": voice_id, "label": spec.label, "lines": lines,
            "can_verify": spec.engine != "placeholder",
            "rating": rating["score"] if current else None, "note": rating["note"] if current else "",
            "rating_outdated": bool(rating and not current),
            "verified_score": VERIFIED_SCORE,
            "verified": spec.verified or bool(current and rating["score"] >= VERIFIED_SCORE
                                              and spec.engine != "placeholder"),
        }

    def _sample_current(self, spec: VoiceSpec, number: int) -> bool:
        """A sample counts only when it was made by the voice as it is configured now."""
        path = self.sample_path(spec.id, number)
        mark = path.with_suffix(".fp")
        return path.is_file() and mark.is_file() and mark.read_text(encoding="utf-8").strip() == fingerprint(spec)

    # ---- make the samples -----------------------------------------------------------------

    def generate(self, voice_id: str, *, allow_credits: bool = False) -> dict:
        spec = self._spec(voice_id)
        lines = self._lines(spec)
        engine = self.registry.engine(voice_id)
        health = engine.health()
        if not health.available:
            raise VoiceTestError(f"The voice cannot run: {health.detail or 'it is not available'}.")
        if not self.processor.available():
            raise VoiceTestError("FFmpeg was not found on the server. Install it to hear voice tests.")
        estimate = getattr(engine, "estimate_credits", None)
        if estimate is not None and not allow_credits:
            cost = sum(int(estimate(text)) for text in lines)
            raise VoiceTestError(f"This voice is metered: the test would use about {cost} credits. "
                                 "Confirm to spend them.")
        compiled = self.pronunciation.compiled() if self.pronunciation is not None else None
        speech = SpeechPrep(spec.language, "phonetic", compiled)
        target = self._dir(voice_id)
        target.mkdir(parents=True, exist_ok=True)
        for number, text in enumerate(lines, start=1):
            made = synthesize_segment(engine, self.processor, text, spec.language, NEUTRAL, speech=speech)
            path = self.sample_path(voice_id, number)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(made.wav)
            tmp.replace(path)
            path.with_suffix(".fp").write_text(fingerprint(spec), encoding="utf-8")
        return self.state(voice_id)

    # ---- rate -------------------------------------------------------------------------------

    def rate(self, voice_id: str, score: int, note: str = "") -> dict:
        spec = self._spec(voice_id)
        if spec.engine == "placeholder":
            raise VoiceTestError("A placeholder tone is for development only and cannot be verified.")
        if not 1 <= score <= 5:
            raise VoiceTestError("The score must be from 1 to 5.")
        if not all(self._sample_current(spec, n) for n in range(1, len(self._lines(spec)) + 1)):
            raise VoiceTestError("Play the three test lines first; a voice can only be rated after it was heard.")
        ratings_repo.save(self.conn, voice_id, score, note.strip()[:300], fingerprint(spec))
        return self.state(voice_id)

    def clear_rating(self, voice_id: str) -> dict:
        self._spec(voice_id)
        ratings_repo.delete(self.conn, voice_id)
        return self.state(voice_id)
