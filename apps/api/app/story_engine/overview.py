"""What the story engine can tell about a story before it is analyzed (update plan v2, 10.5):
who speaks, how many lines, how long it is when read aloud, and the fewest scenes the approve gate will accept."""
from dataclasses import dataclass, field
from typing import List

from app.story_engine.clean import clean_story
from app.story_engine.planner import scene_floor, total_seconds
from app.story_engine.segmenter import segment


@dataclass(frozen=True)
class StoryOverview:
    mode: str = "prose"
    speakers: List[str] = field(default_factory=list)
    beats: int = 0
    natural_seconds: int = 0
    min_scenes: int = 0
    direction_problems: List[str] = field(default_factory=list)


def story_overview(raw: str, language: str) -> StoryOverview:
    segmented = segment(clean_story(raw), language)
    seconds = total_seconds(segmented.beats, language)
    return StoryOverview(
        mode=segmented.mode, speakers=list(segmented.speakers), beats=len(segmented.beats),
        natural_seconds=round(seconds), min_scenes=scene_floor(seconds, len(segmented.beats)),
        direction_problems=segmented.hint_problems(),
    )
