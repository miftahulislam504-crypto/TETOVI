"""Shared test doubles and sample data."""
import copy
import json

from app.llm.base import LLMHealth

VALID_STORY = {
    "title": "The River Crossing",
    "language": "en",
    "summary": "A boy and his sister cross a flooded river to reach their village.",
    "characters": [
        {"id": "rahim", "name": "Rahim", "role": "protagonist", "age_description": "about 12",
         "appearance": "short black hair, faded blue shirt, brown shorts",
         "hair": "short black hair", "clothing": "faded blue shirt and brown shorts",
         "colors": ["blue", "brown", "black"], "distinctive_features": "none"},
        {"id": "nila", "name": "Nila", "role": "sister", "age_description": "about 8",
         "appearance": "two braids, red dress",
         "hair": "two black braids", "clothing": "red cotton dress",
         "colors": ["red", "black"], "distinctive_features": "a silver anklet"},
    ],
    "scenes": [
        {"id": "scene-001", "title": "The flooded bank", "location": "river bank",
         "time_of_day": "dawn", "mood": "anxious", "emotion": "tense",
         "narration": "The river had swallowed the road overnight.",
         "dialogue": [{"character_id": "nila", "text": "Can we still cross?", "emotion": "fearful"}],
         "characters_present": ["rahim", "nila"],
         "visual_description": "Two children stand at a wide brown river under a grey sky.",
         "camera": "zoom_in", "estimated_duration_seconds": 8, "transition": "fade"},
        {"id": "scene-002", "title": "Across the water", "location": "river",
         "time_of_day": "morning", "mood": "hopeful", "emotion": "determined",
         "narration": "Rahim took her hand and stepped into the current.",
         "dialogue": [], "characters_present": ["rahim", "nila"],
         "visual_description": "A boy leads a girl through knee-deep water toward green fields.",
         "camera": "pan_right", "estimated_duration_seconds": 10, "transition": "cut"},
    ],
}

BENGALI_STORY_TEXT = "রহিম নদীর পাড়ে দাঁড়িয়ে ছিল। ভোরের আলো তখন সবে ফুটছে।"


def valid_story(**overrides) -> dict:
    data = copy.deepcopy(VALID_STORY)
    data.update(overrides)
    return data


def valid_story_json(**overrides) -> str:
    return json.dumps(valid_story(**overrides))


class FakeLLM:
    """Returns queued responses in order; an Exception in the queue is raised."""

    model = "fake-model"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_json(self, messages, json_schema=None):
        self.calls.append({"messages": messages, "json_schema": json_schema})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def health(self):
        return LLMHealth(reachable=True, model=self.model, model_available=True)
