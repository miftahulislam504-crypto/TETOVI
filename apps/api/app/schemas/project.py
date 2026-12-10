"""Request and response models for projects and generation jobs."""
from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.story import Language, SceneId, Story


class AspectRatio(str, Enum):
    WIDE = "16:9"
    VERTICAL = "9:16"
    SQUARE = "1:1"


class ProjectCreate(BaseModel):
    """Body for POST (create) and PUT (replace) /projects."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    story_text: str = Field(min_length=1, max_length=50000)
    language: Language
    aspect_ratio: AspectRatio = AspectRatio.WIDE
    target_duration_seconds: Optional[int] = Field(default=None, ge=5, le=3600)
    voice_id: Optional[str] = Field(default=None, max_length=100)


class ProjectSummary(BaseModel):
    id: str
    title: str
    language: Language
    aspect_ratio: AspectRatio
    status: str
    created_at: str
    updated_at: str


class ProjectOut(ProjectSummary):
    story_text: str
    target_duration_seconds: Optional[int] = None
    voice_id: Optional[str] = None
    storyboard: Optional[Story] = None


class JobOut(BaseModel):
    id: str
    project_id: str
    kind: str
    # queued, running, succeeded, failed or cancelled
    status: str
    attempts: int
    error: Optional[str] = None
    created_at: str
    finished_at: Optional[str] = None
    # How far a background job has got, for the page to show.
    stage: str = ""
    progress: float = 0.0
    message: str = ""
    cancel_requested: bool = False
    # Problems the model did not fix after retrying; the user can correct them in the editor.
    warnings: List[str] = Field(default_factory=list)


class AnalyzeStartResponse(BaseModel):
    """The analysis runs in the background; poll GET /generation-jobs/{job_id}."""

    job_id: str
    job: JobOut


class StoryStatsOut(BaseModel):
    paragraphs: int
    characters: int
    # A rough length when read aloud. It is an estimate; the real length comes from the voice.
    estimated_seconds: int
    title: Optional[str] = None
    removed: List[str] = Field(default_factory=list)
    # Phase 10: what the story engine reads from the text before any model is asked.
    mode: str = "prose"                      # "script" when lines start with a name and a colon
    speakers: List[str] = Field(default_factory=list)
    beats: int = 0                           # sentences and spoken lines
    natural_seconds: int = 0                 # at a natural pace; the length the storyboard will have
    min_scenes: int = 0                      # the fewest scenes the approve gate accepts
    direction_problems: List[str] = Field(default_factory=list)  # [..] directions that are not understood


class StoryboardCheckOut(BaseModel):
    """Whether the storyboard may be approved, and if not, why."""

    ok: bool
    problems: List[str] = Field(default_factory=list)


class ApproveBody(BaseModel):
    """`accept_problems` approves a storyboard that still has problems, knowing what they are."""

    model_config = ConfigDict(extra="forbid")

    accept_problems: bool = False


class NewSceneBody(BaseModel):
    """A scene the person adds by hand (Phase 14). The words are theirs: the program writes none of them."""

    model_config = ConfigDict(extra="forbid")

    narration: str = Field(min_length=1, max_length=2000)
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    after: Optional[SceneId] = None  # the scene it goes after; none puts it at the end


class MoveSceneBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal["up", "down"]
