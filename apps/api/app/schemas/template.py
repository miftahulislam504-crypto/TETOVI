"""Request and response models for project templates."""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.project import AspectRatio, ProjectOut
from app.schemas.render import RenderSettingsOut
from app.schemas.story import Language


class TemplateOut(BaseModel):
    id: str
    name: str
    description: str
    builtin: bool
    created_at: Optional[str] = None
    language: Optional[Language] = None  # None: chosen when the template is used
    aspect_ratio: AspectRatio
    target_duration_seconds: Optional[int] = None
    voice_id: Optional[str] = None
    render_settings: RenderSettingsOut
    emotion_model: str


class SaveTemplateRequest(BaseModel):
    """Save the setup of a project as a template."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)


class UpdateTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=300)


class UseTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    story_text: str = Field(min_length=1, max_length=50000)
    language: Optional[Language] = None  # needed when the template leaves the language open


class ProjectFromTemplateOut(BaseModel):
    project: ProjectOut
    notes: List[str] = Field(default_factory=list)  # anything in the template that could not be applied
