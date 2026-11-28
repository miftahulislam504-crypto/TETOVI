import logging
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response

from app.config import Settings, get_settings
from app.deps import get_db, get_llm
from app.llm.base import LLMClient, LLMResponseError, LLMUnavailableError
from app.render_engine.jobs import JOBS
from app.render_engine.service import remove_project_renders
from app.repositories import projects as repo
from app.repositories import renders as renders_repo
from app.schemas.project import (
    AnalyzeStoryResponse,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
)
from app.schemas.story import Language, Story
from app.story_engine.analyzer import StoryAnalysisError, StoryAnalyzer
from app.visual_engine.service import remove_project_frames
from app.voice_engine.service import remove_project_audio

logger = logging.getLogger(__name__)
router = APIRouter(tags=["projects"])

JOB_ANALYZE_STORY = "analyze_story"


def _project_or_404(conn: sqlite3.Connection, project_id: str) -> dict:
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, conn: sqlite3.Connection = Depends(get_db)):
    return repo.create_project(conn, **body.model_dump(mode="json"))


@router.get("/projects", response_model=list[ProjectSummary])
def list_projects(conn: sqlite3.Connection = Depends(get_db)):
    return repo.list_projects(conn)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, conn: sqlite3.Connection = Depends(get_db)):
    return _project_or_404(conn, project_id)


@router.put("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectCreate,
                   conn: sqlite3.Connection = Depends(get_db)):
    project = repo.update_project(conn, project_id, **body.model_dump(mode="json"))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    running = renders_repo.active_job(conn, project_id)
    if not repo.delete_project(conn, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    if running:
        JOBS.cancel(running["id"])
    remove_project_audio(settings.audio_dir, project_id)
    remove_project_frames(settings.frames_dir, project_id)
    remove_project_renders(settings.render_dir, settings.exports_dir, project_id)
    return Response(status_code=204)


@router.get("/projects/{project_id}/storyboard", response_model=Story)
def get_storyboard(project_id: str, conn: sqlite3.Connection = Depends(get_db)):
    project = _project_or_404(conn, project_id)
    if project["storyboard"] is None:
        raise HTTPException(status_code=404, detail="This project has no storyboard yet.")
    return project["storyboard"]


@router.post("/projects/{project_id}/analyze-story", response_model=AnalyzeStoryResponse)
def analyze_story(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
    settings: Settings = Depends(get_settings),
):
    project = _project_or_404(conn, project_id)
    job = repo.create_job(conn, project_id, JOB_ANALYZE_STORY)
    analyzer = StoryAnalyzer(llm, max_retries=settings.llm_max_retries)

    try:
        result = analyzer.analyze(project["story_text"], Language(project["language"]))
    except LLMUnavailableError as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=analyzer.attempts, error=str(exc))
        logger.warning("analyze-story: LLM unreachable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="The local language model is not reachable. Start Ollama and try again.",
        )
    except LLMResponseError as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=analyzer.attempts, error=str(exc))
        logger.warning("analyze-story: LLM error: %s", exc)
        raise HTTPException(status_code=502, detail=f"The language model returned an error: {exc}")
    except StoryAnalysisError as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=exc.attempts, error=exc.last_error)
        logger.warning("analyze-story: validation failed: %s", exc.last_error)
        raise HTTPException(
            status_code=502,
            detail=(
                f"The model did not return a valid storyboard after {exc.attempts} attempts. "
                "Try again, or use a larger model."
            ),
        )

    storyboard = result.story.model_dump(mode="json")
    repo.save_storyboard(conn, project_id, storyboard)
    job = repo.finish_job(conn, job["id"], status="succeeded", attempts=result.attempts)
    return {"storyboard": storyboard, "job": job, "warnings": list(result.warnings)}
