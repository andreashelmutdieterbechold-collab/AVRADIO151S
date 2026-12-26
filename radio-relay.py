#!/usr/bin/env python3
"""Small, fixed-source HTTP relay for an authorized audio stream on a trusted LAN."""
import argparse
import ipaddress
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")

class RadioServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, address, allowed, config):
        self.allowed = frozenset(allowed)
        self.config = Path(config)
        self.slots = BoundedSemaphore(4)
        super().__init__(address, Radio)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

class Radio(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 15

    def get_station(self):
        if self.client_address[0] not in self.server.allowed:
            self.send_error(403)
            return None
        if not self.path.startswith("/") or not self.path.endswith(".mp3"):
            self.send_error(404)
            return None
        key = self.path[1:-4]
        if not KEY.fullmatch(key):
            self.send_error(404)
            return None
        try:
            stations = json.loads(self.server.config.read_text(encoding="utf-8"))
            if not isinstance(stations, dict):
                raise ValueError("Invalid configuration")
            station = stations.get(key)
            if station is None:
                self.send_error(404)
                return None
            url = station["url"]
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError("Invalid source URL")
            return url
        except (OSError, ValueError, TypeError, KeyError):
            self.send_error(503)
            return None

    def send_stream_headers(self):
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_HEAD(self):
        if self.get_station():
            self.send_stream_headers()

    def do_GET(self):
        station = self.get_station()
        if station is None:
            return
        try:
            upstream = urlopen(Request(station, headers={
                "User-Agent": "AVRADIO151S",
                "Icy-MetaData": "0",
            }), timeout=15)
        except (OSError, ValueError):
            self.send_error(502)
            return
        with upstream:
            try:
                self.send_stream_headers()
                while data := upstream.read(4096):
                    self.wfile.write(data)
            except OSError:
                pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", required=True, type=ipaddress.IPv4Address)
    parser.add_argument("--allow", required=True, action="append", type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=52003)
    parser.add_argument("--config", required=True, type=Path)
    opt = parser.parse_args()
    if opt.bind.is_unspecified:
        parser.error("Bind to one explicit LAN IPv4 address.")
    with RadioServer((str(opt.bind), opt.port), map(str, opt.allow), opt.config) as server:
        server.serve_forever()

if __name__ == "__main__":
    main()
