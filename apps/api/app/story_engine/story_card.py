"""Stage 1: the Story Card (update plan v2, 10.3). One small call; the answer is English tags.

The model reads the story and says who is in it and what they look like, choosing looks from the
closed lists. It never writes Bengali: the Bengali name of a character must be copied from the story
and is checked against it. A card that breaks a rule is asked for again with the reason; if it still
breaks one, `fallback_card` makes a card from the names the program found, and the looks stay empty so
the Character editor and the approve gate show what is missing (no invented default look).
"""
import json
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from app.schemas.story import Language
from app.story_engine.json_extract import JSONExtractError, extract_json
from app.story_engine.segmenter import Segmented
from app.story_engine.textutil import compare_key, has_bengali, mixed_script_tokens, repeated_phrase
from app.story_engine.vocab import Vocabulary

GENDERS = ("male", "female", "unknown")
AGE_GROUPS = ("child", "teen", "adult", "elder")
AGE_WORDS = {"child": "child", "teen": "teenager", "adult": "adult", "elder": "elderly"}
GENDER_WORDS = {"male": "male", "female": "female", "unknown": "person"}
PALETTE = ("black", "white", "red", "blue", "navy", "green", "yellow", "orange", "purple", "pink", "brown", "grey", "teal", "maroon")
GROUP_KINDS = ("crowd", "audience", "family", "classmates", "other")
MAX_CARD_CHARACTERS = 8
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
LANGUAGE_NAMES = {Language.BN: "Bengali", Language.EN: "English"}


@dataclass(frozen=True)
class CardCharacter:
    id: str
    name_bn: str                       # copied from the story (for an English story: the name as written)
    name_en: str
    role: str
    gender: str = "unknown"
    age_group: str = "adult"
    hair: str = ""                     # vocabulary ids; empty = the story engine could not tell
    skin: str = ""
    wardrobe: str = ""
    accessories: Tuple[str, ...] = ()
    colors: Tuple[str, ...] = ()
    described: bool = True             # False: made by `fallback_card`; its look must be filled in by hand


@dataclass(frozen=True)
class CardGroup:
    id: str
    label_en: str
    kind: str


@dataclass(frozen=True)
class StoryCard:
    title_en: str
    logline: str
    setting: str
    tone: str
    characters: Tuple[CardCharacter, ...]
    groups: Tuple[CardGroup, ...] = ()
    fallback: bool = False


def card_schema(vocab: Vocabulary) -> dict:
    def pick(kind: str) -> dict:
        return {"type": "string", "enum": list(vocab.ids(kind))}

    character = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "id": {"type": "string", "pattern": ID_PATTERN.pattern},
            "name_bn": {"type": "string", "maxLength": 60},
            "name_en": {"type": "string", "maxLength": 40},
            "role": {"type": "string", "maxLength": 40},
            "gender": {"type": "string", "enum": list(GENDERS)},
            "age_group": {"type": "string", "enum": list(AGE_GROUPS)},
            "hair": pick("hair"), "skin": pick("skin"), "wardrobe": pick("wardrobe"),
            "accessories": {"type": "array", "maxItems": 3, "items": pick("accessories")},
            "colors": {"type": "array", "minItems": 2, "maxItems": 3, "items": {"type": "string", "enum": list(PALETTE)}},
        },
    }
    group = {
        "type": "object", "additionalProperties": False,
        "properties": {"id": {"type": "string", "pattern": ID_PATTERN.pattern},
                       "label_en": {"type": "string", "maxLength": 40},
                       "kind": {"type": "string", "enum": list(GROUP_KINDS)}},
    }
    for item in (character, group):
        item["required"] = list(item["properties"])
    schema = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "title_en": {"type": "string", "maxLength": 80},
            "logline": {"type": "string", "maxLength": 300},
            "setting": {"type": "string", "maxLength": 120},
            "tone": {"type": "string", "maxLength": 60},
            "characters": {"type": "array", "maxItems": MAX_CARD_CHARACTERS, "items": character},
            "groups": {"type": "array", "maxItems": 4, "items": group},
        },
    }
    schema["required"] = list(schema["properties"])
    return schema


def _allowed(vocab: Vocabulary, kind: str) -> str:
    return ", ".join(vocab.ids(kind))


EXAMPLE_CARD = {
    "title_en": "The Lantern", "logline": "A girl walks home in the dark and finds her grandmother waiting with a lantern.",
    "setting": "a Bengali village at night, present day", "tone": "warm, quiet",
    "characters": [{"id": "mira", "name_bn": "মিরা", "name_en": "Mira", "role": "protagonist", "gender": "female",
                    "age_group": "child", "hair": "braids", "skin": "brown", "wardrobe": "frock",
                    "accessories": ["none"], "colors": ["yellow", "black"]}],
    "groups": [],
}


def system_prompt(vocab: Vocabulary, language: Language) -> str:
    return (
        "You tag a story for a 2D animation tool. You never write, translate, summarize or rewrite the story. "
        "Reply with one JSON object and nothing else.\n\n"
        "Rules:\n"
        f"- The story is written in {LANGUAGE_NAMES[language]}. Write every value in English letters except name_bn.\n"
        "- name_bn: copy the character's name exactly as the story writes it. For a person who has no name but speaks "
        "or acts (for example a friend), copy the word the story uses for them. Never invent a name.\n"
        "- id: lowercase latin letters, digits and underscores, starting with a letter, different for every character.\n"
        "- characters: the individual people in the story, at most 8. Do not list crowds or society as a character; "
        "put them in groups.\n"
        "- hair, skin, wardrobe, accessories, colors: choose only from the allowed lists. If the story does not "
        "describe a look, choose the simplest plausible one.\n"
        "- logline: one English sentence about what happens. Do not repeat yourself.\n\n"
        "Allowed values:\n"
        f"- hair: {_allowed(vocab, 'hair')}\n- skin: {_allowed(vocab, 'skin')}\n- wardrobe: {_allowed(vocab, 'wardrobe')}\n"
        f"- accessories: {_allowed(vocab, 'accessories')}\n- colors: {', '.join(PALETTE)}\n"
        f"- gender: {', '.join(GENDERS)}\n- age_group: {', '.join(AGE_GROUPS)}\n- group kind: {', '.join(GROUP_KINDS)}\n\n"
        "Top-level keys: title_en, logline, setting, tone, characters, groups.\n\n"
        "Example of the exact shape:\n" + json.dumps(EXAMPLE_CARD, ensure_ascii=False)
    )


def card_messages(story_text: str, language: Language, vocab: Vocabulary, *, speakers: Sequence[str] = (),
                  candidates: Sequence[str] = (), previous: Optional[str] = None, error: Optional[str] = None) -> list:
    user = f"Story:\n\n{story_text}"
    if speakers:
        user += ("\n\nThe story is a script. These speakers were found by a program. Every one of them must be a "
                 "character, with name_bn copied exactly: " + ", ".join(speakers))
    elif candidates:
        user += "\n\nWords found before speech verbs, which may be names or roles: " + ", ".join(candidates)
    messages = [{"role": "system", "content": system_prompt(vocab, language)}, {"role": "user", "content": user}]
    if previous is not None and error:
        messages.append({"role": "assistant", "content": previous[:6000]})
        messages.append({"role": "user", "content": f"That answer was rejected: {error}\nReturn the complete corrected JSON object only."})
    return messages


def english_problems(label: str, text: str) -> List[str]:
    """Problems with a field that must be plain English: Bengali letters, broken words, a loop."""
    problems = []
    if has_bengali(text):
        problems.append(f"{label} must be English but contains Bengali letters")
    if mixed_script_tokens(text):
        problems.append(f"{label} has a word that mixes scripts: {mixed_script_tokens(text)[0]}")
    loop = repeated_phrase(text)
    if loop:
        problems.append(f"{label} repeats itself ('{loop}')")
    return problems


def _text(value, limit: int) -> Optional[str]:
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def parse_card(raw: str, source_text: str, vocab: Vocabulary, *, required_names: Sequence[str] = ()) -> Tuple[Optional[StoryCard], List[str]]:
    """(card, []) when the answer passes every rule, else (None, the problems, in plain words)."""
    try:
        data = extract_json(raw)
    except JSONExtractError as exc:
        return None, [str(exc)]
    if not isinstance(data, dict):
        return None, ["the answer must be one JSON object"]
    problems: List[str] = []
    fields = {}
    for key, limit in (("title_en", 80), ("logline", 300), ("setting", 120), ("tone", 60)):
        value = _text(data.get(key), limit)
        if value is None:
            problems.append(f"{key} is missing")
        else:
            problems.extend(english_problems(key, value))
        fields[key] = value or ""
    raw_characters = data.get("characters")
    if not isinstance(raw_characters, list):
        return None, problems + ["characters must be a list"]
    source_key = compare_key(source_text)
    characters: List[CardCharacter] = []
    seen_ids, seen_names = set(), set()
    for number, item in enumerate(raw_characters[:MAX_CARD_CHARACTERS + 1], 1):
        if number > MAX_CARD_CHARACTERS:
            problems.append(f"at most {MAX_CARD_CHARACTERS} characters")
            break
        if not isinstance(item, dict):
            problems.append(f"characters[{number}] must be an object")
            continue
        cid = item.get("id")
        name_bn = _text(item.get("name_bn"), 60)
        label = f"character {cid or number}"
        if not isinstance(cid, str) or not ID_PATTERN.match(cid):
            problems.append(f"characters[{number}].id must be lowercase latin letters, digits or underscores")
            continue
        if cid in seen_ids:
            problems.append(f"character id '{cid}' is used twice")
        seen_ids.add(cid)
        if not name_bn:
            problems.append(f"{label}: name_bn is missing")
            continue
        if compare_key(name_bn) not in source_key:
            problems.append(f"{label}: name_bn '{name_bn}' is not written in the story; copy it exactly or leave the character out")
        if compare_key(name_bn) in seen_names:
            problems.append(f"{label}: '{name_bn}' is listed twice")
        seen_names.add(compare_key(name_bn))
        if mixed_script_tokens(name_bn):
            problems.append(f"{label}: name_bn mixes Bengali and Latin letters")
        name_en, role = _text(item.get("name_en"), 40) or cid, _text(item.get("role"), 40) or "character"
        problems.extend(english_problems(f"{label} name_en", name_en) + english_problems(f"{label} role", role))
        gender, age = item.get("gender"), item.get("age_group")
        if gender not in GENDERS:
            problems.append(f"{label}: gender must be one of {', '.join(GENDERS)}")
        if age not in AGE_GROUPS:
            problems.append(f"{label}: age_group must be one of {', '.join(AGE_GROUPS)}")
        picks = {}
        for kind in ("hair", "skin", "wardrobe"):
            value = item.get(kind)
            if not isinstance(value, str) or not vocab.has(kind, value):
                problems.append(f"{label}: {kind} '{value}' is not in the allowed list")
            picks[kind] = value if isinstance(value, str) else ""
        accessories = item.get("accessories") if isinstance(item.get("accessories"), list) else []
        bad = [a for a in accessories if not (isinstance(a, str) and vocab.has("accessories", a))]
        if bad:
            problems.append(f"{label}: accessories {bad} are not in the allowed list")
        colors = item.get("colors") if isinstance(item.get("colors"), list) else []
        bad_colors = [c for c in colors if c not in PALETTE]
        if bad_colors or len(colors) < 2:
            problems.append(f"{label}: colors must be 2 or 3 of {', '.join(PALETTE)}")
        characters.append(CardCharacter(
            id=cid, name_bn=name_bn, name_en=name_en, role=role,
            gender=gender if gender in GENDERS else "unknown", age_group=age if age in AGE_GROUPS else "adult",
            hair=picks["hair"], skin=picks["skin"], wardrobe=picks["wardrobe"],
            accessories=tuple(a for a in accessories if isinstance(a, str) and vocab.has("accessories", a)),
            colors=tuple(dict.fromkeys(c for c in colors if c in PALETTE)),
        ))
    for name in required_names:
        key = compare_key(name)
        if not any(compare_key(c.name_bn) == key or compare_key(c.name_bn).startswith(key) for c in characters):
            problems.append(f"the speaker '{name}' is in the script but is not a character; add it with name_bn '{name}'")
    groups: List[CardGroup] = []
    for item in (data.get("groups") or [])[:4] if isinstance(data.get("groups"), list) else []:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and ID_PATTERN.match(item["id"]):
            label = _text(item.get("label_en"), 40) or item["id"]
            problems.extend(english_problems(f"group {item['id']}", label))
            kind = item.get("kind") if item.get("kind") in GROUP_KINDS else "other"
            groups.append(CardGroup(item["id"], label, kind))
    if problems:
        return None, problems
    return StoryCard(fields["title_en"], fields["logline"], fields["setting"], fields["tone"],
                     tuple(characters), tuple(groups)), []


def fallback_card(segmented: Segmented, title: Optional[str] = None) -> StoryCard:
    """A card without the model: one character per name the program found, with no look. The Character
    editor and the approve gate then ask for what is missing."""
    names: List[str] = []
    if segmented.mode == "script":
        names = list(segmented.speakers)
    else:
        for beat in segmented.beats:
            if beat.is_speech and beat.speaker_tokens:
                first = beat.speaker_tokens[0]
                if first not in names:
                    names.append(first)
    characters = tuple(
        CardCharacter(id=f"speaker_{i}", name_bn=name, name_en=f"Speaker {i}", role="speaker", described=False)
        for i, name in enumerate(names[:MAX_CARD_CHARACTERS], 1))
    return StoryCard(title_en=title or "Untitled story", logline="", setting="", tone="", characters=characters, fallback=True)
