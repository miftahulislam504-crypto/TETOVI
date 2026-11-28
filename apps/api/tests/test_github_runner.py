import ast
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

from fake_github import RUNNER_TOKEN, TOKEN, FakeGitHub, load_workflow, yaml
from render_fixtures import Env
from app.render_engine import github_runner
from app.render_engine.archive import sha256_file, zip_folder
from app.render_engine.github_api import GitHubClient, GitHubConfig
from app.render_engine.github_callback import SIGNATURE_HEADER, TIMESTAMP_HEADER, CallbackError, verify
from app.render_engine.github_runner import REQUIRED_ENV, Notifier, _annotation, run
from app.render_engine.video import probe
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

READY = AudioProcessor().available() and FrameRasterizer().available()
API_DIR = Path(__file__).resolve().parents[1]


class NotifierTests(unittest.TestCase):
    def make(self, **over):
        self.sent, self.said, self.now = [], [], [100.0]
        post = over.pop("post", lambda url, body, headers: self.sent.append((url, body, headers)))
        return Notifier("https://api.example/", "s3cret", "job1", post=post, clock=lambda: self.now[0],
                        wall=lambda: 1_800_000_000, interval=2.0, say=self.said.append, **over)

    def test_what_is_sent_is_signed_and_the_api_can_verify_it(self):
        notifier = self.make()
        notifier.progress("frames", 0.25)
        url, body, headers = self.sent[0]
        self.assertEqual(url, "https://api.example/api/render-callbacks/github")
        self.assertEqual(json.loads(body), {"job_id": "job1", "stage": "frames", "progress": 0.25})
        verify("s3cret", headers[TIMESTAMP_HEADER], headers[SIGNATURE_HEADER], body, now=1_800_000_000)
        with self.assertRaises(CallbackError):
            verify("other", headers[TIMESTAMP_HEADER], headers[SIGNATURE_HEADER], body, now=1_800_000_000)
        self.assertNotIn("s3cret", json.dumps(headers))

    def test_progress_within_the_same_stage_is_throttled_but_a_new_stage_and_the_end_always_go(self):
        notifier = self.make()
        notifier.progress("frames", 0.1)
        self.now[0] += 0.5
        notifier.progress("frames", 0.2)       # too soon, same stage: skipped
        notifier.progress("audio", 0.3)        # new stage: sent
        self.now[0] += 0.5
        notifier.progress("audio", 1.0)        # stage complete: sent
        self.now[0] += 3
        notifier.progress("audio", 0.9)        # enough time has passed: sent
        self.assertEqual([json.loads(b)["progress"] for _, b, _ in self.sent], [0.1, 0.3, 1.0, 0.9])

    def test_a_dead_callback_is_given_up_on_after_three_failures_and_never_raises(self):
        def broken(url, body, headers):
            raise urllib.error.URLError("connection refused")
        notifier = self.make(post=broken)
        for i in range(6):
            self.now[0] += 5
            notifier.progress(f"stage{i}", 0.5)
            notifier.message("hello")
        self.assertFalse(notifier.enabled)
        self.assertEqual(len(self.said), 1)
        self.assertIn("switched off", self.said[0])

    def test_without_an_address_or_a_secret_nothing_is_sent(self):
        for url, secret in (("", "s"), ("https://x", "")):
            sent = []
            notifier = Notifier(url, secret, "job1", post=lambda *a: sent.append(a))
            notifier.progress("frames", 0.5)
            notifier.message("hi")
            self.assertEqual(sent, [])


class AnnotationTests(unittest.TestCase):
    def test_newlines_and_percent_signs_cannot_break_the_workflow_command(self):
        text = _annotation("50% done\nsecond line")
        self.assertNotIn("\n", text)
        self.assertEqual(text, "::error title=Render failed::50%25 done%0Asecond line")


@unittest.skipUnless(READY, "ffmpeg with SVG support is required")
class RunTests(unittest.TestCase):
    """The runner program in this process, talking to the fake GitHub, on a real render package."""

    def setUp(self):
        self.env = Env(self)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.gh = FakeGitHub(self)
        self.gh.execute = False
        self.client = GitHubClient(GitHubConfig(token=TOKEN, repo="me/story", api_url=self.gh.url))

    def upload(self, mutate=None):
        project = self.env.project
        prepared = self.env.service.prepare(project)
        package = self.env.service.build_package(project, prepared, self.tmp / "pkg")
        if mutate:
            mutate(package)
        digest = zip_folder(package, self.tmp / "package-job1.zip")
        release = self.client.create_release("stvas-render-job1", "n", "b")
        self.client.upload_asset(release, self.tmp / "package-job1.zip", "package-job1.zip")
        return digest

    def runner_env(self, digest, **over):
        env = {"STVAS_JOB_ID": "job1", "STVAS_QUALITY": "preview", "STVAS_RELEASE_TAG": "stvas-render-job1",
               "STVAS_ASSET": "package-job1.zip", "STVAS_PACKAGE_SHA256": digest, "GITHUB_TOKEN": RUNNER_TOKEN,
               "GITHUB_REPOSITORY": "me/story", "GITHUB_API_URL": self.gh.url, "STVAS_OUT_DIR": str(self.tmp / "out"),
               "RUNNER_TEMP": str(self.tmp / "runner-temp")}
        env.update(over)
        return env

    def result(self):
        return json.loads((self.tmp / "out" / "result.json").read_text(encoding="utf-8"))

    def test_a_good_package_becomes_a_video_a_result_file_and_signed_progress(self):
        digest = self.upload()
        sent = []

        def post(url, body, headers):
            verify("s3cret", headers[TIMESTAMP_HEADER], headers[SIGNATURE_HEADER], body)  # raises if not authentic
            sent.append(json.loads(body))
        env = self.runner_env(digest, STVAS_CALLBACK_URL="https://api.example", STVAS_CALLBACK_SECRET="s3cret")
        self.assertEqual(run(env, post=post), 0)

        out = self.tmp / "out"
        result = self.result()
        self.assertTrue(result["ok"])
        self.assertEqual(result["job_id"], "job1")
        self.assertEqual((result["video"]["width"], result["video"]["height"], result["video"]["fps"]), (640, 360, 12))
        for name in ("video.mp4", "narration.wav", "captions.srt", "storyboard.jpg", "render.log", "result.json"):
            self.assertTrue((out / name).is_file(), name)
        self.assertEqual(result["video"]["bytes"], (out / "video.mp4").stat().st_size)
        info = probe(out / "video.mp4")
        if info is not None:  # ffprobe is installed wherever ffmpeg is, but do not fail the test if it is not
            self.assertEqual((info["video_codec"], info["audio_codec"]), ("h264", "aac"))
            self.assertAlmostEqual(info["duration"], result["video"]["duration_seconds"], delta=0.3)
        self.assertIn("checksum matches", (out / "render.log").read_text())
        self.assertFalse((out / "work").exists(), "the scratch folder must not be uploaded")
        self.assertFalse((self.tmp / "runner-temp" / "stvas-job1").exists(), "the package must be removed from the runner")
        stages = {item.get("stage") for item in sent}
        self.assertTrue({"download", "frames", "encode"} <= stages, stages)
        self.assertTrue(any("Package received" in (item.get("message") or "") for item in sent))
        self.assertNotIn("s3cret", json.dumps(sent))

    def test_a_package_that_is_not_the_one_that_was_sent_is_refused_before_anything_is_unpacked(self):
        digest = self.upload()
        self.assertEqual(run(self.runner_env("0" * 64)), 1)
        result = self.result()
        self.assertFalse(result["ok"])
        self.assertIn("checksum", result["error"])
        self.assertFalse((self.tmp / "out" / "video.mp4").exists())
        self.assertNotEqual(digest, "0" * 64)

    def test_a_package_that_fails_validation_says_why(self):
        digest = self.upload(mutate=lambda pkg: next((pkg / "audio" / "narration").glob("*.wav")).unlink())
        self.assertEqual(run(self.runner_env(digest)), 1)
        self.assertIn("not valid", self.result()["error"])

    def test_a_release_without_the_package_says_so(self):
        self.client.create_release("stvas-render-job1", "n", "b")
        self.assertEqual(run(self.runner_env("0" * 64)), 1)
        self.assertIn("no file named", self.result()["error"])

    def test_missing_settings_and_an_unknown_quality_are_named(self):
        self.assertEqual(run({"STVAS_OUT_DIR": str(self.tmp / "o1")}), 1)
        result = json.loads((self.tmp / "o1" / "result.json").read_text())
        self.assertIn("STVAS_JOB_ID", result["error"])
        self.assertIn("GITHUB_REPOSITORY", result["error"])
        self.assertEqual(run(self.runner_env("0" * 64, STVAS_QUALITY="ultra")), 1)
        self.assertIn("Unknown quality", self.result()["error"])

    def test_a_callback_that_never_answers_does_not_change_the_outcome(self):
        digest = self.upload()
        calls = []

        def post(url, body, headers):
            calls.append(1)
            raise urllib.error.URLError("gone")
        env = self.runner_env("0" * 64, STVAS_CALLBACK_URL="https://api.example", STVAS_CALLBACK_SECRET="s3cret")
        self.assertEqual(run(env, post=post), 1)
        self.assertEqual(self.result()["error"][:20], "The downloaded packa")  # the real reason, not the callback
        self.assertEqual(len(calls), 3)  # it gave up after three tries
        self.assertNotEqual(digest, "0" * 64)


class RunnerContractTests(unittest.TestCase):
    @unittest.skipIf(yaml is None, "PyYAML is required to read the workflow file")
    def test_the_workflow_sets_every_variable_the_runner_needs(self):
        step = next(s for s in load_workflow()["jobs"]["render"]["steps"] if s["name"] == "Render the video")
        self.assertEqual(step["run"], "python -m app.render_engine.github_runner")
        self.assertEqual(step["working-directory"], "apps/api")
        for name in REQUIRED_ENV + github_runner.OPTIONAL_ENV:
            self.assertIn(name, step["env"], name)

    def test_the_runner_needs_nothing_to_be_installed_with_pip(self):
        """Everything the runner imports, followed through this project, is the standard library."""
        seen, queue, outside = set(), ["app.render_engine.github_runner"], set()
        while queue:
            module = queue.pop()
            if module in seen:
                continue
            seen.add(module)
            path = API_DIR / (module.replace(".", "/") + ".py")
            if not path.exists():
                path = API_DIR / module.replace(".", "/") / "__init__.py"
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
                for name in names:
                    top = name.split(".")[0]
                    if top == "app":
                        if (API_DIR / (name.replace(".", "/") + ".py")).exists() or (API_DIR / name.replace(".", "/")).is_dir():
                            queue.append(name)
                    elif top not in sys.stdlib_module_names:
                        outside.add((module, top))
        self.assertIn("app.render_engine.pipeline", seen)  # the walk really went through the renderer
        self.assertEqual(outside, set())
        self.assertFalse({m for m in seen if m.startswith(("app.routers", "app.schemas", "app.repositories", "app.database", "app.config"))})


if __name__ == "__main__":
    unittest.main()
