"""Request and response models for projects and generation jobs."""
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.story import Language, Story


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
    status: str
    attempts: int
    error: Optional[str] = None
    created_at: str
    finished_at: Optional[str] = None


class AnalyzeStoryResponse(BaseModel):
    storyboard: Story
    job: JobOut
    # Problems the model did not fix after retrying; the user can correct them in the editor.
    warnings: List[str] = Field(default_factory=list)
