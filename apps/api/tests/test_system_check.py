"""Phase 9.2 and 9.7: the system check, the doctor command, and the model-size hint."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import system_check
from app.config import ROOT_DIR, get_settings
from app.llm.base import LLMHealth
from app.llm.suitability import describe_model, parameter_billions
from app.main import create_app
from app.render_engine.github_api import GitHubConfig
from fakes import FakeLLM
from app.deps import get_llm
from app.config import get_settings as settings_dependency

FAKE_FFMPEG = """#!/bin/sh
case "$*" in
  *-version*) echo "ffmpeg version fake-1.0" ;;
  *-encoders*) printf ' V....D libx264              libx264 H.264\\n' ;;
  *) ;;
esac
"""


def by_id(checks):
    return {c.id: c for c in checks}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.settings = replace(get_settings(), database_path=self.tmp / "db" / "t.sqlite3",
                                voices_config_path=self.tmp / "voices.json")


class FfmpegTests(Base):
    def test_a_missing_ffmpeg_is_a_failure_that_says_what_it_breaks_and_how_to_install_it(self):
        checks = system_check.check_ffmpeg(replace(self.settings, ffmpeg_path="/nonexistent/ffmpeg"))
        self.assertEqual([(c.id, c.status) for c in checks], [("ffmpeg", "fail")])
        self.assertIn("no video can be rendered", checks[0].detail)
        self.assertIn("apt-get install -y ffmpeg", checks[0].fix)
        self.assertIn("scripts/setup.sh", checks[0].fix)

    def test_an_ffmpeg_without_the_needed_encoders_decoders_and_filters_says_which(self):
        fake = self.tmp / "ffmpeg"
        fake.write_text(FAKE_FFMPEG)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        found = by_id(system_check.check_ffmpeg(replace(self.settings, ffmpeg_path=str(fake))))
        self.assertEqual(found["ffmpeg"].status, "ok")
        self.assertEqual(found["ffmpeg_features"].status, "fail")
        detail = found["ffmpeg_features"].detail
        for missing in ("encoder aac", "decoder librsvg", "filter ass", "filter xfade", "filter loudnorm"):
            self.assertIn(missing, detail)
        self.assertNotIn("encoder libx264", detail)  # that one is present

    def test_the_real_ffmpeg_here_has_everything_the_renderer_uses(self):
        import shutil
        if shutil.which("ffmpeg") is None:
            self.skipTest("no ffmpeg on this machine")
        found = by_id(system_check.check_ffmpeg(self.settings))
        self.assertEqual((found["ffmpeg"].status, found["ffmpeg_features"].status), ("ok", "ok"), found["ffmpeg_features"].detail)


class FontAndStorageTests(Base):
    def test_the_bundled_font_passes_and_is_reported_as_bundled(self):
        check = system_check.check_font(self.settings)
        self.assertEqual(check.status, "ok")
        self.assertIn("Hind Siliguri", check.detail)
        self.assertIn("bundled", check.detail)

    def test_no_usable_font_fails_and_points_at_the_fonts_folder(self):
        with mock.patch.object(system_check, "find_font", return_value=None):
            check = system_check.check_font(self.settings)
        self.assertEqual(check.status, "fail")
        self.assertIn("conjuncts", check.detail)
        self.assertIn(str(self.settings.fonts_dir), check.fix)

    def test_a_writable_folder_with_room_is_ok(self):
        found = by_id(system_check.check_storage(self.settings))
        self.assertEqual((found["storage"].status, found["disk"].status), ("ok", "ok"))

    def test_a_folder_that_cannot_be_written_fails(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("a file where a folder should be")
        checks = system_check.check_storage(replace(self.settings, database_path=blocker / "x" / "t.sqlite3"))
        self.assertEqual([(c.id, c.status) for c in checks], [("storage", "fail")])

    def test_little_free_disk_is_a_warning_and_almost_none_is_a_failure(self):
        usage = lambda free_gb: mock.Mock(free=int(free_gb * 1024 ** 3))  # noqa: E731
        with mock.patch.object(system_check.shutil, "disk_usage", return_value=usage(1.2)):
            self.assertEqual(by_id(system_check.check_storage(self.settings))["disk"].status, "warn")
        with mock.patch.object(system_check.shutil, "disk_usage", return_value=usage(0.2)):
            disk = by_id(system_check.check_storage(self.settings))["disk"]
        self.assertEqual(disk.status, "fail")
        self.assertIn("storage/exports", disk.fix)


class LlmTests(Base):
    def health(self, **kw):
        return lambda: LLMHealth(**{"reachable": True, "model": "qwen2.5:7b", "model_available": True, **kw})

    def test_an_unreachable_ollama_fails_with_how_to_start_it(self):
        checks = system_check.check_llm(self.settings, self.health(reachable=False, model_available=False, detail="refused"))
        self.assertEqual([(c.id, c.status) for c in checks], [("llm", "fail")])
        self.assertIn("ollama serve", checks[0].fix)

    def test_a_missing_model_fails_with_the_pull_command(self):
        checks = system_check.check_llm(self.settings, self.health(model_available=False, detail=""))
        self.assertEqual(checks[0].status, "fail")
        self.assertIn("ollama pull qwen2.5:7b", checks[0].fix)

    def test_a_small_model_is_a_warning_about_what_it_can_be_trusted_with(self):
        found = by_id(system_check.check_llm(self.settings, self.health(model="qwen2.5:3b")))
        self.assertEqual((found["llm"].status, found["llm_model"].status), ("ok", "warn"))
        self.assertIn("short English tags", found["llm_model"].detail)
        self.assertIn("OLLAMA_MODEL", found["llm_model"].fix)

    def test_a_7b_model_is_ok_but_not_claimed_to_be_proven(self):
        found = by_id(system_check.check_llm(self.settings, self.health(model="qwen2.5:7b")))
        self.assertEqual(found["llm_model"].status, "ok")
        self.assertIn("not been measured", found["llm_model"].detail)


class VoiceGithubEnvTests(Base):
    def test_only_placeholder_voices_is_a_warning(self):
        self.settings.voices_config_path.write_text(json.dumps({"voices": []}))
        check = system_check.check_voices(self.settings)
        self.assertEqual(check.status, "warn")
        self.assertIn("placeholder", check.detail)

    def test_a_broken_voices_file_fails_and_says_where(self):
        self.settings.voices_config_path.write_text(json.dumps({"voices": [{"id": "x"}]}))
        check = system_check.check_voices(self.settings)
        self.assertEqual(check.status, "fail")
        self.assertIn("voices[0]", check.detail)

    def test_github_is_optional_a_warning_when_missing_and_ok_when_set(self):
        self.assertEqual(system_check.check_github(replace(self.settings, github=GitHubConfig())).status, "warn")
        ok = system_check.check_github(replace(self.settings, github=GitHubConfig(token="t", repo="me/render")))
        self.assertEqual(ok.status, "ok")
        self.assertIn("me/render", ok.detail)
        self.assertNotIn("t,", ok.detail)  # the token is never printed

    def test_a_missing_python_package_is_named(self):
        with mock.patch.object(system_check.importlib.util, "find_spec", side_effect=lambda n: None if n == "uvicorn" else object()):
            check = system_check.check_packages()
        self.assertEqual(check.status, "fail")
        self.assertIn("uvicorn", check.detail)
        self.assertIn("requirements-dev.txt", check.fix)


class RunTests(Base):
    def test_a_check_that_itself_breaks_is_reported_and_the_others_still_run(self):
        with mock.patch.object(system_check, "check_packages", side_effect=RuntimeError("boom")):
            checks = system_check.run_checks(self.settings, llm_health=lambda: LLMHealth(True, "qwen2.5:7b", True))
        found = by_id(checks)
        self.assertEqual(found["python_packages"].status, "fail")
        self.assertIn("boom", found["python_packages"].detail)
        self.assertIn("subtitle_font", found)

    def test_the_summary_is_ok_only_when_nothing_failed_and_counts_warnings(self):
        C = system_check.Check
        ok = system_check.summarize([C("a", "A", "ok", ""), C("b", "B", "warn", "")])
        self.assertEqual((ok["ok"], ok["failed"], ok["warnings"]), (True, 0, 1))
        bad = system_check.summarize([C("a", "A", "fail", ""), C("b", "B", "warn", "")])
        self.assertEqual((bad["ok"], bad["failed"]), (False, 1))


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = replace(get_settings(), database_path=Path(tmp.name) / "t.sqlite3",
                           voices_config_path=Path(tmp.name) / "voices.json")
        app = create_app()
        app.dependency_overrides[settings_dependency] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: FakeLLM([])
        self.client = TestClient(app)

    def test_the_page_gets_every_check_and_whether_anything_must_be_fixed(self):
        body = self.client.get("/api/system-check").json()
        self.assertEqual(set(body), {"ok", "failed", "warnings", "checks"})
        ids = [c["id"] for c in body["checks"]]
        self.assertEqual(ids[:3], ["python_packages", "ffmpeg", "ffmpeg_features"])
        self.assertIn("llm", ids)
        for check in body["checks"]:
            self.assertEqual(set(check), {"id", "label", "status", "detail", "fix"})
            self.assertIn(check["status"], ("ok", "warn", "fail"))

    def test_health_tells_what_size_the_running_model_is_good_for(self):
        body = self.client.get("/api/health").json()
        self.assertEqual(body["model_hint"]["model"], "fake-model")
        self.assertEqual(body["model_hint"]["level"], "unknown")
        self.assertEqual(body["ollama"]["model"], "fake-model")  # what the page already read is unchanged


class ModelHintTests(unittest.TestCase):
    def test_the_size_is_read_from_the_model_name(self):
        for name, size in [("qwen2.5:3b", 3.0), ("qwen2.5:7b-instruct-q4_K_M", 7.0), ("llama3.1:8b", 8.0),
                           ("qwen2.5:0.5b", 0.5), ("gemma2:27b", 27.0), ("qwen2.5-3b", 3.0),
                           ("llama3", None), ("phi3:mini", None), ("mistral:latest", None)]:
            self.assertEqual(parameter_billions(name), size, name)

    def test_models_below_7b_are_for_short_english_tags_only(self):
        hint = describe_model("qwen2.5:3b")
        self.assertEqual((hint["level"], hint["size_billions"]), ("tags_only", 3.0))
        self.assertIn("7B model or larger", hint["summary"])

    def test_7b_and_up_can_be_tried_but_is_not_called_verified(self):
        hint = describe_model("qwen2.5:7b")
        self.assertEqual(hint["level"], "bengali_unverified")
        self.assertIn("not been measured", hint["summary"])

    def test_an_unknown_size_is_not_guessed(self):
        self.assertEqual(describe_model("llama3")["level"], "unknown")


class DoctorCommandTests(unittest.TestCase):
    def run_doctor(self, *args):
        env = {**os.environ, "OLLAMA_BASE_URL": "http://127.0.0.1:1", "DATABASE_PATH": tempfile.mkdtemp() + "/t.sqlite3"}
        return subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "doctor.py"), *args],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_it_prints_json_and_exits_1_when_something_that_must_work_is_broken(self):
        done = self.run_doctor("--json")
        body = json.loads(done.stdout)
        self.assertFalse(body["ok"])  # nothing listens on port 1, so the language model check fails
        self.assertEqual(done.returncode, 1)
        self.assertEqual({c["id"]: c["status"] for c in body["checks"]}["llm"], "fail")

    def test_the_quiet_report_shows_only_what_is_wrong_with_what_to_do(self):
        out = self.run_doctor("--quiet").stdout
        self.assertIn("FAIL  Language model", out)
        self.assertIn("what to do:", out)
        self.assertNotIn("ok    Python packages", out)

    def test_the_full_report_lists_the_passing_checks_too(self):
        out = self.run_doctor().stdout
        self.assertIn("ok    FFmpeg", out)
        self.assertIn("ok    Bengali subtitle font", out)


if __name__ == "__main__":
    unittest.main()
