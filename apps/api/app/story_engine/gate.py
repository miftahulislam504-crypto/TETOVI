"""The checks a storyboard must pass before it can be approved.

Approval is what lets voice and video be made from a storyboard, so a broken storyboard must not
get through by one tap. The problems are worked out from the storyboard as it is now, not stored:
fix the problem in the editor and the block goes away by itself.

Two lists are read. `VALIDATORS` take the storyboard alone. `SOURCE_VALIDATORS` also take the writer's
text and run when it is given and the storyboard was made by the story engine v2: they compare the
storyboard with the story (every word there, nothing repeated, not too few scenes). Phase 11 adds the
pictures that could not be matched. Each is a function that returns a list of plain-language problems.
"""
from typing import Callable, List, Optional

from app.schemas.story import Story
from app.story_engine import validators
from app.story_engine.character_builder import bible_problems
from app.story_engine.scene_builder import scene_problems

Validator = Callable[[Story], List[str]]
SourceValidator = Callable[[Story, Optional[str]], List[str]]



def _scene_problems_for_the_gate(story: Story) -> List[str]:
    return scene_problems(story, ordered_ids=False)  # scenes can be added, deleted and moved (Phase 14)


VALIDATORS: List[Validator] = [bible_problems, _scene_problems_for_the_gate, validators.vocabulary_problems]
SOURCE_VALIDATORS: List[SourceValidator] = [
    validators.coverage_problems,
    validators.repetition_problems,
    validators.script_problems,
    validators.scene_count_problems,
    validators.hint_problems,
]


def storyboard_problems(story: Story, source_text: Optional[str] = None) -> List[str]:
    problems: List[str] = []
    for validate in VALIDATORS:
        problems.extend(validate(story))
    if source_text is not None:
        for validate_with_source in SOURCE_VALIDATORS:
            problems.extend(validate_with_source(story, source_text))
    return problems
