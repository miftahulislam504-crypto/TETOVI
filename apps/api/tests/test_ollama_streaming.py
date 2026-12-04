"""Phase 9: the Ollama answer is streamed, so a slow model is visible, bounded and stoppable."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.llm.base import (
    LLMCancelledError, LLMResponseError, LLMTimeoutError, LLMUnavailableError, bind_hooks,
)
from app.llm.ollama import OllamaClient


class _StreamHandler(BaseHTTPRequestHandler):
    # Each step is (seconds_to_wait_first, line_to_send). The server sends them one per line, like Ollama.
    steps = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        try:
            for wait, body in type(self).steps:
                time.sleep(wait)
                self.wfile.write(json.dumps(body).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


def chunk(text, done=False):
    return {"message": {"role": "assistant", "content": text}, "done": done}


class StreamingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StreamHandler)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def client(self, **kw):
        kw.setdefault("timeout", 5)
        return OllamaClient(self.base_url, "m", **kw)

    def test_the_pieces_are_joined_and_progress_is_reported(self):
        _StreamHandler.steps = [(0, chunk('{"a"')), (0, chunk(": 1")), (0, chunk("}", done=True))]
        seen = []
        text = self.client(on_stream=seen.append).chat_json([{"role": "user", "content": "hi"}])
        self.assertEqual(text, '{"a": 1}')
        self.assertEqual(seen, [4, 7, 8])  # characters received so far

    def test_silence_longer_than_the_timeout_is_a_timeout_not_an_unreachable_server(self):
        _StreamHandler.steps = [(0, chunk("{")), (1.5, chunk("}", done=True))]
        with self.assertRaises(LLMTimeoutError) as ctx:
            self.client(timeout=0.4).chat_json([{"role": "user", "content": "hi"}])
        self.assertIn("1 characters", str(ctx.exception))
        self.assertIsInstance(ctx.exception, LLMUnavailableError)  # callers that catch the base class still work

    def test_the_whole_answer_has_a_limit_even_when_pieces_keep_coming(self):
        _StreamHandler.steps = [(0.15, chunk("x")) for _ in range(12)] + [(0, chunk("", done=True))]
        with self.assertRaises(LLMTimeoutError) as ctx:
            self.client(timeout=2, total_timeout=0.5).chat_json([{"role": "user", "content": "hi"}])
        self.assertIn("still answering", str(ctx.exception))

    def test_cancel_stops_the_call_between_pieces(self):
        _StreamHandler.steps = [(0.1, chunk("x")) for _ in range(30)] + [(0, chunk("", done=True))]
        cancel = threading.Event()
        threading.Timer(0.35, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(LLMCancelledError):
            self.client(cancel=cancel).chat_json([{"role": "user", "content": "hi"}])
        self.assertLess(time.monotonic() - started, 2.0)  # not the 3 s the whole answer needs

    def test_an_error_line_in_the_stream_becomes_a_response_error(self):
        _StreamHandler.steps = [(0, chunk("{")), (0, {"error": "model runner has unexpectedly stopped"})]
        with self.assertRaises(LLMResponseError) as ctx:
            self.client().chat_json([{"role": "user", "content": "hi"}])
        self.assertIn("unexpectedly stopped", str(ctx.exception))

    def test_a_stream_with_no_text_is_a_response_error(self):
        _StreamHandler.steps = [(0, chunk("", done=True))]
        with self.assertRaises(LLMResponseError):
            self.client().chat_json([{"role": "user", "content": "hi"}])

    def test_bind_gives_a_copy_with_the_hooks_and_leaves_the_original_alone(self):
        original = self.client()
        cancel = threading.Event()
        bound = bind_hooks(original, cancel=cancel, on_stream=lambda n: None)
        self.assertIsNot(bound, original)
        self.assertEqual((bound.model, bound.timeout, bound.total_timeout), (original.model, original.timeout, original.total_timeout))
        self.assertIsNone(original._cancel)

    def test_a_client_without_hooks_is_returned_unchanged(self):
        class Plain:
            model = "x"

        plain = Plain()
        self.assertIs(bind_hooks(plain, cancel=threading.Event()), plain)


if __name__ == "__main__":
    unittest.main()
