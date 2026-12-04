"""Who says each line (update plan v2, 10.2). Code first; the language model is asked only for what is left.

In order: the name written before the colon (script mode); the name in the tag phrase around the
speech ("রাফি কিছুক্ষণ চুপ থেকে বলল,"); two people taking turns. A line that is still unresolved goes to the
director's call for that scene; if the model cannot say either, it belongs to `unknown_speaker`, which
is shown as a problem to fix. A line is never given to a guessed person.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from app.story_engine.segmenter import Beat, Segmented
from app.story_engine.textutil import compare_key

UNKNOWN_SPEAKER = "unknown_speaker"
_LOOKBACK = 6  # how many beats back to look for the other person in a conversation


@dataclass(frozen=True)
class Named:
    """What speaker resolution needs to know about a character."""
    id: str
    name_bn: str
    name_en: str = ""


@dataclass(frozen=True)
class Resolution:
    character_id: Optional[str]    # None: not known yet
    source: str                    # label | tag | alternation | model | none


def _matches(token: str, character: Named) -> bool:
    key = compare_key(token)
    if not key:
        return False
    for name in (character.name_bn, character.name_en):
        name_key = compare_key(name)
        if len(name_key) < 2:
            continue
        if key == name_key or key.startswith(name_key):  # "রাফির", "রাফিকে" start with the name
            return True
    return False


def match_label(label: str, characters: Sequence[Named]) -> Optional[str]:
    key = compare_key(label)
    for character in characters:
        if key and key in (compare_key(character.name_bn), compare_key(character.name_en)):
            return character.id
    for character in characters:
        if _matches(label, character):
            return character.id
    return None


def match_tokens(tokens: Sequence[str], characters: Sequence[Named]) -> Optional[str]:
    """The first character named among the words of a tag phrase. Earlier words win ("রাফি ... বলল")."""
    for token in tokens:
        for character in characters:
            if _matches(token, character):
                return character.id
    return None


def resolve_speakers(segmented: Segmented, characters: Sequence[Named]) -> Dict[str, Resolution]:
    """A Resolution for every dialogue beat, by beat uid."""
    result: Dict[str, Resolution] = {}
    beats = segmented.beats
    speech_ids = [c.id for c in characters]

    for index, beat in enumerate(beats):
        if not beat.is_speech:
            continue
        found: Optional[str] = None
        source = "none"
        if beat.speaker:
            found, source = match_label(beat.speaker, characters), "label"
        elif beat.speaker_tokens:
            found, source = match_tokens(beat.speaker_tokens, characters), "tag"
        if found is None:
            found = _alternate(beats, index, result, speech_ids)
            source = "alternation" if found else "none"
        result[beat.uid] = Resolution(found, source if found else "none")
    return result


def _alternate(beats: List[Beat], index: int, resolved: Dict[str, Resolution], character_ids: List[str]) -> Optional[str]:
    """Two people taking turns: the line nobody tagged belongs to the other speaker of the exchange."""
    recent: List[str] = []
    for back in range(index - 1, max(-1, index - 1 - _LOOKBACK), -1):
        beat = beats[back]
        if not beat.is_speech:
            continue
        found = resolved.get(beat.uid)
        if found and found.character_id:
            recent.append(found.character_id)
    if not recent:
        return None
    previous = recent[0]
    others = [c for c in dict.fromkeys(recent) if c != previous]
    if others:
        return others[0]
    if len(character_ids) == 2 and previous in character_ids:
        return next(c for c in character_ids if c != previous)
    return None
