"""Request and response models for the Codespace endpoints."""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class CodespaceBusyOut(BaseModel):
    """Work that a stop would cut short or leave unattended."""

    local_renders: int
    github_renders: int
    batch_items: int


class CodespaceOut(BaseModel):
    available: bool  # False when this API is not running inside a Codespace
    name: Optional[str] = None
    can_stop: bool  # a token is set
    missing: List[str]  # settings still to be filled in, by environment variable name
    busy: CodespaceBusyOut
    url: str


class CodespaceStopIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Stop even though a render or a batch is running on this computer.
    force: bool = False


class CodespaceStopOut(BaseModel):
    stopping: bool
    name: str
    url: str
