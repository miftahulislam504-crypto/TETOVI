"""Phase 8 through the voice service: a voice that acts emotion, credits, and the emotion model setting."""
import tempfile
import unittest
from pathlib import Path

from fake_elevenlabs import FakeElevenLabs
from fakes import valid_story
from app.database import connect, init_db
from app.repositories import projects as projects_repo
from app.tts.base import TTSUnavailableError, VoiceSpec
from app.tts.elevenlabs import ElevenLabsSettings
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry, load_voice_specs
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.service import VoiceSelectionError, VoiceService

PROCESSOR = AudioProcessor()
EL_VOICE = VoiceSpec(id="el-en", label="ElevenLabs English", engine="elevenlabs", language="en",
                     model="eleven_v3", provider_voice_id="voice123")


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class EmotionServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "db.sqlite3"
        init_db(self.db_path)
        self.conn = connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.server = FakeElevenLabs().start()
        self.addCleanup(self.server.stop)
        self.make_service()
        self.project_id = projects_repo.create_project(
            self.conn, title="River", story_text="A boy crosses a river.", language="en",
            aspect_ratio="16:9", voice_id="placeholder-en")["id"]
        projects_repo.save_storyboard(self.conn, self.project_id, valid_story())
        projects_repo.set_status(self.conn, self.project_id, "approved")
        self.service.set_cast(self.project, {"nila": "el-en"})

    def make_service(self, api_key="secret-key", credits=1000.0):
        settings = ElevenLabsSettings(api_key=api_key, api_url=self.server.url, monthly_credits=credits,
                                      cache_dir=Path(self.tmp.name) / "cache", database_path=self.db_path, retries=0)
        self.registry = VoiceRegistry(list(BUILTIN_VOICES) + [EL_VOICE], elevenlabs=settings)
        self.service = VoiceService(self.conn, self.registry, PROCESSOR, Path(self.tmp.name) / "audio")

    @property
    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)

    def segments(self):
        return {s["id"]: s for scene in self.service.state(self.project)["scenes"] for s in scene["segments"]}

    # ---- a voice that acts emotion ---------------------------------------------------

    def test_only_the_line_of_the_metered_voice_goes_to_the_network(self):
        result = self.service.generate(self.project)
        self.assertEqual((result["generated"], result["failures"]), (3, []))
        self.assertEqual([r["body"]["text"] for r in self.server.requests], ["[scared] Can we still cross?"])

    def test_the_voice_is_not_bent_a_second_time(self):
        segments = self.segments()
        self.assertEqual((segments["scene-001-s02"]["prosody"]["speed"], segments["scene-001-s02"]["prosody"]["pitch"]), (1.0, 0.0))
        self.assertNotEqual(segments["scene-001-s01"]["prosody"]["speed"], 1.0)  # the narrator is still shaped

    def test_the_voice_list_says_which_voices_act_emotion(self):
        described = {v["id"]: v["native_emotion"] for v in self.registry.describe()}
        self.assertEqual((described["el-en"], described["placeholder-en"]), (True, False))

    def test_asking_again_costs_nothing(self):
        self.service.generate(self.project)
        self.service.generate(self.project, force=True)
        self.assertEqual(len(self.server.requests), 1)  # the second request was served from the cache
        self.assertEqual(self.registry.credits()["used"], 28)

    def test_a_missing_key_stops_generation_with_the_reason(self):
        self.make_service(api_key="")
        with self.assertRaises(TTSUnavailableError):
            self.service.generate(self.project)

    # ---- credits -----------------------------------------------------------------------

    def test_estimate_before_generating(self):
        estimate = self.service.credit_estimate(self.project)
        self.assertEqual((estimate["pending_segments"], estimate["pending_credits"]), (1, 28))
        self.assertEqual(estimate["by_voice"], {"el-en": 28})
        self.assertEqual((estimate["used"], estimate["remaining"], estimate["enough"]), (0, 1000, True))

    def test_estimate_after_generating_is_zero(self):
        self.service.generate(self.project)
        estimate = self.service.credit_estimate(self.project)
        self.assertEqual((estimate["pending_segments"], estimate["pending_credits"]), (0, 0))
        self.assertEqual(estimate["used"], 28)

    def test_estimate_says_when_there_is_not_enough(self):
        self.make_service(credits=10)
        estimate = self.service.credit_estimate(self.project)
        self.assertFalse(estimate["enough"])

    def test_estimate_without_a_metered_voice_is_empty(self):
        self.service.set_cast(self.project, {})
        estimate = self.service.credit_estimate(self.project)
        self.assertEqual((estimate["pending_segments"], estimate["pending_credits"], estimate["by_voice"]), (0, 0, {}))

    def test_running_out_fails_that_line_and_the_others_still_get_made(self):
        self.make_service(credits=10)
        result = self.service.generate(self.project)
        self.assertEqual((result["attempted"], result["generated"]), (3, 2))
        self.assertEqual([f["segment_id"] for f in result["failures"]], ["scene-001-s02"])
        self.assertIn("Not enough ElevenLabs credits", result["failures"][0]["error"])
        self.assertEqual(self.segments()["scene-001-s02"]["status"], "failed")
        self.assertEqual(self.segments()["scene-001-s01"]["status"], "ready")
        self.assertEqual(self.server.requests, [])

    def test_the_count_can_be_corrected_to_the_providers_figure(self):
        self.assertTrue(self.registry.set_credits_used(940))
        self.assertEqual(self.registry.credits()["remaining"], 60)
        self.assertTrue(self.service.credit_estimate(self.project)["enough"])

    def test_without_settings_no_count_is_kept(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES) + [EL_VOICE])
        self.assertEqual(registry.credits()["tracked"], False)
        self.assertFalse(registry.set_credits_used(5))

    # ---- the emotion model -----------------------------------------------------------------

    def test_the_default_model_is_basic(self):
        self.assertEqual(self.service.state(self.project)["emotion_model"], "basic")

    def test_the_choice_is_kept(self):
        self.service.set_emotion_model(self.project, "contextual")
        self.assertEqual(self.service.state(self.project)["emotion_model"], "contextual")

    def test_an_unknown_model_is_refused(self):
        with self.assertRaises(VoiceSelectionError):
            self.service.set_emotion_model(self.project, "telepathic")
        self.assertEqual(self.service.state(self.project)["emotion_model"], "basic")

    def test_switching_to_contextual_redoes_only_lines_whose_sound_changes(self):
        story = valid_story()
        story["scenes"][0]["dialogue"][0]["text"] = "Can we still cross!"
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        projects_repo.set_status(self.conn, self.project_id, "approved")
        self.service.generate(self.project)
        self.service.set_emotion_model(self.project, "contextual")
        states = {sid: s["status"] for sid, s in self.segments().items()}
        self.assertEqual(states, {"scene-001-s01": "ready", "scene-001-s02": "stale", "scene-002-s01": "ready"})
        self.assertEqual(self.service.generate(self.project)["attempted"], 1)

    def test_contextual_pauses_reach_the_scene_without_redoing_audio(self):
        self.service.generate(self.project)
        before = self.service.state(self.project)["scenes"][0]["duration_seconds"]
        self.service.set_emotion_model(self.project, "contextual")
        state = self.service.state(self.project)
        self.assertTrue(state["ready"])
        self.assertEqual(self.service.generate(self.project)["attempted"], 0)
        self.assertGreater(state["scenes"][0]["duration_seconds"], before)  # the beats lengthen the scene

    def test_the_model_applies_to_a_project_that_has_no_metered_voice_too(self):
        self.service.set_cast(self.project, {})
        self.service.set_emotion_model(self.project, "contextual")
        pauses = [s["prosody"]["pause_after"] for s in self.segments().values()]
        self.service.set_emotion_model(self.project, "basic")
        basic = [s["prosody"]["pause_after"] for s in self.segments().values()]
        self.assertNotEqual(pauses, basic)


class VoiceConfigTests(unittest.TestCase):
    def load(self, voice):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voices.json"
            path.write_text(json.dumps({"voices": [voice]}))
            return load_voice_specs(path)[-1]

    def test_an_elevenlabs_voice_loads_with_the_v3_default(self):
        spec = self.load({"id": "e", "label": "E", "engine": "elevenlabs", "language": "bn", "provider_voice_id": "abc"})
        self.assertEqual((spec.engine, spec.model, spec.provider_voice_id), ("elevenlabs", "eleven_v3", "abc"))

    def test_the_model_can_be_chosen(self):
        spec = self.load({"id": "e", "label": "E", "engine": "elevenlabs", "language": "en",
                          "model": "eleven_flash_v2_5", "provider_voice_id": "abc"})
        self.assertEqual(spec.model, "eleven_flash_v2_5")

    def test_a_voice_needs_its_provider_voice(self):
        from app.tts.registry import VoiceConfigError
        with self.assertRaises(VoiceConfigError):
            self.load({"id": "e", "label": "E", "engine": "elevenlabs", "language": "en"})


if __name__ == "__main__":
    unittest.main()
