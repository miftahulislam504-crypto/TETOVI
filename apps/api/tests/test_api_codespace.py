"""Stopping the Codespace: the call to GitHub, and the two endpoints over HTTP.

GitHub is imitated by a small server on localhost that records what it is asked. Like the other API
tests, the endpoint tests need fastapi, pydantic and httpx, and are skipped without them.
"""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.render_engine.github_api import GitHubClient, GitHubConfig, GitHubError

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import connect, init_db
    from app.main import create_app
    from app.repositories import batches as batches_repo
    from app.repositories import projects as projects_repo
    from app.repositories import renders as renders_repo
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

TOKEN = "stop-token-123"
NAME = "urban-space-garbanzo-abc123"


class FakeCodespaces:
    """Answers POST /user/codespaces/{name}/stop with the status it is told to."""

    def __init__(self, testcase, status=200, message="Resource not accessible"):
        self.requests = []
        self.status = status
        self.message = message
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                owner.requests.append({"path": self.path, "auth": self.headers.get("Authorization")})
                payload = {"message": owner.message} if owner.status >= 400 else {"state": "ShuttingDown"}
                body = json.dumps(payload).encode("utf-8")
                self.send_response(owner.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        testcase.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ClientTests(unittest.TestCase):
    def client(self, gh):
        return GitHubClient(GitHubConfig(token=TOKEN, api_url=gh.url), sleep=lambda _: None, backoff=0.0)

    def test_the_stop_request_goes_to_the_codespace_with_the_token(self):
        gh = FakeCodespaces(self)
        self.client(gh).stop_codespace(NAME)
        self.assertEqual(gh.requests, [{"path": f"/user/codespaces/{NAME}/stop", "auth": f"Bearer {TOKEN}"}])

    def test_a_refusal_says_which_permission_is_missing_and_never_shows_the_token(self):
        gh = FakeCodespaces(self, status=403)
        with self.assertRaises(GitHubError) as caught:
            self.client(gh).stop_codespace(NAME)
        text = str(caught.exception)
        self.assertEqual(caught.exception.status, 403)
        self.assertIn("Codespaces lifecycle admin", text)
        self.assertIn("GitHub says: Resource not accessible", text)
        self.assertNotIn(TOKEN, text)
        self.assertEqual(len(gh.requests), 1, "a refusal is not retried")

    def test_an_unknown_codespace_is_explained(self):
        gh = FakeCodespaces(self, status=404, message="Not Found")
        with self.assertRaisesRegex(GitHubError, "could not find this Codespace"):
            self.client(gh).stop_codespace(NAME)

    def test_other_calls_keep_their_own_hints(self):
        gh = FakeCodespaces(self, status=403)
        with self.assertRaisesRegex(GitHubError, "Contents and Actions"):
            self.client(gh)._json("POST", f"{gh.url}/x", doing="Doing something")


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class CodespaceApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / "api.sqlite3"
        init_db(self.db_path)
        self.gh = FakeCodespaces(self)

    def make(self, **over):
        values = dict(database_path=self.db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                      ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1,
                      cors_origins=("http://localhost:3000",), codespace_name=NAME, codespace_token=TOKEN,
                      github=GitHubConfig(api_url=self.gh.url))
        values.update(over)
        settings = Settings(**values)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app)

    def add_render(self, executor="local", status="running"):
        conn = connect(self.db_path)
        try:
            project = projects_repo.create_project(conn, title="T", story_text="S", language="en", aspect_ratio="9:16",
                                                   target_duration_seconds=60, voice_id=None)
            job = renders_repo.create_job(conn, project["id"], "preview", "hash", {}, executor=executor)
            conn.execute("UPDATE render_jobs SET status = ? WHERE id = ?", (status, job["id"]))
            conn.commit()
        finally:
            conn.close()

    def test_outside_a_codespace_there_is_no_button_and_nothing_to_stop(self):
        client = self.make(codespace_name="")
        status = client.get("/api/codespace").json()
        self.assertFalse(status["available"])
        self.assertEqual(client.post("/api/codespace/stop", json={}).status_code, 404)
        self.assertEqual(self.gh.requests, [])

    def test_without_a_token_the_status_names_the_missing_setting_and_stopping_is_refused(self):
        client = self.make(codespace_token="")
        status = client.get("/api/codespace").json()
        self.assertTrue(status["available"])
        self.assertFalse(status["can_stop"])
        self.assertEqual(status["missing"], ["CODESPACE_STOP_TOKEN"])
        reply = client.post("/api/codespace/stop", json={})
        self.assertEqual(reply.status_code, 409)
        self.assertIn("CODESPACE_STOP_TOKEN", reply.json()["detail"])
        self.assertEqual(self.gh.requests, [])

    def test_stopping_asks_github_to_stop_this_codespace(self):
        client = self.make()
        status = client.get("/api/codespace").json()
        self.assertTrue(status["can_stop"])
        self.assertEqual(status["busy"], {"local_renders": 0, "github_renders": 0, "batch_items": 0})
        reply = client.post("/api/codespace/stop", json={})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["stopping"], True)
        self.assertEqual(self.gh.requests, [{"path": f"/user/codespaces/{NAME}/stop", "auth": f"Bearer {TOKEN}"}])

    def test_a_render_on_this_computer_blocks_the_stop_unless_forced(self):
        self.add_render("local")
        client = self.make()
        self.assertEqual(client.get("/api/codespace").json()["busy"]["local_renders"], 1)
        blocked = client.post("/api/codespace/stop", json={})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.gh.requests, [])
        self.assertEqual(client.post("/api/codespace/stop", json={"force": True}).status_code, 200)
        self.assertEqual(len(self.gh.requests), 1)

    def test_a_render_on_github_does_not_block_the_stop(self):
        self.add_render("github")
        client = self.make()
        self.assertEqual(client.get("/api/codespace").json()["busy"]["github_renders"], 1)
        self.assertEqual(client.post("/api/codespace/stop", json={}).status_code, 200)

    def test_a_waiting_batch_item_blocks_the_stop(self):
        conn = connect(self.db_path)
        try:
            batches_repo.create_batch(conn, name="b", quality="preview", executor="local",
                                      items=[{"project_id": "p1", "project_title": "One", "status": "queued"}])
        finally:
            conn.close()
        client = self.make()
        self.assertEqual(client.get("/api/codespace").json()["busy"]["batch_items"], 1)
        self.assertEqual(client.post("/api/codespace/stop", json={}).status_code, 409)

    def test_githubs_refusal_comes_back_as_a_readable_error(self):
        self.gh.status = 403
        reply = self.make().post("/api/codespace/stop", json={})
        self.assertEqual(reply.status_code, 502)
        self.assertIn("Codespaces lifecycle admin", reply.json()["detail"])
        self.assertNotIn(TOKEN, reply.text)

    def test_a_page_on_another_site_cannot_stop_it(self):
        client = self.make()
        reply = client.post("/api/codespace/stop", json={}, headers={"Origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        self.assertEqual(self.gh.requests, [])
        ok = client.post("/api/codespace/stop", json={}, headers={"Origin": "http://localhost:3000"})
        self.assertEqual(ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
