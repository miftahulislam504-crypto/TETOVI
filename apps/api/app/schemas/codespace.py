"""Request and response models for stopping the Codespace."""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class CodespaceStatusOut(BaseModel):
    in_codespace: bool          # False everywhere except inside a Codespace: the page shows no button
    name: Optional[str] = None
    can_stop: bool              # in a Codespace, and the token is set
    missing: List[str] = []     # settings still to fill in, by environment variable name
    message: str = ""           # what to do about the missing settings
    busy: List[str] = []        # what stopping now would lose


class CodespaceStopIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False         # stop even though work would be lost


class CodespaceStopOut(BaseModel):
    stopping: bool
    name: str
