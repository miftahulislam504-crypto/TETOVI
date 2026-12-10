"""The Scene Graph (update plan v2, 11.1, Appendix A): the one contract between a story and its pictures.

It is read from the storyboard, never stored, so it cannot go stale. Visual, voice and timeline all read the
same facts here. `uid` is the scene's id in a stable form and `order` is its place in the story; Phase 14
will let a scene be added, removed or moved by changing `order` only. The text is always copied from the
storyboard, never written by the language model.
"""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class SgLine(BaseModel):
    character_id: str
    text: str
    emotion: Optional[str] = None


class SgText(BaseModel):
    narration: str = ""
    dialogue: List[SgLine] = Field(default_factory=list)


class SgSetting(BaseModel):
    location: str                      # what the story asked for (a vocabulary id, or "unknown")
    location_art: Optional[str] = None  # the picture that draws it (a background id), None when there is none
    time_of_day: str
    weather: str
    indoor: bool = False
    backdrop_extra: List[str] = Field(default_factory=list)


class SgShot(BaseModel):
    type: str          # wide | medium | close_up
    camera: str
    duration_hint: float


class SgCharacter(BaseModel):
    id: str
    variant: str                 # age group
    pose: str                    # what the story asked for
    pose_art: str                # the pose that is drawn
    expression: str
    facing: str
    position: str                # left | center_left | center | center_right | right
    wardrobe: str


class SgProp(BaseModel):
    id: str
    slot: str                    # floor | wall | surface | background | sky
    state: Optional[str] = None  # for example the time a wall clock shows
    drawn_by: str                # prop | background | sky | none
    status: str                  # ok | review | unresolved


class SgOverlay(BaseModel):
    type: str
    icon: Optional[str] = None
    at: Optional[str] = None


class SceneGraph(BaseModel):
    uid: str
    order: int
    text: SgText
    setting: SgSetting
    shots: List[SgShot]
    characters: List[SgCharacter]
    props: List[SgProp]
    overlays: List[SgOverlay] = Field(default_factory=list)
    sfx: List[str] = Field(default_factory=list)
    music_mood: str = "none"
    emotion: str
    metaphor: Optional[str] = None
    confidence: Dict[str, float] = Field(default_factory=dict)
    status: str = "ok"           # the worst of the picture decisions: ok | review | unresolved
    flags: List[str] = Field(default_factory=list)


class SceneGraphOut(BaseModel):
    project_id: str
    scenes: List[SceneGraph]
