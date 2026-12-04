"""A small GitHub REST client: just the calls Phase 6 needs. Standard library only.

The backend uses it to send a render package to GitHub, start the workflow, watch the run and
fetch the result. The runner uses it to download the package. Nothing here logs or returns the
token: error messages carry GitHub's own text and the status code, never a request header.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.render_engine.errors import RenderError

API_VERSION = "2022-11-28"
DEFAULT_API_URL = "https://api.github.com"
RETRY_STATUSES = (500, 502, 503, 504)
MAX_RATE_WAIT_SECONDS = 60.0


class GitHubError(RenderError):
    """A GitHub call failed. `retryable` says whether trying again later could help."""

    def __init__(self, message: str, status: Optional[int] = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True)
class GitHubConfig:
    token: str = field(default="", repr=False)
    repo: str = ""  # owner/name
    workflow: str = "render-video.yml"
    ref: str = "main"
    api_url: str = DEFAULT_API_URL
    poll_seconds: float = 10.0
    timeout_minutes: int = 120
    callback_url: str = ""
    callback_secret: str = field(default="", repr=False)

    def missing(self) -> List[str]:
        """The settings still to be filled in, by environment variable name."""
        out = []
        if not self.token:
            out.append("GITHUB_RENDER_TOKEN")
        if not self.repo or self.repo.count("/") != 1 or not all(self.repo.split("/")):
            out.append("GITHUB_RENDER_REPO")
        return out

    @property
    def configured(self) -> bool:
        return not self.missing()

    @property
    def callbacks_enabled(self) -> bool:
        return bool(self.callback_url and self.callback_secret)


class _Redirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never send the token to another host.

    GitHub answers an artifact or asset download with a redirect to a pre-signed storage URL.
    That URL carries its own authorisation; adding ours makes the storage service refuse it.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlparse(newurl).netloc != urllib.parse.urlparse(req.full_url).netloc:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


def _message(body: bytes) -> str:
    try:
        data = json.loads(body.decode("utf-8", "replace"))
        if isinstance(data, dict) and data.get("message"):
            return str(data["message"])[:300]
    except ValueError:
        pass
    return ""


RENDER_HINTS = {
    401: "GitHub did not accept the token. Check GITHUB_RENDER_TOKEN and that it has not expired.",
    403: "GitHub refused this. The token may lack a permission (Contents and Actions, read and write), or a rate limit applies.",
    404: "GitHub could not find it. Check GITHUB_RENDER_REPO, the workflow file name and the branch, and that the token can see the repository.",
    422: "GitHub did not accept the request.",
}

# Stopping a Codespace is not a repository call, so the render hints above would send the reader to the wrong setting.
CODESPACE_HINTS = {
    401: "GitHub did not accept the token. Check CODESPACE_STOP_TOKEN and that it has not expired.",
    403: "GitHub refused this. The token needs the permission \"Codespaces lifecycle admin\" (read and write) on the "
         "repository this Codespace belongs to, or the \"codespace\" scope if it is a classic token. Add it, then try again.",
    404: "GitHub could not find this Codespace. It may already be stopped or deleted, or CODESPACE_STOP_TOKEN belongs to "
         "another account than the one that owns the Codespace.",
    422: "GitHub did not accept the request.",
}


def _explain(status: int, text: str, doing: str, hints: Optional[Dict[int, str]] = None) -> str:
    hint = (hints or RENDER_HINTS).get(status, f"GitHub answered with status {status}.")
    return f"{doing}: {hint}" + (f" GitHub says: {text}" if text else "")


class GitHubClient:
    def __init__(self, config: GitHubConfig, *, timeout: float = 60.0, attempts: int = 3, backoff: float = 2.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.config = config
        self.timeout = timeout
        self.attempts = max(1, attempts)
        self.backoff = backoff
        self._sleep = sleep
        self._opener = urllib.request.build_opener(_Redirect)

    # ---- plumbing ----------------------------------------------------------------------

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.config.api_url.rstrip('/')}/repos/{self.config.repo}{path}"

    def _request(self, method: str, url: str, *, body=None, headers: Optional[Dict[str, str]] = None,
                 doing: str = "GitHub request", open_body: Optional[Callable[[], object]] = None,
                 length: Optional[int] = None, timeout: Optional[float] = None,
                 hints: Optional[Dict[int, str]] = None):
        """Send one request with retries; returns an open response. The caller closes it."""
        last: Optional[GitHubError] = None
        for attempt in range(1, self.attempts + 1):
            data = open_body() if open_body else body
            request = urllib.request.Request(url, data=data, method=method)
            request.add_header("Authorization", f"Bearer {self.config.token}")
            request.add_header("Accept", "application/vnd.github+json")
            request.add_header("X-GitHub-Api-Version", API_VERSION)
            request.add_header("User-Agent", "story-to-video")
            for key, value in (headers or {}).items():
                request.add_header(key, value)
            if length is not None:
                request.add_header("Content-Length", str(length))
            try:
                return self._opener.open(request, timeout=timeout or self.timeout)
            except urllib.error.HTTPError as exc:
                text = _message(exc.read() if exc.fp else b"")
                exc.close()
                wait = self._rate_limit_wait(exc)
                retryable = exc.code in RETRY_STATUSES or wait is not None
                last = GitHubError(_explain(exc.code, text, doing, hints), exc.code, retryable)
                if not retryable:
                    raise last from None
                delay = wait if wait is not None else self.backoff ** attempt
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                reason = getattr(exc, "reason", exc)
                last = GitHubError(f"{doing}: GitHub could not be reached ({reason}).", None, True)
                delay = self.backoff ** attempt
            finally:
                if open_body and hasattr(data, "close"):
                    data.close()
            if attempt < self.attempts:
                self._sleep(min(delay, MAX_RATE_WAIT_SECONDS))
        assert last is not None
        raise last

    @staticmethod
    def _rate_limit_wait(exc: urllib.error.HTTPError) -> Optional[float]:
        """Seconds to wait when GitHub says slow down (429, or 403 with a rate-limit header); else None."""
        if exc.code not in (403, 429):
            return None
        retry_after = exc.headers.get("Retry-After")
        if retry_after and retry_after.isdigit():
            return float(retry_after)
        if exc.headers.get("X-RateLimit-Remaining") == "0":
            reset = exc.headers.get("X-RateLimit-Reset")
            if reset and reset.isdigit():
                return max(1.0, float(reset) - time.time())
            return 30.0
        return 30.0 if exc.code == 429 else None

    def _json(self, method: str, path: str, payload: Optional[dict] = None, *, doing: str,
              hints: Optional[Dict[int, str]] = None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else None
        with self._request(method, self._url(path), body=body, headers=headers, doing=doing, hints=hints) as response:
            raw = response.read()
            status = response.status
        if status == 204 or not raw:
            return {"_status": status}
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise GitHubError(f"{doing}: GitHub sent something that is not JSON.", status, True) from exc
        if isinstance(data, dict):
            data["_status"] = status
        return data

    def _download(self, path: str, dest: Path, *, accept: str, doing: str, limit: Optional[int] = None) -> int:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        total = 0
        with self._request("GET", self._url(path), headers={"Accept": accept}, doing=doing, timeout=120) as response:
            try:
                with dest.open("wb") as out:
                    for block in iter(lambda: response.read(1 << 20), b""):
                        total += len(block)
                        if limit is not None and total > limit:
                            raise GitHubError(f"{doing}: the file is larger than the allowed {limit} bytes.")
                        out.write(block)
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise GitHubError(f"{doing}: the download was interrupted ({exc}).", None, True) from exc
        return total

    # ---- checking the setup ------------------------------------------------------------

    def get_repo(self) -> dict:
        return self._json("GET", "", doing="Looking up the repository")

    def get_branch(self, branch: str) -> dict:
        return self._json("GET", f"/branches/{urllib.parse.quote(branch, safe='')}", doing=f"Looking up the branch '{branch}'")

    def get_workflow(self, workflow: str) -> dict:
        return self._json("GET", f"/actions/workflows/{urllib.parse.quote(workflow, safe='')}",
                          doing=f"Looking up the workflow '{workflow}'")

    def check_setup(self) -> List[dict]:
        """Can this token see the repository, the branch and an active workflow? Stops at the first problem.

        Creating a release or starting a run cannot be tried without doing it, so a missing write
        permission only shows up on the first render.
        """
        checks: List[dict] = []
        steps = (("repository", f"Repository {self.config.repo} found.", self.get_repo),
                 ("branch", f"Branch {self.config.ref} found.", lambda: self.get_branch(self.config.ref)),
                 ("workflow", None, lambda: self.get_workflow(self.config.workflow)))
        for key, ok_message, call in steps:
            try:
                data = call()
            except GitHubError as exc:
                checks.append({"key": key, "ok": False, "message": str(exc)})
                break
            if key == "workflow" and data.get("state") not in (None, "active"):
                checks.append({"key": key, "ok": False,
                               "message": f"The workflow {self.config.workflow} is {data.get('state')}. Enable it on the Actions tab."})
                break
            checks.append({"key": key, "ok": True, "message": ok_message or f"Workflow {self.config.workflow} found and active."})
        return checks

    # ---- the package -------------------------------------------------------------------

    def create_release(self, tag: str, name: str, body: str) -> dict:
        return self._json("POST", "/releases", {"tag_name": tag, "target_commitish": self.config.ref, "name": name,
                                                "body": body, "draft": False, "prerelease": True},
                          doing="Creating the release that carries the package")

    def upload_asset(self, release: dict, file: Path, name: str, content_type: str = "application/zip") -> dict:
        template = release.get("upload_url") or ""
        base = template.split("{", 1)[0]
        if not base:
            raise GitHubError("Uploading the package: GitHub gave no upload address.")
        file = Path(file)
        size = file.stat().st_size
        url = f"{base}?{urllib.parse.urlencode({'name': name})}"
        with self._request("POST", url, open_body=lambda: file.open("rb"), length=size,
                           headers={"Content-Type": content_type}, doing="Uploading the package", timeout=300) as response:
            return json.loads(response.read().decode("utf-8"))

    def find_release_asset(self, tag: str, name: str) -> dict:
        release = self._json("GET", f"/releases/tags/{urllib.parse.quote(tag, safe='')}", doing="Finding the package")
        for asset in release.get("assets", []):
            if asset.get("name") == name:
                return asset
        raise GitHubError(f"Finding the package: the release '{tag}' has no file named '{name}'.")

    def download_asset(self, asset_id: int, dest: Path, *, limit: Optional[int] = None) -> int:
        return self._download(f"/releases/assets/{int(asset_id)}", dest, accept="application/octet-stream",
                              doing="Downloading the package", limit=limit)

    def delete_release(self, release_id: int) -> None:
        self._json("DELETE", f"/releases/{int(release_id)}", doing="Deleting the release")

    def delete_tag(self, tag: str) -> None:
        self._json("DELETE", f"/git/refs/tags/{urllib.parse.quote(tag, safe='')}", doing="Deleting the tag")

    # ---- the run -----------------------------------------------------------------------

    def dispatch(self, inputs: Dict[str, str]) -> Optional[dict]:
        """Start the workflow. Returns {"id", "html_url"} when GitHub names the run, else None (use `find_run`)."""
        path = f"/actions/workflows/{urllib.parse.quote(self.config.workflow, safe='')}/dispatches"
        payload = {"ref": self.config.ref, "inputs": inputs, "return_run_details": True}
        try:
            data = self._json("POST", path, payload, doing="Starting the workflow")
        except GitHubError as exc:
            # An older GitHub Enterprise Server does not know return_run_details and says so with 400 or 422.
            if exc.status in (400, 422) and "return_run_details" in str(exc):
                payload.pop("return_run_details")
                data = self._json("POST", path, payload, doing="Starting the workflow")
            else:
                raise
        run_id = data.get("workflow_run_id")
        return {"id": int(run_id), "html_url": data.get("html_url") or ""} if run_id else None

    def find_run(self, marker: str, since_iso: str) -> Optional[dict]:
        """The workflow_dispatch run whose title contains `marker`, created at or after `since_iso`."""
        query = urllib.parse.urlencode({"event": "workflow_dispatch", "branch": self.config.ref, "per_page": 30,
                                        "created": f">={since_iso}"})
        path = f"/actions/workflows/{urllib.parse.quote(self.config.workflow, safe='')}/runs?{query}"
        data = self._json("GET", path, doing="Looking for the workflow run")
        for run in data.get("workflow_runs", []):
            if marker in (run.get("display_title") or "") or marker in (run.get("name") or ""):
                return run
        return None

    def get_run(self, run_id: int) -> dict:
        return self._json("GET", f"/actions/runs/{int(run_id)}", doing="Checking the workflow run")

    def list_steps(self, run_id: int) -> List[dict]:
        """Every step of every job of the run, in order, as {"name", "status", "conclusion"}."""
        data = self._json("GET", f"/actions/runs/{int(run_id)}/jobs", doing="Checking the workflow steps")
        steps: List[dict] = []
        for job in data.get("jobs", []):
            steps.extend(job.get("steps") or [])
        return steps

    def cancel_run(self, run_id: int) -> None:
        self._json("POST", f"/actions/runs/{int(run_id)}/cancel", doing="Stopping the workflow run")

    # ---- this Codespace ----------------------------------------------------------------

    def stop_codespace(self, name: str) -> dict:
        """Ask GitHub to stop the Codespace called `name` (`POST /user/codespaces/{name}/stop`).

        It belongs to the user, not to a repository, so the path does not start with /repos. GitHub answers
        at once and shuts the machine down a moment later: whatever runs inside it ends with it.
        """
        if not name or any(c in name for c in "/\\ ?#%"):
            raise GitHubError("Stopping this Codespace: its name is missing or not valid.")
        url = f"{self.config.api_url.rstrip('/')}/user/codespaces/{urllib.parse.quote(name, safe='')}/stop"
        return self._json("POST", url, doing="Stopping this Codespace", hints=CODESPACE_HINTS)

    # ---- the result --------------------------------------------------------------------

    def list_artifacts(self, run_id: int) -> List[dict]:
        data = self._json("GET", f"/actions/runs/{int(run_id)}/artifacts", doing="Finding the result")
        return list(data.get("artifacts", []))

    def download_artifact(self, artifact_id: int, dest: Path, *, limit: Optional[int] = None) -> int:
        return self._download(f"/actions/artifacts/{int(artifact_id)}/zip", dest, accept="application/vnd.github+json",
                              doing="Downloading the result", limit=limit)

    def delete_artifact(self, artifact_id: int) -> None:
        self._json("DELETE", f"/actions/artifacts/{int(artifact_id)}", doing="Deleting the result from GitHub")


def client_from_env(env=None, *, config: Optional[GitHubConfig] = None) -> GitHubClient:
    """The client the runner uses: the workflow's own token, repository and API address."""
    env = os.environ if env is None else env
    cfg = config or GitHubConfig(token=env.get("GITHUB_TOKEN", ""), repo=env.get("GITHUB_REPOSITORY", ""),
                                 api_url=env.get("GITHUB_API_URL", DEFAULT_API_URL))
    return GitHubClient(cfg)
