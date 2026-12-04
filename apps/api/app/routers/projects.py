import logging
import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Response

from app.config import Settings, get_settings
from app.deps import get_db, get_llm
from app.llm.base import LLMClient
from app.render_engine.jobs import JOBS
from app.render_engine.service import remove_project_renders
from app.repositories import projects as repo
from app.repositories import renders as renders_repo
from app.schemas.project import (
    AnalyzeStartResponse,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
    StoryStatsOut,
)
from app.schemas.story import Story
from app.story_engine.analysis_job import JOB_ANALYZE_STORY, start_analysis
from app.story_engine.clean import story_stats
from app.story_engine.overview import story_overview
from app.visual_engine.service import remove_project_frames
from app.voice_engine.service import remove_project_audio

logger = logging.getLogger(__name__)
router = APIRouter(tags=["projects"])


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


@router.post("/projects/{project_id}/analyze-story", response_model=AnalyzeStartResponse, status_code=202)
def analyze_story(
    project_id: str,
    conn: sqlite3.Connection = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
    settings: Settings = Depends(get_settings),
):
    """Start the analysis and return at once. The model can take minutes on a small machine, longer
    than any proxy in front of this API waits, so the work runs in the background."""
    _project_or_404(conn, project_id)
    running = repo.active_jobs(conn, project_id, JOB_ANALYZE_STORY)
    if running:  # a second tap on the button joins the analysis that is already running
        return {"job_id": running[0]["id"], "job": running[0]}
    job = repo.create_job(conn, project_id, JOB_ANALYZE_STORY, status="queued")
    start_analysis(settings.database_path, job["id"], project_id, llm, settings.llm_max_retries,
                   engine=settings.story_engine, drop_speaker_tags=settings.story_drop_speaker_tags)
    return {"job_id": job["id"], "job": job}


@router.get("/projects/{project_id}/story-stats", response_model=StoryStatsOut)
def story_info(project_id: str, conn: sqlite3.Connection = Depends(get_db)):
    """What the story looks like once formatting marks are removed: paragraphs and a rough length."""
    project = _project_or_404(conn, project_id)
    return {**asdict(story_stats(project["story_text"], project["language"])),
            **asdict(story_overview(project["story_text"], project["language"]))}
