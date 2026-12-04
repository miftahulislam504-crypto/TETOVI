"""A stand-in for the language model of the story engine v2, for tests. It answers the Story Card and each
Scene Director call the way a good model would, from small tables, and can be told to misbehave."""
import json
import re
from typing import Callable, Dict, List, Optional

from app.llm.base import LLMHealth

DEFAULT_LOOK = {"hair": "short_black", "skin": "brown", "wardrobe": "tshirt_jeans", "accessories": ["none"],
                "colors": ["blue", "black"], "gender": "male", "age_group": "adult"}


def character(cid: str, name_bn: str, name_en: str, **look) -> dict:
    return {"id": cid, "name_bn": name_bn, "name_en": name_en, "role": look.pop("role", "character"),
            **{**DEFAULT_LOOK, **look}}


class TaggingLLM:
    model = "tagging-fake"
    provider = "fake"
    cloud = False

    def __init__(self, characters: List[dict], *, location: str = "bedroom_window", time_of_day: str = "night",
                 locations: Optional[Dict[str, str]] = None, scripted: Optional[List[str]] = None,
                 title_en: str = "A test story", logline: str = "Two people talk.",
                 director: Optional[Callable[[dict], dict]] = None):
        self.characters = characters
        self.location = location
        self.time_of_day = time_of_day
        self.locations = locations or {}
        self.scripted = list(scripted or [])      # raw answers handed out first, one per call
        self.title_en = title_en
        self.logline = logline
        self.director = director
        self.calls: List[list] = []
        self.accepted = 0

    # the client interface
    def bind(self, *, cancel=None, on_stream=None):
        return self

    def with_limits(self, *, max_tokens=None):
        return self

    def accept_last(self):
        self.accepted += 1

    def health(self):
        return LLMHealth(True, self.model, True, "")

    def chat_json(self, messages, json_schema=None):
        self.calls.append(messages)
        if self.scripted:
            return self.scripted.pop(0)
        system = messages[0]["content"]
        if "You tag a story" in system:
            return json.dumps(self.card(), ensure_ascii=False)
        return json.dumps(self.direct(messages), ensure_ascii=False)

    # what it answers
    def card(self) -> dict:
        return {"title_en": self.title_en, "logline": self.logline, "setting": "a city, present day", "tone": "quiet",
                "characters": self.characters, "groups": []}

    def direct(self, messages) -> dict:
        first = next(m["content"] for m in messages if m["role"] == "user" and m["content"].startswith("Tag these scenes."))
        payload = json.loads(first[len("Tag these scenes.\n"):])
        ids = [c["id"] for c in self.characters]
        scenes = []
        for scene in payload["scenes"]:
            speakers = [b["speaker"] for b in scene["beats"] if b.get("speaker") and b["speaker"] != "?"]
            shown = list(dict.fromkeys(speakers)) or ids[:1]
            fixed = scene.get("fixed", {})
            entry = {
                "uid": scene["uid"], "title": "A scene", "location": fixed.get("location") or self.locations.get(scene["uid"], self.location),
                "time_of_day": fixed.get("time_of_day") or self.time_of_day, "weather": "clear",
                "props": fixed.get("props", [])[:2], "characters": [{"id": c, "pose": "stand", "expression": "neutral"} for c in shown],
                "emotion": "calm", "mood": "quiet", "shot": "medium", "camera": "static", "metaphor": "none", "sfx": [],
                "music_mood": "reflective", "note": "",
                "dialogue_emotions": [{"beat": b["uid"], "emotion": "calm"} for b in scene["beats"] if b["kind"] == "dialogue"],
                "speakers": [{"beat": b["uid"], "character": ids[-1]} for b in scene["beats"] if b.get("speaker") == "?"],
            }
            scenes.append(entry)
        answer = {"scenes": scenes}
        return self.director(answer) if self.director else answer
