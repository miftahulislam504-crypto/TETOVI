"""A stand-in for the ElevenLabs text-to-speech endpoint, on localhost.

It records every request and answers with a short PCM tone, or with whatever the test queued
(an error, a quota message). The real service has not been called from the test environment.
"""
import json
import math
import threading
from array import array
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RATE = 24000


def tone(text: str) -> bytes:
    """16-bit mono PCM, a little longer for longer text."""
    seconds = 0.2 + 0.01 * len(text)
    samples = array("h", (int(8000 * math.sin(2 * math.pi * 220 * i / RATE)) for i in range(int(RATE * seconds))))
    return samples.tobytes()


class FakeElevenLabs:
    def __init__(self):
        self.requests = []
        self.script = []  # (status, headers, body bytes) answered first, in order
        self.cost_header = None  # a function text -> str, or None to send no character-cost header
        self._server = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def queue(self, status, body=b"", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.script.append((status, headers or {}, body))

    def start(self) -> "FakeElevenLabs":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                outer.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
                if outer.script:
                    status, headers, payload = outer.script.pop(0)
                else:
                    status, headers, payload = 200, {}, tone(body.get("text", ""))
                    if outer.cost_header is not None:
                        headers = {"character-cost": outer.cost_header(body.get("text", ""))}
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return self

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
