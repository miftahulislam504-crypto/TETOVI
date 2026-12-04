"""Phase 10.7: the sampling options are sent only when set, so nothing changes for a client built without them."""
import json
import unittest

from app.llm.ollama import OllamaClient


class Options(unittest.TestCase):
    def payload(self, client):
        captured = {}

        class Done(Exception):
            pass

        import urllib.request

        original = urllib.request.urlopen

        def fake(request, timeout=None):
            captured.update(json.loads(request.data))
            raise Done()

        urllib.request.urlopen = fake
        try:
            try:
                client.chat_json([{"role": "user", "content": "x"}])
            except Exception:
                pass
        finally:
            urllib.request.urlopen = original
        return captured

    def test_a_plain_client_sends_what_it_always_sent(self):
        body = self.payload(OllamaClient("http://x", "m"))
        self.assertEqual(body["options"], {"temperature": 0.2, "num_ctx": 8192})
        self.assertNotIn("keep_alive", body)

    def test_the_options_are_sent_when_set(self):
        client = OllamaClient("http://x", "m", repeat_penalty=1.15, num_predict=900, stop=["\n\n\n"], keep_alive="10m")
        body = self.payload(client)
        self.assertEqual(body["options"]["repeat_penalty"], 1.15)
        self.assertEqual(body["options"]["num_predict"], 900)
        self.assertEqual(body["options"]["stop"], ["\n\n\n"])
        self.assertEqual(body["keep_alive"], "10m")

    def test_with_limits_caps_one_answer_and_keeps_everything_else(self):
        base = OllamaClient("http://x", "m", repeat_penalty=1.2, keep_alive="5m")
        limited = base.with_limits(max_tokens=500)
        body = self.payload(limited)
        self.assertEqual((body["options"]["num_predict"], body["options"]["repeat_penalty"]), (500, 1.2))
        self.assertIsNone(base.num_predict)
        self.assertIs(base.with_limits(), base)

    def test_bind_keeps_the_options(self):
        bound = OllamaClient("http://x", "m", repeat_penalty=1.1).bind()
        self.assertEqual(bound.repeat_penalty, 1.1)


if __name__ == "__main__":
    unittest.main()
