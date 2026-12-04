import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.llm.base import LLMResponseError, LLMUnavailableError
from app.llm.ollama import OllamaClient


class _Handler(BaseHTTPRequestHandler):
    routes = {}      # (method, path) -> (status, body dict)
    received = []    # parsed request bodies

    def log_message(self, *args):
        pass

    def _reply(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            type(self).received.append(json.loads(self.rfile.read(length)))
        status, body = type(self).routes.get((method, self.path), (404, {"error": "not found"}))
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self._reply("GET")

    def do_POST(self):
        self._reply("POST")


class OllamaClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.routes = {}
        _Handler.received = []
        self.client = OllamaClient(self.base_url, "qwen2.5:7b", timeout=5, num_ctx=4096)

    def test_chat_json_sends_schema_and_returns_content(self):
        _Handler.routes[("POST", "/api/chat")] = (200, {"message": {"content": '{"ok": true}'}})
        schema = {"type": "object"}
        self.assertEqual(self.client.chat_json([{"role": "user", "content": "hi"}], schema), '{"ok": true}')
        sent = _Handler.received[0]
        self.assertEqual(sent["model"], "qwen2.5:7b")
        self.assertTrue(sent["stream"])  # the answer is streamed, so a slow model is visible and stoppable
        self.assertEqual(sent["format"], schema)
        self.assertEqual(sent["options"]["num_ctx"], 4096)

    def test_chat_json_without_schema_uses_json_mode(self):
        _Handler.routes[("POST", "/api/chat")] = (200, {"message": {"content": "{}"}})
        self.client.chat_json([{"role": "user", "content": "hi"}])
        self.assertEqual(_Handler.received[0]["format"], "json")

    def test_http_error_becomes_response_error(self):
        _Handler.routes[("POST", "/api/chat")] = (404, {"error": "model 'qwen2.5:7b' not found"})
        with self.assertRaises(LLMResponseError) as ctx:
            self.client.chat_json([{"role": "user", "content": "hi"}])
        self.assertIn("not found", str(ctx.exception))

    def test_missing_content_becomes_response_error(self):
        _Handler.routes[("POST", "/api/chat")] = (200, {"message": {}})
        with self.assertRaises(LLMResponseError):
            self.client.chat_json([{"role": "user", "content": "hi"}])

    def test_unreachable_server(self):
        client = OllamaClient("http://127.0.0.1:1", "m", timeout=2)
        with self.assertRaises(LLMUnavailableError):
            client.chat_json([{"role": "user", "content": "hi"}])

    def test_health_model_installed(self):
        _Handler.routes[("GET", "/api/tags")] = (200, {"models": [{"name": "qwen2.5:7b"}]})
        health = self.client.health()
        self.assertTrue(health.reachable)
        self.assertTrue(health.model_available)

    def test_health_model_missing_gives_pull_hint(self):
        _Handler.routes[("GET", "/api/tags")] = (200, {"models": [{"name": "llama3:8b"}]})
        health = self.client.health()
        self.assertTrue(health.reachable)
        self.assertFalse(health.model_available)
        self.assertIn("ollama pull qwen2.5:7b", health.detail)

    def test_health_unreachable(self):
        health = OllamaClient("http://127.0.0.1:1", "m", timeout=2).health()
        self.assertFalse(health.reachable)


if __name__ == "__main__":
    unittest.main()
