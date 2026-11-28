import copy
import tempfile
import unittest
from pathlib import Path

from fakes import valid_story
from app.database import connect, init_db
from app.repositories import audio as audio_repo
from app.repositories import projects as projects_repo
from app.tts.base import TTSSynthesisError, TTSUnavailableError
from app.tts.placeholder import PlaceholderEngine
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from app.voice_engine.audio import AudioProcessor, FFmpegNotFoundError, wav_duration
from app.voice_engine.service import (
    SegmentNotFoundError, VoiceNotReadyError, VoiceSelectionError, VoiceService, remove_project_audio,
)

PROCESSOR = AudioProcessor()


class ScriptedEngine(PlaceholderEngine):
    """Placeholder audio, but fails on text containing 'FAIL' and counts calls."""

    calls = 0

    def synthesize(self, text):
        type(self).calls += 1
        if "FAIL" in text:
            raise TTSSynthesisError("scripted failure")
        if "DOWN" in text:
            raise TTSUnavailableError("scripted outage")
        return super().synthesize(text)


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class VoiceServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audio_dir = Path(tmp.name) / "audio"
        db_path = Path(tmp.name) / "db.sqlite3"
        init_db(db_path)
        self.conn = connect(db_path)
        self.addCleanup(self.conn.close)
        ScriptedEngine.calls = 0
        self.registry = VoiceRegistry(list(BUILTIN_VOICES), factories={"placeholder": ScriptedEngine})
        self.service = VoiceService(self.conn, self.registry, PROCESSOR, self.audio_dir)
        self.project_id = projects_repo.create_project(
            self.conn, title="River", story_text="A boy crosses a river.", language="en",
            aspect_ratio="16:9", voice_id="placeholder-en")["id"]
        self.set_story(valid_story())

    def set_story(self, story, approve=True):
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        if approve:
            projects_repo.set_status(self.conn, self.project_id, "approved")

    @property
    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)

    def segment(self, state, segment_id):
        return next(s for scene in state["scenes"] for s in scene["segments"] if s["id"] == segment_id)

    def statuses(self):
        return {s["id"]: s["status"] for scene in self.service.state(self.project)["scenes"] for s in scene["segments"]}

    # ---- state and generation ----------------------------------------------------------

    def test_state_before_generation_is_all_pending(self):
        state = self.service.state(self.project)
        self.assertFalse(state["ready"])
        self.assertIsNone(state["total_duration_seconds"])
        self.assertEqual([s["scene_id"] for s in state["scenes"]], ["scene-001", "scene-002"])
        self.assertEqual(set(self.statuses().values()), {"pending"})
        self.assertEqual(self.segment(state, "scene-001-s02")["speaker_id"], "nila")

    def test_generate_everything(self):
        result = self.service.generate(self.project)
        self.assertEqual((result["attempted"], result["generated"], result["failures"]), (3, 3, []))
        state = self.service.state(self.project)
        self.assertTrue(state["ready"])
        for scene in state["scenes"]:
            self.assertEqual(scene["status"], "ready")
            self.assertTrue(self.service.scene_path(self.project_id, scene["scene_id"]).is_file())
            # the scene track is as long as the reported scene duration
            self.assertAlmostEqual(wav_duration(self.service.scene_path(self.project_id, scene["scene_id"]).read_bytes()),
                                   scene["duration_seconds"], places=2)
        self.assertAlmostEqual(state["total_duration_seconds"], sum(s["duration_seconds"] for s in state["scenes"]), places=2)
        first, second = state["scenes"][0]["segments"]
        self.assertGreaterEqual(first["start_seconds"], first["prosody"]["pause_before"] - 0.001)
        self.assertAlmostEqual(second["start_seconds"], first["end_seconds"] + first["prosody"]["pause_after"]
                               + second["prosody"]["pause_before"], places=2)
        self.assertTrue(all(c["end"] > c["start"] for c in first["chunks"]))
        self.assertTrue(self.service.segment_path(self.project_id, "scene-001-s01").is_file())

    def test_generating_again_does_nothing(self):
        self.service.generate(self.project)
        before = ScriptedEngine.calls
        result = self.service.generate(self.project)
        self.assertEqual((result["attempted"], result["generated"]), (0, 0))
        self.assertEqual(ScriptedEngine.calls, before)
        forced = self.service.generate(self.project, force=True)
        self.assertEqual(forced["generated"], 3)

    def test_one_scene_at_a_time(self):
        result = self.service.generate(self.project, scene_id="scene-002")
        self.assertEqual(result["generated"], 1)
        self.assertEqual(self.statuses(), {"scene-001-s01": "pending", "scene-001-s02": "pending", "scene-002-s01": "ready"})
        state = self.service.state(self.project)
        self.assertEqual([s["status"] for s in state["scenes"]], ["pending", "ready"])
        self.assertFalse(state["ready"])
        with self.assertRaises(SegmentNotFoundError):
            self.service.generate(self.project, scene_id="scene-009")

    def test_editing_a_scene_makes_only_its_segments_stale(self):
        self.service.generate(self.project)
        story = valid_story()
        story["scenes"][0]["narration"] = "The river was wider than ever."
        self.set_story(story)
        self.assertEqual(self.statuses(), {"scene-001-s01": "stale", "scene-001-s02": "ready", "scene-002-s01": "ready"})
        before = ScriptedEngine.calls
        result = self.service.generate(self.project)
        self.assertEqual((result["attempted"], result["generated"]), (1, 1))
        self.assertGreaterEqual(ScriptedEngine.calls - before, 1)
        self.assertTrue(self.service.state(self.project)["ready"])

    def test_changing_the_voice_makes_everything_stale(self):
        self.service.generate(self.project)
        self.conn.execute("UPDATE projects SET voice_id = 'placeholder-bn' WHERE id = ?", (self.project_id,))
        self.conn.commit()
        self.assertEqual(set(self.statuses().values()), {"stale"})

    def test_a_lost_file_is_pending_again(self):
        self.service.generate(self.project)
        self.service.segment_path(self.project_id, "scene-002-s01").unlink()
        self.assertEqual(self.statuses()["scene-002-s01"], "pending")
        self.assertEqual(self.service.generate(self.project)["generated"], 1)

    def test_missing_scene_timing_is_repaired_when_state_is_read(self):
        self.service.generate(self.project)
        self.conn.execute("UPDATE audio_segments SET start_seconds = NULL, end_seconds = NULL")
        self.conn.commit()
        state = self.service.state(self.project)
        self.assertTrue(state["ready"])
        self.assertIsNotNone(state["scenes"][0]["segments"][0]["start_seconds"])

    # ---- preconditions -----------------------------------------------------------------

    def test_requires_an_approved_storyboard(self):
        self.set_story(valid_story(), approve=False)
        with self.assertRaisesRegex(VoiceNotReadyError, "Approve"):
            self.service.generate(self.project)
        with self.assertRaises(VoiceNotReadyError):
            self.service.regenerate_segment(self.project, "scene-001-s01")

    def test_requires_a_storyboard(self):
        other = projects_repo.create_project(self.conn, title="x", story_text="y", language="en", aspect_ratio="16:9")
        with self.assertRaises(VoiceNotReadyError):
            self.service.state(projects_repo.get_project(self.conn, other["id"]))

    def test_requires_a_usable_voice(self):
        for voice_id, error in ((None, VoiceNotReadyError), ("ghost", VoiceSelectionError), ("placeholder-bn", VoiceSelectionError)):
            self.conn.execute("UPDATE projects SET voice_id = ? WHERE id = ?", (voice_id, self.project_id))
            self.conn.commit()
            with self.subTest(voice_id), self.assertRaises(error):
                self.service.generate(self.project)

    def test_missing_ffmpeg_is_reported_before_any_work(self):
        service = VoiceService(self.conn, self.registry, AudioProcessor(ffmpeg="no-such-ffmpeg"), self.audio_dir)
        with self.assertRaises(FFmpegNotFoundError):
            service.generate(self.project)
        self.assertEqual(ScriptedEngine.calls, 0)

    # ---- failures ----------------------------------------------------------------------

    def test_a_failed_segment_is_recorded_and_the_rest_continue(self):
        story = valid_story()
        story["scenes"][0]["dialogue"][0]["text"] = "FAIL here"
        self.set_story(story)
        result = self.service.generate(self.project)
        self.assertEqual((result["attempted"], result["generated"]), (3, 2))
        self.assertEqual(result["failures"][0]["segment_id"], "scene-001-s02")
        self.assertIn("scripted failure", result["failures"][0]["error"])
        state = self.service.state(self.project)
        self.assertEqual([s["status"] for s in state["scenes"]], ["failed", "ready"])
        self.assertIn("scripted failure", self.segment(state, "scene-001-s02")["error"])
        self.assertFalse(state["ready"])
        self.assertFalse(self.service.scene_path(self.project_id, "scene-001").is_file())
        # fixing the text and generating again repairs it
        self.set_story(valid_story())
        self.assertEqual(self.service.generate(self.project)["generated"], 1)
        self.assertTrue(self.service.state(self.project)["ready"])

    def test_an_unavailable_engine_aborts_the_run(self):
        story = valid_story()
        story["scenes"][1]["narration"] = "DOWN now"
        self.set_story(story)
        with self.assertRaises(TTSUnavailableError):
            self.service.generate(self.project)
        # what was finished before the outage is kept
        self.assertEqual(self.statuses()["scene-001-s01"], "ready")

    # ---- single segments and overrides -------------------------------------------------

    def test_regenerate_one_segment(self):
        self.service.generate(self.project)
        result = self.service.regenerate_segment(self.project, "scene-001-s02")
        self.assertEqual((result["attempted"], result["generated"]), (1, 1))
        self.assertTrue(self.service.state(self.project)["ready"])
        with self.assertRaises(SegmentNotFoundError):
            self.service.regenerate_segment(self.project, "scene-001-s09")

    def test_a_sound_override_makes_the_segment_stale_and_changes_its_length(self):
        self.service.generate(self.project)
        normal = self.segment(self.service.state(self.project), "scene-002-s01")["duration_seconds"]
        self.service.set_overrides(self.project, "scene-002-s01", {"speed": 0.6})
        self.assertEqual(self.statuses()["scene-002-s01"], "stale")
        self.service.generate(self.project)
        slow = self.segment(self.service.state(self.project), "scene-002-s01")
        self.assertGreater(slow["duration_seconds"], normal * 1.4)
        self.assertEqual(slow["overrides"], {"speed": 0.6})
        self.assertEqual(slow["prosody"]["speed"], 0.6)

    def test_a_pause_override_remixes_the_scene_without_new_synthesis(self):
        self.service.generate(self.project)
        before_calls = ScriptedEngine.calls
        before = self.service.state(self.project)["scenes"][0]
        self.service.set_overrides(self.project, "scene-001-s01", {"pause_after": 2.0})
        after = self.service.state(self.project)["scenes"][0]
        self.assertEqual(ScriptedEngine.calls, before_calls)
        self.assertEqual(after["status"], "ready")
        old_gap = before["segments"][1]["start_seconds"] - before["segments"][0]["end_seconds"]
        new_gap = after["segments"][1]["start_seconds"] - after["segments"][0]["end_seconds"]
        self.assertAlmostEqual(new_gap - old_gap, 2.0 - before["segments"][0]["prosody"]["pause_after"], places=2)
        self.assertAlmostEqual(after["duration_seconds"] - before["duration_seconds"],
                               2.0 - before["segments"][0]["prosody"]["pause_after"], places=2)
        self.service.set_overrides(self.project, "scene-001-s01", {})  # reset
        self.assertAlmostEqual(self.service.state(self.project)["scenes"][0]["duration_seconds"], before["duration_seconds"], places=2)

    def test_overrides_are_cleaned_and_unknown_segments_rejected(self):
        self.service.set_overrides(self.project, "scene-001-s01", {"speed": 9, "junk": 1})
        self.assertEqual(self.segment(self.service.state(self.project), "scene-001-s01")["overrides"], {"speed": 1.5})
        with self.assertRaises(SegmentNotFoundError):
            self.service.set_overrides(self.project, "scene-001-s09", {"speed": 1})

    def test_a_failed_segment_goes_back_to_pending_when_its_overrides_change(self):
        story = valid_story()
        story["scenes"][1]["narration"] = "FAIL now"
        self.set_story(story)
        self.service.generate(self.project, scene_id="scene-002")
        self.assertEqual(self.statuses()["scene-002-s01"], "failed")
        self.service.set_overrides(self.project, "scene-002-s01", {"speed": 1.1})
        self.assertEqual(self.statuses()["scene-002-s01"], "pending")

    # ---- audio access, pruning, removal ------------------------------------------------

    def test_audio_paths(self):
        self.assertIsNone(self.service.segment_audio(self.project, "scene-001-s01"))
        self.service.generate(self.project, scene_id="scene-001")
        self.assertTrue(self.service.segment_audio(self.project, "scene-001-s01").is_file())
        with self.assertRaises(SegmentNotFoundError):
            self.service.segment_audio(self.project, "../../etc/passwd")
        self.assertTrue(self.service.ensure_scene_audio(self.project, "scene-001").is_file())
        self.assertIsNone(self.service.ensure_scene_audio(self.project, "scene-002"))

    def test_a_deleted_scene_track_is_rebuilt_on_demand(self):
        self.service.generate(self.project)
        self.service.scene_path(self.project_id, "scene-001").unlink()
        self.assertTrue(self.service.ensure_scene_audio(self.project, "scene-001").is_file())

    def test_segments_removed_from_the_storyboard_are_pruned(self):
        self.service.generate(self.project)
        story = valid_story()
        story["scenes"][0]["dialogue"] = []
        del story["scenes"][1]
        self.set_story(story)
        self.service.generate(self.project)
        self.assertEqual(set(audio_repo.get_rows(self.conn, self.project_id)), {"scene-001-s01"})
        self.assertFalse(self.service.segment_path(self.project_id, "scene-001-s02").exists())
        self.assertFalse(self.service.segment_path(self.project_id, "scene-002-s01").exists())
        self.assertFalse(self.service.scene_path(self.project_id, "scene-002").exists())

    def test_remove_project_audio(self):
        self.service.generate(self.project)
        remove_project_audio(self.audio_dir, self.project_id)
        self.assertFalse((self.audio_dir / self.project_id).exists())
        remove_project_audio(self.audio_dir, self.project_id)  # a second call is harmless

    # ---- subtitles ---------------------------------------------------------------------

    def test_subtitles_cover_every_sentence_in_order(self):
        with self.assertRaises(VoiceNotReadyError):
            self.service.build_srt(self.project)
        self.service.generate(self.project)
        srt = self.service.build_srt(self.project)
        blocks = [b.splitlines() for b in srt.strip().split("\n\n")]
        texts = [" ".join(b[2:]) for b in blocks]  # long cues are wrapped onto two lines
        self.assertEqual(texts, ["The river had swallowed the road overnight.", "Can we still cross?",
                                 "Rahim took her hand and stepped into the current."])
        state = self.service.state(self.project)
        times = [b[1].split(" --> ") for b in blocks]

        def seconds(stamp):
            h, m, rest = stamp.split(":")
            s, ms = rest.split(",")
            return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

        starts = [seconds(t[0]) for t in times]
        ends = [seconds(t[1]) for t in times]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(all(e > s for s, e in zip(starts, ends)))
        self.assertTrue(all(ends[i] <= starts[i + 1] + 1e-6 for i in range(len(ends) - 1)))
        # the second scene starts after the whole first scene, pauses included
        self.assertGreaterEqual(starts[2], state["scenes"][0]["duration_seconds"])
        self.assertLessEqual(ends[2], state["total_duration_seconds"])


if __name__ == "__main__":
    unittest.main()
