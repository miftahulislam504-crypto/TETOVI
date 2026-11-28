"""Project templates API: save a project's setup, start new projects from it."""
import sqlite3
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response

from app.config import Settings, get_settings
from app.deps import get_audio_processor, get_db, get_rasterizer, get_voice_registry
from app.project_templates import TemplateConflictError, TemplateError, TemplateNotFoundError, TemplateService
from app.routers.render import _build_service
from app.schemas.template import (
    ProjectFromTemplateOut, SaveTemplateRequest, TemplateOut, UpdateTemplateRequest, UseTemplateRequest,
)
from app.tts.registry import VoiceRegistry
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

router = APIRouter(tags=["templates"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TemplateNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, TemplateConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


def _service(conn: sqlite3.Connection, settings: Settings, registry: VoiceRegistry, processor: AudioProcessor,
             rasterizer: FrameRasterizer) -> TemplateService:
    return TemplateService(conn, registry, _build_service(conn, settings, registry, processor, rasterizer))


@router.get("/templates", response_model=List[TemplateOut])
def list_templates(conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                   registry: VoiceRegistry = Depends(get_voice_registry),
                   processor: AudioProcessor = Depends(get_audio_processor),
                   rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """The built-in templates, then the ones saved from projects (newest first)."""
    return _service(conn, settings, registry, processor, rasterizer).list()


@router.post("/templates", response_model=TemplateOut, status_code=201)
def save_template(body: SaveTemplateRequest, conn: sqlite3.Connection = Depends(get_db),
                  settings: Settings = Depends(get_settings), registry: VoiceRegistry = Depends(get_voice_registry),
                  processor: AudioProcessor = Depends(get_audio_processor),
                  rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    try:
        return _service(conn, settings, registry, processor, rasterizer).create_from_project(
            body.project_id, body.name, body.description)
    except TemplateError as exc:
        raise _http_error(exc)


@router.put("/templates/{template_id}", response_model=TemplateOut)
def update_template(template_id: str, body: UpdateTemplateRequest, conn: sqlite3.Connection = Depends(get_db),
                    settings: Settings = Depends(get_settings), registry: VoiceRegistry = Depends(get_voice_registry),
                    processor: AudioProcessor = Depends(get_audio_processor),
                    rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """Rename a saved template or change its description. Its settings change by saving it again from a project."""
    try:
        return _service(conn, settings, registry, processor, rasterizer).update(template_id, body.name, body.description)
    except TemplateError as exc:
        raise _http_error(exc)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: str, conn: sqlite3.Connection = Depends(get_db),
                    settings: Settings = Depends(get_settings), registry: VoiceRegistry = Depends(get_voice_registry),
                    processor: AudioProcessor = Depends(get_audio_processor),
                    rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    try:
        _service(conn, settings, registry, processor, rasterizer).delete(template_id)
    except TemplateError as exc:
        raise _http_error(exc)
    return Response(status_code=204)


@router.post("/templates/{template_id}/projects", response_model=ProjectFromTemplateOut, status_code=201)
def use_template(template_id: str, body: UseTemplateRequest, conn: sqlite3.Connection = Depends(get_db),
                 settings: Settings = Depends(get_settings), registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """Create a project with the template's choices already made."""
    try:
        project, notes = _service(conn, settings, registry, processor, rasterizer).use(
            template_id, body.title, body.story_text, body.language.value if body.language else None)
    except TemplateError as exc:
        raise _http_error(exc)
    return {"project": project, "notes": notes}
