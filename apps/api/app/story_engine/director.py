"""Stage 2: the Scene Director (update plan v2, 10.4). Small calls, English tags, closed lists.

The program has already cut the story into scenes. For a few scenes at a time the model is shown the
story's beats and the lists of allowed ids, and answers with tags only: place, props, who stands how,
the feeling, the shot. It writes no story. What the writer fixed with a `[জায়গা: ...]` hint is shown
to it as fixed and put back over its answer afterwards, so the writer always wins. An answer that breaks a rule
is asked for again with the reason (only that call); after the last try the scene gets safe tags and a
`review:` flag.
"""
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.schemas.story import CameraMove, Emotion, Language, TimeOfDay
from app.story_engine.hints import Hint, resolve_time
from app.story_engine.json_extract import JSONExtractError, extract_json
from app.story_engine.planner import ScenePlan
from app.story_engine.segmenter import Beat
from app.story_engine.speakers import Named, Resolution, match_tokens
from app.story_engine.story_card import StoryCard, english_problems
from app.story_engine.vocab import UNKNOWN, Vocabulary

SHOTS = ("wide", "medium", "close_up")
CAMERAS = tuple(m.value for m in CameraMove)
TIMES = tuple(t.value for t in TimeOfDay)
EMOTIONS = tuple(e.value for e in Emotion)
CHUNK_SCENES = 3      # scenes per call, ...
CHUNK_BEATS = 5       # ... or beats per call, whichever is reached first
MAX_PROPS = 6
MAX_SFX = 3
REVIEW = "review:"    # a flag that starts with this is a problem the approve gate lists
INFO = "info:"


def scene_uid(index: int) -> str:
    return f"s{index}"


@dataclass
class SceneTags:
    uid: str
    location: str = UNKNOWN
    time_of_day: str = "unspecified"
    weather: str = "clear"
    props: List[str] = field(default_factory=list)
    characters: List[Tuple[str, str, str]] = field(default_factory=list)   # (character id, pose, expression)
    emotion: str = "neutral"
    mood: str = ""
    title: str = ""
    shot: str = "medium"
    camera: str = "static"
    metaphor: Optional[str] = None
    sfx: List[str] = field(default_factory=list)
    music_mood: str = "none"
    note: str = ""
    dialogue_emotions: Dict[str, str] = field(default_factory=dict)   # beat uid -> emotion
    speakers: Dict[str, str] = field(default_factory=dict)            # beat uid -> character id (only where the program could not tell)
    flags: List[str] = field(default_factory=list)
    sources: Dict[str, str] = field(default_factory=dict)


@dataclass
class Fixed:
    """What the writer fixed for a scene with hints, already turned into ids."""
    location: Optional[str] = None
    time_of_day: Optional[str] = None
    props: List[str] = field(default_factory=list)
    pose: Optional[Tuple[Optional[str], str]] = None         # (character id or None for the first one, pose id)
    expression: Optional[Tuple[Optional[str], str]] = None
    emotion: Optional[str] = None
    sfx: List[str] = field(default_factory=list)
    metaphor: Optional[str] = None
    flags: List[str] = field(default_factory=list)


def resolve_hints(hints: Sequence[Hint], vocab: Vocabulary, characters: Sequence[Named]) -> Fixed:
    """The writer's hints for one scene as ids. A hint that names nothing in the vocabulary becomes a `review:` flag."""
    fixed = Fixed()
    for hint in hints:
        if not hint.understood:
            fixed.flags.append(f"{REVIEW}direction_not_understood:{hint.raw[:50]}")
            continue
        for value in hint.values or ("",):
            if hint.key == "location":
                found = vocab.match("locations", value)
                if found:
                    fixed.location = found
                else:
                    fixed.flags.append(f"{REVIEW}hint_place_not_in_list:{value[:40]}")
            elif hint.key == "time":
                found = resolve_time(value)
                if found:
                    fixed.time_of_day = found
                else:
                    fixed.flags.append(f"{REVIEW}hint_time_not_understood:{value[:40]}")
            elif hint.key == "props":
                found = vocab.match("props", value)
                if found:
                    fixed.props.append(found)
                else:
                    fixed.flags.append(f"{REVIEW}hint_prop_not_in_list:{value[:40]}")
            elif hint.key in ("pose", "expression"):
                kind = "poses" if hint.key == "pose" else "expressions"
                found = vocab.match(kind, value)
                who = match_tokens(value.split(), characters)
                if found:
                    setattr(fixed, hint.key, (who, found))
                else:
                    fixed.flags.append(f"{REVIEW}hint_{hint.key}_not_in_list:{value[:40]}")
            elif hint.key == "emotion":
                found = vocab.match("expressions", value)
                if found in EMOTIONS:
                    fixed.emotion = found
                else:
                    fixed.flags.append(f"{REVIEW}hint_emotion_not_in_list:{value[:40]}")
            elif hint.key == "sfx":
                found = vocab.match("sfx", value)
                if found:
                    fixed.sfx.append(found)
                else:
                    fixed.flags.append(f"{REVIEW}hint_sound_not_in_list:{value[:40]}")
            elif hint.key == "metaphor":
                found = vocab.match("metaphors", value)
                if found:
                    fixed.metaphor = found
                else:
                    fixed.flags.append(f"{REVIEW}hint_metaphor_not_in_list:{value[:40]}")
            elif hint.key == "card":
                fixed.flags.append(f"{INFO}card_hint_for_the_dialogue_engine")
    return fixed


def chunk_plans(plans: Sequence[ScenePlan]) -> List[List[ScenePlan]]:
    chunks: List[List[ScenePlan]] = []
    current: List[ScenePlan] = []
    beats = 0
    for plan in plans:
        if current and (len(current) >= CHUNK_SCENES or beats + len(plan.beats) > CHUNK_BEATS):
            chunks.append(current)
            current, beats = [], 0
        current.append(plan)
        beats += len(plan.beats)
    if current:
        chunks.append(current)
    return chunks


def director_schema(vocab: Vocabulary, character_ids: Sequence[str], scene_uids: Sequence[str],
                    dialogue_uids: Sequence[str], unresolved_uids: Sequence[str]) -> dict:
    def one_of(values) -> dict:
        return {"type": "string", "enum": list(values)}

    with_unknown = lambda kind: [*vocab.ids(kind), UNKNOWN]
    characters = list(character_ids) or [UNKNOWN]
    shown = {
        "type": "object", "additionalProperties": False,
        "properties": {"id": one_of(characters), "pose": one_of(with_unknown("poses")),
                       "expression": one_of(with_unknown("expressions"))},
    }
    shown["required"] = list(shown["properties"])
    scene = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "uid": one_of(scene_uids),
            "title": {"type": "string", "maxLength": 60},
            "location": one_of(with_unknown("locations")),
            "time_of_day": one_of(TIMES),
            "weather": one_of(vocab.ids("weather")),
            "props": {"type": "array", "maxItems": MAX_PROPS, "items": one_of(vocab.ids("props"))},
            "characters": {"type": "array", "maxItems": 6, "items": shown},
            "emotion": one_of(EMOTIONS),
            "mood": {"type": "string", "maxLength": 40},
            "shot": one_of(SHOTS),
            "camera": one_of(CAMERAS),
            "metaphor": one_of(["none", *vocab.ids("metaphors")]),
            "sfx": {"type": "array", "maxItems": MAX_SFX, "items": one_of(vocab.ids("sfx"))},
            "music_mood": one_of(vocab.ids("music_moods")),
            "note": {"type": "string", "maxLength": 100},
            "dialogue_emotions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["beat", "emotion"],
                "properties": {"beat": one_of(dialogue_uids or ["none"]), "emotion": one_of(EMOTIONS)}}},
            "speakers": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["beat", "character"],
                "properties": {"beat": one_of(unresolved_uids or ["none"]), "character": one_of(characters)}}},
        },
    }
    scene["required"] = list(scene["properties"])
    return {"type": "object", "additionalProperties": False, "required": ["scenes"],
            "properties": {"scenes": {"type": "array", "items": scene}}}


EXAMPLE_ANSWER = {"scenes": [{
    "uid": "s1", "title": "Window at night", "location": "bedroom_window", "time_of_day": "night", "weather": "clear",
    "props": ["window_frame", "wall_clock"], "characters": [{"id": "mira", "pose": "sit_window", "expression": "pensive"}],
    "emotion": "calm", "mood": "quiet", "shot": "close_up", "camera": "zoom_in", "metaphor": "none", "sfx": ["night_ambience"],
    "music_mood": "reflective", "note": "", "dialogue_emotions": [], "speakers": []}]}


def system_prompt(vocab: Vocabulary) -> str:
    lists = "\n".join(f"- {name}: {', '.join(vocab.ids(kind))}" for name, kind in (
        ("location", "locations"), ("props", "props"), ("pose", "poses"), ("expression", "expressions"),
        ("metaphor", "metaphors"), ("sfx", "sfx"), ("weather", "weather"), ("music_mood", "music_moods")))
    return (
        "You are a visual director for a 2D animated short. You tag scenes; you never write story text.\n"
        "Reply with one JSON object only, in English, with the key \"scenes\".\n\n"
        "Rules:\n"
        "- The story text is Bengali or English. Never rewrite, translate, summarize or repeat it.\n"
        "- Every id must come from the allowed lists. If nothing fits, use \"unknown\" and say in \"note\" what is missing "
        "(at most 12 words). Never use a different place just to fill the field.\n"
        "- Use only character ids from the story card. Do not invent people, places or events the text does not mention.\n"
        "- Give one entry per scene, with the scene's uid, in the same order.\n"
        "- location: where the scene happens. If the text does not say, keep the place of the previous scene.\n"
        "- shot: wide for a new place, medium for action, close_up for strong emotion or speech.\n"
        "- characters: who is visible, each with a pose and an expression. A speaker is always visible.\n"
        "- props: only things the text mentions or clearly implies, at most 6.\n"
        "- metaphor: an id only when the text is figurative (for example many voices judging someone); otherwise \"none\".\n"
        "- dialogue_emotions: the feeling of each spoken line, by beat uid. speakers: only for beats whose speaker is \"?\".\n"
        "- A value listed under \"fixed\" was set by the writer: copy it exactly.\n"
        "- Keep every list short. Do not repeat yourself.\n\n"
        "Allowed values:\n" + lists + f"\n- time_of_day: {', '.join(TIMES)}\n- emotion: {', '.join(EMOTIONS)}\n"
        f"- shot: {', '.join(SHOTS)}\n- camera: {', '.join(CAMERAS)}\n\n"
        "Example of the exact shape:\n" + json.dumps(EXAMPLE_ANSWER, ensure_ascii=False)
    )


def _beat_json(beat: Beat, speaker_id: Optional[str]) -> dict:
    item = {"uid": beat.uid, "kind": beat.kind, "text": beat.text}
    if beat.is_speech:
        item["speaker"] = speaker_id or "?"
        if beat.tag_text:
            item["stage_direction"] = beat.tag_text
    return item


def summarize(tags: SceneTags) -> str:
    """One line about the scene before, so the next call keeps place, time and cast steady."""
    who = ", ".join(c[0] for c in tags.characters) or "nobody"
    return (f"location={tags.location}, time_of_day={tags.time_of_day}, characters={who}, "
            f"emotion={tags.emotion}")


def director_messages(card: StoryCard, chunk: Sequence[ScenePlan], vocab: Vocabulary, *, previous_summary: Optional[str],
                      speaker_of: Dict[str, Optional[str]], fixed: Dict[str, Fixed], language: Language,
                      previous: Optional[str] = None, error: Optional[str] = None) -> list:
    payload = {
        "story_card": {"setting": card.setting, "tone": card.tone,
                       "characters": [{"id": c.id, "name": c.name_en, "role": c.role} for c in card.characters],
                       "groups": [{"id": g.id, "label": g.label_en} for g in card.groups]},
        "previous_scene": previous_summary,
        "scenes": [],
    }
    for plan in chunk:
        entry = {"uid": scene_uid(plan.index), "beats": [_beat_json(b, speaker_of.get(b.uid)) for b in plan.beats]}
        scene_fixed = fixed.get(scene_uid(plan.index))
        if scene_fixed:
            keep = {}
            if scene_fixed.location:
                keep["location"] = scene_fixed.location
            if scene_fixed.time_of_day:
                keep["time_of_day"] = scene_fixed.time_of_day
            if scene_fixed.props:
                keep["props"] = scene_fixed.props
            if scene_fixed.emotion:
                keep["emotion"] = scene_fixed.emotion
            if keep:
                entry["fixed"] = keep
        payload["scenes"].append(entry)
    messages = [{"role": "system", "content": system_prompt(vocab)},
                {"role": "user", "content": "Tag these scenes.\n" + json.dumps(payload, ensure_ascii=False)}]
    if previous is not None and error:
        messages.append({"role": "assistant", "content": previous[:4000]})
        messages.append({"role": "user", "content": f"That answer was rejected: {error}\nReturn the complete corrected JSON object only."})
    return messages


def _pick(value, allowed, label: str, problems: List[str], *, extra: Sequence[str] = ()) -> Optional[str]:
    if isinstance(value, str) and (value in allowed or value in extra):
        return value
    problems.append(f"{label} '{value}' is not an allowed value")
    return None


def parse_director(raw: str, chunk: Sequence[ScenePlan], vocab: Vocabulary, character_ids: Sequence[str],
                   dialogue_uids: Sequence[str], unresolved_uids: Sequence[str]) -> Tuple[List[SceneTags], List[str]]:
    """(tags for every scene in the chunk, []) or ([], the problems in plain words)."""
    try:
        data = extract_json(raw)
    except JSONExtractError as exc:
        return [], [str(exc)]
    items = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return [], ['the answer must be {"scenes": [...]}']
    by_uid = {item.get("uid"): item for item in items if isinstance(item, dict)}
    problems: List[str] = []
    result: List[SceneTags] = []
    characters = set(character_ids)
    for plan in chunk:
        uid = scene_uid(plan.index)
        item = by_uid.get(uid)
        if item is None:
            problems.append(f"scene {uid} is missing from the answer")
            continue
        label = f"scene {uid}"
        tags = SceneTags(uid=uid)
        tags.location = _pick(item.get("location"), vocab.ids("locations"), f"{label} location", problems, extra=(UNKNOWN,)) or UNKNOWN
        tags.time_of_day = _pick(item.get("time_of_day"), TIMES, f"{label} time_of_day", problems) or "unspecified"
        tags.weather = _pick(item.get("weather"), vocab.ids("weather"), f"{label} weather", problems) or "clear"
        props = item.get("props") if isinstance(item.get("props"), list) else []
        for prop in props:
            if not (isinstance(prop, str) and vocab.has("props", prop)):
                problems.append(f"{label} prop '{prop}' is not in the allowed list")
        tags.props = list(dict.fromkeys(p for p in props if isinstance(p, str) and vocab.has("props", p)))[:MAX_PROPS]
        for shown in (item.get("characters") if isinstance(item.get("characters"), list) else []):
            if not isinstance(shown, dict):
                continue
            cid = shown.get("id")
            if cid not in characters:
                problems.append(f"{label} uses character '{cid}', who is not in the story card")
                continue
            pose = _pick(shown.get("pose"), vocab.ids("poses"), f"{label} pose", problems, extra=(UNKNOWN,)) or UNKNOWN
            expression = _pick(shown.get("expression"), vocab.ids("expressions"), f"{label} expression", problems,
                               extra=(UNKNOWN,)) or UNKNOWN
            if all(c[0] != cid for c in tags.characters):
                tags.characters.append((cid, pose, expression))
        tags.emotion = _pick(item.get("emotion"), EMOTIONS, f"{label} emotion", problems) or "neutral"
        tags.shot = _pick(item.get("shot"), SHOTS, f"{label} shot", problems) or "medium"
        tags.camera = _pick(item.get("camera"), CAMERAS, f"{label} camera", problems) or "static"
        metaphor = item.get("metaphor")
        if metaphor in (None, "none"):
            tags.metaphor = None
        elif isinstance(metaphor, str) and vocab.has("metaphors", metaphor):
            tags.metaphor = metaphor
        else:
            problems.append(f"{label} metaphor '{metaphor}' is not in the allowed list")
        sfx = item.get("sfx") if isinstance(item.get("sfx"), list) else []
        for sound in sfx:
            if not (isinstance(sound, str) and vocab.has("sfx", sound)):
                problems.append(f"{label} sfx '{sound}' is not in the allowed list")
        tags.sfx = list(dict.fromkeys(s for s in sfx if isinstance(s, str) and vocab.has("sfx", s)))[:MAX_SFX]
        tags.music_mood = _pick(item.get("music_mood"), vocab.ids("music_moods"), f"{label} music_mood", problems) or "none"
        for key, limit in (("title", 60), ("mood", 40), ("note", 100)):
            value = item.get(key)
            value = value.strip()[:limit] if isinstance(value, str) else ""
            problems.extend(english_problems(f"{label} {key}", value))
            setattr(tags, key, value)
        for entry in item.get("dialogue_emotions") or []:
            if isinstance(entry, dict) and entry.get("beat") in dialogue_uids and entry.get("emotion") in EMOTIONS:
                tags.dialogue_emotions[entry["beat"]] = entry["emotion"]
        for entry in item.get("speakers") or []:
            if isinstance(entry, dict) and entry.get("beat") in unresolved_uids and entry.get("character") in characters:
                tags.speakers[entry["beat"]] = entry["character"]
        tags.sources = {k: "model" for k in ("location", "time_of_day", "props", "characters", "emotion")}
        result.append(tags)
    if problems:
        return [], problems
    return result, []


def safe_tags(plan: ScenePlan, previous: Optional[SceneTags], speaker_ids: Sequence[str]) -> SceneTags:
    """What a scene gets when the model could not be made to answer properly: nothing guessed, flagged for review."""
    tags = SceneTags(uid=scene_uid(plan.index))
    if previous is not None:
        tags.location = previous.location
        tags.time_of_day = previous.time_of_day
        tags.weather = previous.weather
        tags.sources = {"location": "inherited", "time_of_day": "inherited"}
    tags.characters = [(cid, "unknown", "unknown") for cid in dict.fromkeys(speaker_ids)]
    tags.note = "the director did not answer this scene"
    tags.flags.append(f"{REVIEW}director_failed")
    return tags


def apply_fixed(tags: SceneTags, fixed: Fixed) -> None:
    """The writer's hints win over everything the model said."""
    if fixed.location:
        tags.location, tags.sources["location"] = fixed.location, "hint"
        tags.note = "" if tags.note.startswith("the director did not") else tags.note
    if fixed.time_of_day:
        tags.time_of_day, tags.sources["time_of_day"] = fixed.time_of_day, "hint"
    for prop in fixed.props:
        if prop not in tags.props:
            tags.props.append(prop)
    if fixed.emotion:
        tags.emotion = fixed.emotion
    for sound in fixed.sfx:
        if sound not in tags.sfx:
            tags.sfx.append(sound)
    if fixed.metaphor:
        tags.metaphor = fixed.metaphor
    for attr, index in (("pose", 1), ("expression", 2)):
        chosen = getattr(fixed, attr)
        if not chosen:
            continue
        who, value = chosen
        if not tags.characters:
            continue
        target = who if who and any(c[0] == who for c in tags.characters) else tags.characters[0][0]
        tags.characters = [tuple(value if k == index else v for k, v in enumerate(c)) if c[0] == target else c
                           for c in tags.characters]
    tags.flags.extend(fixed.flags)
