"""Request and response models for the timeline and render endpoints."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class RenderSettingsIn(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    subtitles: Optional[Literal["off", "burned", "soft", "both"]] = None
    music: Optional[Literal["off", "generated", "file"]] = None
    music_file: Optional[str] = Field(default=None, max_length=200)
    music_volume: Optional[float] = Field(default=None, ge=0, le=1)
    ambience: Optional[bool] = None
    ambience_volume: Optional[float] = Field(default=None, ge=0, le=1)
    character_motion: Optional[Literal["full", "basic"]] = None


class RenderSettingsOut(BaseModel):
    subtitles: str
    music: str
    music_file: Optional[str] = None
    music_volume: float
    ambience: bool
    ambience_volume: float
    character_motion: str = "full"


class StartRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quality: Literal["preview", "standard", "final"] = "final"
    executor: Literal["local", "github"] = "local"


class CheckOut(BaseModel):
    key: str
    ok: bool
    message: str


class QualityOut(BaseModel):
    id: str
    label: str
    fps: int
    width: int
    height: int


class RenderFileOut(BaseModel):
    name: str
    kind: str
    bytes: int
    media_type: str


class RenderVideoOut(BaseModel):
    width: int
    height: int
    fps: int
    duration_seconds: float
    subtitles: str
    bytes: int


class RenderJobOut(BaseModel):
    id: str
    project_id: str
    status: str
    stage: str
    progress: float
    quality: str
    error: Optional[str] = None
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    executor: str
    cancel_requested: bool
    render_hash: str
    files: List[RenderFileOut] = []
    video: Optional[RenderVideoOut] = None
    github_run_url: Optional[str] = None


class GitHubSummaryOut(BaseModel):
    configured: bool
    repo: Optional[str] = None
    workflow: str
    ref: str
    missing: List[str]
    callbacks: bool
    ready: bool  # a render on GitHub could start now


class RenderOverviewOut(BaseModel):
    ready: bool
    checks: List[CheckOut]
    warnings: List[str]
    github: GitHubSummaryOut
    settings: RenderSettingsOut
    music_files: List[str]
    ambience_labels: Dict[str, str]
    qualities: List[QualityOut]
    default_quality: str
    timeline: Optional[Dict[str, Any]] = None  # see timeline_engine/timeline.py for the shape
    render_hash: Optional[str] = None
    active_job: Optional[RenderJobOut] = None
    latest_render: Optional[RenderJobOut] = None
    latest_is_current: bool
    jobs: List[RenderJobOut]


class ExportFileOut(BaseModel):
    name: str
    kind: str
    bytes: int
    media_type: str
    url: str


class ExportsOut(BaseModel):
    job_id: Optional[str] = None
    is_current: bool = False
    files: List[ExportFileOut] = []


class GitHubCheckOut(BaseModel):
    ok: bool
    checks: List[CheckOut]


class GitHubCallbackIn(BaseModel):
    """What the runner reports. Only a progress bar and a log line can be changed by it."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=40)
    stage: Optional[str] = Field(default=None, max_length=40)
    progress: Optional[float] = Field(default=None, ge=0, le=1)
    message: Optional[str] = Field(default=None, max_length=500)


class GitHubCallbackOut(BaseModel):
    accepted: bool
