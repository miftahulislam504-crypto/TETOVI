"""Build the Scene Graph of a scene from the storyboard and the resolver's report (update plan v2, 11.1)."""
import re
from typing import List, Optional

from app.schemas.scene_graph import (
    SceneGraph, SgCharacter, SgLine, SgProp, SgSetting, SgShot, SgText,
)
from app.visual_engine.registry import PROP_LAYOUT

_WIDE_PLACES_INDOOR = frozenset({"bedroom", "bedroom_window", "study_room", "living_room", "classroom", "library", "office", "stage"})
_POSITIONS = ((0.2, "left"), (0.4, "center_left"), (0.6, "center"), (0.8, "center_right"), (1.01, "right"))


def uid_for(scene_id: str) -> str:
    digits = re.sub(r"\D", "", scene_id)
    return f"sc_{int(digits):03d}" if digits else f"sc_{scene_id}"


def _position(x: float, width: float) -> str:
    share = x / width if width else 0.5
    return next(name for limit, name in _POSITIONS if share < limit)


def _slot(prop: dict, placed: Optional[dict]) -> str:
    if prop.get("drawn_by") == "background":
        return "background"
    if prop.get("drawn_by") == "sky":
        return "sky"
    return PROP_LAYOUT.get(prop["id"] or "", {}).get("kind", "floor") if prop.get("id") else "floor"


def build_scene_graph(scene: dict, composition: dict, order: int) -> SceneGraph:
    """`composition` is what compose_scene returned for this scene."""
    report = composition["resolution"]
    direction = scene.get("direction") or {}
    width = composition["canvas"]["width"]
    place = report["location"]
    placed = {p["id"]: p for p in composition["props"]}

    characters: List[SgCharacter] = []
    for person in composition["characters"]:
        decided = report["characters"].get(person["id"])
        characters.append(SgCharacter(
            id=person["id"], variant=person["profile"].get("age_class", "adult"),
            pose=decided["pose"]["wanted"] if decided else "unknown", pose_art=person["pose"], expression=person["expression"],
            facing=person["facing"], position=_position(person["x"], width), wardrobe=person["profile"].get("outfit", "trousers")))

    props = [SgProp(id=item["wanted"], slot=_slot(item, placed.get(item["id"] or "")), state=(placed.get(item["id"] or "") or {}).get("state"),
                    drawn_by=item.get("drawn_by", "none") if item["id"] else "none", status=item["status"])
             for item in report["props"]]

    confidence = {"location": place["confidence"]}
    if report["props"]:
        confidence["props"] = min(item["confidence"] for item in report["props"])
    if report["characters"]:
        confidence["pose"] = min(pair["pose"]["confidence"] for pair in report["characters"].values())

    flags = list(direction.get("flags", []))
    for item in [place] + report["props"] + [r for pair in report["characters"].values() for r in pair.values()]:
        if item["status"] != "ok" and item["reason"]:
            flags.append(f'{item["kind"]}: {item["reason"]}')
    metaphor = report["metaphor"]
    if metaphor and metaphor["status"] != "ok" and metaphor["reason"]:
        flags.append(f'metaphor: {metaphor["reason"]}')

    background = composition["background"]["id"]
    return SceneGraph(
        uid=uid_for(scene["id"]), order=order,
        text=SgText(narration=scene.get("narration", ""),
                    dialogue=[SgLine(character_id=l["character_id"], text=l["text"], emotion=l.get("emotion")) for l in scene.get("dialogue", [])]),
        setting=SgSetting(location=place["wanted"] if place["wanted"] else "unknown", location_art=place["id"],
                          time_of_day=scene.get("time_of_day", "unspecified"), weather=composition["weather"],
                          indoor=background in _WIDE_PLACES_INDOOR or background == "interior_room"),
        shots=[SgShot(type=direction.get("shot", "medium"), camera=scene.get("camera", "static"),
                      duration_hint=float(scene.get("estimated_duration_seconds", 5)))],
        characters=characters, props=props, sfx=list(direction.get("sfx", [])), music_mood=direction.get("music_mood", "none"),
        emotion=scene["emotion"], metaphor=metaphor["wanted"] if metaphor else None, confidence=confidence,
        status=report["summary"]["status"], flags=flags)
