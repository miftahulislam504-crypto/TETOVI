"""Story scene to composition: which background, props and characters go where.

The composition is plain JSON and is rebuilt from the storyboard on every request, so it
cannot go stale. It carries everything the renderer needs, including each character's
resolved look, which makes it the contract Phase 5 reads.
"""
import hashlib
import json
from typing import Dict, List, Optional

from app.visual_engine.canvas import MARGIN_X, MARGIN_Y, canvas_size, feet_fraction, horizon_fraction
from app.visual_engine.characters import figure_height, profile_from_bible
from app.visual_engine.library import (
    BACKGROUNDS, EXPRESSIONS, FACINGS, POSES, PROPS, WEATHER, classify_background, detect_props, detect_weather,
)
from app.visual_engine.palette import EMOTION_TINT, EMOTION_VIGNETTE
from app.visual_engine.props import FRONT_PROPS

RENDER_VERSION = 1
CUSTOM_PREFIX = "custom:"


class VisualInputError(ValueError):
    """The requested visual change is not valid (HTTP 422)."""


# Height of each prop as a share of the frame height.
_PROP_HEIGHT = {"tree": 0.42, "hut": 0.26, "lantern": 0.07, "lamp_post": 0.46, "boat": 0.14, "rock": 0.09,
                "fence": 0.12, "table": 0.14, "campfire": 0.10, "flowers": 0.09}
_SPREAD_WIDE = {2: 0.26, 3: 0.46, 4: 0.60, 5: 0.70, 6: 0.70}
# Tall frame: people are drawn large, and from three on they stand in two rows (see _portrait_rows),
# so the spread is wider than the width of one row needs.
_SPREAD_TALL = {2: 0.42, 3: 0.56, 4: 0.58, 5: 0.64, 6: 0.68}
_CHARACTER_WIDTH_RATIO = 0.46  # figure width as a share of its height
_PORTRAIT_EDGE = 0.02  # share of a tall frame's width kept clear at its sides
_PORTRAIT_GROUP_HEIGHT = 0.50  # of the frame height, for the front row of a group in a tall frame
_BACK_ROW_SCALE, _BACK_ROW_LIFT = 0.86, 0.045  # the back row is smaller and stands higher (depth)
# Width of each prop at scale 1, as drawn by props.py (a test keeps this table in step with it).
_PROP_UNIT_WIDTH = {"tree": 190, "hut": 250, "lantern": 70, "lamp_post": 80, "boat": 270, "rock": 150,
                    "fence": 270, "table": 205, "campfire": 110, "flowers": 110}
_PORTRAIT_PROP_SHARE = 0.36  # a prop is at most this share of a tall frame's width
_PORTRAIT_PROP_X = [0.22, 0.78, 0.5]


def template_name(count: int) -> str:
    return {0: "empty", 1: "solo", 2: "duo", 3: "trio"}.get(count, "group")


def _slots(count: int, aspect_ratio: str) -> List[float]:
    if count == 1:
        return [0.5]
    spread = (_SPREAD_TALL if aspect_ratio == "9:16" else _SPREAD_WIDE)[min(count, 6)]
    return [0.5 + spread * (i / (count - 1) - 0.5) for i in range(count)]


def _portrait_rows(count: int) -> List[int]:
    """Row of each person in a tall frame: 0 is the front row, 1 the back row. One or two people
    stand side by side; from three on they alternate, so a group fills the height of the frame."""
    return [0] * count if count < 3 else [index % 2 for index in range(count)]


def validate_overrides(overrides: dict, scene: dict, asset_kinds: Dict[str, str]) -> dict:
    """The overrides for one scene, checked against the library and the scene.

    `asset_kinds` maps each uploaded asset id of the project to its kind. Raises
    VisualInputError with a message the user can act on.
    """
    allowed = {"background", "props", "weather", "characters", "order"}
    unknown = set(overrides) - allowed
    if unknown:
        raise VisualInputError(f"Unknown visual setting: {', '.join(sorted(unknown))}.")
    present = list(scene.get("characters_present", []))
    clean: dict = {}

    background = overrides.get("background")
    if background:
        if background.startswith(CUSTOM_PREFIX):
            if asset_kinds.get(background[len(CUSTOM_PREFIX):]) != "background":
                raise VisualInputError("That uploaded background does not exist in this project.")
        elif background not in BACKGROUNDS:
            raise VisualInputError(f"Unknown background '{background}'.")
        clean["background"] = background
    if "props" in overrides and overrides["props"] is not None:
        bad = [p for p in overrides["props"] if p not in PROPS]
        if bad:
            raise VisualInputError(f"Unknown prop '{bad[0]}'.")
        if len(set(overrides["props"])) != len(overrides["props"]) or len(overrides["props"]) > 3:
            raise VisualInputError("Choose up to three different props.")
        clean["props"] = list(overrides["props"])
    if overrides.get("weather"):
        if overrides["weather"] not in WEATHER:
            raise VisualInputError(f"Unknown weather '{overrides['weather']}'.")
        clean["weather"] = overrides["weather"]
    if overrides.get("order"):
        if sorted(overrides["order"]) != sorted(present):
            raise VisualInputError("The character order must list exactly the characters in this scene.")
        clean["order"] = list(overrides["order"])
    per_character = {}
    for cid, values in (overrides.get("characters") or {}).items():
        if cid not in present:
            raise VisualInputError(f"'{cid}' is not in this scene.")
        entry = {}
        for key, options in (("expression", EXPRESSIONS), ("pose", POSES), ("facing", FACINGS)):
            if values.get(key):
                if values[key] not in options:
                    raise VisualInputError(f"Unknown {key} '{values[key]}'.")
                entry[key] = values[key]
        if values.get("asset"):
            if asset_kinds.get(values["asset"]) != "character":
                raise VisualInputError("That uploaded character image does not exist in this project.")
            entry["asset"] = values["asset"]
        if entry:
            per_character[cid] = entry
    if per_character:
        clean["characters"] = per_character
    return clean


def _expression_for(scene: dict, character_id: str) -> str:
    """A character who speaks shows the emotion of their first line; others show the scene's."""
    for line in scene.get("dialogue", []):
        if line["character_id"] == character_id:
            return line.get("emotion") or scene["emotion"]
    return scene["emotion"]


def compose_scene(story: dict, scene: dict, aspect_ratio: str, overrides: Optional[dict] = None,
                  asset_kinds: Optional[Dict[str, str]] = None) -> dict:
    overrides = overrides or {}
    asset_kinds = asset_kinds or {}
    width, height = canvas_size(aspect_ratio)
    warnings: List[str] = []
    horizon, feet = horizon_fraction(aspect_ratio) * height, feet_fraction(aspect_ratio) * height

    # background
    chosen = overrides.get("background")
    asset_id = None
    if chosen and chosen.startswith(CUSTOM_PREFIX):
        asset_id = chosen[len(CUSTOM_PREFIX):]
        if asset_kinds.get(asset_id) != "background":
            warnings.append("The uploaded background was removed, so the automatic one is used.")
            chosen, asset_id = None, None
    if chosen and not asset_id and chosen not in BACKGROUNDS:
        chosen = None
    auto = classify_background(scene["location"], scene.get("visual_description", ""))
    background = {"id": "custom" if asset_id else (chosen or auto), "asset_id": asset_id,
                  "source": "custom" if asset_id else ("override" if chosen else "auto")}
    if asset_id:
        background["fallback_id"] = auto

    # props
    prop_ids = overrides.get("props")
    if prop_ids is None:
        prop_ids = detect_props(scene["location"], scene.get("visual_description", ""),
                                auto if background["id"] == "custom" else background["id"])
    present = list(scene.get("characters_present", []))
    saved_order = overrides.get("order")
    if saved_order and sorted(saved_order) == sorted(present):  # ignored once the scene's cast has changed
        present = list(saved_order)
    portrait = aspect_ratio == "9:16"
    xs = _PORTRAIT_PROP_X if portrait else [0.14, 0.86, 0.5 if not present else 0.3]
    water_mid = None
    if background["id"] in ("river", "sea"):
        water_top = horizon + 0.05 * height
        water_bottom = feet - (0.09 if background["id"] == "river" else 0.10) * height
        water_mid = (water_top + water_bottom) / 2 + 20
    props = []
    for index, prop_id in enumerate(prop_ids):
        unit_height = {"tree": 290, "hut": 215, "lantern": 92, "lamp_post": 310, "boat": 125, "rock": 66,
                       "fence": 96, "table": 112, "campfire": 80, "flowers": 78}[prop_id]
        scale = _PROP_HEIGHT[prop_id] * height / unit_height * (0.85 if index == 2 else 1.0)
        if portrait:  # a tall frame is narrow: a prop sized by height alone would run off its sides
            scale = min(scale, _PORTRAIT_PROP_SHARE * width / _PROP_UNIT_WIDTH[prop_id])
        on_water = prop_id == "boat" and water_mid is not None
        props.append({
            "id": prop_id, "x": round(xs[index] * width, 1), "scale": round(scale, 3),
            "y": round(water_mid if on_water else feet - 0.012 * height, 1),
            "layer": "front" if prop_id in FRONT_PROPS else "back",
        })

    # characters
    by_id = {c["id"]: c for c in story.get("characters", [])}
    slots = _slots(len(present), aspect_ratio) if present else []
    rows = _portrait_rows(len(slots)) if portrait else [0] * len(slots)
    adult_px = 0.56 * height
    if len(slots) > 1:
        # People in the same row must not overlap; people in different rows may.
        gap = min(slots[j] - slots[i] for i in range(len(slots)) for j in range(i + 1, len(slots))
                  if rows[i] == rows[j]) * width
        adult_px = min(adult_px, gap / _CHARACTER_WIDTH_RATIO)
        if portrait:
            # The people at either end must stay inside the narrow frame, whatever the group size.
            room = (min(slots[0], 1 - slots[-1]) - _PORTRAIT_EDGE) * width
            adult_px = min(adult_px, room / (0.5 * _CHARACTER_WIDTH_RATIO))
            if len(slots) > 2:
                adult_px = min(adult_px, _PORTRAIT_GROUP_HEIGHT * height)
    unit = adult_px / figure_height("adult")
    per_character = overrides.get("characters", {})
    characters = []
    for index, cid in enumerate(present):
        profile = profile_from_bible(by_id[cid])
        choice = per_character.get(cid, {})
        x = slots[index]
        facing = "front" if len(slots) == 1 or abs(x - 0.5) < 0.01 else ("right" if x < 0.5 else "left")
        stagger = len(slots) >= 3 and index % 2 == 1
        back = rows[index] == 1
        asset = choice.get("asset")
        if asset and asset_kinds.get(asset) != "character":
            warnings.append(f"The uploaded image for {profile.name} was removed, so the drawn character is used.")
            asset = None
        characters.append({
            "id": cid, "name": profile.name, "profile": profile.to_dict(),
            "x": round(x * width, 1),
            "y": round(feet - (_BACK_ROW_LIFT * height if back else 0.02 * height if stagger else 0), 1),
            "scale": round(unit * (_BACK_ROW_SCALE if back else 0.96 if stagger else 1.0), 4),
            "facing": choice.get("facing", facing), "pose": choice.get("pose", "stand"),
            "expression": choice.get("expression", _expression_for(scene, cid)), "asset_id": asset,
        })

    tint_color, tint_opacity = EMOTION_TINT[scene["emotion"]]
    return {
        "version": RENDER_VERSION, "scene_id": scene["id"], "title": scene["title"],
        "canvas": {"width": width, "height": height, "aspect_ratio": aspect_ratio,
                   "margin_x": round(MARGIN_X * width, 1), "margin_y": round(MARGIN_Y * height, 1),
                   "horizon": round(horizon, 1), "feet": round(feet, 1)},
        "template": template_name(len(characters)),
        "time_of_day": scene["time_of_day"], "emotion": scene["emotion"],
        "weather": overrides.get("weather") or detect_weather(scene["location"], scene.get("visual_description", ""), scene.get("mood", "")),
        "background": background, "props": props, "characters": characters,
        "overlay": {"tint": {"color": tint_color, "opacity": tint_opacity}, "vignette": EMOTION_VIGNETTE[scene["emotion"]]},
        "warnings": warnings,
    }


def composition_hash(composition: dict, motion: dict, asset_digests: Dict[str, str]) -> str:
    """Changes whenever the rendered frame would change."""
    used = [composition["background"].get("asset_id")] + [c.get("asset_id") for c in composition["characters"]]
    payload = {"c": composition, "m": motion, "a": {k: asset_digests.get(k) for k in used if k}, "v": RENDER_VERSION}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
