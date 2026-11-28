"""Character Bible: prompt rules and a completeness check.

The bible is what keeps one character looking the same in every scene, so each entry
needs concrete visual details, not only a summary.
"""
from typing import List

from app.schemas.story import Story

PROMPT_RULES = (
    "- characters is the Character Bible. Give every character: appearance (one sentence summary), "
    "hair, clothing, colors (2 to 5 plain color names such as \"navy\") and distinctive_features "
    "(for example glasses, a scar, a cane; write \"none\" if there is nothing).\n"
    "- Take details from the story. Where the story is silent, choose simple, plausible details and "
    "keep them the same for the whole story.\n"
    "- visual_description names characters but never redescribes their appearance; that lives in the bible.\n"
)


def bible_problems(story: Story) -> List[str]:
    problems = []
    for character in story.characters:
        missing = [
            name for name in ("hair", "clothing", "distinctive_features")
            if not getattr(character, name).strip()
        ]
        if not character.colors:
            missing.append("colors")
        if missing:
            problems.append(f"character '{character.id}' is missing: {', '.join(missing)}")
    return problems
