"""A small imitation of GitHub, served on localhost, for the Phase 6 tests.

It speaks only the calls `app/render_engine/github_api.py` makes: releases and their assets,
workflow dispatch, runs, jobs, artifacts. It is built from GitHub's documentation, not checked
against GitHub itself, so these tests prove this code is consistent with that reading of the API
and no more.

What makes it more than a stub: when the workflow is dispatched it *runs the real runner program*
(`python -m app.render_engine.github_runner`) with the environment taken from the real
`.github/workflows/render-video.yml`, then zips the output folder as the run's artifact. A name
that drifts between the workflow file and the code therefore fails these tests.
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

try:
    import yaml
except ImportError:  # PyYAML is only needed by the tests that read the workflow file
    yaml = None

API_DIR = Path(__file__).resolve().parents[1]
WORKFLOW_FILE = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "render-video.yml"
TOKEN = "backend-token-123"
RUNNER_TOKEN = "runner-token-456"


def load_workflow() -> dict:
    return yaml.safe_load(WORKFLOW_FILE.read_text(encoding="utf-8"))


def workflow_inputs(workflow: dict) -> dict:
    return (workflow.get("on") or workflow.get(True))["workflow_dispatch"]["inputs"]


def evaluate(text: str, context: dict) -> str:
    """Replace ${{ a.b }} with context values; anything this does not know is a test failure."""
    def one(match):
        key = match.group(1).strip()
        if key not in context:
            raise AssertionError(f"the workflow uses ${{{{ {key} }}}}, which the fake does not provide")
        return str(context[key])
    return re.sub(r"\$\{\{\s*(.+?)\s*\}\}", one, str(text))


class Run:
    def __init__(self, run_id: int, inputs: dict, title: str):
        self.id, self.inputs, self.title = run_id, inputs, title
        self.polls = 0
        self.cancelled = False
        self.done = threading.Event()
        self.returncode = None
        self.stdout = ""
        self.artifact_ids = []


class FakeGitHub:
    def __init__(self, test, *, repo="me/story", workflow="render-video.yml", ref="main", callback_secret="",
                 queued_polls=1):
        self.repo, self.workflow, self.ref = repo, workflow, ref
        self.callback_secret = callback_secret  # the repository secret STVAS_CALLBACK_SECRET
        self.queued_polls = queued_polls        # how many checks of a run still say "queued"
        self.dispatch_returns_run_id = True     # False: the older 204 answer
        self.legacy_dispatch = False            # True: refuse return_run_details like an older GitHub Enterprise Server
        self.execute = True                     # False: do not run the runner; use `canned`
        self.canned = None                      # {"returncode", "files": {name: bytes}} when execute is False
        self.hold = threading.Event()           # clear it to keep a run "in progress" until set
        self.hold.set()
        self.run_delay = 0.0
        self.workflow_state = "active"
        self.releases, self.tags, self.assets, self.runs, self.artifacts = {}, set(), {}, {}, {}
        self.requests = []
        self.blob_auth = []
        self.injections = []
        self._ids = {"release": 100, "asset": 500, "run": 9000, "artifact": 7000}
        self._lock = threading.Lock()
        self._tmp = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                fake._handle(self, "GET")

            def do_POST(self):
                fake._handle(self, "POST")

            def do_DELETE(self):
                fake._handle(self, "DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        test.addCleanup(self.close)

    def close(self):
        self.hold.set()
        for run in list(self.runs.values()):
            run.done.wait(timeout=60)
        self.server.shutdown()
        self.server.server_close()
        if self._tmp is not None:
            self._tmp.cleanup()

    # ---- test helpers ------------------------------------------------------------------

    def inject(self, method: str, pattern: str, status: int, times: int = 1, headers=None, body=None):
        """Answer the next `times` matching requests with `status` instead of the normal answer."""
        self.injections.append({"method": method, "pattern": re.compile(pattern), "status": status, "times": times,
                                "headers": headers or {}, "body": body or {"message": "injected"}})

    def count(self, method: str, pattern: str) -> int:
        regex = re.compile(pattern)
        return sum(1 for m, p in self.requests if m == method and regex.search(p))

    # ---- HTTP plumbing -----------------------------------------------------------------

    def _send(self, handler, status, body=None, headers=None, raw=None):
        payload = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else b"")
        handler.send_response(status)
        for key, value in (headers or {}).items():
            handler.send_header(key, value)
        if raw is None and body is not None:
            handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    def _handle(self, handler, method):
        parsed = urlparse(handler.path)
        path = parsed.path
        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        with self._lock:
            self.requests.append((method, path + (("?" + parsed.query) if parsed.query else "")))
        if path.startswith("/blob/"):  # a pre-signed storage URL: it must not receive our token
            self.blob_auth.append(handler.headers.get("Authorization"))
            return self._blob(handler, path)
        if handler.headers.get("Authorization") != f"Bearer {TOKEN}" and handler.headers.get("Authorization") != f"Bearer {RUNNER_TOKEN}":
            return self._send(handler, 401, {"message": "Bad credentials"})
        for item in self.injections:
            if item["times"] > 0 and item["method"] == method and item["pattern"].search(path):
                item["times"] -= 1
                return self._send(handler, item["status"], item["body"], item["headers"])
        try:
            self._route(handler, method, path, parse_qs(parsed.query), body)
        except BrokenPipeError:
            pass

    def _blob(self, handler, path):
        kind, _, ident = path[len("/blob/"):].partition("/")
        data = self.assets.get(int(ident), {}).get("data") if kind == "asset" else self.artifacts.get(int(ident), {}).get("data")
        if data is None:
            return self._send(handler, 404, {"message": "Not Found"})
        self._send(handler, 200, headers={"Content-Type": "application/octet-stream"}, raw=data)

    def _route(self, handler, method, path, query, body):
        repo = re.escape(self.repo)
        wf = re.escape(self.workflow)
        base = f"/repos/{self.repo}"

        def match(verb, pattern):
            return method == verb and re.fullmatch(pattern, path)

        if match("GET", rf"/repos/{repo}"):
            return self._send(handler, 200, {"full_name": self.repo, "default_branch": self.ref})
        if match("GET", rf"/repos/{repo}/branches/.+"):
            if unquote(path.split("/branches/", 1)[1]) != self.ref:
                return self._send(handler, 404, {"message": "Branch not found"})
            return self._send(handler, 200, {"name": self.ref})
        if match("GET", rf"/repos/{repo}/actions/workflows/[^/]+"):
            name = unquote(path.rsplit("/", 1)[1])
            if name != self.workflow:
                return self._send(handler, 404, {"message": "Not Found"})
            return self._send(handler, 200, {"path": f".github/workflows/{self.workflow}", "state": self.workflow_state})

        if match("POST", rf"{base}/releases"):
            data = json.loads(body)
            if data["tag_name"] in self.tags:
                return self._send(handler, 422, {"message": "Validation Failed"})
            self._ids["release"] += 1
            rid = self._ids["release"]
            self.tags.add(data["tag_name"])
            self.releases[rid] = {"id": rid, "tag_name": data["tag_name"], "target_commitish": data.get("target_commitish"),
                                  "prerelease": data.get("prerelease"), "assets": []}
            return self._send(handler, 201, {**self.releases[rid], "html_url": f"https://github.com/{self.repo}/releases/tag/{data['tag_name']}",
                                             "upload_url": f"{self.url}/uploads/repos/{self.repo}/releases/{rid}/assets{{?name,label}}"})
        m = re.fullmatch(rf"/uploads/repos/{repo}/releases/(\d+)/assets", path)
        if method == "POST" and m:
            rid = int(m.group(1))
            if rid not in self.releases:
                return self._send(handler, 404, {"message": "Not Found"})
            self._ids["asset"] += 1
            aid = self._ids["asset"]
            name = query["name"][0]
            self.assets[aid] = {"data": body, "name": name, "content_type": handler.headers.get("Content-Type")}
            asset = {"id": aid, "name": name, "size": len(body)}
            self.releases[rid]["assets"].append(asset)
            return self._send(handler, 201, asset)
        m = re.fullmatch(rf"{base}/releases/tags/(.+)", path)
        if method == "GET" and m:
            tag = unquote(m.group(1))
            for release in self.releases.values():
                if release["tag_name"] == tag:
                    return self._send(handler, 200, release)
            return self._send(handler, 404, {"message": "Not Found"})
        m = re.fullmatch(rf"{base}/releases/assets/(\d+)", path)
        if method == "GET" and m:
            aid = int(m.group(1))
            if aid not in self.assets:
                return self._send(handler, 404, {"message": "Not Found"})
            return self._send(handler, 302, headers={"Location": f"http://localhost:{self.port}/blob/asset/{aid}"})
        m = re.fullmatch(rf"{base}/releases/(\d+)", path)
        if method == "DELETE" and m:
            release = self.releases.pop(int(m.group(1)), None)
            if release is None:
                return self._send(handler, 404, {"message": "Not Found"})
            for asset in release["assets"]:
                self.assets.pop(asset["id"], None)
            return self._send(handler, 204)
        m = re.fullmatch(rf"{base}/git/refs/tags/(.+)", path)
        if method == "DELETE" and m:
            tag = unquote(m.group(1))
            if tag not in self.tags:
                return self._send(handler, 422, {"message": "Reference does not exist"})
            self.tags.discard(tag)
            return self._send(handler, 204)

        if match("POST", rf"{base}/actions/workflows/{wf}/dispatches"):
            return self._dispatch(handler, json.loads(body))
        if match("GET", rf"{base}/actions/workflows/{wf}/runs"):
            wanted = query.get("created", [""])[0]
            runs = [{"id": r.id, "name": "Render video", "display_title": r.title, "event": "workflow_dispatch",
                     "head_branch": self.ref, "html_url": f"https://github.com/{self.repo}/actions/runs/{r.id}"}
                    for r in self.runs.values()]
            return self._send(handler, 200, {"total_count": len(runs), "workflow_runs": runs, "_created_filter": wanted})
        m = re.fullmatch(rf"{base}/actions/runs/(\d+)", path)
        if method == "GET" and m:
            return self._run(handler, int(m.group(1)))
        m = re.fullmatch(rf"{base}/actions/runs/(\d+)/jobs", path)
        if method == "GET" and m:
            return self._jobs(handler, int(m.group(1)))
        m = re.fullmatch(rf"{base}/actions/runs/(\d+)/cancel", path)
        if method == "POST" and m:
            run = self.runs.get(int(m.group(1)))
            if run is None:
                return self._send(handler, 404, {"message": "Not Found"})
            run.cancelled = True
            self.hold.set()
            return self._send(handler, 202, {})
        m = re.fullmatch(rf"{base}/actions/runs/(\d+)/artifacts", path)
        if method == "GET" and m:
            run = self.runs.get(int(m.group(1)))
            items = [{"id": i, "name": self.artifacts[i]["name"], "expired": False, "size_in_bytes": len(self.artifacts[i]["data"])}
                     for i in (run.artifact_ids if run else []) if i in self.artifacts]
            return self._send(handler, 200, {"total_count": len(items), "artifacts": items})
        m = re.fullmatch(rf"{base}/actions/artifacts/(\d+)/zip", path)
        if method == "GET" and m:
            aid = int(m.group(1))
            if aid not in self.artifacts:
                return self._send(handler, 404, {"message": "Not Found"})
            return self._send(handler, 302, headers={"Location": f"http://localhost:{self.port}/blob/artifact/{aid}"})
        m = re.fullmatch(rf"{base}/actions/artifacts/(\d+)", path)
        if method == "DELETE" and m:
            if self.artifacts.pop(int(m.group(1)), None) is None:
                return self._send(handler, 404, {"message": "Not Found"})
            return self._send(handler, 204)
        self._send(handler, 404, {"message": f"fake GitHub has no {method} {path}"})

    # ---- the run -----------------------------------------------------------------------

    def _dispatch(self, handler, data):
        if data.get("ref") != self.ref:
            return self._send(handler, 422, {"message": f"No ref found for: {data.get('ref')}"})
        if self.legacy_dispatch and "return_run_details" in data:
            return self._send(handler, 422, {"message": "Unexpected inputs provided: return_run_details"})
        declared = workflow_inputs(load_workflow())
        given = data.get("inputs", {})
        unknown = sorted(set(given) - set(declared))
        if unknown:
            return self._send(handler, 422, {"message": f"Unexpected inputs provided: {unknown}"})
        for name, spec in declared.items():
            if spec.get("required") and name not in given:
                return self._send(handler, 422, {"message": f"Required input '{name}' not provided"})
        context = {f"inputs.{k}": v for k, v in given.items()}
        title = evaluate(load_workflow()["run-name"], context)
        self._ids["run"] += 1
        run = Run(self._ids["run"], given, title)
        self.runs[run.id] = run
        threading.Thread(target=self._execute, args=(run,), daemon=True).start()
        if data.get("return_run_details") and self.dispatch_returns_run_id:
            return self._send(handler, 200, {"workflow_run_id": run.id,
                                             "run_url": f"{self.url}/repos/{self.repo}/actions/runs/{run.id}",
                                             "html_url": f"https://github.com/{self.repo}/actions/runs/{run.id}"})
        self._send(handler, 204)

    def _execute(self, run: Run):
        """What the runner machine does: set up the environment from the workflow, run the program, upload the folder."""
        try:
            self.hold.wait()
            if run.cancelled:
                return
            time.sleep(self.run_delay)
            workspace = Path(self._workspace(run))
            out = workspace / "render-out"
            if self.execute:
                workflow = load_workflow()
                step = next(s for s in workflow["jobs"]["render"]["steps"] if s["name"] == "Render the video")
                context = {**{f"inputs.{k}": v for k, v in run.inputs.items()}, "github.token": RUNNER_TOKEN,
                           "secrets.STVAS_CALLBACK_SECRET": self.callback_secret, "github.workspace": str(workspace)}
                env = {k: evaluate(v, context) for k, v in step["env"].items()}
                env.update({k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT")})
                env.update({"GITHUB_API_URL": self.url, "GITHUB_REPOSITORY": self.repo, "RUNNER_TEMP": str(workspace / "tmp")})
                (workspace / "tmp").mkdir(parents=True, exist_ok=True)
                done = subprocess.run([sys.executable, "-m"] + step["run"].split()[2:], cwd=API_DIR, env=env,
                                      capture_output=True, text=True, timeout=600)
                run.returncode, run.stdout = done.returncode, done.stdout + done.stderr
            else:
                out.mkdir(parents=True, exist_ok=True)
                run.returncode = (self.canned or {}).get("returncode", 0)
                for name, data in ((self.canned or {}).get("files") or {}).items():
                    (out / name).write_bytes(data)
            artifact = self._artifact(workflow_name=f"render-{run.inputs['job_id']}", folder=out)
            if artifact is not None:
                run.artifact_ids.append(artifact)
        finally:
            run.done.set()

    def _workspace(self, run: Run) -> str:
        if self._tmp is None:
            self._tmp = tempfile.TemporaryDirectory()
        path = Path(self._tmp.name) / f"run-{run.id}"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def _artifact(self, workflow_name: str, folder: Path):
        files = sorted(p for p in folder.rglob("*") if p.is_file()) if folder.exists() else []
        if not files:
            return None
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(folder).as_posix())
        self._ids["artifact"] += 1
        aid = self._ids["artifact"]
        self.artifacts[aid] = {"name": workflow_name, "data": buffer.getvalue()}
        return aid

    def _status(self, run: Run):
        run.polls += 1
        if run.cancelled:
            return "completed", "cancelled"
        if run.polls <= self.queued_polls:
            return "queued", None
        if not run.done.is_set():
            return "in_progress", None
        return "completed", ("success" if run.returncode == 0 else "failure")

    def _run(self, handler, run_id):
        run = self.runs.get(run_id)
        if run is None:
            return self._send(handler, 404, {"message": "Not Found"})
        status, conclusion = self._status(run)
        self._send(handler, 200, {"id": run.id, "status": status, "conclusion": conclusion, "display_title": run.title,
                                  "html_url": f"https://github.com/{self.repo}/actions/runs/{run.id}"})

    def _jobs(self, handler, run_id):
        run = self.runs.get(run_id)
        if run is None:
            return self._send(handler, 404, {"message": "Not Found"})
        names = [s["name"] for s in load_workflow()["jobs"]["render"]["steps"]]
        finished = run.done.is_set()
        steps = [{"name": "Set up job", "status": "completed", "conclusion": "success"}]
        for name in names:
            if finished:
                steps.append({"name": name, "status": "completed", "conclusion": "success"})
            elif name == "Render the video":
                steps.append({"name": name, "status": "in_progress", "conclusion": None})
                break
            else:
                steps.append({"name": name, "status": "completed", "conclusion": "success"})
        self._send(handler, 200, {"total_count": 1, "jobs": [{"id": 1, "steps": steps}]})
