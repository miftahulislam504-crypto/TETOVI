"""Batch rendering API: render several projects one after another and watch them."""
import logging
import sqlite3
import threading
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.database import connect
from app.deps import get_audio_processor, get_db, get_rasterizer, get_voice_registry
from app.render_engine.batch import (
    BatchError, BatchInputError, BatchNothingToDoError, BatchNotFoundError, BatchService,
)
from app.render_engine.jobs import BATCH_JOBS, GITHUB_JOBS, JOBS
from app.render_engine.service import RenderBusyError, RenderNotReadyError, RenderServiceError, RenderSettingsError
from app.routers.render import _build_service, _start, _start_github
from app.schemas.batch import BatchOut, BatchSummaryOut, CreateBatchRequest
from app.tts.registry import VoiceRegistry
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

logger = logging.getLogger(__name__)
router = APIRouter(tags=["render-batches"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, BatchNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (BatchInputError, RenderSettingsError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, (BatchNothingToDoError, RenderNotReadyError, RenderBusyError)):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Batch failed: {exc}")


def _service(conn: sqlite3.Connection, settings: Settings, registry: VoiceRegistry, processor: AudioProcessor,
             rasterizer: FrameRasterizer) -> BatchService:
    return BatchService(conn, _build_service(conn, settings, registry, processor, rasterizer))


def _cancel_job(job_id: str) -> None:
    JOBS.cancel(job_id)
    GITHUB_JOBS.cancel(job_id)


def _drive(batch: dict, settings: Settings, registry: VoiceRegistry, processor: AudioProcessor,
           rasterizer: FrameRasterizer) -> None:
    """Hand a batch to a worker thread, which opens its own database connection."""
    batch_id, executor = batch["id"], batch["executor"]

    def start_job(job_id: str) -> None:
        (_start_github if executor == "github" else _start)(job_id, settings, registry, processor, rasterizer)

    def work(cancel: threading.Event) -> None:
        conn = connect(settings.database_path)
        try:
            _service(conn, settings, registry, processor, rasterizer).run(batch_id, start_job, _cancel_job)
        except Exception:  # run reports what happens to each item; this is a last resort
            logger.exception("Batch %s crashed", batch_id)
        finally:
            conn.close()

    BATCH_JOBS.submit(batch_id, work)


@router.post("/render-batches", response_model=BatchOut, status_code=202)
def create_batch(body: CreateBatchRequest, conn: sqlite3.Connection = Depends(get_db),
                 settings: Settings = Depends(get_settings), registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """Render the chosen projects one after another. A project that is not ready is skipped, with the reason."""
    service = _service(conn, settings, registry, processor, rasterizer)
    try:
        batch = service.create(body.project_ids, body.quality, body.executor, body.name)
    except (BatchError, RenderServiceError) as exc:
        raise _http_error(exc)
    _drive(batch, settings, registry, processor, rasterizer)
    return batch


@router.get("/render-batches", response_model=List[BatchSummaryOut])
def list_batches(conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                 registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    return _service(conn, settings, registry, processor, rasterizer).list()


@router.get("/render-batches/{batch_id}", response_model=BatchOut)
def get_batch(batch_id: str, conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
              registry: VoiceRegistry = Depends(get_voice_registry),
              processor: AudioProcessor = Depends(get_audio_processor),
              rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    try:
        return _service(conn, settings, registry, processor, rasterizer).get(batch_id)
    except BatchError as exc:
        raise _http_error(exc)


@router.post("/render-batches/{batch_id}/cancel", response_model=BatchOut)
def cancel_batch(batch_id: str, conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                 registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """Stop the batch: items not started are cancelled, and the render that is running is stopped."""
    try:
        batch = _service(conn, settings, registry, processor, rasterizer).cancel(batch_id)
    except BatchError as exc:
        raise _http_error(exc)
    for item in batch["items"]:
        if item["status"] == "running" and item["job_id"]:
            _cancel_job(item["job_id"])
    return batch


@router.post("/render-batches/{batch_id}/retry", response_model=BatchOut, status_code=202)
def retry_batch(batch_id: str, conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                registry: VoiceRegistry = Depends(get_voice_registry),
                processor: AudioProcessor = Depends(get_audio_processor),
                rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """A new batch of everything here that did not succeed."""
    service = _service(conn, settings, registry, processor, rasterizer)
    try:
        batch = service.retry(batch_id)
    except (BatchError, RenderServiceError) as exc:
        raise _http_error(exc)
    _drive(batch, settings, registry, processor, rasterizer)
    return batch
