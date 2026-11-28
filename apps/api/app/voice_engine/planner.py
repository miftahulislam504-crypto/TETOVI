"""Story JSON to a list of speakable segments.

Works on the stored storyboard dict, so it needs no schema classes. A scene's narration is
spoken first, then its dialogue lines in order (the Story JSON does not say how they
interleave). Narration is spoken by the project's voice. A line of dialogue is spoken by its
character's own voice when the cast gives one (Phase 7), and by the project's voice otherwise.
"""
import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional

from app.tts.base import Direction
from app.voice_engine.emotion import Prosody, clean_overrides
from app.voice_engine.emotion_model import DEFAULT_MODEL, Line, direct
from app.voice_engine.text import normalize_text

NARRATOR = "narrator"
HASH_VERSION = 1


@dataclass(frozen=True)
class SegmentPlan:
    id: str
    scene_id: str
    position: int  # 1-based inside the scene
    kind: str  # "narration" | "dialogue"
    speaker_id: str
    text: str  # normalized for speech
    emotion: str
    voice_id: str
    prosody: Prosody
    overrides: Dict[str, float] = field(default_factory=dict)
    # Changes whenever the audio itself would change. Pauses are left out: they only
    # affect the scene mix, which is cheap to rebuild.
    audio_hash: str = ""
    # Set only for a voice that acts emotion itself (Phase 8): what it is asked to perform.
    direction: Optional[Direction] = None


def segment_id(scene_id: str, position: int) -> str:
    return f"{scene_id}-s{position:02d}"


def compute_audio_hash(text: str, voice_id: str, prosody: Prosody, direction: Optional[Direction] = None) -> str:
    payload = {
        "v": HASH_VERSION, "text": text, "voice": voice_id,
        "speed": round(prosody.speed, 3), "pitch": round(prosody.pitch, 3),
        "gain": round(prosody.gain_db, 3), "gap": round(prosody.sentence_gap, 3),
    }
    if direction is not None:  # left out otherwise, so the hash of every earlier voice is unchanged
        payload["direction"] = [direction.emotion, round(direction.intensity, 3)]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def build_plan(storyboard: dict, voice_id: str, overrides: Optional[Dict[str, dict]] = None,
               character_voices: Optional[Dict[str, str]] = None, *, emotion_model: str = DEFAULT_MODEL,
               native_voices: FrozenSet[str] = frozenset()) -> List[SegmentPlan]:
    """One plan entry per speakable piece of the storyboard, in playing order.

    `character_voices` maps a character id to the voice that speaks that character's dialogue.
    `emotion_model` is how emotion is performed (see emotion_model.py); `native_voices` are the
    voice ids that act emotion themselves.
    """
    language = storyboard.get("language", "en")
    overrides = overrides or {}
    character_voices = character_voices or {}
    pending = []  # (id, scene_id, position, kind, speaker, text, emotion, voice, chosen overrides)
    for scene in storyboard.get("scenes", []):
        scene_id = scene["id"]
        pieces = []
        if scene.get("narration"):
            pieces.append(("narration", NARRATOR, scene["narration"], scene["emotion"]))
        for line in scene.get("dialogue", []):
            pieces.append(("dialogue", line["character_id"], line["text"], line.get("emotion", "neutral")))
        position = 0
        for kind, speaker, raw_text, emotion in pieces:
            text = normalize_text(raw_text, language)
            if not text:
                continue
            position += 1
            sid = segment_id(scene_id, position)
            speaking_voice = (character_voices.get(speaker) or voice_id) if kind == "dialogue" else voice_id
            pending.append((sid, scene_id, position, kind, speaker, text, emotion, speaking_voice,
                            clean_overrides(overrides.get(sid))))
    deliveries = direct([Line(scene_id=item[1], text=item[5], emotion=item[6], overrides=item[8],
                              native=item[7] in native_voices) for item in pending], emotion_model)
    plan: List[SegmentPlan] = []
    for (sid, scene_id, position, kind, speaker, text, emotion, speaking_voice, chosen), delivery in zip(pending, deliveries):
        plan.append(SegmentPlan(
            id=sid, scene_id=scene_id, position=position, kind=kind, speaker_id=speaker,
            text=text, emotion=emotion, voice_id=speaking_voice, prosody=delivery.prosody, overrides=chosen,
            audio_hash=compute_audio_hash(text, speaking_voice, delivery.prosody, delivery.direction),
            direction=delivery.direction,
        ))
    return plan
