"""Run a story through the story engine and print its scorecard (update plan v2, 15 and 6).

    python -m tools.eval_story tests/fixtures/golden/g1_dialogue_script.bn.txt            # no model: checks the program's part
    python -m tools.eval_story story.txt --llm configured                                # the model in .env (Ollama or Groq)
    python -m tools.eval_story story.txt --expect story.expect.json --json

`--llm mock` (the default) uses a stand-in that tags every scene the same way, so it measures what the
program does (cutting, speakers, words kept, scene count, the checks) and costs nothing: run it before every
merge. `--llm configured` asks the real model and so measures the model as well; it spends quota with Groq.

An optional expectation file holds what the writer knows is right:
    {"dialogue_speakers": ["রাফি", "স্যার"], "min_scenes": 6, "places": {"1": "library"}}
The exit code is 1 when a target of the scorecard is missed, so it can be used in CI.
"""
import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.config import get_settings
from app.llm.base import LLMHealth
from app.llm.factory import build_llm
from app.schemas.story import Language
from app.story_engine.clean import clean_story
from app.story_engine.pipeline import EngineResult, StoryDirector
from app.story_engine.segmenter import segment
from app.story_engine.story_card import PALETTE
from app.story_engine.textutil import compare_key, mixed_script_tokens
from app.story_engine import validators
from app.story_engine.vocab import UNKNOWN, load_vocabulary
from app.visual_engine import registry
from app.visual_engine.coverage import visual_problems


class MockDirector:
    """A model that tags everything the same way. It reads the card from the names the program found."""
    model = "mock"
    provider = "mock"
    cloud = False

    def __init__(self, names: List[str], location: str = "bedroom"):
        self.names, self.location, self.calls = names, location, 0

    def bind(self, **kw):
        return self

    def with_limits(self, **kw):
        return self

    def accept_last(self):
        pass

    def health(self):
        return LLMHealth(True, self.model, True, "")

    def chat_json(self, messages, json_schema=None):
        self.calls += 1
        if "You tag a story" in messages[0]["content"]:
            people = [{"id": f"p{i}", "name_bn": n, "name_en": f"Person {i}", "role": "character", "gender": "unknown",
                       "age_group": "adult", "hair": "short_black", "skin": "brown", "wardrobe": "tshirt_jeans",
                       "accessories": ["none"], "colors": list(PALETTE[:2])} for i, n in enumerate(self.names, 1)]
            return json.dumps({"title_en": "Mock", "logline": "A mock story.", "setting": "anywhere", "tone": "plain",
                               "characters": people, "groups": []}, ensure_ascii=False)
        first = next(m["content"] for m in messages if m["role"] == "user" and m["content"].startswith("Tag these scenes."))
        payload = json.loads(first[len("Tag these scenes.\n"):])
        ids = [c["id"] for c in payload["story_card"]["characters"]]
        scenes = []
        for scene in payload["scenes"]:
            fixed = scene.get("fixed", {})
            scenes.append({
                "uid": scene["uid"], "title": "Scene", "location": fixed.get("location", self.location),
                "time_of_day": fixed.get("time_of_day", "unspecified"), "weather": "clear", "props": fixed.get("props", [])[:2],
                "characters": [{"id": c, "pose": "stand", "expression": "neutral"}
                               for c in dict.fromkeys(b["speaker"] for b in scene["beats"] if b.get("speaker") in ids)],
                "emotion": "neutral", "mood": "plain", "shot": "medium", "camera": "static", "metaphor": "none", "sfx": [],
                "music_mood": "none", "note": "", "dialogue_emotions": [],
                "speakers": [{"beat": b["uid"], "character": ids[0]} for b in scene["beats"] if b.get("speaker") == "?"] if ids else []})
        return json.dumps({"scenes": scenes})


@dataclass
class Score:
    name: str
    value: str
    target: str
    ok: Optional[bool]          # None: not measured here

    def line(self) -> str:
        mark = {True: "pass", False: "FAIL", None: " -  "}[self.ok]
        return f"  [{mark}] {self.name:<44} {self.value:<14} (target {self.target})"


@dataclass
class Report:
    story: str
    mode: str
    llm: str
    scores: List[Score] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(s.ok is not False for s in self.scores)


def evaluate(path: Path, llm, expect: Optional[dict] = None, language: str = "bn") -> Report:
    source = path.read_text(encoding="utf-8")
    clean = clean_story(source)
    result: EngineResult = StoryDirector(llm).analyze(clean, Language(language))
    story = result.story
    report = Report(story=path.name, mode=result.mode, llm=getattr(llm, "model", "?"))

    # The same checks the approve gate runs, so the scorecard and the gate cannot disagree.
    coverage = validators.coverage_problems(story, source)
    missing = [p for p in coverage if "holds only" in p or "different order" in p]
    extra = [p for p in coverage if "not in the story" in p]
    report.scores.append(Score("Coverage (the writer's words are all there, in order)", "100%" if not missing else "below 98%",
                               "100%", not missing))
    report.scores.append(Score("Words that are not the writer's", "0" if not extra else "found", "0", not extra))
    repeats = validators.repetition_problems(story, source)
    report.scores.append(Score("Repeated sentences or loops", str(len(repeats)), "0", not repeats))
    everything = " ".join([story.title, story.summary] + [s.narration for s in story.scenes]
                          + [l.text for s in story.scenes for l in s.dialogue])
    broken = [t for t in mixed_script_tokens(everything) if t not in set(mixed_script_tokens(source))]
    report.scores.append(Score("Broken (Latin-mixed) Bengali words", str(len(broken)), "0", not broken))
    english = [p for p in validators.script_problems(story, source) if "must be English" in p]
    report.scores.append(Score("Bengali in English-only fields", str(len(english)), "0", not english))
    floor_ok = result.scene_count >= result.min_scenes
    minimum = (expect or {}).get("min_scenes", result.min_scenes)
    report.scores.append(Score("Scenes vs the minimum for this length", f"{result.scene_count} / {minimum}", ">=", result.scene_count >= max(minimum, 0) and floor_ok))

    lines = [(l.character_id, l.text) for s in story.scenes for l in s.dialogue]
    unknown_lines = sum(1 for cid, _ in lines if cid == "unknown_speaker")
    names = {c.id: c.name for c in story.characters}
    wanted = (expect or {}).get("dialogue_speakers")
    if wanted is not None:
        got = [names.get(cid, cid) for cid, _ in lines]
        right = sum(1 for a, b in zip(got, wanted) if a == b)
        accuracy = right / max(len(wanted), 1) if len(got) == len(wanted) else min(right / max(len(wanted), 1), 0.99)
        report.scores.append(Score("Speakers right (against the expectation file)", f"{accuracy:.0%}", "100%", accuracy == 1.0))
    else:
        report.scores.append(Score("Speakers right", "no expectation file", "100%", None))
    report.scores.append(Score("Spoken lines with no known speaker", str(unknown_lines), "0", unknown_lines == 0))

    vocab = load_vocabulary()
    places = [s.direction.location for s in story.scenes if s.direction]
    unresolved = [p for p in places if p == UNKNOWN or not vocab.has("locations", p)]
    report.scores.append(Score("Scenes whose place is unresolved (shown red)", f"{len(unresolved)} / {len(places)}", "0", len(unresolved) == 0))
    silent = [s.id for s in story.scenes if s.direction and s.direction.sources.get("location") == "default"]
    report.scores.append(Score("Places put in quietly as a default", str(len(silent)), "0", not silent))
    # Phase 11: a place can be in the vocabulary and still have no picture. That is red too.
    board = story.model_dump(mode="json")
    pictureless = [p for p in visual_problems(board)]
    report.scores.append(Score("Pictures missing for a place, prop or pose (red, blocks approval)", str(len(pictureless)), "0", not pictureless))
    drawn = [s.direction.location for s in story.scenes if s.direction and vocab.has("locations", s.direction.location)]
    with_art = [p for p in drawn if registry.location_art(p) is not None]
    report.scores.append(Score("Places that have a picture", f"{len(with_art)} / {len(places)}", "all", len(with_art) == len(places) if places else None))
    expected_places = (expect or {}).get("places")
    if expected_places:
        hit = sum(1 for n, place in expected_places.items() if int(n) <= len(story.scenes)
                  and story.scenes[int(n) - 1].direction.location == place)
        share = hit / len(expected_places)
        report.scores.append(Score("Places that match the expectation file", f"{share:.0%}", ">= 90%", share >= 0.9))
    report.scores.append(Score("Model calls", str(result.attempts), "few", None))
    report.scores.append(Score("Length read aloud at a natural pace", f"{result.estimated_seconds:.0f} s", "-", None))
    report.scores.append(Score("Audio QA, burned subtitles, loudness, moving frames", "later phases", "-", None))
    report.problems = validators_all(story, source)
    report.warnings = list(result.warnings)
    return report


def validators_all(story, source) -> List[str]:
    from app.story_engine.gate import storyboard_problems
    return storyboard_problems(story, source) + visual_problems(story.model_dump(mode="json"))


def print_report(report: Report) -> None:
    print(f"\n{report.story}  ({report.mode} mode, model: {report.llm})")
    for score in report.scores:
        print(score.line())
    if report.problems:
        print(f"  The approve gate would list {len(report.problems)} problem(s):")
        for problem in report.problems[:8]:
            print(f"    - {problem}")
    if report.warnings:
        print(f"  Warnings: {len(report.warnings)}")
    print("  Result: " + ("all measured targets met" if report.passed else "a target was missed"))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Score a story against the story engine v2.")
    parser.add_argument("stories", nargs="+", type=Path)
    parser.add_argument("--llm", choices=("mock", "configured"), default="mock")
    parser.add_argument("--language", choices=("bn", "en"), default="bn")
    parser.add_argument("--expect", type=Path, help="a JSON file with what is known to be right (one story only)")
    parser.add_argument("--json", action="store_true", help="print the scorecard as JSON")
    args = parser.parse_args(argv)
    if args.expect and len(args.stories) != 1:
        parser.error("--expect works with one story at a time")
    reports = []
    for path in args.stories:
        expect = json.loads(args.expect.read_text(encoding="utf-8")) if args.expect else None
        if expect is None:
            sibling = path.with_suffix("").with_suffix(".expect.json")
            if sibling.exists():
                expect = json.loads(sibling.read_text(encoding="utf-8"))
        if args.llm == "mock":
            seg = segment(clean_story(path.read_text(encoding="utf-8")), args.language)
            from app.story_engine.story_card import fallback_card
            names = [c.name_bn for c in fallback_card(seg).characters]
            llm = MockDirector(names)
        else:
            llm = build_llm(get_settings())
        reports.append(evaluate(path, llm, expect, args.language))
    if args.json:
        print(json.dumps([{"story": r.story, "passed": r.passed, "scores": [s.__dict__ for s in r.scores],
                           "problems": r.problems} for r in reports], ensure_ascii=False, indent=2))
    else:
        for report in reports:
            print_report(report)
    return 0 if all(r.passed for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
