"""What runs on the GitHub Actions runner. Standard library plus this package: nothing to pip install.

    python -m app.render_engine.github_runner

Everything comes from environment variables that .github/workflows/render-video.yml sets:

    STVAS_JOB_ID, STVAS_QUALITY       which render, and how big
    STVAS_RELEASE_TAG, STVAS_ASSET    where the render package was uploaded
    STVAS_PACKAGE_SHA256              what that file must hash to
    STVAS_OUT_DIR                     where the result goes (default render-out)
    STVAS_CALLBACK_URL / _SECRET      optional: report progress to the API
    GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL    the workflow's own

It writes video.mp4, narration.wav, captions.srt, storyboard.jpg and render.log to the out
folder, plus result.json saying whether it worked. The workflow uploads that folder as the
run's artifact whatever happened, so the API can read why a render failed.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from app.render_engine.archive import MAX_BYTES, safe_extract, sha256_file
from app.render_engine.errors import PackageError, RenderError
from app.render_engine.github_api import DEFAULT_API_URL, GitHubClient, GitHubConfig
from app.render_engine.github_callback import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from app.render_engine.package import validate_package
from app.render_engine.pipeline import render_package
from app.render_engine.quality import QUALITIES

CALLBACK_PATH = "/api/render-callbacks/github"
CALLBACK_TIMEOUT = 3.0
CALLBACK_GIVE_UP_AFTER = 3  # consecutive failures; a dead callback must not slow the render
CALLBACK_INTERVAL = 2.0

# What the workflow must set; a test compares this with the step's env in render-video.yml.
REQUIRED_ENV = ("STVAS_JOB_ID", "STVAS_QUALITY", "STVAS_RELEASE_TAG", "STVAS_ASSET", "STVAS_PACKAGE_SHA256",
                "GITHUB_TOKEN")
OPTIONAL_ENV = ("STVAS_OUT_DIR", "STVAS_CALLBACK_URL", "STVAS_CALLBACK_SECRET")

Post = Callable[[str, bytes, dict], None]


def _post(url: str, body: bytes, headers: dict) -> None:
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=CALLBACK_TIMEOUT):
        pass


class Notifier:
    """Tells the API how far the render is. Optional, throttled, and never allowed to fail the render."""

    def __init__(self, base_url: str, secret: str, job_id: str, *, post: Post = _post,
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time,
                 interval: float = CALLBACK_INTERVAL, say: Callable[[str], None] = print):
        self.enabled = bool(base_url and secret)
        self.url = base_url.rstrip("/") + CALLBACK_PATH
        self.secret, self.job_id = secret, job_id
        self._post, self._clock, self._wall, self._say = post, clock, wall, say
        self.interval = interval
        self._last = float("-inf")
        self._last_stage = ""
        self._failures = 0
        self._lock = threading.Lock()

    def _send(self, payload: dict) -> None:
        body = json.dumps({"job_id": self.job_id, **payload}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        stamp = str(int(self._wall()))
        headers = {"Content-Type": "application/json", TIMESTAMP_HEADER: stamp,
                   SIGNATURE_HEADER: sign(self.secret, stamp, body), "User-Agent": "story-to-video-runner"}
        try:
            self._post(self.url, body, headers)
            self._failures = 0
        except (urllib.error.URLError, OSError, ValueError) as exc:
            self._failures += 1
            if self._failures >= CALLBACK_GIVE_UP_AFTER:
                self.enabled = False
                self._say(f"The progress callback is not answering ({exc}); it is switched off for this run. "
                          "The render goes on and the API will still see the result.")

    def progress(self, stage: str, fraction: float) -> None:
        if not self.enabled:
            return
        with self._lock:
            now = self._clock()
            if stage == self._last_stage and fraction < 1.0 and now - self._last < self.interval:
                return
            self._last, self._last_stage = now, stage
            self._send({"stage": stage, "progress": round(min(max(fraction, 0.0), 1.0), 4)})

    def message(self, text: str) -> None:
        if self.enabled:
            with self._lock:
                self._send({"message": text[:500]})


def _annotation(text: str) -> str:
    """A GitHub workflow command; the run page shows it as an error."""
    escaped = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::error title=Render failed::{escaped}"


def run(env=None, *, post: Post = _post) -> int:
    env = os.environ if env is None else env
    out = Path(env.get("STVAS_OUT_DIR", "render-out"))
    out.mkdir(parents=True, exist_ok=True)
    log_file = out / "render.log"
    job_id = env.get("STVAS_JOB_ID", "")
    notifier = Notifier(env.get("STVAS_CALLBACK_URL", ""), env.get("STVAS_CALLBACK_SECRET", ""), job_id, post=post)
    lock = threading.Lock()

    def log(message: str) -> None:
        with lock:
            print(message, flush=True)
            with log_file.open("a", encoding="utf-8") as handle:
                handle.write(message + "\n")
        notifier.message(message)

    def finish(result: dict) -> int:
        (out / "result.json").write_text(json.dumps({"job_id": job_id, **result}, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        return 0 if result["ok"] else 1

    work = Path(env.get("RUNNER_TEMP") or tempfile.gettempdir()) / f"stvas-{job_id or 'job'}"
    started = time.monotonic()
    try:
        missing = [n for n in REQUIRED_ENV + ("GITHUB_REPOSITORY",) if not env.get(n)]
        if missing:
            raise RenderError("The workflow did not set: " + ", ".join(missing) + ".")
        quality = env["STVAS_QUALITY"]
        if quality not in QUALITIES:
            raise RenderError(f"Unknown quality '{quality}'.")

        client = GitHubClient(GitHubConfig(token=env["GITHUB_TOKEN"], repo=env["GITHUB_REPOSITORY"],
                                           api_url=env.get("GITHUB_API_URL", DEFAULT_API_URL)))
        notifier.progress("download", 0.0)
        log(f"Downloading the package {env['STVAS_ASSET']}")
        asset = client.find_release_asset(env["STVAS_RELEASE_TAG"], env["STVAS_ASSET"])
        if work.exists():
            shutil.rmtree(work)
        zip_path = work / "package.zip"
        size = client.download_asset(asset["id"], zip_path, limit=MAX_BYTES)
        digest = sha256_file(zip_path)
        if digest != env["STVAS_PACKAGE_SHA256"].lower():
            raise PackageError("The downloaded package is not the one that was sent (its checksum differs).")
        log(f"Package received: {size / 1e6:.1f} MB, checksum matches")

        package = work / "package"
        safe_extract(zip_path, package)
        zip_path.unlink()
        problems = validate_package(package)
        if problems:
            raise PackageError("The package is not valid: " + "; ".join(problems))

        result = render_package(package, out, quality_id=quality, progress=notifier.progress, log=log)
        facts = {"width": result.width, "height": result.height, "fps": result.fps,
                 "duration_seconds": result.duration_seconds, "subtitles": result.subtitles,
                 "bytes": result.video.stat().st_size}
        seconds = round(time.monotonic() - started, 1)
        log(f"Done in {seconds} s.")
        return finish({"ok": True, "video": facts, "warnings": list(result.warnings), "render_seconds": seconds,
                       "loudness": result.loudness, "qa": result.qa})
    except RenderError as exc:
        log(f"Failed: {exc}")
        print(_annotation(str(exc)), flush=True)
        return finish({"ok": False, "error": str(exc)})
    except Exception as exc:  # a bug: keep the traceback in the log, say plainly what happened
        log("Unexpected error:\n" + traceback.format_exc(limit=8))
        print(_annotation(f"Unexpected error: {exc}"), flush=True)
        return finish({"ok": False, "error": f"Unexpected error: {exc}"})
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    return run()


if __name__ == "__main__":
    sys.exit(main())
