"""Timeline and render API: what the video will be, start a render, watch it, download it."""
import logging
import sqlite3
import threading
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse, StreamingResponse

from app.audio_http import RangeNotSatisfiable, iter_file_range, parse_byte_range
from app.config import Settings, get_settings
from app.database import connect
from app.deps import get_audio_processor, get_db, get_rasterizer, get_voice_registry
from app.render_engine.github_remote import resume_remote_job, run_remote_job
from app.render_engine.jobs import GITHUB_JOBS, JOBS
from app.render_engine.service import (
    EXPORT_FILES, RenderBusyError, RenderConfig, RenderJobNotFoundError, RenderNotReadyError, RenderService,
    RenderServiceError, RenderSettingsError,
)
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo
from app.schemas.render import (
    ExportFileOut, ExportsOut, RenderJobOut, RenderOverviewOut, RenderSettingsIn, StartRenderRequest,
)
from app.tts.registry import VoiceRegistry
from app.visual_engine.raster import FrameRasterizer
from app.visual_engine.service import VisualService
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.pronunciation import get_store as get_pronunciation_store
from app.voice_engine.service import VoiceService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["render"])


def _config(settings: Settings) -> RenderConfig:
    return RenderConfig(render_dir=settings.render_dir, exports_dir=settings.exports_dir, music_dir=settings.music_dir,
                        fonts_dir=settings.fonts_dir, ffmpeg=settings.ffmpeg_path, workers=settings.render_workers,
                        github=settings.github, sfx_dir=settings.sfx_dir)


def _build_service(conn: sqlite3.Connection, settings: Settings, registry: VoiceRegistry,
                   processor: AudioProcessor, rasterizer: FrameRasterizer) -> RenderService:
    voice = VoiceService(conn, registry, processor, settings.audio_dir,
                         pronunciation=get_pronunciation_store(settings.pronunciation_path))
    visual = VisualService(conn, settings.frames_dir, rasterizer)
    return RenderService(conn, voice, visual, _config(settings))


def get_render_service(conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                       registry: VoiceRegistry = Depends(get_voice_registry),
                       processor: AudioProcessor = Depends(get_audio_processor),
                       rasterizer: FrameRasterizer = Depends(get_rasterizer)) -> RenderService:
    return _build_service(conn, settings, registry, processor, rasterizer)


def _project_or_404(conn: sqlite3.Connection, project_id: str) -> dict:
    project = projects_repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (RenderNotReadyError, RenderBusyError)):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, RenderJobNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, RenderSettingsError):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Render failed: {exc}")


def _start(job_id: str, settings: Settings, registry: VoiceRegistry, processor: AudioProcessor,
           rasterizer: FrameRasterizer) -> None:
    """Hand a queued job to the worker thread, which opens its own database connection."""

    def work(cancel: threading.Event) -> None:
        conn = connect(settings.database_path)
        try:
            _build_service(conn, settings, registry, processor, rasterizer).run_job(job_id, cancel)
        except Exception:  # run_job reports its own failures; this is a last resort
            logger.exception("Render %s crashed", job_id)
        finally:
            conn.close()

    JOBS.submit(job_id, work)


def _start_github(job_id: str, settings: Settings, registry: VoiceRegistry, processor: AudioProcessor,
                  rasterizer: FrameRasterizer) -> None:
    """Hand a queued job to a GitHub worker thread (it mostly waits, so it has its own pool)."""

    def work(cancel: threading.Event) -> None:
        conn = connect(settings.database_path)
        try:
            run_remote_job(_build_service(conn, settings, registry, processor, rasterizer), job_id, cancel)
        except Exception:  # run_remote_job reports its own failures; this is a last resort
            logger.exception("GitHub render %s crashed", job_id)
        finally:
            conn.close()

    GITHUB_JOBS.submit(job_id, work)


def resume_github_jobs(settings: Settings) -> int:
    """After a restart, follow the jobs that were running on GitHub. Needs no voice or visual engine."""
    conn = connect(settings.database_path)
    try:
        jobs = renders_repo.remote_jobs(conn)
    finally:
        conn.close()

    def make(job_id: str):
        def work(cancel: threading.Event) -> None:
            db = connect(settings.database_path)
            try:
                resume_remote_job(RenderService(db, None, None, _config(settings)), job_id, cancel)
            except Exception:
                logger.exception("Following GitHub render %s crashed", job_id)
            finally:
                db.close()
        return work

    for job in jobs:
        GITHUB_JOBS.submit(job["id"], make(job["id"]))
    return len(jobs)


@router.get("/projects/{project_id}/render", response_model=RenderOverviewOut)
def get_render_overview(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                        service: RenderService = Depends(get_render_service)):
    """Whether a render is possible, the timeline it would use, the settings and the recent renders."""
    project = _project_or_404(conn, project_id)
    return service.overview(project)


@router.put("/projects/{project_id}/render/settings", response_model=RenderOverviewOut)
def put_render_settings(project_id: str, body: RenderSettingsIn, conn: sqlite3.Connection = Depends(get_db),
                        service: RenderService = Depends(get_render_service)):
    project = _project_or_404(conn, project_id)
    try:
        service.save_settings(project_id, body.model_dump(exclude_unset=True))
    except RenderServiceError as exc:
        raise _http_error(exc)
    return service.overview(project)


@router.post("/projects/{project_id}/render", response_model=RenderJobOut, status_code=202)
def start_render(project_id: str, body: Optional[StartRenderRequest] = None,
                 conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                 registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    body = body or StartRenderRequest()
    project = _project_or_404(conn, project_id)
    service = _build_service(conn, settings, registry, processor, rasterizer)
    try:
        job = service.create_job(project, body.quality, body.executor)
    except RenderServiceError as exc:
        raise _http_error(exc)
    (_start_github if body.executor == "github" else _start)(job["id"], settings, registry, processor, rasterizer)
    return service.job_out(job)


@router.get("/render-jobs/{job_id}", response_model=RenderJobOut)
def get_render_job(job_id: str, service: RenderService = Depends(get_render_service)):
    try:
        return service.job_out(service.get_job(job_id))
    except RenderServiceError as exc:
        raise _http_error(exc)


@router.get("/render-jobs/{job_id}/log", response_class=PlainTextResponse)
def get_render_log(job_id: str, service: RenderService = Depends(get_render_service)):
    try:
        return PlainTextResponse(service.log_text(job_id), headers={"Cache-Control": "no-cache"})
    except RenderServiceError as exc:
        raise _http_error(exc)


@router.post("/render-jobs/{job_id}/cancel", response_model=RenderJobOut)
def cancel_render(job_id: str, service: RenderService = Depends(get_render_service)):
    try:
        job = service.cancel(job_id)
    except RenderServiceError as exc:
        raise _http_error(exc)
    JOBS.cancel(job_id)
    GITHUB_JOBS.cancel(job_id)
    return service.job_out(job)


@router.post("/render-jobs/{job_id}/retry", response_model=RenderJobOut, status_code=202)
def retry_render(job_id: str, conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings),
                 registry: VoiceRegistry = Depends(get_voice_registry),
                 processor: AudioProcessor = Depends(get_audio_processor),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer)):
    """Render the project again with the same quality, using whatever the project is now."""
    service = _build_service(conn, settings, registry, processor, rasterizer)
    try:
        old = service.get_job(job_id)
        project = _project_or_404(conn, old["project_id"])
        job = service.create_job(project, old["quality"], old["executor"])
    except RenderServiceError as exc:
        raise _http_error(exc)
    (_start_github if old["executor"] == "github" else _start)(job["id"], settings, registry, processor, rasterizer)
    return service.job_out(job)


@router.get("/projects/{project_id}/exports", response_model=ExportsOut)
def list_exports(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                 service: RenderService = Depends(get_render_service)):
    """The files of the latest finished render."""
    project = _project_or_404(conn, project_id)
    latest = renders_repo.latest_success(conn, project_id)
    if latest is None:
        return ExportsOut()
    job = service.job_out(latest)
    current = service.is_current(project, latest)
    return ExportsOut(job_id=job["id"], is_current=current, files=[
        ExportFileOut(**f, url=f"/api/render-jobs/{job['id']}/files/{f['name']}") for f in job["files"]])


@router.get("/render-jobs/{job_id}/files/{name}")
def download_render_file(job_id: str, name: str, request: Request, download: bool = Query(False),
                         service: RenderService = Depends(get_render_service)):
    """A file of a finished render. Supports byte ranges, so the browser can seek in the video."""
    try:
        path = service.export_path(job_id, name)
    except RenderServiceError as exc:
        raise _http_error(exc)
    media_type = EXPORT_FILES[name][1]
    size = path.stat().st_size
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{name}"'
    try:
        byte_range = parse_byte_range(request.headers.get("range"), size)
    except RangeNotSatisfiable:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    if byte_range is None:
        return StreamingResponse(iter_file_range(path, 0, size - 1), media_type=media_type,
                                 headers={**headers, "Content-Length": str(size)})
    first, last = byte_range
    return StreamingResponse(iter_file_range(path, first, last), status_code=206, media_type=media_type,
                             headers={**headers, "Content-Range": f"bytes {first}-{last}/{size}",
                                      "Content-Length": str(last - first + 1)})
