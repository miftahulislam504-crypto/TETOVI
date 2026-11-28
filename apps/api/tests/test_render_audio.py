import subprocess
import tempfile
import unittest
from pathlib import Path

from test_render_package import make_package
from app.render_engine import audio, synth
from app.render_engine.errors import PackageError, RenderError
from app.voice_engine.audio import AudioProcessor, concat, wav_duration, wav_info

HAS_FFMPEG = AudioProcessor().available()


def probe_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels:format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.split()
    rate, channels = out[0].split(",")
    return int(rate), int(channels), float(out[1])


class NarrationTests(unittest.TestCase):
    def test_every_scene_is_padded_to_its_place_on_the_timeline(self):
        package, timeline = make_package(self)
        wav = audio.build_narration(package, timeline)
        self.assertAlmostEqual(wav_duration(wav), sum(s["duration"] for s in timeline["scenes"]), places=2)
        self.assertEqual(wav_info(wav)[:3], (1, 2, 24000))

    def test_a_scene_longer_than_its_slot_is_an_error(self):
        package, timeline = make_package(self)
        (package / "audio" / "narration" / "scene-001.wav").write_bytes(concat([9.0]))
        with self.assertRaises(PackageError):
            audio.build_narration(package, timeline)

    def test_a_silent_scene_becomes_silence(self):
        package, timeline = make_package(self)
        timeline["scenes"][1]["audio"] = None
        wav = audio.build_narration(package, timeline)
        self.assertAlmostEqual(wav_duration(wav), sum(s["duration"] for s in timeline["scenes"]), places=2)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class SynthesisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_no_clips_means_no_file(self):
        self.assertIsNone(synth.build_bed([], 10.0, self.dir / "a.wav", self.dir / "w", kind="music"))

    def test_a_music_bed_is_stereo_48k_and_as_long_as_the_video(self):
        clips = [{"start": 0, "end": 3, "mood": "sad", "fade": 1.5, "source": "generated"},
                 {"start": 3, "end": 6, "mood": "tense", "fade": 1.5, "source": "generated"}]
        out = synth.build_bed(clips, 6.0, self.dir / "m.wav", self.dir / "w", kind="music")
        self.assertEqual(probe_audio(out), (48000, 2, 6.0))

    def test_every_mood_and_every_ambient_sound_can_be_made(self):
        moods = [{"start": i, "end": i + 1, "mood": m, "fade": 0.4, "source": "generated"} for i, m in enumerate(synth.PADS)]
        self.assertEqual(probe_audio(synth.build_bed(moods, float(len(moods)), self.dir / "all.wav", self.dir / "w", kind="music"))[2],
                         float(len(moods)))
        sounds = [{"start": 0, "end": 2, "sound": s, "fade": 0.4} for s in synth.AMBIENCE]
        out = synth.build_bed(sounds, 2.0, self.dir / "amb.wav", self.dir / "w", kind="ambience")
        self.assertEqual(probe_audio(out)[2], 2.0)

    def test_a_music_file_is_looped_to_fit(self):
        song = self.dir / "song.wav"
        song.write_bytes(concat([1.0]))
        clip = {"source": "file", "file": "song.wav", "start": 0, "end": 4, "fade": 0.5}
        out = synth.build_bed([clip], 4.0, self.dir / "m.wav", self.dir / "w", kind="music", music_files={"song.wav": song})
        self.assertEqual(probe_audio(out)[2], 4.0)

    def test_the_level_corrections_cover_every_sound(self):
        self.assertEqual(set(synth.PAD_LEVEL_DB), set(synth.PADS))
        self.assertEqual(set(synth.AMBIENCE_LEVEL_DB), set(synth.AMBIENCE))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class MixTests(unittest.TestCase):
    SETTINGS = {"music_volume": 0.5, "ambience_volume": 0.5}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=4", "-ar", "24000", "-ac", "1",
                        str(self.dir / "voice.wav")], check=True)

    def test_voice_only_is_levelled_to_the_target_and_has_the_exact_length(self):
        out = audio.mix_audio(self.dir / "voice.wav", None, None, 6.0, self.dir / "mix.wav", self.SETTINGS)
        self.assertEqual(probe_audio(out), (48000, 2, 6.0))
        self.assertAlmostEqual(float(audio.measure_loudness(out)["input_i"]), audio.TARGET_LUFS, delta=1.0)
        self.assertFalse((self.dir / "mix-raw.wav").exists())

    def test_music_and_ambience_are_mixed_under_the_voice(self):
        music = synth.build_bed([{"start": 0, "end": 6, "mood": "calm", "fade": 1.0, "source": "generated"}], 6.0,
                                self.dir / "m.wav", self.dir / "w", kind="music")
        ambience = synth.build_bed([{"start": 0, "end": 6, "sound": "rain", "fade": 1.0}], 6.0, self.dir / "a.wav",
                                   self.dir / "w", kind="ambience")
        out = audio.mix_audio(self.dir / "voice.wav", music, ambience, 6.0, self.dir / "mix.wav", self.SETTINGS)
        self.assertEqual(probe_audio(out)[2], 6.0)
        self.assertAlmostEqual(float(audio.measure_loudness(out)["input_i"]), audio.TARGET_LUFS, delta=1.5)

    def test_measuring_something_that_is_not_audio_fails_clearly(self):
        junk = self.dir / "junk.wav"
        junk.write_bytes(b"nope")
        with self.assertRaises(RenderError):
            audio.measure_loudness(junk)


if __name__ == "__main__":
    unittest.main()
