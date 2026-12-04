"""Phase 10.8: the Groq adapter, its cache and the fallback to local Ollama, against a real local HTTP server."""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.config import Settings
from app.llm.base import (
    LLMAuthError, LLMCancelledError, LLMHealth, LLMInvalidOutputError, LLMRateLimitError, LLMResponseError,
    LLMUnavailableError, accept_last, with_limits,
)
from app.llm.cache import LLMCache
from app.llm.factory import build_llm
from app.llm.fallback import FallbackLLM
from app.llm.groq import GroqClient, GroqSettings
from app.llm.ollama import OllamaClient


class FakeGroq:
    """Plays Groq's OpenAI-compatible API. `script` lists what to do with each chat request, in order."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.model_ids = ["good-model"]
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, code, body, headers=None):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append(("GET", self.path, dict(self.headers), None))
                if self.headers.get("Authorization") != "Bearer secret":
                    return self._json(401, {"error": {"message": "Invalid API Key"}})
                self._json(200, {"data": [{"id": m} for m in outer.model_ids]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(("POST", self.path, dict(self.headers), body))
                step = outer.script.pop(0) if outer.script else ("ok", '{"a": 1}')
                kind = step[0]
                if kind == "http":
                    return self._json(step[1], {"error": {"message": step[2], "code": step[3] if len(step) > 3 else ""}},
                                      step[4] if len(step) > 4 else None)
                text = step[1]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for i in range(0, len(text), 5):
                    chunk = {"choices": [{"delta": {"content": text[i:i + 5]}}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/openai/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class GroqTests(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.close()

    def server(self, script):
        fake = FakeGroq(script)
        self.servers.append(fake)
        return fake

    def client(self, fake, **kw):
        kw.setdefault("sleep", self.sleeps.append)
        return GroqClient("secret", "good-model", base_url=fake.url, timeout=5, **kw)

    MESSAGES = [{"role": "system", "content": "You tag stories."}, {"role": "user", "content": "Story: ..."}]

    def test_the_answer_is_streamed_back_whole_and_the_request_asks_for_json(self):
        fake = self.server([("ok", '{"title": "বাংলা", "n": 2}')])
        seen = []
        client = self.client(fake).bind(on_stream=seen.append)
        self.assertEqual(client.chat_json(self.MESSAGES, {"type": "object"}), '{"title": "বাংলা", "n": 2}')
        method, path, headers, body = fake.requests[0]
        self.assertEqual((method, path), ("POST", "/openai/v1/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer secret")
        self.assertIn("story-to-video", headers["User-Agent"])           # the default Python agent is refused by some hosts
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual((body["model"], body["stream"]), ("good-model", True))
        self.assertIn("JSON", " ".join(m["content"] for m in body["messages"]))
        self.assertIn('"type":"object"', body["messages"][0]["content"])  # the schema is also in the prompt
        self.assertTrue(seen and seen[-1] == len('{"title": "বাংলা", "n": 2}'))

    def test_json_mode_needs_the_word_json_so_it_is_added_when_missing(self):
        fake = self.server([("ok", "{}")])
        self.client(fake).chat_json([{"role": "user", "content": "tag this"}])
        self.assertIn("JSON", fake.requests[0][3]["messages"][-1]["content"])

    def test_a_rate_limit_is_waited_out_then_the_call_succeeds(self):
        fake = self.server([("http", 429, "Rate limit reached", "rate_limit_exceeded", {"retry-after": "2"}), ("ok", "{}")])
        self.assertEqual(self.client(fake).chat_json(self.MESSAGES), "{}")
        self.assertEqual(len(fake.requests), 2)
        self.assertAlmostEqual(sum(self.sleeps), 2.0, delta=0.6)

    def test_a_long_wait_is_not_waited_for_it_says_so(self):
        fake = self.server([("http", 429, "Rate limit reached: tokens per day", "rate_limit_exceeded", {"retry-after": "3600"})])
        with self.assertRaises(LLMRateLimitError) as ctx:
            self.client(fake, max_wait=60).chat_json(self.MESSAGES)
        self.assertEqual(ctx.exception.retry_after, 3600.0)
        self.assertIn("limits page", str(ctx.exception))
        self.assertEqual(len(fake.requests), 1)

    def test_it_gives_up_after_the_last_attempt(self):
        fake = self.server([("http", 429, "slow down", "", {"retry-after": "1"})] * 3)
        with self.assertRaises(LLMRateLimitError):
            self.client(fake, max_attempts=3).chat_json(self.MESSAGES)
        self.assertEqual(len(fake.requests), 3)

    def test_a_server_error_is_tried_again(self):
        fake = self.server([("http", 503, "overloaded"), ("ok", "{}")])
        self.assertEqual(self.client(fake).chat_json(self.MESSAGES), "{}")

    def test_a_wrong_key_says_where_to_get_one_and_is_not_retried(self):
        fake = self.server([("http", 401, "Invalid API Key")])
        client = GroqClient("wrong", "good-model", base_url=fake.url, sleep=self.sleeps.append)
        with self.assertRaises(LLMAuthError) as ctx:
            client.chat_json(self.MESSAGES)
        self.assertIn("console.groq.com/keys", str(ctx.exception))
        self.assertEqual(len(fake.requests), 1)

    def test_no_key_is_an_auth_error_before_any_request(self):
        fake = self.server([])
        with self.assertRaises(LLMAuthError):
            GroqClient("", "m", base_url=fake.url).chat_json(self.MESSAGES)
        self.assertEqual(fake.requests, [])

    def test_a_retired_model_says_so_and_where_to_choose_another(self):
        fake = self.server([("http", 404, "The model `old` has been decommissioned", "model_decommissioned")])
        with self.assertRaises(LLMResponseError) as ctx:
            self.client(fake).chat_json(self.MESSAGES)
        self.assertIn("GROQ_MODEL", str(ctx.exception))
        self.assertIn("console.groq.com/docs/models", str(ctx.exception))

    def test_invalid_json_from_the_model_is_a_bad_answer(self):
        fake = self.server([("http", 400, "Failed to generate JSON", "json_validate_failed")])
        with self.assertRaises(LLMInvalidOutputError):
            self.client(fake).chat_json(self.MESSAGES)

    def test_nothing_listening_is_unavailable(self):
        with self.assertRaises(LLMUnavailableError):
            GroqClient("secret", "m", base_url="http://127.0.0.1:9/openai/v1", timeout=2).chat_json(self.MESSAGES)

    def test_cancel_stops_a_wait(self):
        fake = self.server([("http", 429, "slow", "", {"retry-after": "30"})])
        stop = threading.Event()
        stop.set()
        with self.assertRaises(LLMCancelledError):
            self.client(fake).bind(cancel=stop).chat_json(self.MESSAGES)

    def test_health_checks_the_key_and_that_the_model_exists(self):
        fake = self.server([])
        self.assertEqual(self.client(fake).health(), LLMHealth(True, "good-model", True, ""))
        retired = GroqClient("secret", "retired", base_url=fake.url).health()
        self.assertTrue(retired.reachable and not retired.model_available)
        self.assertIn("GROQ_MODEL", retired.detail)
        wrong = GroqClient("nope", "good-model", base_url=fake.url).health()
        self.assertIn("API key", wrong.detail)
        self.assertFalse(GroqClient("", "m").health().reachable)

    def test_the_reasoning_effort_is_sent_only_when_set(self):
        fake = self.server([("ok", "{}"), ("ok", "{}")])
        self.client(fake).chat_json(self.MESSAGES)
        self.client(fake, reasoning_effort="low").chat_json(self.MESSAGES)
        self.assertNotIn("reasoning_effort", fake.requests[0][3])
        self.assertEqual(fake.requests[1][3]["reasoning_effort"], "low")

    def test_there_is_no_default_model_in_the_settings(self):
        self.assertEqual(GroqSettings().model, "")
        self.assertFalse(GroqSettings(api_key="k").configured)
        self.assertTrue(GroqSettings(api_key="k", model="m").configured)


class CacheTests(unittest.TestCase):
    def test_only_an_accepted_answer_is_kept_and_a_rerun_costs_nothing(self):
        fake = FakeGroq([("ok", '{"v": 1}'), ("ok", '{"v": 2}')])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cache = LLMCache(Path(tmp))
                messages = [{"role": "user", "content": "JSON please"}]
                first = GroqClient("secret", "good-model", base_url=fake.url, cache=cache)
                self.assertEqual(first.chat_json(messages), '{"v": 1}')
                # not accepted: asking again goes to the server again (a rejected answer is never replayed)
                self.assertEqual(first.chat_json(messages), '{"v": 2}')
                accept_last(first)
                self.assertEqual(len(fake.requests), 2)
                again = GroqClient("secret", "good-model", base_url=fake.url, cache=cache)
                self.assertEqual(again.chat_json(messages), '{"v": 2}')
                self.assertEqual(len(fake.requests), 2)  # served from the cache
        finally:
            fake.close()

    def test_the_key_depends_on_the_model_and_the_messages(self):
        self.assertNotEqual(LLMCache.key("groq", "a", [1]), LLMCache.key("groq", "b", [1]))
        self.assertNotEqual(LLMCache.key("groq", "a", [1]), LLMCache.key("groq", "a", [2]))

    def test_an_unwritable_cache_is_a_missed_saving_not_an_error(self):
        LLMCache(Path("/proc/nonexistent/cache")).put("abc", "text")


class StubClient:
    def __init__(self, provider, error=None, answer="{}"):
        self.provider, self.model, self.cloud = provider, provider + "-model", provider == "groq"
        self.error, self.answer, self.calls, self.accepted = error, answer, 0, 0

    def bind(self, **kw):
        return self

    def with_limits(self, **kw):
        return self

    def accept_last(self):
        self.accepted += 1

    def chat_json(self, messages, json_schema=None):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer

    def health(self):
        return LLMHealth(True, self.model, self.error is None, "" if self.error is None else "not usable")


class FallbackTests(unittest.TestCase):
    def test_a_limit_moves_the_rest_of_the_job_to_local_and_says_why(self):
        groq, local = StubClient("groq", LLMRateLimitError("limit")), StubClient("ollama", answer='{"local": 1}')
        chain = FallbackLLM(groq, local)
        self.assertEqual(chain.chat_json([]), '{"local": 1}')
        self.assertEqual(chain.chat_json([]), '{"local": 1}')
        self.assertEqual((groq.calls, local.calls), (1, 2))   # Groq is not asked again after it refused
        self.assertTrue(chain.switched)
        self.assertIn("local ollama", chain.notes[0])

    def test_an_outage_also_moves_to_local(self):
        chain = FallbackLLM(StubClient("groq", LLMUnavailableError("down")), StubClient("ollama"))
        self.assertEqual(chain.chat_json([]), "{}")

    def test_a_wrong_key_is_not_hidden_by_a_quiet_switch(self):
        chain = FallbackLLM(StubClient("groq", LLMAuthError("bad key")), StubClient("ollama"))
        with self.assertRaises(LLMAuthError):
            chain.chat_json([])

    def test_accepting_goes_to_the_client_that_answered(self):
        groq, local = StubClient("groq"), StubClient("ollama")
        chain = FallbackLLM(groq, local)
        chain.chat_json([])
        accept_last(chain)
        self.assertEqual((groq.accepted, local.accepted), (1, 0))

    def test_the_state_is_shared_by_the_bound_copies_of_one_job(self):
        chain = FallbackLLM(StubClient("groq", LLMRateLimitError("limit")), StubClient("ollama"))
        limited = with_limits(chain, max_tokens=100)
        limited.chat_json([])
        self.assertTrue(chain.switched)

    def test_health_says_local_will_be_used_when_groq_cannot(self):
        chain = FallbackLLM(StubClient("groq", LLMAuthError("x")), StubClient("ollama"))
        self.assertIn("will be used instead", chain.health().detail)

    def test_it_reports_the_first_provider_as_its_own(self):
        chain = FallbackLLM(StubClient("groq"), StubClient("ollama"))
        self.assertEqual((chain.provider, chain.cloud, chain.model), ("groq", True, "groq-model"))


class FactoryTests(unittest.TestCase):
    def settings(self, **kw):
        return Settings(database_path=Path("unused.sqlite3"), ollama_base_url="http://unused", ollama_model="fake-model",
                        ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(), **kw)

    def test_the_default_is_local_ollama(self):
        self.assertIsInstance(build_llm(self.settings()), OllamaClient)

    def test_groq_comes_with_ollama_behind_it_unless_turned_off(self):
        groq = GroqSettings(api_key="k", model="m")
        self.assertIsInstance(build_llm(self.settings(llm_provider="groq", groq=groq)), FallbackLLM)
        self.assertIsInstance(build_llm(self.settings(llm_provider="groq", groq=groq, llm_fallback_to_ollama=False)), GroqClient)


if __name__ == "__main__":
    unittest.main()
