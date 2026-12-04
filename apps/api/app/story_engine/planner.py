"""Group beats into scenes and plan their length (update plan v2, 10.5). Plain code.

A scene is a few beats that stay in one place for about six seconds. Packing is by length and by the
writer's paragraphs; the model is not asked where to cut. Two rules keep the sound in the writer's
order: a list of beats (the four questions) is never split, and narration is never put after dialogue
inside one scene (a scene plays its narration first, then its dialogue).

`SCENE_FLOOR_SECONDS` is the line the approve gate uses: a story that is much longer than
`floor x seconds` was probably squeezed into too few scenes (the two-scene storyboard of a 28-paragraph story).
"""
import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from app.story_engine.clean import DEFAULT_CHARS_PER_SECOND, SPOKEN_CHARS_PER_SECOND
from app.story_engine.hints import STICKY_KEYS, Hint
from app.story_engine.segmenter import Beat

TARGET_SCENE_SECONDS = 6.0       # the aim; the plan asks for at least ceil(length / 6)
MIN_SCENE_SECONDS = 2.5
PARAGRAPH_BREAK_SECONDS = 3.0    # a new paragraph starts a new scene once the scene is this long
MAX_BEATS_PER_SCENE = 5
MAX_SCENES = 60                  # the Story schema's limit
BEAT_PAUSE_SECONDS = 0.35
SCENE_FLOOR_SECONDS = 10.0       # the gate's floor: ceil(length / 10), never more than the number of beats
LONG_STORY_SECONDS = 720         # about 12 minutes read aloud; beyond this the scenes cannot all be short


@dataclass
class ScenePlan:
    index: int                    # 1-based
    beats: List[Beat]
    seconds: float
    hints: List[Hint] = field(default_factory=list)

    @property
    def beat_uids(self) -> List[str]:
        return [b.uid for b in self.beats]


def beat_seconds(beat: Beat, language: str, chars_per_second: Optional[float] = None) -> float:
    rate = chars_per_second or SPOKEN_CHARS_PER_SECOND.get(language, DEFAULT_CHARS_PER_SECOND)
    letters = sum(1 for ch in beat.text if not ch.isspace())
    return letters / rate + BEAT_PAUSE_SECONDS


def total_seconds(beats: Sequence[Beat], language: str, chars_per_second: Optional[float] = None) -> float:
    return sum(beat_seconds(b, language, chars_per_second) for b in beats)


def scene_floor(seconds: float, beat_count: int) -> int:
    """The fewest scenes the gate accepts for a story of this length."""
    if beat_count <= 0:
        return 0
    return max(1, min(beat_count, math.ceil(seconds / SCENE_FLOOR_SECONDS)))


MAX_LIST_BEATS = 8   # a list this long is cut in runs: a scene must stay inside the Story schema's limits
MAX_NARRATION_CHARS = 1900   # the Story schema allows 2000 characters of narration in a scene
MAX_DIALOGUE_LINES = 40


class StoryTooLongError(Exception):
    """The story cannot be cut into the 60 scenes a storyboard may have. The message says what to do."""


def _units(beats: Sequence[Beat]) -> List[List[Beat]]:
    units: List[List[Beat]] = []
    for beat in beats:
        if (units and beat.cluster is not None and units[-1][0].cluster == beat.cluster
                and len(units[-1]) < MAX_LIST_BEATS):
            units[-1].append(beat)
        else:
            units.append([beat])
    return units


def _starts_new_place(unit: List[Beat]) -> bool:
    return any(h.key in STICKY_KEYS for b in unit for h in b.hints)


def _pack(units: List[List[Beat]], language: str, target: float, rate: Optional[float],
          max_beats: int = MAX_BEATS_PER_SCENE) -> List[List[Beat]]:
    scenes: List[List[Beat]] = []
    current: List[Beat] = []
    current_seconds = 0.0
    scale = target / TARGET_SCENE_SECONDS  # a very long story gets longer scenes all round, not only a longer target
    for unit in units:
        unit_seconds = total_seconds(unit, language, rate)
        if current:
            has_dialogue = any(b.is_speech for b in current)
            narration_after_speech = has_dialogue and any(not b.is_speech for b in unit)
            new_paragraph = unit[0].paragraph != current[-1].paragraph
            narration_chars = sum(len(b.text) + 1 for b in current + unit if not b.is_speech)
            lines = sum(1 for b in current + unit if b.is_speech)
            if (narration_after_speech
                    or _starts_new_place(unit)
                    or len(current) + len(unit) > max_beats
                    or narration_chars > MAX_NARRATION_CHARS or lines > MAX_DIALOGUE_LINES
                    or (current_seconds + unit_seconds > target and current_seconds >= MIN_SCENE_SECONDS * scale)
                    or (new_paragraph and current_seconds >= PARAGRAPH_BREAK_SECONDS * scale)):
                scenes.append(current)
                current, current_seconds = [], 0.0
        current.extend(unit)
        current_seconds += unit_seconds
    if current:
        scenes.append(current)
    return scenes


def _split_longest(scenes: List[List[Beat]], language: str, rate: Optional[float]) -> bool:
    """Split the longest scene that can be split without breaking a list or the narration-then-dialogue order."""
    order = sorted(range(len(scenes)), key=lambda i: -total_seconds(scenes[i], language, rate))
    for i in order:
        beats = scenes[i]
        cuts = [k for k in range(1, len(beats))
                if not (beats[k].cluster is not None and beats[k].cluster == beats[k - 1].cluster)]
        if not cuts:
            continue
        half = total_seconds(beats, language, rate) / 2
        best = min(cuts, key=lambda k: abs(total_seconds(beats[:k], language, rate) - half))
        scenes[i:i + 1] = [beats[:best], beats[best:]]
        return True
    return False


def plan_scenes(beats: Sequence[Beat], language: str = "bn", *, chars_per_second: Optional[float] = None,
                max_scenes: int = MAX_SCENES) -> List[ScenePlan]:
    """Scenes for these beats, in order. Every beat is in exactly one scene."""
    if not beats:
        return []
    units = _units(beats)
    total = total_seconds(beats, language, chars_per_second)
    target = TARGET_SCENE_SECONDS
    scenes = _pack(units, language, target, chars_per_second)
    max_beats = MAX_BEATS_PER_SCENE
    for _ in range(30):  # a very long story: longer scenes, with more beats, rather than more than the schema allows
        if len(scenes) <= max_scenes:
            break
        target *= 1.25
        max_beats = max(max_beats, math.ceil(len(beats) / max_scenes) + 1)
        scenes = _pack(units, language, target, chars_per_second, max_beats)
    if len(scenes) > max_scenes:
        raise StoryTooLongError(
            f"This story is about {total / 60:.0f} minutes long when read aloud and cannot be cut into at most "
            f"{max_scenes} scenes. Split it into two or more parts and make one video for each.")
    wanted = min(len(beats), max(1, math.ceil(total / TARGET_SCENE_SECONDS)), max_scenes)
    while len(scenes) < wanted and _split_longest(scenes, language, chars_per_second):
        pass
    plans = []
    for number, group in enumerate(scenes, 1):
        hints = [h for b in group for h in b.hints]
        plans.append(ScenePlan(number, list(group), total_seconds(group, language, chars_per_second), hints))
    return plans
