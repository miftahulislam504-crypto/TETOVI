"""Scene breakdown and emotion tagging: prompt rules and a consistency check."""
from typing import List

from app.schemas.story import Story

PROMPT_RULES = (
    "- A story usually needs several scenes. Keep each scene to one place, one time and one main action.\n"
    "- emotion is the dominant feeling of the scene's narration. Each dialogue line carries the "
    "speaker's feeling in that line. Use neutral only when no feeling is expressed.\n"
    "- camera: zoom_in for rising tension or intimacy, zoom_out for reveals or loneliness, a pan for "
    "travel or scanning a place, static for calm talk.\n"
    "- transition: fade or dissolve for passing time or a mood shift, cut for continuous action, "
    "slide for a change of place.\n"
    "- Every character who speaks in a scene must also be listed in that scene's characters_present.\n"
)


def scene_problems(story: Story, *, ordered_ids: bool = True) -> List[str]:
    """`ordered_ids` asks for scene-001, scene-002, ... in story order. That is what a model's answer must look like;
    a storyboard the person has changed (Phase 14: a scene added, deleted or moved) keeps each scene's id for good, so
    the approve gate does not ask for it (the ids are already known to be unique and well formed)."""
    problems = []
    expected = [f"scene-{n:03d}" for n in range(1, len(story.scenes) + 1)]
    if ordered_ids and [scene.id for scene in story.scenes] != expected:
        problems.append("scene ids must be scene-001, scene-002, ... in story order")
    for scene in story.scenes:
        silent = sorted({line.character_id for line in scene.dialogue} - set(scene.characters_present))
        if silent:
            problems.append(f"{scene.id}: speakers {', '.join(silent)} must be listed in characters_present")
    return problems
