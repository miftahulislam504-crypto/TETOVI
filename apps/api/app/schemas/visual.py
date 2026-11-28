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
