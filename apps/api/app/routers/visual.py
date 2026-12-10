"""Visual Studio API: frames for each scene, choices, replacement images, motion data."""
import logging
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.config import Settings, get_settings
from app.deps import get_db, get_rasterizer
from app.repositories import projects as repo
from app.schemas.scene_graph import SceneGraphOut
from app.schemas.visual import (
    AssetOut, GenerateVisualRequest, GenerateVisualResponse, VisualChoicesIn, VisualStateOut,
)
from app.visual_engine.composer import VisualInputError
from app.visual_engine.raster import FrameRasterizer
from app.visual_engine.service import (
    AssetError, AssetNotFoundError, SceneNotFoundError, VisualError, VisualNotReadyError, VisualService,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["visual"])

JOB_GENERATE_VISUALS = "generate_visuals"

# Frames are drawn by this server, but they are shown in a browser: if one is opened on its
# own, these headers stop it from running anything.
_SAFE_IMAGE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
}


def _service(conn: sqlite3.Connection, rasterizer: FrameRasterizer, settings: Settings) -> VisualService:
    return VisualService(conn, settings.frames_dir, rasterizer)


def _project_or_404(conn: sqlite3.Connection, project_id: str) -> dict:
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, VisualNotReadyError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (SceneNotFoundError, AssetNotFoundError)):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (AssetError, VisualInputError)):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Visual generation failed: {exc}")


@router.get("/projects/{project_id}/visual", response_model=VisualStateOut)
def get_visual_state(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                     rasterizer: FrameRasterizer = Depends(get_rasterizer),
                     settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    try:
        return _service(conn, rasterizer, settings).state(project)
    except VisualError as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/scene-graph", response_model=SceneGraphOut)
def get_scene_graph(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                    rasterizer: FrameRasterizer = Depends(get_rasterizer),
                    settings: Settings = Depends(get_settings)):
    """The Scene Graph (Appendix A of the update plan): every scene's place, people, props and confidence."""
    project = _project_or_404(conn, project_id)
    try:
        return {"project_id": project_id, "scenes": _service(conn, rasterizer, settings).scene_graphs(project)}
    except VisualError as exc:
        raise _http_error(exc)


@router.post("/projects/{project_id}/visual/generate", response_model=GenerateVisualResponse)
def generate_visuals(project_id: str, body: Optional[GenerateVisualRequest] = None,
                     conn: sqlite3.Connection = Depends(get_db),
                     rasterizer: FrameRasterizer = Depends(get_rasterizer),
                     settings: Settings = Depends(get_settings)):
    """Write the frame files for one scene or all. Only scenes that are missing, outdated or
    failed are drawn unless `force` is set."""
    body = body or GenerateVisualRequest()
    project = _project_or_404(conn, project_id)
    service = _service(conn, rasterizer, settings)
    job = repo.create_job(conn, project_id, JOB_GENERATE_VISUALS)
    try:
        result = service.generate(project, scene_id=body.scene_id, force=body.force)
    except VisualError as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=0, error=str(exc))
        raise _http_error(exc)
    failed = len(result["failures"])
    job = repo.finish_job(
        conn, job["id"], status="failed" if failed else "succeeded", attempts=result["attempted"],
        error=f"{failed} scene(s) failed: " + "; ".join(f["error"] for f in result["failures"][:3]) if failed else None,
    )
    return {"state": service.state(project), "job": job, **result}


@router.put("/projects/{project_id}/visual/scenes/{scene_id}", response_model=VisualStateOut)
def set_scene_choices(project_id: str, scene_id: str, body: VisualChoicesIn,
                      conn: sqlite3.Connection = Depends(get_db),
                      rasterizer: FrameRasterizer = Depends(get_rasterizer),
                      settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    service = _service(conn, rasterizer, settings)
    try:
        service.set_overrides(project, scene_id, body.model_dump(exclude_none=True))
        return service.state(project)
    except (VisualError, VisualInputError) as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/visual/scenes/{scene_id}/composition")
def get_composition(project_id: str, scene_id: str, conn: sqlite3.Connection = Depends(get_db),
                    rasterizer: FrameRasterizer = Depends(get_rasterizer),
                    settings: Settings = Depends(get_settings)):
    """The composition and motion plan of a scene: the data Phase 5 renders from."""
    project = _project_or_404(conn, project_id)
    try:
        return _service(conn, rasterizer, settings).composition(project, scene_id)
    except VisualError as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/visual/scenes/{scene_id}/frame.svg")
def get_frame_svg(project_id: str, scene_id: str,
                  progress: float = Query(0.0, ge=0.0, le=1.0),
                  animated: bool = Query(False),
                  conn: sqlite3.Connection = Depends(get_db),
                  rasterizer: FrameRasterizer = Depends(get_rasterizer),
                  settings: Settings = Depends(get_settings)):
    """The scene as it is now. `progress` 0 is the start frame and 1 the end frame of the
    camera move; `animated` returns a looping preview instead."""
    project = _project_or_404(conn, project_id)
    try:
        svg = _service(conn, rasterizer, settings).frame_svg(project, scene_id, progress=progress, animated=animated)
    except VisualError as exc:
        raise _http_error(exc)
    return Response(content=svg, media_type="image/svg+xml", headers=_SAFE_IMAGE_HEADERS)


@router.get("/projects/{project_id}/visual/scenes/{scene_id}/frame.png")
def get_frame_png(project_id: str, scene_id: str, conn: sqlite3.Connection = Depends(get_db),
                  rasterizer: FrameRasterizer = Depends(get_rasterizer),
                  settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    try:
        path = _service(conn, rasterizer, settings).stored_frame(project, scene_id, "png")
    except VisualError as exc:
        raise _http_error(exc)
    if path is None:
        raise HTTPException(status_code=409, detail="No current PNG for this scene. Generate its frame first.")
    return Response(content=path.read_bytes(), media_type="image/png", headers=_SAFE_IMAGE_HEADERS)


@router.put("/projects/{project_id}/visual/assets", response_model=AssetOut)
async def upload_asset(project_id: str, request: Request, kind: str = Query(...),
                       filename: str = Query("image"), conn: sqlite3.Connection = Depends(get_db),
                       rasterizer: FrameRasterizer = Depends(get_rasterizer),
                       settings: Settings = Depends(get_settings)):
    """Upload a PNG, JPEG or WebP image as the raw request body. `kind` is 'background' or 'character'."""
    _project_or_404(conn, project_id)
    data = await request.body()
    try:
        return _service(conn, rasterizer, settings).add_asset(project_id, kind, filename, data)
    except VisualError as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/visual/assets/{asset_id}")
def get_asset(project_id: str, asset_id: str, conn: sqlite3.Connection = Depends(get_db),
              rasterizer: FrameRasterizer = Depends(get_rasterizer),
              settings: Settings = Depends(get_settings)):
    _project_or_404(conn, project_id)
    try:
        path, mime = _service(conn, rasterizer, settings).asset_file(project_id, asset_id)
    except VisualError as exc:
        raise _http_error(exc)
    return Response(content=path.read_bytes(), media_type=mime, headers=_SAFE_IMAGE_HEADERS)


@router.delete("/projects/{project_id}/visual/assets/{asset_id}", status_code=204)
def delete_asset(project_id: str, asset_id: str, conn: sqlite3.Connection = Depends(get_db),
                 rasterizer: FrameRasterizer = Depends(get_rasterizer),
                 settings: Settings = Depends(get_settings)):
    """Remove an uploaded image. Scenes that used it fall back to the automatic look."""
    _project_or_404(conn, project_id)
    try:
        _service(conn, rasterizer, settings).delete_asset(project_id, asset_id)
    except VisualError as exc:
        raise _http_error(exc)
    return Response(status_code=204)
