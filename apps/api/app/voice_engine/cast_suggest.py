"""Suggest a voice for each character (update plan v2, 12.3).

The suggestion uses only what is written down: the character's `gender` and `age_group` (kept from the Story
Card) and the `gender` and `age` of each voice in models/voices.json. Nothing is guessed. A character whose
gender the story does not give gets no suggestion, and a voice with no gender in the config is never matched.
The answer is a proposal: the page fills the pickers, the person listens and saves.
"""
from typing import Dict, Iterable, List, Optional, Sequence

# Character age group to the age words used in voices.json.
VOICE_AGE_FOR_GROUP = {"child": "child", "teen": "young", "adult": "adult", "elder": "older"}
_AGE_ORDER = ("child", "young", "adult", "older")


def _age_score(character_age: str, voice_age: str) -> int:
    """3 exact, 1 next to it or not stated by the voice, 0 further away."""
    wanted = VOICE_AGE_FOR_GROUP.get(character_age)
    if wanted is None:
        return 1  # the story does not give an age: any voice age is as good as another
    if not voice_age:
        return 1
    if voice_age == wanted:
        return 3
    if abs(_AGE_ORDER.index(voice_age) - _AGE_ORDER.index(wanted)) == 1:
        return 1
    return 0


def _usable(voice: dict, language: str) -> bool:
    return (voice.get("language") == language and bool(voice.get("available"))
            and voice.get("engine") != "placeholder" and voice.get("gender") in ("female", "male"))


def suggest_cast(characters: Sequence[dict], voices: Iterable[dict], *, language: str,
                 narrator_voice_id: Optional[str], lines: Optional[Dict[str, int]] = None) -> List[dict]:
    """One entry per character: `{character_id, name, voice_id, reason, shared_with}`.

    `characters` are storyboard characters (`id`, `name`, `gender`, `age_group`). `voices` are the dicts of
    `VoiceRegistry.describe()`. Characters with more lines choose first, so the main speakers get the best fit.
    Different characters get different voices, and none takes the narrator's voice, while there are enough voices;
    when there are not, a voice is shared and the entry says with whom.
    """
    lines = lines or {}
    voices = list(voices)
    pool = [v for v in voices if _usable(v, language)]
    order = sorted(range(len(characters)), key=lambda i: (-lines.get(characters[i]["id"], 0), i))
    taken: Dict[str, str] = {}  # voice id to the character that has it
    result: Dict[str, dict] = {}

    for index in order:
        character = characters[index]
        cid, name = character["id"], character["name"]
        entry = {"character_id": cid, "name": name, "voice_id": None, "reason": "", "shared_with": []}
        result[cid] = entry
        gender = character.get("gender", "unknown")
        if gender not in ("male", "female"):
            entry["reason"] = "The story does not say this character's gender, so no voice is suggested."
            continue
        fitting = [v for v in pool if v["gender"] == gender]
        if not fitting:
            entry["reason"] = (f"No available {gender} voice for this language."
                               if pool else "No voice has its gender set in models/voices.json, so none can be matched.")
            continue

        def rank(voice: dict):
            free = voice["id"] not in taken and voice["id"] != narrator_voice_id
            return (-int(free), -_age_score(character.get("age_group", "unknown"), voice.get("age", "")),
                    -int(bool(voice.get("verified"))), voice["id"])

        best = min(fitting, key=rank)
        entry["voice_id"] = best["id"]
        age_group = character.get("age_group", "unknown")
        age_part = ""
        if age_group in VOICE_AGE_FOR_GROUP:
            age_part = (f", {best['age']} age" if best.get("age") == VOICE_AGE_FOR_GROUP[age_group]
                        else (", age not set on the voice" if not best.get("age") else f", age differs ({best['age']})"))
        entry["reason"] = f"{gender.capitalize()} voice{age_part}."
        holder = taken.get(best["id"])
        if best["id"] == narrator_voice_id:
            entry["shared_with"].append("narrator")
            entry["reason"] += " No other voice fits, so it is the narrator's voice."
        elif holder is not None:
            entry["shared_with"].append(holder)
            entry["reason"] += " No other voice fits, so it is shared."
        else:
            taken[best["id"]] = cid
    return [result[c["id"]] for c in characters]
