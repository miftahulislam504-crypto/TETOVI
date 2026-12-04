"""The checks a story engine v2 storyboard must pass (update plan v2, 10.6). Plain code, no language model.

| Check | What it looks at |
| --- | --- |
| Coverage | every word of the story is in the storyboard, in the writer's order, and nothing else is |
| Repetition | no sentence or phrase more often than the story itself has it |
| Script | no Bengali word broken by Latin letters; no Bengali in a field that must be English |
| Vocabulary | every picture tag is in the closed lists; a place or a speaker that is unknown is shown |
| Speakers | every spoken line has a known speaker who is in the scene (the speaker check lives in `scene_builder`) |
| Scene count | not too few scenes for the length of the story |
| IDs | scene ids in order (`scene_builder`) and no character used that does not exist (the Story schema) |

Each function takes the storyboard (and, where it needs it, the writer's text) and returns plain-language problems.
They are used twice: while the storyboard is made, to ask the model again for the part that failed, and by the
approve gate, so a storyboard that was edited afterwards is checked too.
"""
import difflib
from collections import Counter
from typing import Dict, List, Optional, Tuple

from app.schemas.story import Story
from app.story_engine.clean import clean_story
from app.story_engine.planner import MAX_SCENES, scene_floor, total_seconds
from app.story_engine.segmenter import Segmented, segment
from app.story_engine.speakers import UNKNOWN_SPEAKER
from app.story_engine.textutil import (
    compare_key, has_bengali, mixed_script_tokens, repeated_phrase, split_sentences, tokens,
)
from app.story_engine.vocab import UNKNOWN, load_vocabulary

COVERAGE_MIN = 0.98          # share of the story's characters that must be in the storyboard
EXTRA_MAX = 0.02             # share of extra characters (not in the story) that is tolerated
_FUZZY_MATCH = 0.8           # a beat that is almost there (a changed letter) still counts, with the loss counted


def is_v2_storyboard(story: Story) -> bool:
    """Made by the story engine v2: every scene carries the director's tags."""
    return bool(story.scenes) and all(scene.direction is not None for scene in story.scenes)


def _streams(story: Story) -> Tuple[str, str]:
    narration = "".join(compare_key(s.narration) for s in story.scenes)
    dialogue = "".join(compare_key(line.text) for s in story.scenes for line in s.dialogue)
    return narration, dialogue


def _match(expected: List[str], actual: str) -> Tuple[int, List[bool], List[str], int]:
    """Walk the expected pieces through `actual` in order. Returns characters matched, a mask of the
    characters of `actual` that were matched, the pieces that were not found, and how many were found out of order."""
    mask = [False] * len(actual)
    matched, cursor, out_of_order = 0, 0, 0
    missing: List[str] = []
    for piece in expected:
        if not piece:
            continue
        at = actual.find(piece, cursor)
        if at >= 0:
            matched += len(piece)
            for i in range(at, at + len(piece)):
                mask[i] = True
            cursor = at + len(piece)
            continue
        if actual.find(piece) >= 0:
            out_of_order += 1
        window = actual[cursor: cursor + len(piece) * 3 + 50]
        blocks = [b for b in difflib.SequenceMatcher(None, piece, window, autojunk=False).get_matching_blocks() if b.size]
        got = sum(b.size for b in blocks)
        if blocks and got / len(piece) >= _FUZZY_MATCH:
            matched += got
            for b in blocks:
                for i in range(cursor + b.b, cursor + b.b + b.size):
                    mask[i] = True
            cursor += max(b.b + b.size for b in blocks)
        else:
            missing.append(piece)
    return matched, mask, missing, out_of_order


def _unmatched_runs(actual: str, mask: List[bool], allowed: List[str]) -> List[str]:
    runs, current = [], []
    for ch, hit in zip(actual, mask):
        if hit:
            if current:
                runs.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        runs.append("".join(current))
    cleaned = []
    for run in runs:
        for tag in allowed:
            run = run.replace(tag, "")
        if run:
            cleaned.append(run)
    return cleaned


def segment_source(source_text: str, language: str) -> Segmented:
    return segment(clean_story(source_text), language)


def coverage_problems(story: Story, source_text: Optional[str]) -> List[str]:
    """The storyboard must hold the whole story, in order, and nothing the writer did not write."""
    if not source_text or not is_v2_storyboard(story):
        return []
    segmented = segment_source(source_text, story.language.value)
    allowed = [compare_key(d.text) for d in segmented.dropped]
    problems: List[str] = []
    totals = {"narration": 0, "dialogue": 0}
    got = {"narration": 0, "dialogue": 0}
    extra_chars, extra_first = 0, ""
    missing_first = ""
    out_of_order = 0
    actual_narration, actual_dialogue = _streams(story)
    for kind, actual in (("narration", actual_narration), ("dialogue", actual_dialogue)):
        expected = [compare_key(b.text) for b in segmented.beats if (b.is_speech) == (kind == "dialogue")]
        matched, mask, missing, order = _match(expected, actual)
        totals[kind] = sum(len(e) for e in expected)
        got[kind] = matched
        out_of_order += order
        if missing and not missing_first:
            missing_first = next(b.text for b in segmented.beats
                                 if compare_key(b.text) == missing[0] and b.is_speech == (kind == "dialogue"))
        for run in _unmatched_runs(actual, mask, allowed):
            extra_chars += len(run)
            extra_first = extra_first or run
    total = totals["narration"] + totals["dialogue"]
    if total == 0:
        return []
    share = (got["narration"] + got["dialogue"]) / total
    if share < COVERAGE_MIN:
        hint = f" The first missing part: \"{missing_first[:60]}\"." if missing_first else ""
        problems.append(f"The storyboard holds only {share:.0%} of the story's words.{hint} "
                        "Regenerate the storyboard, or put the missing words back in the scenes.")
    if extra_chars > max(10, EXTRA_MAX * total):
        problems.append(f"The storyboard has about {extra_chars} characters of text that are not in the story "
                        f"(for example \"{extra_first[:40]}\"). The narration and dialogue must be the writer's own words.")
    if out_of_order:
        problems.append(f"{out_of_order} line(s) of the story are in a different order in the storyboard.")
    return problems


def _ngram_counts(text: str, n: int) -> Counter:
    words = [w.casefold() for w in tokens(text)]
    return Counter(tuple(words[i:i + n]) for i in range(len(words) - n + 1))


def repetition_problems(story: Story, source_text: Optional[str]) -> List[str]:
    """A sentence or phrase that appears more often than the writer wrote it: the loop of a small model."""
    problems: List[str] = []
    spoken = [s.narration for s in story.scenes] + [line.text for s in story.scenes for line in s.dialogue]
    if source_text:
        source = segment_source(source_text, story.language.value)
        source_sentences = Counter(compare_key(sent) for b in source.beats for sent, _, _ in split_sentences(b.text))
        source_trigrams = _ngram_counts(" ".join(b.text for b in source.beats), 3)
        out_sentences = Counter(compare_key(sent) for text in spoken for sent, _, _ in split_sentences(text))
        shown = {compare_key(sent): sent for text in spoken for sent, _, _ in split_sentences(text)}
        for key, count in out_sentences.items():
            if key and count > source_sentences.get(key, 0) and count >= 2:
                problems.append(f"The sentence \"{shown[key][:50]}\" appears {count} times in the storyboard "
                                f"but only {source_sentences.get(key, 0)} time(s) in the story.")
        out_trigrams = _ngram_counts(" ".join(spoken), 3)
        for gram, count in out_trigrams.most_common(3):
            if count >= 3 and count > source_trigrams.get(gram, 0):
                problems.append(f"The words \"{' '.join(gram)}\" repeat {count} times in the narration or dialogue, "
                                "more than in the story.")
                break
    fields = [("title", story.title), ("summary", story.summary)]
    for scene in story.scenes:
        fields += [(f"{scene.id} visual description", scene.visual_description), (f"{scene.id} mood", scene.mood)]
    for character in story.characters:
        fields += [(f"character '{character.id}' appearance", character.appearance),
                   (f"character '{character.id}' hair", character.hair),
                   (f"character '{character.id}' clothing", character.clothing),
                   (f"character '{character.id}' features", character.distinctive_features)]
    for label, text in fields:
        loop = repeated_phrase(text)
        if loop:
            problems.append(f"{label} repeats itself (\"{loop}\").")
    return problems


def script_problems(story: Story, source_text: Optional[str]) -> List[str]:
    """Broken Bengali words, and Bengali letters in a field that must be English."""
    allowed = set(mixed_script_tokens(source_text or ""))
    problems: List[str] = []

    def broken(label: str, text: str) -> None:
        bad = [t for t in mixed_script_tokens(text) if t not in allowed]
        if bad:
            problems.append(f"{label} has a broken word (Bengali and Latin letters mixed): \"{bad[0]}\".")

    broken("The title", story.title)
    broken("The summary", story.summary)
    for scene in story.scenes:
        broken(f"{scene.id} narration", scene.narration)
        for line in scene.dialogue:
            broken(f"{scene.id} dialogue", line.text)
        broken(f"{scene.id} title", scene.title)
    for character in story.characters:
        broken(f"Character '{character.id}' name", character.name)

    def english(label: str, text: str) -> None:
        if has_bengali(text):
            problems.append(f"{label} must be English but has Bengali letters (\"{text[:30]}\").")

    for scene in story.scenes:
        for label, text in (("location", scene.location), ("mood", scene.mood),
                            ("visual description", scene.visual_description)):
            english(f"{scene.id} {label}", text)
    for character in story.characters:
        for label, text in (("role", character.role), ("appearance", character.appearance), ("hair", character.hair),
                            ("clothing", character.clothing), ("features", character.distinctive_features),
                            ("age", character.age_description)):
            english(f"Character '{character.id}' {label}", text)
    return problems


def vocabulary_problems(story: Story) -> List[str]:
    """Every picture tag is in the closed lists. A place that is `unknown` and a line with an unknown speaker are listed."""
    problems: List[str] = []
    vocab = load_vocabulary()
    known = {c.id for c in story.characters}
    for scene in story.scenes:
        d = scene.direction
        if d is None:
            continue
        checks = [("location", [d.location], "locations", True), ("props", d.props, "props", False),
                  ("weather", [d.weather], "weather", False), ("sfx", d.sfx, "sfx", False),
                  ("music mood", [d.music_mood], "music_moods", False)]
        if d.metaphor:
            checks.append(("metaphor", [d.metaphor], "metaphors", False))
        for label, values, kind, allow_unknown in checks:
            for value in values:
                if not vocab.has(kind, value) and not (allow_unknown and value == UNKNOWN):
                    problems.append(f"{scene.id}: the {label} \"{value}\" is not in the list of allowed ones.")
        for shown in d.characters:
            if shown.id not in known:
                problems.append(f"{scene.id}: the picture shows \"{shown.id}\", who is not a character of the story.")
            for label, value, kind in (("pose", shown.pose, "poses"), ("expression", shown.expression, "expressions")):
                if value != UNKNOWN and not vocab.has(kind, value):
                    problems.append(f"{scene.id}: the {label} \"{value}\" of {shown.id} is not in the list of allowed ones.")
        if d.location == UNKNOWN:
            note = f" The model said: \"{d.note}\"." if d.note else ""
            problems.append(f"{scene.id}: the place of this scene is not known.{note} Choose a place in the scene editor, "
                            "or write [জায়গা: ...] in the story and generate again.")
        if any(line.character_id == UNKNOWN_SPEAKER for line in scene.dialogue):
            problems.append(f"{scene.id}: a spoken line has no known speaker. Choose the speaker in the scene editor.")
    return problems


def scene_count_problems(story: Story, source_text: Optional[str]) -> List[str]:
    """Not too few scenes for the length of the story: a 28-paragraph story squeezed into two scenes."""
    if not source_text or not is_v2_storyboard(story):
        return []
    beats = segment_source(source_text, story.language.value).beats
    seconds = total_seconds(beats, story.language.value)
    needed = min(scene_floor(seconds, len(beats)), MAX_SCENES)
    if len(story.scenes) < needed:
        return [f"The story is about {seconds:.0f} seconds long but has only {len(story.scenes)} scene(s); "
                f"at least {needed} are needed so each picture changes often enough. Regenerate the storyboard."]
    return []


def hint_problems(story: Story, source_text: Optional[str]) -> List[str]:
    """Directions in the story (`[জায়গা: ...]`) that were not understood."""
    if not source_text or not is_v2_storyboard(story):
        return []
    return segment_source(source_text, story.language.value).hint_problems()
