"""What a language model can be trusted with, guessed from its name.

The story engine asks the model to read a Bengali story and put short English tags on it. A small
model (3B and below) cannot be trusted even with that: it breaks Bengali words and repeats itself.
This is a guess from the size in the model's name ("qwen2.5:3b"), not a measurement. Since Phase 10 the model
only tags and never writes the story, so a small model can be used; the guess says how far to trust its reading of Bengali.
"""
import re
from typing import Optional

TAGS_ONLY_BELOW_BILLIONS = 7.0

_SIZE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)b(?![a-z])", re.IGNORECASE)


def parameter_billions(model: str) -> Optional[float]:
    """The size written in a model name, in billions of parameters: 'qwen2.5:3b' is 3.0. None when it has none."""
    tag = model.split(":", 1)[1] if ":" in model else model
    found = _SIZE.search(tag)
    return float(found.group(1)) if found else None


def describe_model(model: str) -> dict:
    """`level` is tags_only, bengali_unverified or unknown. `summary` is one sentence for the page."""
    size = parameter_billions(model)
    if size is None:
        return {"model": model, "size_billions": None, "level": "unknown",
                "summary": "The size of this model is not in its name, so it cannot be judged. Check the storyboard it makes."}
    if size < TAGS_ONLY_BELOW_BILLIONS:
        return {"model": model, "size_billions": size, "level": "tags_only",
                "summary": f"A {size:g}B model is small, so it is used only for short English tags: the story engine never lets "
                           "it write the story, so words cannot break. It may still misread Bengali, so check the place and "
                           "props of each scene. A 7B model or larger (or the Groq provider) reads Bengali better."}
    return {"model": model, "size_billions": size, "level": "bengali_unverified",
            "summary": f"A {size:g}B model can usually read Bengali well enough to try. It has not been measured on the Golden Story yet."}
