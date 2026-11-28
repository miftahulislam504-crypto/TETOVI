"""Applying user edits to a stored Story. Every edit is re-validated as a whole Story."""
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
