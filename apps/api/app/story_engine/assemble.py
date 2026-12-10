"""Build the storyboard from the writer's beats, the Story Card and the director's tags.

Every word of narration and dialogue is copied from a beat. The model's tags fill only the fields that
describe pictures. Nothing here asks the model anything.
"""
from typing import Dict, List, Optional, Sequence

from app.schemas.story import (
    Character, DialogueLine, DirectedCharacter, Language, Scene, SceneDirection, Story,
)
from app.story_engine.clean import CleanStory
from app.story_engine.director import INFO, REVIEW, SceneTags
from app.story_engine.planner import ScenePlan
from app.story_engine.speakers import UNKNOWN_SPEAKER
from app.story_engine.story_card import AGE_WORDS, GENDER_WORDS, CardCharacter, StoryCard
from app.story_engine.vocab import UNKNOWN, Vocabulary

SHOT_WORDS = {"wide": "Wide shot", "medium": "Medium shot", "close_up": "Close-up"}
MIN_SCENE_SECONDS = 2.5


def _label(vocab: Vocabulary, kind: str, value: str) -> str:
    return vocab.label(kind, value, "")


def to_character(card_character: CardCharacter, vocab: Vocabulary) -> Character:
    if not card_character.described:
        return Character(id=card_character.id, name=card_character.name_bn, role=card_character.role,
                         appearance="not described yet")
    age = AGE_WORDS.get(card_character.age_group, "adult")
    parts = [f"{age} {GENDER_WORDS.get(card_character.gender, 'person')}",
             _label(vocab, "hair", card_character.hair), _label(vocab, "skin", card_character.skin)]
    wardrobe = _label(vocab, "wardrobe", card_character.wardrobe)
    if wardrobe:
        parts.append(f"wearing {wardrobe}")
    extras = [_label(vocab, "accessories", a) for a in card_character.accessories if a != "none"]
    return Character(
        id=card_character.id, name=card_character.name_bn, role=card_character.role, age_description=age,
        appearance=", ".join(p for p in parts if p),
        hair=_label(vocab, "hair", card_character.hair), clothing=wardrobe,
        colors=list(card_character.colors), distinctive_features=", ".join(extras) or "none",
        gender=card_character.gender if card_character.gender in ("male", "female") else "unknown",
        age_group=card_character.age_group if card_character.age_group in AGE_WORDS else "unknown",
    )


def unknown_speaker_character() -> Character:
    return Character(id=UNKNOWN_SPEAKER, name="Unknown speaker", role="unknown speaker", appearance="not described yet")


def _description(tags: SceneTags, vocab: Vocabulary, names: Dict[str, str], location_label: str) -> str:
    sentence = SHOT_WORDS.get(tags.shot, "Medium shot")
    if location_label:
        sentence += f", {location_label}"
    if tags.time_of_day not in ("unspecified", ""):
        sentence += f", {tags.time_of_day}"
    parts = [sentence + "."]
    for cid, pose, expression in tags.characters:
        bits = [b for b in (_label(vocab, "poses", pose), _label(vocab, "expressions", expression)) if b]
        parts.append(f"{names.get(cid, cid)}: {', '.join(bits)}." if bits else f"{names.get(cid, cid)} is in the scene.")
    if tags.metaphor:
        parts.append(f"Symbolic image: {_label(vocab, 'metaphors', tags.metaphor)}.")
    props = [_label(vocab, "props", p) for p in tags.props if _label(vocab, "props", p)]
    if props:
        parts.append("Visible: " + ", ".join(props) + ".")
    return " ".join(parts)[:800]


def _transition(current: SceneTags, following: Optional[SceneTags]) -> str:
    if following is None:
        return "fade"
    known = ("unspecified", "")
    if current.time_of_day not in known and following.time_of_day not in known \
            and current.time_of_day != following.time_of_day:
        return "fade"
    if bool(current.metaphor) != bool(following.metaphor):
        return "dissolve"
    return "cut"


def inherit(all_tags: List[SceneTags]) -> None:
    """A time of day the model left open keeps the scene before's, so night stays night. The place is never inherited here."""
    previous: Optional[SceneTags] = None
    for tags in all_tags:
        if tags.time_of_day == "unspecified" and previous is not None and previous.time_of_day != "unspecified":
            tags.time_of_day = previous.time_of_day
            tags.sources["time_of_day"] = "inherited"
        previous = tags


def build_story(*, clean: CleanStory, language: Language, card: StoryCard, plans: Sequence[ScenePlan],
                tags: Sequence[SceneTags], speaker_ids: Dict[str, Optional[str]], vocab: Vocabulary,
                sticky_flags: Optional[Dict[str, List[str]]] = None) -> Story:
    """`speaker_ids` maps every dialogue beat uid to a character id, or None when nobody could be found."""
    characters = [to_character(c, vocab) for c in card.characters]
    known = {c.id for c in characters}
    needs_placeholder = any(v is None or v not in known for v in speaker_ids.values())
    if needs_placeholder:
        characters.append(unknown_speaker_character())
        known.add(UNKNOWN_SPEAKER)
    names = {c.id: (next((cc.name_en for cc in card.characters if cc.id == c.id), c.name)) for c in characters}

    scenes: List[Scene] = []
    tags = list(tags)
    for position, (plan, tag) in enumerate(zip(plans, tags)):
        narration = " ".join(b.text for b in plan.beats if not b.is_speech)
        dialogue: List[DialogueLine] = []
        flags = list(tag.flags)
        for beat in plan.beats:
            if not beat.is_speech:
                continue
            who = speaker_ids.get(beat.uid)
            if who is None or who not in known:
                who = UNKNOWN_SPEAKER
                flags.append(f"{REVIEW}speaker_unknown:{beat.uid}")
            dialogue.append(DialogueLine(character_id=who, text=beat.text,
                                         emotion=tag.dialogue_emotions.get(beat.uid, tag.emotion)))
        present = [c[0] for c in tag.characters if c[0] in known]
        for line in dialogue:
            if line.character_id not in present:
                present.append(line.character_id)
        shown = [DirectedCharacter(id=c[0], pose=c[1], expression=c[2]) for c in tag.characters if c[0] in known]
        for cid in present:
            if all(s.id != cid for s in shown):
                shown.append(DirectedCharacter(id=cid))

        location_label = _label(vocab, "locations", tag.location)
        if tag.location == UNKNOWN:
            flags.append(f"{REVIEW}place_unknown" + (f":{tag.note[:60]}" if tag.note else ""))
        for sticky in (sticky_flags or {}).get(tag.uid, []):
            if sticky not in flags:
                flags.append(sticky)
        flags = list(dict.fromkeys(flags))[:12]

        direction = SceneDirection(
            location=tag.location, weather=tag.weather, props=list(tag.props), characters=shown, shot=tag.shot,
            metaphor=tag.metaphor, sfx=list(tag.sfx), music_mood=tag.music_mood, note=tag.note, flags=flags,
            sources=dict(tag.sources),
        )
        following = tags[position + 1] if position + 1 < len(tags) else None
        seconds = min(120.0, max(MIN_SCENE_SECONDS, round(plan.seconds * 2) / 2))
        scenes.append(Scene(
            id=f"scene-{plan.index:03d}", title=(tag.title or f"Scene {plan.index}")[:120],
            location=(location_label or tag.note or "unknown place")[:160],
            time_of_day=tag.time_of_day, mood=(tag.mood or tag.emotion)[:80], emotion=tag.emotion,
            narration=narration, dialogue=dialogue, characters_present=present,
            visual_description=_description(tag, vocab, names, location_label),
            camera=tag.camera, estimated_duration_seconds=seconds,
            transition=_transition(tag, following), direction=direction,
        ))

    first = next((b.text for plan in plans for b in plan.beats), "")
    summary = card.logline or first[:300] or "Story"
    title = (clean.title if clean.title and len(clean.title) <= 120 else card.title_en) or "Untitled story"
    return Story(title=title[:200], language=language, summary=summary[:1500], characters=characters, scenes=scenes)
