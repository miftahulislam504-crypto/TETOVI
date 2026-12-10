import copy
import unittest

from fakes import VALID_STORY
from render_fixtures import compositions_for, fake_voice_state, project_dict, three_scene_story
from app.timeline_engine.ambience import ambience_for, mood_for
from app.timeline_engine.settings import DEFAULT_SETTINGS, SettingsError, ambience_gain_db, clean_settings, music_gain_db
from app.timeline_engine.timeline import (
    END_HOLD_SECONDS, MIN_SCENE_SECONDS, POLISH_END_HOLD_SECONDS, TimelineError, build_timeline, effective_transition, timeline_hash,
)
from app.voice_engine.subtitles import build_cues, format_srt, TimedChunk


def build(story=None, durations=(6.0, 5.0, 4.0), **setting_changes):
    story = story or three_scene_story()
    settings = clean_settings(setting_changes)
    return build_timeline(project_dict(story), fake_voice_state(story, list(durations)), compositions_for(story), settings)


class SettingsTests(unittest.TestCase):
    def test_defaults_fill_in_whatever_is_missing(self):
        self.assertEqual(clean_settings(None), DEFAULT_SETTINGS)
        self.assertEqual(clean_settings({"music": "off"})["subtitles"], "off")  # Phase 12.8: off unless asked for

    def test_bad_values_are_refused(self):
        for bad in ({"subtitles": "huge"}, {"music": "loud"}, {"music_volume": 1.5}, {"music_volume": True},
                    {"ambience": "yes"}, {"colour": "red"}, {"music": "file"}, {"music": "file", "music_file": "../x.mp3"}):
            with self.subTest(bad=bad), self.assertRaises(SettingsError):
                clean_settings(bad)

    def test_volume_to_gain_is_monotonic_and_quiet(self):
        self.assertLess(music_gain_db(0.0), music_gain_db(0.5))
        self.assertLess(music_gain_db(0.5), music_gain_db(1.0))
        self.assertLess(ambience_gain_db(0.5), 0)


class AmbienceTests(unittest.TestCase):
    def composition(self, background, weather="none", time_of_day="morning", fallback=None):
        return {"background": {"id": background, "fallback_id": fallback}, "weather": weather, "time_of_day": time_of_day}

    def test_place_decides_the_sound(self):
        self.assertEqual(ambience_for(self.composition("river")), ["water"])
        self.assertEqual(ambience_for(self.composition("sea")), ["waves"])
        self.assertEqual(ambience_for(self.composition("interior_room")), ["room"])

    def test_rain_replaces_a_breeze_and_night_adds_crickets_outdoors_only(self):
        self.assertEqual(ambience_for(self.composition("forest", weather="rain")), ["rain"])
        self.assertEqual(ambience_for(self.composition("forest", time_of_day="night")), ["wind_soft", "crickets"])
        self.assertEqual(ambience_for(self.composition("interior_room", time_of_day="night")), ["room"])
        self.assertNotIn("crickets", ambience_for(self.composition("river", weather="rain", time_of_day="night")))

    def test_an_uploaded_background_uses_its_stand_in(self):
        self.assertEqual(ambience_for(self.composition("custom", fallback="sea")), ["waves"])
        self.assertEqual(ambience_for(self.composition("custom")), [])

    def test_every_emotion_has_a_mood(self):
        self.assertEqual(mood_for("tense"), "tense")
        self.assertEqual(mood_for("something else"), "neutral")


class TransitionTests(unittest.TestCase):
    def test_nominal_length_when_the_scenes_are_long(self):
        self.assertEqual(effective_transition("fade", 10, 10), {"type": "fade", "seconds": 0.6})
        self.assertEqual(effective_transition("slide", 10, 10)["seconds"], 0.7)

    def test_never_longer_than_a_third_of_the_shorter_scene(self):
        self.assertEqual(effective_transition("dissolve", 2.0, 10)["seconds"], 0.7)

    def test_a_cut_and_a_hair_of_a_transition_are_cuts(self):
        self.assertEqual(effective_transition("cut", 10, 10), {"type": "cut", "seconds": 0.0})
        self.assertEqual(effective_transition("fade", 0.2, 10)["type"], "cut")


class TimelineTests(unittest.TestCase):
    def test_scenes_follow_the_narration_clock(self):
        tl = build()
        ends = [s["end"] for s in tl["scenes"]]
        self.assertEqual([s["start"] for s in tl["scenes"]], [0.0, 6.0, 11.0])
        self.assertEqual(ends[:2], [6.0, 11.0])
        self.assertEqual(tl["narration_seconds"], 15.0)
        # Phase 13: with polish (the default) the video holds a little longer after the last word, for the slower ending
        self.assertEqual(tl["duration_seconds"], 15.0 + POLISH_END_HOLD_SECONDS)
        self.assertEqual(build(polish=False)["duration_seconds"], 15.0 + END_HOLD_SECONDS)  # the Phase 12 timeline
        self.assertEqual(ends[2], tl["duration_seconds"])  # the last scene holds through the end

    def test_transitions_are_centred_on_the_cut(self):
        first, second, third = build()["scenes"]
        self.assertEqual(first["transition_out"], {"type": "fade", "seconds": 0.6})
        self.assertEqual(second["transition_in"], first["transition_out"])
        self.assertEqual(first["visual_end"], 6.3)
        self.assertEqual(second["visual_start"], 5.7)
        self.assertEqual(second["transition_out"]["type"], "slide")
        self.assertEqual(third["transition_out"], {"type": "cut", "seconds": 0.0})
        self.assertEqual((first["visual_start"], first["transition_in"]["seconds"]), (0.0, 0.0))

    def test_a_short_voice_over_still_gets_a_minimum_scene(self):
        tl = build(durations=(0.4, 5.0, 4.0))
        self.assertEqual(tl["scenes"][0]["duration"], MIN_SCENE_SECONDS)

    def test_a_scene_with_nothing_to_say_uses_the_estimate_and_has_no_audio(self):
        story = three_scene_story()
        tl = build(story, durations=(6.0, None, 4.0))
        silent = tl["scenes"][1]
        self.assertFalse(silent["spoken"])
        self.assertIsNone(silent["audio"])
        self.assertEqual(silent["duration"], float(story["scenes"][1]["estimated_duration_seconds"]))

    def test_voice_segments_and_captions_are_at_absolute_times(self):
        tl = build()
        voice = tl["tracks"]["voice"]
        self.assertEqual([v["scene_id"] for v in voice], ["scene-001", "scene-002", "scene-003"])
        self.assertEqual(voice[1]["start"], 6.0)
        cues = tl["tracks"]["subtitles"]
        self.assertEqual(len(cues), 6)  # two sentences in each of three scenes
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(cues, cues[1:])))
        self.assertGreaterEqual(cues[2]["start"], 6.0)  # the first sentence of scene 2

    def test_captions_match_the_voice_engines_own_srt(self):
        story = three_scene_story()
        durations = [6.0, 5.0, 4.0]
        state = fake_voice_state(story, durations)
        chunks, offset = [], 0.0
        for scene in state["scenes"]:
            for segment in scene["segments"]:
                base = offset + segment["start_seconds"]
                chunks += [TimedChunk(c["text"], base + c["start"], base + c["end"]) for c in segment["chunks"]]
            offset += scene["duration_seconds"]
        from app.render_engine.captions import timeline_srt
        self.assertEqual(timeline_srt(build(story)["tracks"]["subtitles"]), format_srt(build_cues(chunks)))

    def test_music_follows_the_mood_and_equal_neighbours_join(self):
        story = three_scene_story()
        story["scenes"][1]["emotion"] = "tense"
        story["scenes"][0]["emotion"] = "tense"
        tl = build(story)
        moods = [(m["mood"], m["start"], m["end"]) for m in tl["tracks"]["music"]]
        self.assertEqual(moods[0], ("tense", 0.0, 11.0))
        self.assertEqual(len(moods), 2)

    def test_music_off_and_file(self):
        self.assertEqual(build(music="off")["tracks"]["music"], [])
        settings = clean_settings({"music": "file", "music_file": "song.mp3"})
        story = three_scene_story()
        tl = build_timeline(project_dict(story), fake_voice_state(story, [6.0, 5.0, 4.0]), compositions_for(story), settings, "song.mp3")
        clip = tl["tracks"]["music"][0]
        self.assertEqual((clip["source"], clip["file"], clip["start"], clip["end"]), ("file", "song.mp3", 0.0, tl["duration_seconds"]))

    def test_ambience_clips_join_across_scenes_and_can_be_switched_off(self):
        sounds = [(c["sound"], c["start"], c["end"]) for c in build()["tracks"]["sfx"]]
        self.assertEqual(sounds, [("water", 0.0, 11.0), ("wind_soft", 11.0, 15.0 + POLISH_END_HOLD_SECONDS)])  # the third scene is in a village
        story = three_scene_story()
        story["scenes"][2]["location"] = "river"
        joined = [(c["sound"], c["start"], c["end"]) for c in build(story)["tracks"]["sfx"]]
        self.assertEqual(joined, [("water", 0.0, 15.0 + POLISH_END_HOLD_SECONDS)])
        self.assertEqual(build(ambience=False)["tracks"]["sfx"], [])

    def test_it_refuses_to_build_without_voice_or_storyboard(self):
        story = three_scene_story()
        state = fake_voice_state(story, [6.0, 5.0, 4.0])
        state["ready"] = False
        with self.assertRaisesRegex(TimelineError, "voice"):
            build_timeline(project_dict(story), state, compositions_for(story), clean_settings(None))
        with self.assertRaisesRegex(TimelineError, "storyboard"):
            build_timeline({**project_dict(story), "storyboard": None}, state, {}, clean_settings(None))

    def test_a_scene_whose_voice_is_stale_is_refused(self):
        story = three_scene_story()
        state = fake_voice_state(story, [6.0, 5.0, 4.0])
        state["scenes"][1]["status"] = "stale"
        with self.assertRaisesRegex(TimelineError, "scene-002"):
            build_timeline(project_dict(story), state, compositions_for(story), clean_settings(None))

    def test_the_same_input_gives_the_same_timeline_and_hash(self):
        a, b = build(), build()
        self.assertEqual(a, b)
        self.assertEqual(timeline_hash(a), timeline_hash(b))
        self.assertNotEqual(timeline_hash(a), timeline_hash(build(durations=(6.0, 5.0, 4.5))))
        self.assertNotEqual(timeline_hash(a), timeline_hash(a, {"visual": "changed"}))


if __name__ == "__main__":
    unittest.main()
