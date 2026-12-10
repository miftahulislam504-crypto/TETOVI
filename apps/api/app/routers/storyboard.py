"""Storyboard review: edit scenes and characters, approve the result."""
import sqlite3
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from app.deps import get_db
from app.repositories import projects as repo
from app.schemas.project import ApproveBody, MoveSceneBody, NewSceneBody, ProjectOut, StoryboardCheckOut
from app.schemas.story import Character, Scene, Story
from app.story_engine.analyzer import summarize_validation_error
from app.repositories import visuals as visuals_repo
from app.story_engine.gate import storyboard_problems
from app.visual_engine.coverage import visual_problems
from app.story_engine.editing import (
    ItemNotFoundError,
    StoryEditError,
    add_scene,
    delete_scene,
    move_scene,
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


@router.post("/projects/{project_id}/scenes", response_model=ProjectOut, status_code=201)
def create_scene(project_id: str, body: NewSceneBody, conn: sqlite3.Connection = Depends(get_db)):
    """Add a scene with your own narration (Phase 14). The coverage check then compares the storyboard with the
    story again, so words that are not in the story are shown as a problem, not hidden."""
    return _apply(conn, project_id, lambda story: add_scene(story, body.narration, after=body.after, title=body.title))


@router.delete("/projects/{project_id}/scenes/{scene_id}", response_model=ProjectOut)
def remove_scene(project_id: str, scene_id: str, conn: sqlite3.Connection = Depends(get_db)):
    """Delete a scene, with its picture choices. Its voice goes the next time voice is looked at."""
    project = _apply(conn, project_id, lambda story: delete_scene(story, scene_id))
    visuals_repo.delete_scene(conn, project_id, scene_id)  # an id is never reused, but its choices should not linger
    return project


@router.post("/projects/{project_id}/scenes/{scene_id}/move", response_model=ProjectOut)
def reorder_scene(project_id: str, scene_id: str, body: MoveSceneBody, conn: sqlite3.Connection = Depends(get_db)):
    return _apply(conn, project_id, lambda story: move_scene(story, scene_id, body.direction))


@router.put("/projects/{project_id}/characters/{character_id}", response_model=ProjectOut)
def update_character(project_id: str, character_id: str, body: Character,
                     conn: sqlite3.Connection = Depends(get_db)):
    return _apply(conn, project_id, lambda story: replace_character(story, character_id, body))


def _all_problems(conn: sqlite3.Connection, project: dict) -> List[str]:
    """The story problems, then the pictures that could not be matched (Phase 11)."""
    problems = storyboard_problems(Story.model_validate(project["storyboard"]), project["story_text"])
    rows = visuals_repo.get_rows(conn, project["id"])
    kinds = {a["id"]: a["kind"] for a in visuals_repo.list_assets(conn, project["id"])}
    overrides = {scene_id: row.get("overrides", {}) for scene_id, row in rows.items()}
    return problems + visual_problems(project["storyboard"], overrides, kinds)


@router.get("/projects/{project_id}/storyboard-check", response_model=StoryboardCheckOut)
def check_storyboard(project_id: str, conn: sqlite3.Connection = Depends(get_db)):
    """What stops this storyboard from being approved, worked out from it as it is now."""
    _load_story(conn, project_id)  # 404 or 409 when there is no storyboard
    # The writer's text lets the gate compare the storyboard with the story (every word there, nothing repeated).
    problems = _all_problems(conn, repo.get_project(conn, project_id))
    return {"ok": not problems, "problems": problems}


@router.post("/projects/{project_id}/approve-storyboard", response_model=ProjectOut)
def approve_storyboard(project_id: str, body: Optional[ApproveBody] = None,
                       conn: sqlite3.Connection = Depends(get_db)):
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project["storyboard"] is None:
        raise HTTPException(status_code=409, detail="Generate a storyboard before approving it.")
    problems = _all_problems(conn, project)
    if problems and not (body and body.accept_problems):
        raise HTTPException(status_code=409, detail={
            "message": f"The storyboard has {len(problems)} problem(s) and cannot be approved yet. "
                       "Fix them in the editor, or approve anyway knowing what they are.",
            "problems": problems,
        })
    repo.set_status(conn, project_id, "approved")
    return repo.get_project(conn, project_id)
