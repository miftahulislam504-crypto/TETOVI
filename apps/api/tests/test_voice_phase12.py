"""Phase 12: speech preparation (12.1), the pronunciation dictionary, the audio check (12.4) and pacing (12.5)."""
import copy
import dataclasses
import json
import tempfile
import unittest
from array import array
from pathlib import Path

from fakes import valid_story
from app.database import connect, init_db
from app.repositories import audio as audio_repo
from app.repositories import projects as projects_repo
from app.repositories import voice_settings as settings_repo
from app.tts.base import TTSSynthesisError, VoiceSpec
from app.tts.placeholder import PlaceholderEngine
from app.tts.registry import BUILTIN_VOICES, VoiceConfigError, VoiceRegistry, load_voice_specs
from app.voice_engine import qa
from app.voice_engine.audio import AudioProcessor, TARGET_SAMPLE_RATE, concat, wav_duration
from app.voice_engine.emotion import Prosody
from app.voice_engine.numbers_bn import UNDER_100, number_words, parse_int
from app.voice_engine.planner import build_plan, compute_audio_hash
from app.voice_engine.pronunciation import (
    Pronunciation, PronunciationError, PronunciationStore, SEED_ENTRIES, clean_entries, ensure_seed, load_entries,
)
from app.voice_engine.service import VoiceSelectionError, VoiceService
from app.voice_engine.speech import SpeechPrep, numbers_to_words
from app.voice_engine.synth import synthesize_segment
from app.voice_engine.text import gap_extra, normalize_text, pacing_marker

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.deps import get_llm, get_voice_registry
    from app.main import create_app
    from api_helpers import analyze
    from fakes import FakeLLM, valid_story_json
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

PROCESSOR = AudioProcessor()


def tone(seconds, amplitude=0.25, freq=200.0):
    """A target-format WAV of a sine wave."""
    import math
    count = int(TARGET_SAMPLE_RATE * seconds)
    samples = array("h", (int(amplitude * 32767 * math.sin(2 * math.pi * freq * i / TARGET_SAMPLE_RATE)) for i in range(count)))
    return _wav(samples)


def _wav(samples):
    import io, wave
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(TARGET_SAMPLE_RATE)
        out.writeframes(samples.tobytes())
    return buffer.getvalue()


class NumberWordTests(unittest.TestCase):
    def test_table_has_one_word_for_every_number_under_100(self):
        self.assertEqual(len(UNDER_100), 100)
        self.assertEqual(len(set(UNDER_100)), 100)

    def test_known_numbers(self):
        cases = {0: "শূন্য", 2: "দুই", 14: "চৌদ্দ", 29: "ঊনত্রিশ", 99: "নিরানব্বই", 100: "একশো", 101: "একশো এক",
                 250: "দুইশো পঞ্চাশ", 1000: "এক হাজার", 2026: "দুই হাজার ছাব্বিশ", 100000: "এক লাখ",
                 10000000: "এক কোটি", 1234567: "বারো লাখ চৌত্রিশ হাজার পাঁচশো সাতষট্টি"}
        for value, words in cases.items():
            self.assertEqual(number_words(value), words, value)

    def test_out_of_range_is_an_error(self):
        with self.assertRaises(ValueError):
            number_words(-1)
        with self.assertRaises(ValueError):
            number_words(10 ** 13)

    def test_parse_int_accepts_bengali_and_ascii_digits_and_commas(self):
        self.assertEqual(parse_int("২০২৬"), 2026)
        self.assertEqual(parse_int("১,০০০"), 1000)
        self.assertEqual(parse_int("12"), 12)
        self.assertIsNone(parse_int("1,2"))
        self.assertIsNone(parse_int("abc"))


class SpeechTests(unittest.TestCase):
    def prep(self, **kw):
        return SpeechPrep("bn", pronunciation=Pronunciation(SEED_ENTRIES), **kw)

    def test_time_with_suffix_and_clock(self):
        self.assertEqual(numbers_to_words("রাত ২টা, শহর নীরব।"), "রাত দুইটা, শহর নীরব।")
        self.assertEqual(numbers_to_words("২:৩০ এবং ২:০০।"), "দুইটা ত্রিশ এবং দুইটা।")

    def test_percent_decimal_thousands_and_year(self):
        self.assertEqual(numbers_to_words("৫০% মানুষ"), "পঞ্চাশ শতাংশ মানুষ")
        self.assertEqual(numbers_to_words("৩.৫ কেজি"), "তিন দশমিক পাঁচ কেজি")
        self.assertEqual(numbers_to_words("১,০০০ টাকা"), "এক হাজার টাকা")
        self.assertEqual(numbers_to_words("২০২৬ সালে"), "দুই হাজার ছাব্বিশ সালে")

    def test_a_number_at_the_end_of_a_sentence_is_not_missed(self):
        self.assertEqual(numbers_to_words("আমি ১০."), "আমি দশ.")

    def test_ascii_digits_work_in_bengali_text(self):
        self.assertEqual(numbers_to_words("12টি"), "বারোটি")

    def test_what_cannot_be_read_is_reported_not_guessed(self):
        report = self.prep().inspect("১.২.৩ এবং ২৫:৬১")
        self.assertIn("১", report.digits_left)

    def test_dictionary_replaces_phrase_and_longest_wins(self):
        report = self.prep().inspect("My Life, My Rules মানে দায়িত্ব।")
        self.assertEqual(report.spoken, "মাই লাইফ, মাই রুলস মানে দায়িত্ব।")
        self.assertEqual(report.dictionary_hits, ["My Life, My Rules"])
        self.assertEqual(report.unknown_english, [])

    def test_unknown_english_is_left_and_reported(self):
        report = self.prep().inspect("সে Laptop খুলল।")
        self.assertEqual(report.spoken, "সে Laptop খুলল।")
        self.assertEqual(report.unknown_english, ["Laptop"])

    def test_as_is_policy_does_not_touch_english_or_report_it(self):
        report = SpeechPrep("bn", english_words="as_is", pronunciation=Pronunciation(SEED_ENTRIES)).inspect("My Life, My Rules ২টা")
        self.assertEqual(report.spoken, "My Life, My Rules দুইটা")  # numbers are still words
        self.assertEqual(report.unknown_english, [])

    def test_english_text_is_passed_through(self):
        report = SpeechPrep("en").inspect("It was 2 pm.")
        self.assertEqual(report.spoken, "It was 2 pm.")

    def test_bad_policy_is_refused(self):
        with self.assertRaises(ValueError):
            SpeechPrep("bn", english_words="guess")

    def test_signature_follows_dictionary(self):
        a = SpeechPrep("bn", pronunciation=Pronunciation({"A": "এ"}))
        b = SpeechPrep("bn", pronunciation=Pronunciation({"A": "এই"}))
        self.assertNotEqual(a.signature, b.signature)


class PronunciationTests(unittest.TestCase):
    def test_match_ignores_case_and_does_not_match_inside_words(self):
        p = Pronunciation({"OK": "ওকে"})
        self.assertEqual(p.apply("ok হলো")[0], "ওকে হলো")
        self.assertEqual(p.apply("Book")[0], "Book")

    def test_clean_entries_errors(self):
        for bad in ({"": "x"}, {"a": ""}, {"a": 1}, [], {"A": "x", "a": "y"}, {"a" * 81: "x"}):
            with self.assertRaises(PronunciationError, msg=str(bad)[:30]):
                clean_entries(bad)

    def test_save_load_and_cache_follow_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            store = PronunciationStore(path)
            self.assertEqual(store.entries(), {})
            store.save({"Hi": "হাই"})
            self.assertEqual(store.compiled().apply("Hi")[0], "হাই")
            path.write_text(json.dumps({"entries": {"Hi": "হাআই"}}), encoding="utf-8")  # edited by hand
            self.assertEqual(store.compiled().apply("Hi")[0], "হাআই")

    def test_unreadable_file_is_an_error_not_an_empty_dictionary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(PronunciationError):
                load_entries(path)

    def test_seed_is_written_once_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "p.json"
            ensure_seed(path)
            self.assertEqual(load_entries(path), SEED_ENTRIES)
            path.write_text(json.dumps({"entries": {"X": "এক্স"}}), encoding="utf-8")
            ensure_seed(path)
            self.assertEqual(load_entries(path), {"X": "এক্স"})


class TextTests(unittest.TestCase):
    def test_markdown_marks_are_removed(self):
        self.assertEqual(normalize_text("### শিরোনাম\n**মোটা** `কোড` _ঢাল_", "bn"), "শিরোনাম মোটা কোড ঢাল।")

    def test_pacing(self):
        self.assertEqual(gap_extra("কী হলো?"), 0.10)
        self.assertEqual(gap_extra("থামো..."), 0.25)
        self.assertEqual(gap_extra("শেষ।"), 0.0)
        self.assertEqual(pacing_marker("কী হলো? আমি জানি না।"), "p1")
        self.assertEqual(pacing_marker("কী হলো?"), "")  # the last sentence has no pause after it
        self.assertEqual(pacing_marker("সাধারণ। বাক্য।"), "")


class RecordingEngine(PlaceholderEngine):
    def __init__(self, voice):
        super().__init__(voice)
        self.heard = []

    def synthesize(self, text):
        self.heard.append(text)
        return super().synthesize(text)


class SynthTests(unittest.TestCase):
    pros = Prosody(sentence_gap=0.2)

    def run_synth(self, text, language="bn", speech=None, max_chars=None):
        engine = RecordingEngine(BUILTIN_VOICES[0 if language == "bn" else 1])
        if max_chars:
            engine.max_chars = max_chars
        return engine, synthesize_segment(engine, PROCESSOR, text, language, self.pros, None, speech)

    def test_voice_hears_spoken_form_but_subtitle_chunks_keep_the_written_text(self):
        engine, result = self.run_synth("রাত ২টা। My Life, My Rules।", speech=SpeechPrep("bn", pronunciation=Pronunciation(SEED_ENTRIES)))
        self.assertEqual(engine.heard, ["রাত দুইটা।", "মাই লাইফ, মাই রুলস।"])
        self.assertEqual([c.text for c in result.chunks], ["রাত ২টা।", "My Life, My Rules।"])
        self.assertEqual(result.spoken, "রাত দুইটা। মাই লাইফ, মাই রুলস।")

    def test_without_speech_nothing_changes(self):
        engine, result = self.run_synth("রাত ২টা।")
        self.assertEqual(engine.heard, ["রাত ২টা।"])

    def test_a_long_spoken_form_is_split_but_stays_one_timed_chunk(self):
        _, result = self.run_synth("১০০ ২০০ ৩০০ ৪০০ ৫০০ ৬০০।", speech=SpeechPrep("bn"), max_chars=30)
        self.assertEqual(len(result.chunks), 1)
        self.assertAlmostEqual(result.chunks[0].end, result.duration, places=2)

    def test_a_question_is_followed_by_a_longer_pause(self):
        _, plain = self.run_synth("আমি এসেছি। তুমি এসেছ।")
        _, asked = self.run_synth("আমি এসেছি? তুমি এসেছ।")
        _, dots = self.run_synth("আমি এসেছি... তুমি এসেছ।")
        self.assertAlmostEqual(asked.gap_seconds - plain.gap_seconds, 0.10, places=2)
        self.assertAlmostEqual(dots.gap_seconds - plain.gap_seconds, 0.25, places=2)
        self.assertGreater(asked.duration, plain.duration)

    def test_report_collects_unknown_words_and_digits(self):
        _, result = self.run_synth("Laptop ১.২.৩।", speech=SpeechPrep("bn"))
        self.assertEqual(result.unknown_english, ["Laptop"])
        self.assertIn("১", result.digits_left)


class HashTests(unittest.TestCase):
    pros = Prosody()

    def test_hash_is_unchanged_for_a_line_that_is_spoken_as_written(self):
        base = compute_audio_hash("সাধারণ।", "v", self.pros)
        self.assertEqual(compute_audio_hash("সাধারণ।", "v", self.pros, spoken="সাধারণ।", pacing=""), base)

    def test_hash_changes_with_spoken_form_and_pacing(self):
        base = compute_audio_hash("রাত ২টা।", "v", self.pros)
        self.assertNotEqual(compute_audio_hash("রাত ২টা।", "v", self.pros, spoken="রাত দুইটা।"), base)
        self.assertNotEqual(compute_audio_hash("কী? হ্যাঁ।", "v", self.pros, pacing="p1"),
                            compute_audio_hash("কী? হ্যাঁ।", "v", self.pros))

    def test_dictionary_edit_changes_only_the_lines_it_touches(self):
        story = valid_story(language="bn")
        story["scenes"][0]["narration"] = "My Life, My Rules শুরু।"
        story["scenes"][1]["narration"] = "অন্য একটি বাক্য।"
        story["scenes"][0]["dialogue"] = []

        def hashes(entries):
            plan = build_plan(story, "v", speech=SpeechPrep("bn", pronunciation=Pronunciation(entries)))
            return {p.id: p.audio_hash for p in plan}
        before, after = hashes({"My Life, My Rules": "মাই লাইফ"}), hashes({"My Life, My Rules": "মাই লাইফ মাই রুলস"})
        self.assertNotEqual(before["scene-001-s01"], after["scene-001-s01"])
        self.assertEqual(before["scene-002-s01"], after["scene-002-s01"])


class AuditTests(unittest.TestCase):
    def check(self, wav, text="x" * 30, speech=2.0, gap=0.0, speed=1.0, **kw):
        return qa.check_line(wav, spoken_text=text, speech_seconds=speech, gap_seconds=gap, speed=speed,
                             language="en", voice_rate=kw.pop("voice_rate", 15.0), **kw)

    def test_a_normal_line_is_ok(self):
        result = self.check(tone(2.0))
        self.assertEqual(result.status, qa.OK, result.issues)
        self.assertEqual(result.basis, "voice")

    def test_too_slow_and_too_fast_fail_when_the_pace_is_known(self):
        slow = self.check(tone(4.0), speech=4.0)   # 7.5 letters/s against 15
        fast = self.check(tone(1.0), speech=1.0)   # 30 letters/s against 15
        self.assertEqual([i.code for i in slow.issues], ["too_slow"])
        self.assertEqual(slow.status, qa.FAIL)
        self.assertEqual([i.code for i in fast.issues], ["too_fast"])
        self.assertEqual(fast.status, qa.FAIL)

    def test_pace_limit_is_35_percent(self):
        inside = self.check(tone(2.6), speech=2.6)     # 11.5 letters/s: 77% of 15
        outside = self.check(tone(3.2), speech=3.2)    # 9.4 letters/s: 63% of 15
        self.assertEqual(inside.status, qa.OK, inside.issues)
        self.assertEqual(outside.status, qa.FAIL)

    def test_speed_setting_moves_the_expected_pace(self):
        self.assertEqual(self.check(tone(1.2), speech=1.2, speed=1.5).status, qa.OK)  # 25 letters/s against 22.5

    def test_with_only_a_guessed_pace_a_pace_problem_is_a_warning_not_a_failure(self):
        result = self.check(tone(4.0), speech=4.0, voice_rate=None)
        self.assertEqual(result.basis, "default")
        self.assertEqual(result.status, qa.WARN)

    def test_pace_is_learned_from_the_same_voice_after_enough_lines(self):
        few = self.check(tone(4.0), speech=4.0, voice_rate=None, learned=[15.0] * 3)
        enough = self.check(tone(4.0), speech=4.0, voice_rate=None, learned=[15.0] * 4)
        self.assertEqual(few.basis, "default")
        self.assertEqual((enough.basis, enough.status), ("learned", qa.FAIL))

    def test_clipping_silence_and_near_silence(self):
        clipped = array("h", [32767 if i % 2 else -32767 for i in range(TARGET_SAMPLE_RATE * 2)])
        self.assertIn("clipping", [i.code for i in self.check(_wav(clipped)).issues])
        half_silent = concat([tone(1.0), 1.0])
        self.assertIn("silence", [i.code for i in self.check(half_silent, speech=2.0).issues])
        self.assertEqual(self.check(half_silent, speech=2.0).status, qa.WARN)  # 50%: a warning, 55% fails
        mostly_silent = concat([tone(0.8), 1.2])
        self.assertEqual(self.check(mostly_silent, speech=2.0).status, qa.FAIL)
        quiet = self.check(tone(2.0, amplitude=0.005))
        self.assertIn("silent", [i.code for i in quiet.issues])
        self.assertEqual(quiet.status, qa.FAIL)

    def test_gaps_added_between_sentences_are_not_counted_as_silence(self):
        wav = concat([tone(1.0), 0.8, tone(1.0)])
        self.assertNotIn("silence", [i.code for i in self.check(wav, speech=2.0, gap=0.8).issues])

    def test_an_empty_line_fails(self):
        result = self.check(tone(0.05), speech=0.05)
        self.assertIn("too_short", [i.code for i in result.issues])

    def test_unknown_english_and_leftover_digits_warn(self):
        result = self.check(tone(2.0), unknown_english=["Laptop"], digits_left=["১.২"])
        self.assertEqual(result.status, qa.WARN)
        self.assertEqual({i.code for i in result.issues}, {"unknown_english", "digits_left"})

    def test_letters_count_vowel_signs(self):
        self.assertEqual(qa.count_letters("কি, আছে।"), 5)  # ক ি আ ছ ে ; the comma, space and danda are not letters

    def test_summary(self):
        self.assertEqual(qa.summarize([{"status": "ok"}, {"status": "fail"}, None, {"status": "warn"}, {"status": "ok"}]),
                         {"ok": 2, "warn": 1, "fail": 1, "unchecked": 1})

    def test_result_is_json_ready(self):
        json.dumps(self.check(tone(2.0)).to_dict())


class QuietEngine(PlaceholderEngine):
    """First call returns almost-silent audio (a bad run), later calls are normal."""

    calls = 0

    def synthesize(self, text):
        type(self).calls += 1
        wav = super().synthesize(text)
        if type(self).calls == 1:
            import io, wave
            with wave.open(io.BytesIO(wav), "rb") as r:
                frames = array("h")
                frames.frombytes(r.readframes(r.getnframes()))
                rate = r.getframerate()
            quiet = array("h", (int(s * 0.03) for s in frames))  # about -42 dBFS: heard by the trimmer, too quiet to use
            import io as _io
            buffer = _io.BytesIO()
            with wave.open(buffer, "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(quiet.tobytes())
            return buffer.getvalue()
        return wav


class AlwaysQuietEngine(PlaceholderEngine):
    def synthesize(self, text):
        wav = super().synthesize(text)
        import io, wave
        with wave.open(io.BytesIO(wav), "rb") as r:
            frames = array("h")
            frames.frombytes(r.readframes(r.getnframes()))
            rate = r.getframerate()
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(array("h", (int(s * 0.03) for s in frames)).tobytes())
        return buffer.getvalue()


class MeteredQuietEngine(AlwaysQuietEngine):
    calls = 0

    def estimate_credits(self, text, direction=None):
        return 1.0

    def synthesize(self, text):
        type(self).calls += 1
        return super().synthesize(text)


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class ServiceTests(unittest.TestCase):
    def build(self, factory=PlaceholderEngine, pace=15.0, store=None, language="en", narrations=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "db.sqlite3"
        init_db(db_path)
        self.conn = connect(db_path)
        self.addCleanup(self.conn.close)
        spec = dataclasses.replace(BUILTIN_VOICES[1], chars_per_second=pace)
        bn_spec = dataclasses.replace(BUILTIN_VOICES[0], chars_per_second=pace)
        self.registry = VoiceRegistry([bn_spec, spec], factories={"placeholder": factory})
        self.service = VoiceService(self.conn, self.registry, PROCESSOR, Path(tmp.name) / "audio", pronunciation=store)
        self.tmp = Path(tmp.name)
        self.project_id = projects_repo.create_project(
            self.conn, title="River", story_text="x", language=language, aspect_ratio="16:9",
            voice_id="placeholder-bn" if language == "bn" else "placeholder-en")["id"]
        story = valid_story(language=language)
        story["scenes"][0]["dialogue"] = []
        for scene, narration in zip(story["scenes"], narrations or []):
            scene["narration"] = narration
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        projects_repo.set_status(self.conn, self.project_id, "approved")

    @property
    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)

    def segments(self):
        return {s["id"]: s for scene in self.service.state(self.project)["scenes"] for s in scene["segments"]}

    def test_generated_lines_carry_an_audio_check_and_state_summarises_it(self):
        self.build()
        self.service.generate(self.project)
        state = self.service.state(self.project)
        for seg in self.segments().values():
            self.assertEqual(seg["qa"]["status"], qa.OK, seg["qa"])
            self.assertEqual(seg["qa"]["attempts"], 1)
        self.assertEqual(state["qa_summary"], {"ok": 2, "warn": 0, "fail": 0, "unchecked": 0})

    def test_a_failed_line_is_made_once_more_and_the_better_take_is_kept(self):
        QuietEngine.calls = 0
        self.build(factory=QuietEngine)
        self.service.generate(self.project, scene_id="scene-001")
        seg = self.segments()["scene-001-s01"]
        self.assertEqual(seg["qa"]["attempts"], 2)
        self.assertNotEqual(seg["qa"]["status"], qa.FAIL)

    def test_a_line_that_fails_again_is_flagged_red_but_stays_playable(self):
        self.build(factory=AlwaysQuietEngine)
        result = self.service.generate(self.project)
        self.assertEqual(result["generated"], 2)  # still saved
        seg = self.segments()["scene-001-s01"]
        self.assertEqual((seg["status"], seg["qa"]["status"], seg["qa"]["attempts"]), ("ready", qa.FAIL, 2))
        self.assertEqual(self.service.state(self.project)["qa_summary"]["fail"], 2)

    def test_a_voice_that_costs_credits_is_not_retried(self):
        MeteredQuietEngine.calls = 0
        self.build(factory=MeteredQuietEngine)
        self.service.generate(self.project, scene_id="scene-002")
        self.assertEqual(MeteredQuietEngine.calls, 1)
        self.assertEqual(self.segments()["scene-002-s01"]["qa"]["attempts"], 1)

    def test_pace_is_learned_from_lines_already_made(self):
        self.build(pace=None)
        self.service.generate(self.project)
        # two lines only: the guessed pace is still the basis
        self.assertEqual({s["qa"]["basis"] for s in self.segments().values()}, {"default"})

    def test_spoken_form_comes_from_the_dictionary_and_an_edit_re_speaks_only_what_it_changes(self):
        with tempfile.TemporaryDirectory() as dict_dir:
            store = PronunciationStore(Path(dict_dir) / "p.json")
            store.save({"My Life, My Rules": "মাই লাইফ, মাই রুলস"})
            self.build(store=store, language="bn", narrations=["রাত ২টা। My Life, My Rules।", "সাধারণ বাক্য।"])
            self.service.generate(self.project)
            segs = self.segments()
            self.assertEqual(segs["scene-001-s01"]["text"], "রাত ২টা। My Life, My Rules।")  # the written text is untouched
            self.assertEqual(segs["scene-001-s01"]["spoken"], "রাত দুইটা। মাই লাইফ, মাই রুলস।")
            self.assertIsNone(segs["scene-002-s01"]["spoken"])  # said as written: nothing to show
            self.assertEqual({s["status"] for s in segs.values()}, {"ready"})
            self.service.save_pronunciation({"My Life, My Rules": "মাই লাইফ মাই রুলস"})
            after = self.segments()
            self.assertEqual((after["scene-001-s01"]["status"], after["scene-002-s01"]["status"]), ("stale", "ready"))

    def test_unknown_english_word_is_flagged_after_generation(self):
        self.build(store=PronunciationStore(None), language="bn", narrations=["সে Laptop খুলল।", "সাধারণ বাক্য।"])
        self.service.generate(self.project)
        qa_one = self.segments()["scene-001-s01"]["qa"]
        self.assertIn("unknown_english", [i["code"] for i in qa_one["issues"]])
        self.assertEqual(qa_one["status"], qa.WARN)

    def test_as_is_policy_stops_the_warning(self):
        self.build(store=PronunciationStore(None), language="bn", narrations=["সে Laptop খুলল।", "সাধারণ বাক্য।"])
        self.service.set_english_words(self.project, "as_is")
        self.service.generate(self.project)
        self.assertNotIn("unknown_english", [i["code"] for i in self.segments()["scene-001-s01"]["qa"]["issues"]])

    def test_english_words_setting_is_stored_checked_and_keeps_the_emotion_model(self):
        self.build()
        self.assertEqual(self.service.state(self.project)["english_words"], "phonetic")
        self.service.set_english_words(self.project, "as_is")
        self.service.set_emotion_model(self.project, "contextual")  # saved second: must not wipe the first
        state = self.service.state(self.project)
        self.assertEqual((state["english_words"], state["emotion_model"]), ("as_is", "contextual"))
        self.service.set_english_words(self.project, "phonetic")  # and the other way round
        self.assertEqual(self.service.state(self.project)["emotion_model"], "contextual")
        with self.assertRaises(VoiceSelectionError):
            self.service.set_english_words(self.project, "guess")

    def test_pronunciation_needs_a_store(self):
        self.build()
        with self.assertRaises(VoiceSelectionError):
            self.service.save_pronunciation({"A": "এ"})
        self.assertEqual(self.service.pronunciation_entries(), {})


class RegistryFieldTests(unittest.TestCase):
    def load(self, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voices.json"
            voice = {"id": "x", "label": "X", "engine": "placeholder", "language": "bn", **extra}
            path.write_text(json.dumps({"voices": [voice]}), encoding="utf-8")
            return load_voice_specs(path)[-1]

    def test_optional_fields_are_read(self):
        spec = self.load(chars_per_second=14.5, gender="female", age="adult")
        self.assertEqual((spec.chars_per_second, spec.gender, spec.age), (14.5, "female", "adult"))
        self.assertIsNone(self.load().chars_per_second)

    def test_bad_values_are_refused_with_a_message(self):
        for extra in ({"chars_per_second": 0}, {"chars_per_second": "fast"}, {"chars_per_second": True},
                      {"gender": "robot"}, {"age": "ancient"}):
            with self.assertRaises(VoiceConfigError, msg=str(extra)):
                self.load(**extra)


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        init_db(root / "api.sqlite3")
        self.pron_path = root / "models" / "pron.json"
        settings = Settings(database_path=root / "api.sqlite3", ollama_base_url="http://unused", ollama_model="fake",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            audio_dir=root / "audio", pronunciation_path=self.pron_path)
        spec = dataclasses.replace(BUILTIN_VOICES[1], chars_per_second=15.0, gender="female", age="adult")
        registry = VoiceRegistry([BUILTIN_VOICES[0], spec])
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_voice_registry] = lambda: registry
        app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(app)

    def approved_project(self):
        project = self.client.post("/api/projects", json={"title": "River", "story_text": "A boy crosses a river.",
                                                           "language": "en", "voice_id": "placeholder-en"}).json()
        self.assertEqual(analyze(self.client, project["id"])["status"], "succeeded")
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/approve-storyboard").status_code, 200)
        return project["id"]

    def test_voice_list_shows_the_new_optional_fields(self):
        voice = {v["id"]: v for v in self.client.get("/api/voices").json()["voices"]}["placeholder-en"]
        self.assertEqual((voice["chars_per_second"], voice["gender"], voice["age"]), (15.0, "female", "adult"))

    def test_pronunciation_dictionary_round_trip(self):
        first = self.client.get("/api/voice/pronunciation").json()["entries"]
        self.assertEqual(first, SEED_ENTRIES)  # the starter dictionary is written the first time
        response = self.client.put("/api/voice/pronunciation", json={"entries": {"Hi": "হাই"}})
        self.assertEqual((response.status_code, response.json()["entries"]), (200, {"Hi": "হাই"}))
        self.assertEqual(self.client.get("/api/voice/pronunciation").json()["entries"], {"Hi": "হাই"})
        self.assertEqual(json.loads(self.pron_path.read_text(encoding="utf-8"))["entries"], {"Hi": "হাই"})

    def test_pronunciation_rejects_bad_entries_with_a_message(self):
        response = self.client.put("/api/voice/pronunciation", json={"entries": {"A": "x", "a": "y"}})
        self.assertEqual(response.status_code, 422)
        self.assertIn("same word", response.json()["detail"])

    def test_english_words_endpoint(self):
        pid = self.approved_project()
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice").json()["english_words"], "phonetic")
        response = self.client.put(f"/api/projects/{pid}/voice/english-words", json={"english_words": "as_is"})
        self.assertEqual((response.status_code, response.json()["english_words"]), (200, "as_is"))
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/english-words", json={"english_words": "x"}).status_code, 422)

    def test_generated_state_carries_qa_over_http(self):
        pid = self.approved_project()
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate", json={}).status_code, 200)
        state = self.client.get(f"/api/projects/{pid}/voice").json()
        first = state["scenes"][0]["segments"][0]
        self.assertIn(first["qa"]["status"], ("ok", "warn"))
        self.assertEqual(sum(state["qa_summary"].values()), len([s for sc in state["scenes"] for s in sc["segments"]]))


class SubtitleTests(unittest.TestCase):
    """Phase 12.8: off by default, the .srt always there, optional word-by-word highlight."""

    def test_default_is_off_and_highlight_is_a_checked_boolean(self):
        from app.timeline_engine.settings import DEFAULT_SETTINGS, SettingsError, clean_settings
        self.assertEqual((DEFAULT_SETTINGS["subtitles"], DEFAULT_SETTINGS["subtitle_highlight"]), ("off", False))
        self.assertTrue(clean_settings({"subtitle_highlight": True})["subtitle_highlight"])
        with self.assertRaises(SettingsError):
            clean_settings({"subtitle_highlight": "yes"})

    def test_word_times_add_up_to_the_cue(self):
        from app.voice_engine.subtitles import word_timings
        words = word_timings("রাত দুইটা, শহর নীরব", 1.0, 3.0)
        self.assertEqual([w for w, _, _ in words], ["রাত", "দুইটা,", "শহর", "নীরব"])
        self.assertEqual(words[0][1], 1.0)
        self.assertAlmostEqual(words[-1][2], 3.0)
        for (_, _, stop), (_, start, _) in zip(words, words[1:]):
            self.assertAlmostEqual(stop, start)  # no gaps and no overlaps
        self.assertEqual(word_timings("", 0, 1), [])
        self.assertEqual(word_timings("word", 2, 2), [])

    def test_a_longer_word_gets_more_time(self):
        from app.voice_engine.subtitles import word_timings
        (_, a0, a1), (_, b0, b1) = word_timings("আ বিশাল", 0.0, 1.0)
        self.assertGreater(b1 - b0, a1 - a0)

    def test_highlight_ass_has_one_sweep_per_word_and_keeps_the_line_break(self):
        import re
        from app.render_engine.captions import build_ass
        cue = {"index": 1, "start": 0.0, "end": 2.0, "text": "রাত দুইটা, শহর নীরব\nমাথায় হাজারো চিন্তা"}
        ass = build_ass([cue], 1080, 1920, "Hind Siliguri", highlight=True)
        line = next(l for l in ass.splitlines() if l.startswith("Dialogue"))
        sweeps = [int(n) for n in re.findall(r"\{\\kf(\d+)\}", line)]
        self.assertEqual(len(sweeps), 7)
        self.assertEqual(sum(sweeps), 200)  # centiseconds: the whole cue
        self.assertIn("\\N", line)
        self.assertIn("&H0000D7FF", ass)  # the highlight colour is the primary one

    def test_plain_ass_is_unchanged_without_highlight(self):
        from app.render_engine.captions import build_ass
        cue = {"index": 1, "start": 0.0, "end": 2.0, "text": "এক দুই"}
        ass = build_ass([cue], 1080, 1920, "Hind Siliguri")
        self.assertNotIn("\\kf", ass)
        self.assertIn("&H00FFFFFF,&H00FFFFFF", ass)

    def test_timeline_settings_have_no_highlight_key_unless_it_is_on(self):
        from test_timeline import build
        self.assertNotIn("subtitle_highlight", build()["settings"])
        self.assertTrue(build(subtitle_highlight=True)["settings"]["subtitle_highlight"])


if __name__ == "__main__":
    unittest.main()
