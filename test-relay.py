"""Offline-only integration tests: no external audio or network services."""
import importlib.util
import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("relay", Path(__file__).with_name("radio-relay.py"))
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

PAYLOAD = b"synthetic test bytes -- not audio"
release = threading.Event()
started = threading.Event()

class Upstream(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(PAYLOAD)))
        self.end_headers()
        if self.path == "/slow":
            started.set()
            release.wait(5)
        self.wfile.write(PAYLOAD)

@contextmanager
def run_server(s):
    thread = threading.Thread(target=s.serve_forever, daemon=True)
    thread.start()
    try:
        yield s.server_port
    finally:
        s.shutdown()
        s.server_close()
        thread.join()

def request(port, method, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request(method, path)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()

class TestRelay(unittest.TestCase):
    def test_relay(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "radio.json"
            with run_server(ThreadingHTTPServer(("127.0.0.1", 0), Upstream)) as upstream:
                config.write_text(json.dumps({
                    "demo": {"url": f"http://127.0.0.1:{upstream}/data"},
                    "slow": {"url": f"http://127.0.0.1:{upstream}/slow"},
                }))
                with run_server(relay.RadioServer(("127.0.0.1", 0), ["127.0.0.1"], config)) as port:
                    self.assertEqual(request(port, "HEAD", "/demo.mp3"), (200, b""))
                    self.assertEqual(request(port, "GET", "/demo.mp3"), (200, PAYLOAD))
                    self.assertEqual(request(port, "GET", "/missing.mp3")[0], 404)
                    result = []
                    worker = threading.Thread(target=lambda: result.append(request(port, "GET", "/slow.mp3")))
                    worker.start()
                    try:
                        self.assertTrue(started.wait(2))
                        self.assertEqual(request(port, "HEAD", "/demo.mp3"), (200, b""))
                        self.assertEqual(request(port, "GET", "/demo.mp3"), (200, PAYLOAD))
                    finally:
                        release.set()
                        worker.join()
                    self.assertEqual(result, [(200, PAYLOAD)])
                with run_server(relay.RadioServer(("127.0.0.1", 0), [], config)) as port:
                    self.assertEqual(request(port, "HEAD", "/demo.mp3")[0], 403)

if __name__ == "__main__":
    unittest.main(verbosity=2)
