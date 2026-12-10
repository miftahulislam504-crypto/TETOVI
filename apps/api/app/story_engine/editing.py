"""Applying user edits to a stored Story. Every edit is re-validated as a whole Story."""
import copy
from typing import Optional

from app.schemas.story import Character, Scene, Story


class StoryEditError(ValueError):
    """The edit is not allowed, for example the body id does not match the URL."""


class ItemNotFoundError(LookupError):
    """The scene or character being edited does not exist."""


def _rebuild(story: Story, **changes) -> Story:
    """Raises pydantic.ValidationError if the result breaks any Story rule."""
    data = story.model_dump(mode="json")
    data.update(changes)
    return Story.model_validate(data)


def replace_scene(story: Story, scene_id: str, scene: Scene) -> Story:
    if scene.id != scene_id:
        raise StoryEditError("The scene id in the body must match the scene id in the URL.")
    if scene_id not in {s.id for s in story.scenes}:
        raise ItemNotFoundError(f"Scene '{scene_id}' does not exist.")
    scenes = [
        scene.model_dump(mode="json") if s.id == scene_id else s.model_dump(mode="json")
        for s in story.scenes
    ]
    return _rebuild(story, scenes=scenes)


def replace_character(story: Story, character_id: str, character: Character) -> Story:
    if character.id != character_id:
        raise StoryEditError("The character id in the body must match the character id in the URL.")
    if character_id not in {c.id for c in story.characters}:
        raise ItemNotFoundError(f"Character '{character_id}' does not exist.")
    characters = [
        character.model_dump(mode="json") if c.id == character_id else c.model_dump(mode="json")
        for c in story.characters
    ]
    return _rebuild(story, characters=characters)


# ---- the order and the number of scenes (Phase 14) -------------------------------------------------------------------
# A scene keeps its id for good: voice, pictures and choices are kept under it, so moving a scene moves them too and
# deleting one takes them away. The picture's "Scene 3" is only its place in the list.

MAX_SCENE_NUMBER = 999
NEW_SCENE_SECONDS = 5.0  # a guess until the voice is made; the voice's own length is what counts


def next_scene_id(story: Story) -> str:
    """One more than the highest number in use, so a new scene never takes the id of a scene that is still here."""
    numbers = [int(s.id.split("-")[1]) for s in story.scenes]
    number = max(numbers) + 1
    if number > MAX_SCENE_NUMBER:
        raise StoryEditError("There is no free scene number left; delete a scene first.")
    return f"scene-{number:03d}"


def _index_of(story: Story, scene_id: str) -> int:
    for index, scene in enumerate(story.scenes):
        if scene.id == scene_id:
            return index
    raise ItemNotFoundError(f"Scene '{scene_id}' does not exist.")


def add_scene(story: Story, narration: str, *, after: Optional[str] = None, title: Optional[str] = None) -> Story:
    """A new scene with the person's own narration. It starts in the same place, at the same time of day, with the same
    people and the same tags as the scene it follows (the last scene when `after` is none), because that is where
    a scene added by hand usually continues; every one of those can be changed afterwards."""
    narration = narration.strip()
    if not narration:
        raise StoryEditError("A new scene needs some narration.")
    scenes = [s.model_dump(mode="json") for s in story.scenes]
    index = len(scenes) - 1 if after is None else _index_of(story, after)
    base = copy.deepcopy(scenes[index])
    direction = base.get("direction")
    if direction:  # the tags are kept, but they are the scene before's, not something this scene said
        direction["sources"] = {key: "inherited" for key in direction.get("sources", {})}
        direction["flags"] = [flag for flag in direction.get("flags", []) if not flag.startswith("review:")]
    scene = {**base, "id": next_scene_id(story), "title": (title or "New scene").strip() or "New scene",
             "narration": narration, "dialogue": [], "camera": "static", "transition": "cut",
             "estimated_duration_seconds": NEW_SCENE_SECONDS}
    scenes.insert(index + 1, scene)
    return _rebuild(story, scenes=scenes)


def delete_scene(story: Story, scene_id: str) -> Story:
    index = _index_of(story, scene_id)
    if len(story.scenes) == 1:
        raise StoryEditError("A story needs at least one scene, so the last one cannot be deleted.")
    scenes = [s.model_dump(mode="json") for s in story.scenes]
    del scenes[index]
    return _rebuild(story, scenes=scenes)


def move_scene(story: Story, scene_id: str, direction: str) -> Story:
    index = _index_of(story, scene_id)
    target = index - 1 if direction == "up" else index + 1
    if not 0 <= target < len(story.scenes):
        raise StoryEditError("This scene is already " + ("first." if direction == "up" else "last."))
    scenes = [s.model_dump(mode="json") for s in story.scenes]
    scenes[index], scenes[target] = scenes[target], scenes[index]
    return _rebuild(story, scenes=scenes)
