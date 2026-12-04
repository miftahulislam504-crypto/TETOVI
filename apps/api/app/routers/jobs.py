"""Background generation jobs: read how far one has got, stop it, find the one running for a project."""
import sqlite3
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.deps import get_db
from app.repositories import projects as repo
from app.schemas.project import JobOut
from app.story_engine.analysis_job import ANALYSIS_JOBS

router = APIRouter(tags=["jobs"])


def _job_or_404(conn: sqlite3.Connection, job_id: str) -> dict:
    job = repo.get_job(conn, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.get("/generation-jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, conn: sqlite3.Connection = Depends(get_db)):
    return _job_or_404(conn, job_id)


@router.post("/generation-jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: str, conn: sqlite3.Connection = Depends(get_db)):
    """Ask a running job to stop. A job that has not started is cancelled at once; a running one
    stops at its next check (the model call itself is interrupted) and says so when it has."""
    _job_or_404(conn, job_id)
    repo.request_job_cancel(conn, job_id)
    repo.cancel_queued_job(conn, job_id, "Stopped before it started.")
    ANALYSIS_JOBS.cancel(job_id)
    return _job_or_404(conn, job_id)


@router.get("/projects/{project_id}/generation-jobs", response_model=List[JobOut])
def project_jobs(project_id: str, active: bool = True, kind: Optional[str] = None,
                 conn: sqlite3.Connection = Depends(get_db)):
    """The jobs of a project that are queued or running. A page that was reloaded finds its job here."""
    if repo.get_project(conn, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return repo.active_jobs(conn, project_id, kind)
