"""Request and response models for render batches."""
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.render import RenderJobOut


class CreateBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    project_ids: List[str] = Field(min_length=1, max_length=50)
    quality: Literal["preview", "standard", "final"] = "final"
    executor: Literal["local", "github"] = "local"
    name: Optional[str] = Field(default=None, max_length=100)


class BatchCountsOut(BaseModel):
    queued: int
    running: int
    succeeded: int
    failed: int
    cancelled: int
    skipped: int  # not ready when the batch was made; the reason is on the item


class BatchItemOut(BaseModel):
    position: int
    project_id: str
    project_title: str
    status: str  # queued | running | succeeded | failed | cancelled | skipped
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    job_id: Optional[str] = None
    job: Optional[RenderJobOut] = None  # filled in when one batch is read, not in the list


class BatchSummaryOut(BaseModel):
    id: str
    name: str
    quality: str
    executor: str
    status: str  # queued | running | succeeded | partial | failed | cancelled
    created_at: str
    cancel_requested: bool
    total: int
    counts: BatchCountsOut
    progress: float  # 0 to 1 over all items


class BatchOut(BatchSummaryOut):
    items: List[BatchItemOut]
