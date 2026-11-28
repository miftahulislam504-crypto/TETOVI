"""Storyboard review: edit scenes and characters, approve the result."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from app.deps import get_db
from app.repositories import projects as repo
from app.schemas.project import ProjectOut
from app.schemas.story import Character, Scene, Story
from app.story_engine.analyzer import summarize_validation_error
from app.story_engine.editing import (
    ItemNotFoundError,
    StoryEditError,
    replace_character,
    replace_scene,
)

router = APIRouter(tags=["storyboard"])


def _load_story(conn: sqlite3.Connection, project_id: str) -> Story:
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project["storyboard"] is None:
        raise HTTPException(status_code=404, detail="This project has no storyboard yet.")
    return Story.model_validate(project["storyboard"])


def _apply(conn: sqlite3.Connection, project_id: str, edit) -> dict:
    """Run `edit(story) -> Story`, store the result, and return the updated project.

    Saving an edited storyboard puts the project back to 'analyzed', which withdraws any approval.
    """
    story = _load_story(conn, project_id)
    try:
        updated = edit(story)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except StoryEditError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=summarize_validation_error(exc))
    repo.save_storyboard(conn, project_id, updated.model_dump(mode="json"))
    return repo.get_project(conn, project_id)


@router.put("/projects/{project_id}/scenes/{scene_id}", response_model=ProjectOut)
def update_scene(project_id: str, scene_id: str, body: Scene,
                 conn: sqlite3.Connection = Depends(get_db)):
    return _apply(conn, project_id, lambda story: replace_scene(story, scene_id, body))


@router.put("/projects/{project_id}/characters/{character_id}", response_model=ProjectOut)
def update_character(project_id: str, character_id: str, body: Character,
                     conn: sqlite3.Connection = Depends(get_db)):
    return _apply(conn, project_id, lambda story: replace_character(story, character_id, body))


@router.post("/projects/{project_id}/approve-storyboard", response_model=ProjectOut)
def approve_storyboard(project_id: str, conn: sqlite3.Connection = Depends(get_db)):
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project["storyboard"] is None:
        raise HTTPException(status_code=409, detail="Generate a storyboard before approving it.")
    repo.set_status(conn, project_id, "approved")
    return repo.get_project(conn, project_id)
