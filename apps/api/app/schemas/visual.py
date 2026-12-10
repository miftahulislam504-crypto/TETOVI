"""Request and response models for the visual endpoints."""
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.project import JobOut
from app.schemas.story import CharacterId, SceneId


class CharacterChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: Optional[str] = None
    pose: Optional[str] = None
    facing: Optional[str] = None
    asset: Optional[str] = Field(default=None, max_length=32)  # id of an uploaded character image


class VisualChoicesIn(BaseModel):
    """Replaces all of a scene's visual choices; an omitted field is chosen automatically."""

    model_config = ConfigDict(extra="forbid")

    background: Optional[str] = Field(default=None, max_length=60)  # library id, or "custom:<asset id>"
    props: Optional[List[str]] = Field(default=None, max_length=3)
    weather: Optional[str] = None
    order: Optional[List[CharacterId]] = Field(default=None, max_length=12)  # left to right
    characters: Optional[Dict[CharacterId, CharacterChoiceIn]] = None


class AssetOut(BaseModel):
    id: str
    kind: str
    filename: str
    mime: str
    bytes: int
    version: str


class SceneBackgroundOut(BaseModel):
    id: str
    source: str  # auto | override | custom
    asset_id: Optional[str] = None
    label: str


class PropOut(BaseModel):
    id: str
    label: str


class SceneCharacterOut(BaseModel):
    id: str
    name: str
    expression: str
    pose: str
    facing: str
    asset_id: Optional[str] = None


class TransitionOut(BaseModel):
    type: str
    seconds: float


class ResolutionOut(BaseModel):
    """One picture decision of a scene (Phase 11): what was asked for, what is drawn, how sure we are."""
    model_config = ConfigDict(extra="allow")  # the resolver adds kind-specific details (draw, drawn_by, face ...)

    kind: str  # location | prop | pose | expression | metaphor
    wanted: str
    id: Optional[str] = None
    label: str
    confidence: float
    status: str  # ok | review | unresolved
    source: str
    reason: str = ""
    alternatives: List[dict] = Field(default_factory=list)
    character_id: Optional[str] = None


class SceneCoverageOut(BaseModel):
    status: str  # ok | review | unresolved: the worst of its items
    green: int
    yellow: int
    red: int
    v2: bool  # false: the scene has no director tags, so every item is a keyword guess
    items: List[ResolutionOut]


class CoverageOut(BaseModel):
    scenes: int
    green: int  # scenes whose pictures are all sure
    yellow: int
    red: int  # scenes with something that has no picture
    kit: dict  # for each vocabulary kind: how many ids have their own picture, a close one, or none


class SceneVisualOut(BaseModel):
    scene_id: str
    title: str
    status: str  # pending | ready | stale | failed
    error: Optional[str] = None
    version: str
    template: str
    background: SceneBackgroundOut
    props: List[PropOut]
    weather: str
    characters: List[SceneCharacterOut]
    camera: str
    duration_seconds: float
    transition_in: TransitionOut
    transition_out: TransitionOut
    overrides: dict = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)
    has_png: bool
    coverage: Optional[SceneCoverageOut] = None


class CharacterLookOut(BaseModel):
    id: str
    name: str
    profile: dict  # the look read from the Character Bible


class VisualStateOut(BaseModel):
    ready: bool
    png_available: bool
    catalog: dict
    characters: List[CharacterLookOut]
    assets: List[AssetOut]
    scenes: List[SceneVisualOut]
    coverage: Optional[CoverageOut] = None


class GenerateVisualRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: Optional[SceneId] = None  # omit to generate every scene
    force: bool = False


class SceneFailureOut(BaseModel):
    scene_id: str
    error: str


class GenerateVisualResponse(BaseModel):
    state: VisualStateOut
    job: JobOut
    attempted: int
    generated: int
    failures: List[SceneFailureOut] = Field(default_factory=list)
