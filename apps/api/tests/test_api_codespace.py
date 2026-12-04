"""Stopping the Codespace from the page: the GitHub call, the checks before it, and the two endpoints.

GitHub is imitated by a small server on localhost that records what it is asked. It is built from GitHub's
documentation (`POST /user/codespaces/{name}/stop`), not checked against GitHub itself.
"""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app import codespace
from app.config import Settings
from app.database import connect, init_db
from app.render_engine.github_api import GitHubClient, GitHubConfig, GitHubError
from app.repositories import batches as batches_repo
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo

try:
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from app.main import create_app
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

NAME = "bold-space-carnival-x7"
TOKEN = "codespace-token-abc123"


class FakeCodespaces:
    """GitHub's stop call. `status` is what it answers; it records every request it gets."""

    def __init__(self, test, status=200, message=""):
        self.status, self.message = status, message
        self.requests = []  # (method, path, authorization header)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                outer.requests.append((self.command, self.path, self.headers.get("Authorization")))
                if self.path != f"/user/codespaces/{NAME}/stop":
                    code, body = 404, {"message": "Not Found"}
                elif outer.status == 200:
                    code, body = 200, {"name": NAME, "state": "ShuttingDown"}
                else:
                    code, body = outer.status, ({"message": outer.message} if outer.message else {})
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):  # keep the test output quiet
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        test.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def github_client(gh):
    return GitHubClient(GitHubConfig(token=TOKEN, api_url=gh.url), attempts=1, sleep=lambda _: None)


class ClientTests(unittest.TestCase):
    def test_the_stop_request_goes_to_the_codespace_with_the_token(self):
        gh = FakeCodespaces(self)
        reply = github_client(gh).stop_codespace(NAME)
        self.assertEqual(gh.requests, [("POST", f"/user/codespaces/{NAME}/stop", f"Bearer {TOKEN}")])
        self.assertEqual(reply["state"], "ShuttingDown")

    def test_an_unknown_codespace_is_explained(self):
        gh = FakeCodespaces(self, status=404, message="Not Found")
        with self.assertRaisesRegex(GitHubError, "could not find this Codespace"):
            github_client(gh).stop_codespace(NAME)

    def test_a_refusal_says_which_permission_is_missing_and_never_shows_the_token(self):
        gh = FakeCodespaces(self, status=403)
        with self.assertRaises(GitHubError) as caught:
            github_client(gh).stop_codespace(NAME)
        text = str(caught.exception)
        self.assertIn("Codespaces lifecycle admin", text)
        self.assertNotIn(TOKEN, text)
        self.assertEqual(caught.exception.status, 403)

    def test_a_rejected_token_names_the_setting_to_check(self):
        gh = FakeCodespaces(self, status=401, message="Bad credentials")
        with self.assertRaisesRegex(GitHubError, "CODESPACE_STOP_TOKEN"):
            github_client(gh).stop_codespace(NAME)

    def test_a_name_that_cannot_be_a_codespace_is_refused_without_asking_github(self):
        gh = FakeCodespaces(self)
        for bad in ("", "a/b", "a b", "../x", "x?y"):
            with self.subTest(name=bad), self.assertRaises(GitHubError):
                github_client(gh).stop_codespace(bad)
        self.assertEqual(gh.requests, [])


class Base(unittest.TestCase):
    """A database, one project to attach work to, and a fake GitHub."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / "api.sqlite3"
        init_db(self.db_path)
        self.gh = FakeCodespaces(self)
        conn = connect(self.db_path)
        try:
            self.project_id = projects_repo.create_project(
                conn, title="One", story_text="A story.", language="en", aspect_ratio="16:9",
                voice_id="placeholder-en")["id"]
        finally:
            conn.close()

    def settings(self, **over):
        values = dict(database_path=self.db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                      ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1,
                      cors_origins=("http://localhost:3000",), codespace_name=NAME, codespace_token=TOKEN,
                      github=GitHubConfig(api_url=self.gh.url))
        values.update(over)
        return Settings(**values)

    def add_render(self, executor):
        """A render that is running. On GitHub it has already been handed over (it has an id there)."""
        conn = connect(self.db_path)
        try:
            job = renders_repo.create_job(conn, self.project_id, "preview", "hash", {}, executor=executor)
            renders_repo.mark_running(conn, job["id"])
            if executor == "github":
                renders_repo.set_remote(conn, job["id"], "123456", {"run_id": 123456})
        finally:
            conn.close()

    def add_waiting_batch_item(self):
        conn = connect(self.db_path)
        try:
            batches_repo.create_batch(conn, name="b", quality="preview", executor="local",
                                      items=[{"project_id": self.project_id, "project_title": "One", "status": "queued"}])
        finally:
            conn.close()

    def add_analysis(self):
        conn = connect(self.db_path)
        try:
            projects_repo.create_job(conn, self.project_id, "analysis")
        finally:
            conn.close()


class CodespaceLogicTests(Base):
    """The checks, without HTTP."""

    def stop(self, force=False, **over):
        conn = connect(self.db_path)
        try:
            return codespace.stop(self.settings(**over), conn, force=force)
        finally:
            conn.close()

    def status(self, **over):
        conn = connect(self.db_path)
        try:
            return codespace.status(self.settings(**over), conn)
        finally:
            conn.close()

    def test_nothing_in_the_way_means_nothing_is_listed(self):
        self.assertEqual(self.status()["busy"], [])

    def test_outside_a_codespace_there_is_nothing_to_stop(self):
        status = self.status(codespace_name="")
        self.assertFalse(status["in_codespace"])
        self.assertFalse(status["can_stop"])
        with self.assertRaises(codespace.CodespaceError) as caught:
            self.stop(codespace_name="")
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(self.gh.requests, [])

    def test_without_a_token_the_missing_setting_is_named(self):
        status = self.status(codespace_token="")
        self.assertTrue(status["in_codespace"])
        self.assertFalse(status["can_stop"])
        self.assertEqual(status["missing"], ["CODESPACE_STOP_TOKEN"])
        self.assertIn("CODESPACE_STOP_TOKEN", status["message"])
        with self.assertRaisesRegex(codespace.CodespaceError, "CODESPACE_STOP_TOKEN"):
            self.stop(codespace_token="")
        self.assertEqual(self.gh.requests, [])

    def test_a_render_on_this_computer_is_in_the_way(self):
        self.add_render("local")
        self.assertEqual(len(self.status()["busy"]), 1)
        with self.assertRaises(codespace.CodespaceError) as caught:
            self.stop()
        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("render", caught.exception.busy[0])
        self.assertEqual(self.gh.requests, [])

    def test_a_render_that_already_runs_on_github_is_not(self):
        self.add_render("github")
        self.assertEqual(self.status()["busy"], [])
        self.assertEqual(self.stop(), {"stopping": True, "name": NAME})

    def test_a_github_render_that_has_not_been_handed_over_yet_is_in_the_way(self):
        conn = connect(self.db_path)
        try:
            renders_repo.create_job(conn, self.project_id, "preview", "hash", {}, executor="github")  # still queued here
        finally:
            conn.close()
        self.assertEqual(len(self.status()["busy"]), 1)

    def test_a_waiting_batch_item_is_in_the_way(self):
        self.add_waiting_batch_item()
        self.assertIn("batch", self.status()["busy"][0])

    def test_a_running_story_analysis_is_in_the_way(self):
        self.add_analysis()
        self.assertIn("analysis", self.status()["busy"][0])

    def test_force_stops_anyway(self):
        self.add_render("local")
        self.add_waiting_batch_item()
        self.assertEqual(self.stop(force=True), {"stopping": True, "name": NAME})
        self.assertEqual(self.gh.requests, [("POST", f"/user/codespaces/{NAME}/stop", f"Bearer {TOKEN}")])

    def test_githubs_refusal_becomes_a_readable_error_without_the_token(self):
        self.gh.status = 403
        with self.assertRaises(codespace.CodespaceError) as caught:
            self.stop()
        self.assertEqual(caught.exception.status_code, 502)
        self.assertIn("Codespaces lifecycle admin", caught.exception.message)
        self.assertNotIn(TOKEN, caught.exception.message)

    def test_the_token_is_never_in_what_prints_the_settings(self):
        self.assertNotIn(TOKEN, repr(self.settings()))

    def test_only_a_listed_page_may_ask(self):
        settings = self.settings()
        self.assertTrue(codespace.origin_allowed(settings, None))  # curl, a script: no Origin header
        self.assertTrue(codespace.origin_allowed(settings, "http://localhost:3000"))
        self.assertTrue(codespace.origin_allowed(settings, "http://localhost:3000/"))
        self.assertFalse(codespace.origin_allowed(settings, "https://evil.example"))
        self.assertFalse(codespace.origin_allowed(settings, "null"))


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class CodespaceApiTests(Base):
    """The same checks through the real endpoints."""

    def make(self, **over):
        settings = self.settings(**over)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app)

    def stop_request(self, client, **kwargs):
        return client.post("/api/codespace/stop", json=kwargs.pop("json", {}), **kwargs)

    def test_stopping_asks_github_to_stop_this_codespace(self):
        reply = self.stop_request(self.make())
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json(), {"stopping": True, "name": NAME})
        self.assertEqual(self.gh.requests, [("POST", f"/user/codespaces/{NAME}/stop", f"Bearer {TOKEN}")])
        self.assertNotIn(TOKEN, reply.text)

    def test_outside_a_codespace_there_is_no_button_and_nothing_to_stop(self):
        client = self.make(codespace_name="")
        status = client.get("/api/codespace").json()
        self.assertFalse(status["in_codespace"])
        self.assertFalse(status["can_stop"])
        self.assertIsNone(status["name"])
        self.assertEqual(self.stop_request(client).status_code, 404)
        self.assertEqual(self.gh.requests, [])

    def test_without_a_token_the_status_names_the_missing_setting_and_stopping_is_refused(self):
        client = self.make(codespace_token="")
        status = client.get("/api/codespace").json()
        self.assertTrue(status["in_codespace"])
        self.assertFalse(status["can_stop"])
        self.assertEqual(status["missing"], ["CODESPACE_STOP_TOKEN"])
        reply = self.stop_request(client)
        self.assertEqual(reply.status_code, 409)
        self.assertIn("CODESPACE_STOP_TOKEN", reply.json()["detail"])
        self.assertEqual(self.gh.requests, [])

    def test_the_status_says_what_stopping_would_lose(self):
        self.add_render("local")
        status = self.make().get("/api/codespace").json()
        self.assertTrue(status["can_stop"])
        self.assertEqual(len(status["busy"]), 1)

    def test_a_render_on_this_computer_blocks_the_stop_unless_forced(self):
        self.add_render("local")
        client = self.make()
        reply = self.stop_request(client)
        self.assertEqual(reply.status_code, 409)
        detail = reply.json()["detail"]
        self.assertIn("render", detail["busy"][0])
        self.assertIn("lose work", detail["message"])
        self.assertEqual(self.gh.requests, [])
        forced = self.stop_request(client, json={"force": True})
        self.assertEqual(forced.status_code, 200, forced.text)
        self.assertEqual(len(self.gh.requests), 1)

    def test_a_render_on_github_does_not_block_the_stop(self):
        self.add_render("github")
        reply = self.stop_request(self.make())
        self.assertEqual(reply.status_code, 200, reply.text)

    def test_a_waiting_batch_item_blocks_the_stop(self):
        self.add_waiting_batch_item()
        reply = self.stop_request(self.make())
        self.assertEqual(reply.status_code, 409)
        self.assertIn("batch", reply.json()["detail"]["busy"][0])
        self.assertEqual(self.gh.requests, [])

    def test_a_page_on_another_site_cannot_stop_it(self):
        client = self.make()
        reply = self.stop_request(client, headers={"Origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        self.assertEqual(self.gh.requests, [])
        own = self.stop_request(client, headers={"Origin": "http://localhost:3000"})
        self.assertEqual(own.status_code, 200, own.text)

    def test_githubs_refusal_comes_back_as_a_readable_error(self):
        self.gh.status = 403
        reply = self.stop_request(self.make())
        self.assertEqual(reply.status_code, 502)
        detail = reply.json()["detail"]
        self.assertIn("Codespaces lifecycle admin", detail)
        self.assertNotIn(TOKEN, reply.text)

    def test_an_empty_body_is_the_same_as_not_forcing(self):
        self.add_render("local")
        self.assertEqual(self.make().post("/api/codespace/stop").status_code, 409)


if __name__ == "__main__":
    unittest.main()
