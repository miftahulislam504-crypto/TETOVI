"""The visual resolver (update plan v2, 11.3): from what a scene asks for to the pictures that draw it.

For every place, prop, pose, face and symbol the answer is a *resolution*:

    {"kind", "wanted", "id", "label", "confidence", "status", "source", "reason", "alternatives", ...}

`id` is the drawn picture, or None when there is none. `status` is "ok" (confidence at least 0.85,
green), "review" (0.6 up to 0.85, yellow) or "unresolved" (under 0.6, red). A thing that has no picture
is never replaced by a default behind the user's back: the place becomes the "no picture yet"
placeholder and the report says so. Optional things (a symbol) are at most "review".

The input is the scene's director tags (`scene["direction"]`, Phase 10). A storyboard made without
them (hand-built, or by the old engine) is read by the older keyword rules and every result is
marked as a guess ("legacy", yellow at best), because a keyword match is not a decision of the story.
"""
import re
from typing import Dict, List, Optional

from app.story_engine.vocab import UNKNOWN, Vocabulary, load_vocabulary
from app.visual_engine import registry
from app.visual_engine.library import (
    BACKGROUNDS, MAX_PROPS, PLACEHOLDER_BACKGROUND, PROPS, WEATHER, detect_props, detect_weather, match_background,
)

GREEN, RED = 0.85, 0.6  # confidence at or above GREEN is ok; under RED is unresolved
SOURCE_TRUST = {"hint": 1.0, "model": 0.92, "inherited": 0.85, "default": 0.5}
LEGACY_TRUST = 0.75  # a keyword match in an old storyboard
TIME_MISMATCH = {"locations": 0.7, "props": 0.8, "sky": 0.4}
CUSTOM_PREFIX = "custom:"

_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_CLOCK = re.compile(r"(?<!\d)(\d{1,2})(?::(\d{2}))?\s*(টা|টায়|am|pm|a\.m\.|p\.m\.)", re.IGNORECASE)


def status_for(confidence: float, required: bool = True) -> str:
    if confidence >= GREEN:
        return "ok"
    if confidence >= RED or not required:
        return "review"
    return "unresolved"


def _resolution(kind: str, wanted: str, art_id: Optional[str], confidence: float, source: str, label: str, *,
                required: bool = True, reason: str = "", alternatives: Optional[List[dict]] = None, **extra) -> dict:
    confidence = round(max(0.0, min(1.0, confidence)), 2)
    return {"kind": kind, "wanted": wanted, "id": art_id, "label": label, "confidence": confidence,
            "status": status_for(confidence, required), "source": source, "reason": reason,
            "alternatives": alternatives or [], **extra}


def _trust(sources: dict, key: str) -> float:
    return SOURCE_TRUST.get(sources.get(key, "model"), SOURCE_TRUST["model"])


def clock_time(text: str) -> Optional[str]:
    """The time a text says ("রাত ২টা", "2 am", "7:30pm") as "H:MM", or None. Only used to set a wall clock."""
    match = _CLOCK.search((text or "").translate(_DIGITS))
    if not match:
        return None
    hour, minute, mark = int(match.group(1)), int(match.group(2) or 0), match.group(3).lower()
    if hour > 12 or minute > 59:
        return None
    if mark.startswith("p") and hour < 12:
        hour += 12
    return f"{hour % 12 or 12}:{minute:02d}"


# ---- the four resolvers -----------------------------------------------------------------------


def _alternatives_for_place(vocab: Vocabulary, wanted: str) -> List[dict]:
    drawer = registry.LOCATION_ART
    return [{"id": drawer[place], "label": BACKGROUNDS.get(drawer[place], place), "confidence": score}
            for place, score in registry.similar_places(vocab, wanted)]


def resolve_location(vocab: Vocabulary, wanted: str, time_of_day: str, source: str, note: str = "") -> dict:
    label = vocab.label("locations", wanted, wanted) if wanted != UNKNOWN else "No place given"
    if wanted == UNKNOWN or not vocab.has("locations", wanted):
        reason = (note or "The story does not say where this happens.") if wanted == UNKNOWN else f"“{wanted}” is not a place the editor knows."
        return _resolution("location", wanted, None, 0.0, source, label, reason=reason)
    art = registry.location_art(wanted)
    if art is None:
        return _resolution("location", wanted, None, 0.0, source, label, alternatives=_alternatives_for_place(vocab, wanted),
                           reason=f"There is no picture of “{label}” yet.")
    drawer, base, difference = art
    confidence, reasons = base * SOURCE_TRUST.get(source, SOURCE_TRUST["model"]), []
    if difference:
        reasons.append(f"Drawn as {difference}.")
    entry = vocab.get("locations", wanted)
    if entry and entry.time_of_day_ok and time_of_day not in ("unspecified", "") and time_of_day not in entry.time_of_day_ok:
        confidence *= TIME_MISMATCH["locations"]
        reasons.append(f"“{label}” is not usually shown at {time_of_day}.")
    return _resolution("location", wanted, drawer, confidence, source, label, reason=" ".join(reasons),
                       drawn_as=BACKGROUNDS.get(drawer, drawer))


def resolve_prop(vocab: Vocabulary, wanted: str, time_of_day: str, source: str, drawer: Optional[str]) -> dict:
    """One prop. `drawer` is the place's background, to know what it already draws."""
    label = vocab.label("props", wanted, wanted)
    if wanted == UNKNOWN or not vocab.has("props", wanted):
        return _resolution("prop", wanted, None, 0.0, source, label if wanted != UNKNOWN else "Unknown prop",
                           reason="The editor does not know this prop." if wanted != UNKNOWN else "A prop was asked for but not named.", draw=False)
    entry = vocab.get("props", wanted)
    trust = SOURCE_TRUST.get(source, SOURCE_TRUST["model"])
    mismatch = bool(entry and entry.time_of_day_ok and time_of_day not in ("unspecified", "") and time_of_day not in entry.time_of_day_ok)
    if wanted in registry.SKY_PROPS:  # drawn by the sky, so it is right only when the sky would show it
        confidence = trust * (TIME_MISMATCH["sky"] if mismatch else 1.0)
        reason = f"The sky at {time_of_day} does not show the {label.lower()}." if mismatch else ""
        return _resolution("prop", wanted, wanted, confidence, source, label, reason=reason, draw=False, drawn_by="sky")
    if wanted not in registry.DRAWN_PROPS:
        return _resolution("prop", wanted, None, 0.0, source, label, reason=f"There is no picture of “{label}” yet.", draw=False)
    confidence = trust * (TIME_MISMATCH["props"] if mismatch else 1.0)
    reason = f"“{label}” is not usually shown at {time_of_day}." if mismatch else ""
    if drawer and wanted in registry.BUILTIN_PROPS.get(drawer, ()):
        return _resolution("prop", wanted, wanted, confidence, source, label, reason=reason, draw=False, drawn_by="background")
    return _resolution("prop", wanted, wanted, confidence, source, label, reason=reason, draw=True, drawn_by="prop")


def resolve_pose(wanted: str, source: str) -> dict:
    label = wanted.replace("_", " ") if wanted != UNKNOWN else "No pose given"
    trust = SOURCE_TRUST.get(source, SOURCE_TRUST["model"])
    if wanted == UNKNOWN:  # the character is shown standing, and the report says that was not decided
        return _resolution("pose", wanted, "stand", 0.7, source, label, reason="No pose was given, so the character stands.")
    entry = registry.POSE_ART.get(wanted)
    if entry is None:
        return _resolution("pose", wanted, "stand", 0.0, source, label,
                           reason=f"There is no picture of the pose “{label}” yet.")
    drawn, base, face, difference = entry
    return _resolution("pose", wanted, drawn, base * trust, source, label, reason=f"Drawn as {difference}." if difference else "", face=face)


def resolve_expression(wanted: str, fallback: str, source: str) -> dict:
    trust = SOURCE_TRUST.get(source, SOURCE_TRUST["model"])
    if wanted in registry.FACES:
        return _resolution("expression", wanted, wanted, trust, source, wanted)
    if wanted == UNKNOWN or not wanted:  # the face follows the emotion of the scene or of the line
        return _resolution("expression", UNKNOWN, fallback, 0.85, "scene", fallback, reason="No face was given, so it follows the emotion of the scene.")
    return _resolution("expression", wanted, fallback, 0.5, source, wanted, reason=f"There is no face called “{wanted}”.")


def resolve_metaphor(vocab: Vocabulary, wanted: Optional[str], source: str) -> Optional[dict]:
    if not wanted or wanted == UNKNOWN:
        return None
    label = vocab.label("metaphors", wanted, wanted)
    if wanted not in registry.DRAWN_METAPHORS:
        return _resolution("metaphor", wanted, None, 0.5, source, label, required=False,
                           reason=f"There is no picture of “{label}” yet. The place and the people are still drawn.")
    return _resolution("metaphor", wanted, wanted, SOURCE_TRUST.get(source, SOURCE_TRUST["model"]), source, label, required=False)


# ---- one scene --------------------------------------------------------------------------------


def _expression_for(scene: dict, character_id: str) -> str:
    for line in scene.get("dialogue", []):
        if line["character_id"] == character_id:
            return line.get("emotion") or scene["emotion"]
    return scene["emotion"]


def _summary(items: List[dict]) -> dict:
    counts = {"ok": 0, "review": 0, "unresolved": 0}
    for item in items:
        counts[item["status"]] += 1
    status = "unresolved" if counts["unresolved"] else ("review" if counts["review"] else "ok")
    return {"status": status, "green": counts["ok"], "yellow": counts["review"], "red": counts["unresolved"]}


def _override_resolution(kind: str, wanted: str, art_id: str, label: str, source: str = "override", **extra) -> dict:
    return _resolution(kind, wanted, art_id, 1.0, source, label, reason="Chosen by you.", **extra)


def resolve_scene(story: dict, scene: dict, overrides: Optional[dict] = None, asset_kinds: Optional[Dict[str, str]] = None,
                  vocab: Optional[Vocabulary] = None) -> dict:
    """Everything the composer needs to know about a scene's pictures, and how sure each is.

    Pure: no files, no database. `overrides` are the user's choices for the scene (see composer.validate_overrides).
    """
    overrides, asset_kinds = overrides or {}, asset_kinds or {}
    vocab = vocab or load_vocabulary()
    direction = scene.get("direction")
    v2 = bool(direction)
    time_of_day = scene.get("time_of_day") or "unspecified"
    sources = (direction or {}).get("sources", {}) if v2 else {}
    text = f"{scene.get('location', '')} {scene.get('visual_description', '')}"

    # place -------------------------------------------------------------------------------------
    # First what the story alone says, then the user's choice on top of it.
    if v2:
        automatic = resolve_location(vocab, direction.get("location", UNKNOWN), time_of_day, sources.get("location", "model"), direction.get("note", ""))
    else:  # no director tags: the older keyword rules, reported as a guess
        guess = match_background(scene.get("location", ""), scene.get("visual_description", ""))
        if guess:
            automatic = _resolution("location", scene.get("location", ""), guess, LEGACY_TRUST, "legacy", BACKGROUNDS.get(guess, guess),
                                    reason="Picked by keywords in the scene text, not decided by the story.", drawn_as=BACKGROUNDS.get(guess, guess))
        else:
            automatic = _resolution("location", scene.get("location", ""), None, 0.0, "legacy", scene.get("location", "") or "No place given",
                                    reason="No keyword in the scene text points to a picture.")
    # What is drawn when nothing is chosen. A place with no picture is never swapped for another place:
    # the placeholder says so on screen. (Only a storyboard with no director tags keeps the old open field.)
    automatic_background = automatic["id"] or (PLACEHOLDER_BACKGROUND if v2 else "field")

    chosen = overrides.get("background")
    location, drawer = automatic, automatic["id"]
    if chosen and chosen.startswith(CUSTOM_PREFIX) and asset_kinds.get(chosen[len(CUSTOM_PREFIX):]) == "background":
        location = _override_resolution("location", chosen, "custom", "Your uploaded picture", source="upload")
    elif chosen and chosen in BACKGROUNDS:
        location = _override_resolution("location", chosen, chosen, BACKGROUNDS[chosen])
        drawer = chosen
    background_id = location["id"] or automatic_background

    # props -------------------------------------------------------------------------------------
    props: List[dict] = []
    if overrides.get("props") is not None:
        for prop_id in overrides["props"]:
            if prop_id in PROPS:  # a prop you chose is always drawn, even if the place has one like it
                props.append(_override_resolution("prop", prop_id, prop_id, PROPS[prop_id], draw=True, drawn_by="prop"))
    elif v2:
        seen = set()
        for wanted in direction.get("props", []):
            if wanted in seen:
                continue
            seen.add(wanted)
            props.append(resolve_prop(vocab, wanted, time_of_day, sources.get("props", "model"), drawer))
        shown = 0
        for item in props:  # at most MAX_PROPS are drawn in one picture; the rest are reported, not dropped silently
            if item["draw"] and item["id"]:
                shown += 1
                if shown > MAX_PROPS:
                    item.update(draw=False, status="review", reason="Not drawn: too many props for one picture.", confidence=min(item["confidence"], 0.7))
    else:
        for prop_id in detect_props(scene.get("location", ""), scene.get("visual_description", ""), drawer or "field"):
            props.append(_resolution("prop", prop_id, prop_id, LEGACY_TRUST, "legacy", PROPS[prop_id],
                                     reason="Picked by keywords in the scene text.", draw=True, drawn_by="prop"))

    # people ------------------------------------------------------------------------------------
    directed = {c["id"]: c for c in (direction or {}).get("characters", [])} if v2 else {}
    chosen_people = overrides.get("characters", {})
    characters: Dict[str, dict] = {}
    if v2:
        for cid in scene.get("characters_present", []):
            tag, mine = directed.get(cid, {}), chosen_people.get(cid, {})
            char_source = sources.get("characters", "model")
            pose = (_override_resolution("pose", mine["pose"], mine["pose"], mine["pose"].replace("_", " ")) if mine.get("pose")
                    else resolve_pose(tag.get("pose", UNKNOWN), char_source))
            fallback = pose.get("face") or _expression_for(scene, cid)
            face = (_override_resolution("expression", mine["expression"], mine["expression"], mine["expression"]) if mine.get("expression")
                    else resolve_expression(tag.get("expression", UNKNOWN), fallback, char_source))
            characters[cid] = {"pose": pose, "expression": face}

    # Someone who writes or types needs something to write at. It is added to the report, not slipped in:
    # the desk shows as a prop with the source "implied".
    writes = any(pair["pose"]["id"] == "write_type" for pair in characters.values())
    if v2 and writes and overrides.get("props") is None and not any(p["draw"] and p["id"] in ("desk", "table") for p in props):
        props.insert(0, _resolution("prop", "desk", "desk", 0.9, "implied", "Desk", reason="Added so the person has something to write at.",
                                    draw=True, drawn_by="prop"))

    metaphor = resolve_metaphor(vocab, direction.get("metaphor"), sources.get("metaphor", "model")) if v2 else None

    weather = None
    if overrides.get("weather") in WEATHER:
        weather = overrides["weather"]
    elif v2:
        weather = {"rain": "rain", "fog": "fog"}.get(direction.get("weather", "clear"), "none")

    graded = [location] + props + ([metaphor] if metaphor else []) + [r for pair in characters.values() for r in (pair["pose"], pair["expression"])]
    return {
        "v2": v2, "background": background_id, "automatic_background": automatic_background, "location": location, "props": props,
        "draw_props": [p["id"] for p in props if p.get("draw") and p["id"]], "characters": characters, "metaphor": metaphor,
        "weather": weather, "clock": clock_time(text + " " + scene.get("narration", "")),
        "summary": _summary(graded),
    }
