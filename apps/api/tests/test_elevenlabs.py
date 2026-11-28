"""Phase 8: the ElevenLabs adapter, against a stand-in server (the real service is not called)."""
import io
import tempfile
import unittest
import wave
from pathlib import Path

from fake_elevenlabs import FakeElevenLabs
from app.database import init_db
from app.tts.base import Direction, TTSQuotaError, TTSSynthesisError, TTSUnavailableError, VoiceSpec
from app.tts.elevenlabs import ElevenLabsEngine, ElevenLabsSettings, pcm_to_wav
from app.tts.usage import UsageLedger

V3 = VoiceSpec(id="el-v3", label="EL v3", engine="elevenlabs", language="bn", model="eleven_v3",
               provider_voice_id="voice123")
V2 = VoiceSpec(id="el-v2", label="EL v2", engine="elevenlabs", language="en", model="eleven_multilingual_v2",
               provider_voice_id="voice456")
FLASH = VoiceSpec(id="el-fl", label="EL flash", engine="elevenlabs", language="en", model="eleven_flash_v2_5",
                  provider_voice_id="voice789")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "db.sqlite3"
        init_db(self.db)
        self.server = FakeElevenLabs().start()
        self.addCleanup(self.server.stop)
        self.sleeps = []

    def engine(self, voice=V3, **overrides):
        values = dict(api_key="secret-key", api_url=self.server.url, monthly_credits=1000,
                      cache_dir=Path(self.tmp.name) / "cache", database_path=self.db, retries=2)
        values.update(overrides)
        return ElevenLabsEngine(voice, ElevenLabsSettings(**values), sleep=self.sleeps.append)

    def used(self):
        return UsageLedger(self.db, "elevenlabs").used()


def duration(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        return wav.getnframes() / wav.getframerate(), wav.getframerate(), wav.getnchannels()


class RequestShapeTests(Base):
    def test_posts_to_the_voice_with_the_key_and_asks_for_24k_pcm(self):
        self.engine().synthesize("Hello there.")
        request = self.server.requests[0]
        self.assertTrue(request["path"].startswith("/v1/text-to-speech/voice123"))
        self.assertIn("output_format=pcm_24000", request["path"])
        self.assertEqual(request["headers"]["xi-api-key"], "secret-key")
        self.assertEqual(request["body"]["model_id"], "eleven_v3")

    def test_the_reply_becomes_a_24k_mono_wav(self):
        wav = self.engine().synthesize("Hello there.")
        seconds, rate, channels = duration(wav)
        self.assertEqual((rate, channels), (24000, 1))
        self.assertGreater(seconds, 0.2)

    def test_bengali_text_is_sent_as_it_is(self):
        self.engine().synthesize("রহিম নদীর পাড়ে দাঁড়িয়ে ছিল।")
        self.assertEqual(self.server.requests[0]["body"]["text"], "রহিম নদীর পাড়ে দাঁড়িয়ে ছিল।")

    def test_empty_text_is_refused_without_a_request(self):
        with self.assertRaises(TTSSynthesisError):
            self.engine().synthesize("   ")
        self.assertEqual(self.server.requests, [])

    def test_pcm_with_an_odd_length_is_refused(self):
        with self.assertRaises(TTSSynthesisError):
            pcm_to_wav(b"\x00\x01\x02")

    def test_a_wav_reply_is_passed_through(self):
        wav = self.engine().synthesize("Hello.")
        self.assertEqual(pcm_to_wav(wav), wav)


class EmotionMappingTests(Base):
    def sent(self, voice, direction, text="Go."):
        self.engine(voice).synthesize(text, direction=direction)
        return self.server.requests[-1]["body"]

    def test_v3_turns_an_emotion_into_an_audio_tag(self):
        body = self.sent(V3, Direction("sad", 1.0))
        self.assertEqual(body["text"], "[sad] Go.")
        self.assertEqual(body["voice_settings"], {"stability": 0.5})

    def test_v3_neutral_has_no_tag_and_costs_nothing_extra(self):
        self.assertEqual(self.sent(V3, Direction("neutral", 1.0))["text"], "Go.")
        self.assertEqual(self.sent(V3, None, "Again.")["text"], "Again.")

    def test_v3_faint_emotion_has_no_tag(self):
        self.assertEqual(self.sent(V3, Direction("angry", 0.3))["text"], "Go.")

    def test_v3_strong_emotion_uses_the_creative_stability(self):
        body = self.sent(V3, Direction("angry", 1.5))
        self.assertEqual(body["text"], "[angry] Go.")
        self.assertEqual(body["voice_settings"]["stability"], 0.0)

    def test_v3_never_sends_settings_it_does_not_take(self):
        settings = self.sent(V3, Direction("happy", 1.0))["voice_settings"]
        for key in ("similarity_boost", "style", "use_speaker_boost", "speed"):
            self.assertNotIn(key, settings)

    def test_every_story_emotion_has_a_tag_or_is_neutral(self):
        from app.tts.elevenlabs import V3_TAGS
        from app.voice_engine.emotion import PRESETS
        self.assertEqual(set(V3_TAGS), set(PRESETS) - {"neutral"})

    def test_other_models_get_voice_settings_and_no_tag(self):
        body = self.sent(V2, Direction("sad", 1.0))
        self.assertEqual(body["text"], "Go.")
        self.assertEqual(body["voice_settings"]["stability"], 0.45)
        self.assertEqual(body["voice_settings"]["style"], 0.3)

    def test_other_models_neutral_is_steady_and_plain(self):
        settings = self.sent(V2, Direction("neutral", 1.0))["voice_settings"]
        self.assertEqual((settings["stability"], settings["style"]), (0.65, 0.0))

    def test_stronger_intensity_means_less_stability_and_more_style(self):
        mild = self.sent(V2, Direction("angry", 0.5))["voice_settings"]
        strong = self.sent(V2, Direction("angry", 1.8))["voice_settings"]
        self.assertLess(strong["stability"], mild["stability"])
        self.assertGreater(strong["style"], mild["style"])

    def test_voice_settings_stay_in_the_range_the_service_accepts(self):
        for intensity in (0, 0.5, 1, 2, 5, -3):
            settings = self.sent(V2, Direction("angry", intensity))["voice_settings"]
            self.assertTrue(0.2 <= settings["stability"] <= 1.0)
            self.assertTrue(0.0 <= settings["style"] <= 0.8)


class CreditTests(Base):
    def test_a_request_is_charged_by_the_characters_sent(self):
        self.engine().synthesize("Hello there.")  # 12 characters, neutral: no tag
        self.assertEqual(self.used(), 12)

    def test_the_audio_tag_is_part_of_the_bill(self):
        self.engine().synthesize("Hello there.", direction=Direction("sad", 1.0))  # "[sad] " is 6 more
        self.assertEqual(self.used(), 18)

    def test_flash_models_cost_half_a_credit_a_character(self):
        self.engine(FLASH).synthesize("Hello there.")
        self.assertEqual(self.used(), 6)

    def test_the_providers_own_figure_replaces_the_estimate(self):
        self.server.cost_header = lambda text: "7"
        self.engine().synthesize("Hello there.")
        self.assertEqual(self.used(), 7)

    def test_estimate_matches_what_is_charged(self):
        engine = self.engine()
        direction = Direction("angry", 1.2)
        estimate = engine.estimate_credits("Stop right there.", direction)
        engine.synthesize("Stop right there.", direction=direction)
        self.assertEqual(self.used(), estimate)

    def test_the_limit_is_never_passed_and_no_request_is_sent_past_it(self):
        engine = self.engine(monthly_credits=20)
        engine.synthesize("Hello there.")  # 12
        with self.assertRaises(TTSQuotaError) as caught:
            engine.synthesize("Another sentence here.")
        self.assertIn("12", str(caught.exception))
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.used(), 12)

    def test_a_failed_request_is_refunded(self):
        self.server.queue(400, {"detail": "bad text"})
        with self.assertRaises(TTSSynthesisError):
            self.engine().synthesize("Hello there.")
        self.assertEqual(self.used(), 0)

    def test_the_provider_saying_credits_are_gone_closes_the_ledger(self):
        self.server.queue(402, {"detail": {"status": "quota_exceeded", "message": "You have 0 credits left."}})
        engine = self.engine()
        with self.assertRaises(TTSQuotaError):
            engine.synthesize("Hello there.")
        self.assertEqual(self.used(), 1000)
        self.assertFalse(engine.health().available)

    def test_without_a_database_no_count_is_kept(self):
        engine = self.engine(database_path=None)
        engine.synthesize("Hello there.")
        self.assertIn("No credit count", engine.health().detail)


class CacheTests(Base):
    def test_the_same_line_is_not_bought_twice(self):
        engine = self.engine()
        first = engine.synthesize("Hello there.", direction=Direction("sad", 1.0))
        second = engine.synthesize("Hello there.", direction=Direction("sad", 1.0))
        self.assertEqual(first, second)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.used(), 18)

    def test_a_different_emotion_is_a_different_line(self):
        engine = self.engine()
        engine.synthesize("Hello there.", direction=Direction("sad", 1.0))
        engine.synthesize("Hello there.", direction=Direction("angry", 1.0))
        self.assertEqual(len(self.server.requests), 2)

    def test_the_cache_survives_a_new_engine(self):
        self.engine().synthesize("Hello there.")
        self.engine().synthesize("Hello there.")
        self.assertEqual(len(self.server.requests), 1)

    def test_a_cached_line_is_served_even_when_the_credits_are_gone(self):
        self.engine().synthesize("Hello there.")
        UsageLedger(self.db, "elevenlabs").set_used(1000)
        self.engine().synthesize("Hello there.")
        self.assertEqual(len(self.server.requests), 1)

    def test_a_different_voice_is_a_different_line(self):
        self.engine(V2).synthesize("Hello there.")
        self.engine(FLASH).synthesize("Hello there.")
        self.assertEqual(len(self.server.requests), 2)

    def test_no_cache_directory_means_no_cache(self):
        engine = self.engine(cache_dir=None)
        engine.synthesize("Hello there.")
        engine.synthesize("Hello there.")
        self.assertEqual(len(self.server.requests), 2)


class ErrorTests(Base):
    def test_a_missing_key_stops_the_voice(self):
        with self.assertRaises(TTSUnavailableError):
            self.engine(api_key="").synthesize("Hello.")
        self.assertEqual(self.server.requests, [])

    def test_a_missing_provider_voice_stops_the_voice(self):
        bare = VoiceSpec(id="x", label="x", engine="elevenlabs", language="en", model="eleven_v3")
        with self.assertRaises(TTSUnavailableError):
            self.engine(bare).synthesize("Hello.")

    def test_a_rejected_key_is_reported_as_the_key(self):
        self.server.queue(401, {"detail": {"status": "invalid_api_key", "message": "no"}})
        with self.assertRaises(TTSUnavailableError) as caught:
            self.engine().synthesize("Hello.")
        self.assertIn("API key", str(caught.exception))
        self.assertEqual(self.used(), 0)

    def test_a_refused_request_carries_the_providers_reason(self):
        self.server.queue(422, {"detail": [{"msg": "text is too long"}]})
        with self.assertRaises(TTSSynthesisError) as caught:
            self.engine().synthesize("Hello.")
        self.assertIn("text is too long", str(caught.exception))

    def test_a_plan_that_lacks_the_voice_is_a_line_failure_not_a_stop(self):
        self.server.queue(402, {"detail": {"status": "paid_plan_required", "message": "Library voices need a paid plan."}})
        with self.assertRaises(TTSSynthesisError) as caught:
            self.engine().synthesize("Hello.")
        self.assertNotIsInstance(caught.exception, (TTSQuotaError, TTSUnavailableError))
        self.assertIn("paid plan", str(caught.exception))

    def test_a_busy_service_is_retried_and_then_succeeds(self):
        self.server.queue(429, {"detail": "slow down"}, {"Retry-After": "3"})
        self.server.queue(503, b"")
        self.engine().synthesize("Hello.")
        self.assertEqual(len(self.server.requests), 3)
        self.assertEqual(self.sleeps, [3.0, 4.0])

    def test_retries_run_out(self):
        for _ in range(3):
            self.server.queue(500, b"boom")
        with self.assertRaises(TTSSynthesisError) as caught:
            self.engine().synthesize("Hello.")
        self.assertIn("3 tries", str(caught.exception))
        self.assertEqual(self.used(), 0)

    def test_an_unreachable_service_stops_the_voice(self):
        self.server.stop()
        with self.assertRaises(TTSUnavailableError) as caught:
            self.engine().synthesize("Hello.")
        self.assertIn("could not be reached", str(caught.exception))
        self.assertEqual(self.used(), 0)

    def test_the_key_never_appears_in_an_error(self):
        self.server.queue(400, {"detail": "bad"})
        with self.assertRaises(TTSSynthesisError) as caught:
            self.engine().synthesize("Hello.")
        self.assertNotIn("secret-key", str(caught.exception))


class HealthTests(Base):
    def test_no_key(self):
        health = self.engine(api_key="").health()
        self.assertFalse(health.available)
        self.assertIn("ELEVENLABS_API_KEY", health.detail)

    def test_ready_shows_credits_left_and_makes_no_request(self):
        self.engine().synthesize("Hello there.")
        health = self.engine().health()
        self.assertTrue(health.available)
        self.assertIn("988 of 1000", health.detail)
        self.assertEqual(len(self.server.requests), 1)


if __name__ == "__main__":
    unittest.main()
