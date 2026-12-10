"""Phase 13.7: the automatic report on a finished video, tried on small videos made to be good or bad."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.render_engine import audio, qa
from app.render_engine.video import probe
from app.voice_engine.audio import AudioProcessor

HAS_FFMPEG = AudioProcessor().available()
W, H, FPS = 320, 568, 12  # a tall picture, so the caption strip is the 9:16 one


def make_video(path, *, picture="testsrc2", seconds=4, sound="sine=f=300", volume=1.0, extra_filter="",
               fps=FPS, size=(W, H)):
    """A small h264/aac mp4. `picture` is a lavfi source; `sound` a lavfi audio source or None for silence."""
    source = {"testsrc2": f"testsrc2=s={size[0]}x{size[1]}:r={fps}:d={seconds}",
              "still": f"color=c=0x336699:s={size[0]}x{size[1]}:r={fps}:d={seconds}",
              "black": f"color=c=black:s={size[0]}x{size[1]}:r={fps}:d={seconds}",
              "white": f"color=c=white:s={size[0]}x{size[1]}:r={fps}:d={seconds}"}[picture]
    video_filter = ["-vf", extra_filter] if extra_filter else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, "-f", "lavfi", "-i",
                    f"{sound}:d={seconds}" if sound else f"anullsrc=r=48000:cl=stereo:d={seconds}", "-af",
                    f"volume={volume}", *video_filter, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-b:a", "192k", "-ar", "48000", "-t", str(seconds), str(path)], check=True)
    return Path(path)


def timeline(cues=None, scenes=1):
    return {"scenes": [{"id": f"scene-{i}"} for i in range(scenes)], "tracks": {"subtitles": cues or []}}


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class QaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def check(self, video, *, subtitles="off", cues=None, expected=None):
        facts = probe(video)
        expected = expected or {"width": W, "height": H, "fps": FPS, "duration": facts["duration"]}
        report = qa.check_video(video, expected=expected, facts=facts, timeline=timeline(cues), subtitles=subtitles)
        return report, {c["key"]: c for c in report["checks"]}

    # ---- moving frames ----

    def test_a_moving_picture_counts_as_moving_and_a_still_one_does_not(self):
        moving = qa.moving_frames(make_video(self.dir / "m.mp4"), fps=FPS)
        still = qa.moving_frames(make_video(self.dir / "s.mp4", picture="still"), fps=FPS)
        self.assertGreater(moving["ratio"], 0.95)
        self.assertLess(still["ratio"], 0.05)
        self.assertGreaterEqual(still["longest_still_seconds"], 3.5)

    def test_half_still_half_moving_is_about_half(self):
        # 3 s still, then 3 s moving, joined without re-encoding
        still = make_video(self.dir / "a.mp4", picture="still", seconds=3)
        moving = make_video(self.dir / "b.mp4", seconds=3)
        (self.dir / "list.txt").write_text(f"file '{still}'\nfile '{moving}'\n")
        joined = self.dir / "j.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(self.dir / "list.txt"),
                        "-c", "copy", str(joined)], check=True)
        ratio = qa.moving_frames(joined, fps=FPS)["ratio"]
        self.assertAlmostEqual(ratio, 0.5, delta=0.1)

    # ---- sample frames ----

    def test_black_white_and_flat_frames_are_not_a_picture_but_a_test_pattern_is(self):
        self.assertTrue(all(f["ok"] for f in qa.sample_frames(make_video(self.dir / "g.mp4"), 4.0)))
        for kind in ("black", "white", "still"):
            frames = qa.sample_frames(make_video(self.dir / f"{kind}.mp4", picture=kind), 4.0)
            self.assertFalse(any(f["ok"] for f in frames), kind)

    # ---- captions ----

    def with_caption_box(self, name, seconds=6, window="between(t,1,3)"):
        """A moving picture with a white strip in the caption band while `window` holds, like a drawn caption."""
        box = f"drawbox=x=60:y={int(H * 0.73)}:w=200:h=30:color=white:t=fill:enable='{window}'"
        return make_video(self.dir / name, seconds=seconds, picture="black", extra_filter=box)

    def test_a_drawn_caption_is_seen_and_a_missing_one_is_not(self):
        cues = [{"start": 1.0, "end": 3.0, "text": "x"}]
        drawn = qa.caption_pixels(self.with_caption_box("drawn.mp4"), cues, W, H, 6.0)
        self.assertEqual(drawn, {"seen": 1, "checked": 1})
        missing = qa.caption_pixels(self.with_caption_box("none.mp4", window="between(t,9,10)"), cues, W, H, 6.0)
        self.assertEqual(missing, {"seen": 0, "checked": 1})

    def test_bright_background_alone_is_not_taken_for_a_caption_when_a_quiet_moment_shows_it(self):
        cues = [{"start": 1.0, "end": 3.0, "text": "x"}]
        bright_everywhere = make_video(self.dir / "w.mp4", picture="white", seconds=6)
        self.assertEqual(qa.caption_pixels(bright_everywhere, cues, W, H, 6.0), {"seen": 0, "checked": 1})

    def test_no_cues_means_nothing_to_look_for(self):
        self.assertIsNone(qa.caption_pixels(make_video(self.dir / "c.mp4"), [], W, H, 4.0))

    # ---- the whole report ----

    def test_a_good_video_passes_every_check_it_can_do(self):
        video = make_video(self.dir / "ok.mp4", sound="sine=f=300")
        # bring the sound to the target the same way the render does, then put it in a video
        wav = self.dir / "a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=4", "-ac", "2", str(wav)],
                       check=True)
        mixed = audio.mix_audio(wav, None, None, 4.0, self.dir / "mix.wav", {"music_volume": .5, "ambience_volume": .5})
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(mixed), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", "4",
                        str(self.dir / "final.mp4")], check=True)
        report, by_key = self.check(self.dir / "final.mp4")
        self.assertEqual([k for k, c in by_key.items() if c["status"] == "fail"], [], report)
        self.assertTrue(report["passed"])
        self.assertEqual(by_key["captions"]["status"], "skipped")  # subtitles are not drawn in, so not a pass either
        self.assertEqual(by_key["format"]["status"], "pass")

    def test_each_kind_of_problem_is_caught_by_its_own_check(self):
        bad = make_video(self.dir / "bad.mp4", picture="still", sound="sine=f=300", volume=1.0)
        _, by_key = self.check(bad, expected={"width": 640, "height": 360, "fps": 30, "duration": 9.0})
        self.assertEqual(by_key["format"]["status"], "fail")
        self.assertIn("expected 640x360", by_key["format"]["message"])
        self.assertEqual(by_key["duration"]["status"], "fail")
        self.assertEqual(by_key["motion"]["status"], "fail")
        self.assertEqual(by_key["frames"]["status"], "fail")
        self.assertEqual(by_key["loudness"]["status"], "fail")  # a full-scale tone is far above -14 LUFS
        report, _ = self.check(bad)
        self.assertFalse(report["passed"])

    def test_captions_that_should_be_drawn_in_but_are_not_fail(self):
        cues = [{"start": 1.0, "end": 3.0, "text": "x"}]
        _, by_key = self.check(make_video(self.dir / "nocap.mp4"), subtitles="burned", cues=cues)
        self.assertEqual(by_key["captions"]["status"], "fail")
        _, by_key = self.check(self.with_caption_box("cap.mp4"), subtitles="burned", cues=cues)
        self.assertEqual(by_key["captions"]["status"], "pass")

    def test_without_ffprobe_the_format_check_says_it_was_skipped(self):
        video = make_video(self.dir / "v.mp4")
        report = qa.check_video(video, expected={"width": W, "height": H, "fps": FPS, "duration": 4.0}, facts=None,
                                timeline=timeline(), subtitles="off")
        self.assertEqual({c["key"]: c["status"] for c in report["checks"]}["format"], "skipped")

    def test_a_file_that_cannot_be_read_is_skipped_not_passed(self):
        junk = self.dir / "junk.mp4"
        junk.write_bytes(b"not a video")
        report = qa.check_video(junk, expected={"width": W, "height": H, "fps": FPS, "duration": 4.0}, facts=None,
                                timeline=timeline(), subtitles="off")
        by_key = {c["key"]: c["status"] for c in report["checks"]}
        self.assertEqual((by_key["loudness"], by_key["motion"]), ("skipped", "skipped"))
        self.assertNotIn("pass", (by_key["loudness"], by_key["motion"]))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class EncodedPeakTests(unittest.TestCase):
    def test_the_mix_leaves_room_so_the_encoded_sound_stays_under_minus_1_dbtp(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "anoisesrc=color=pink:amplitude=1:sample_rate=24000:duration=10", "-af",
                            "volume='if(lt(mod(t,0.7),0.05),1.0,0.12)':eval=frame,lowpass=f=5000", "-ac", "1",
                            str(d / "bursts.wav")], check=True)
            report = {}
            mixed = audio.mix_audio(d / "bursts.wav", None, None, 10.0, d / "mix.wav",
                                    {"music_volume": .5, "ambience_volume": .5}, report=report)
            for bitrate in ("128k", "192k"):  # the preview and the final are both under the limit
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mixed), "-c:a", "aac", "-b:a", bitrate,
                                "-ar", "48000", str(d / f"{bitrate}.m4a")], check=True)
                measured = audio.measure_loudness(d / f"{bitrate}.m4a")
                self.assertLessEqual(float(measured["input_tp"]), audio.TRUE_PEAK_LIMIT_DB, bitrate)
                self.assertLessEqual(abs(float(measured["input_i"]) - audio.TARGET_LUFS), audio.LUFS_TOLERANCE, bitrate)
            self.assertEqual(report["master_peak_limit_dbtp"], audio.TRUE_PEAK_LIMIT_DB - audio.AAC_HEADROOM_DB)


if __name__ == "__main__":
    unittest.main()
