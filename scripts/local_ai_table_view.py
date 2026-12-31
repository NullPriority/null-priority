"""Loopback-only, read-only summary of the synthetic local tables."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread


class Dashboard:
    def __init__(self, port):
        self.port = port
        self.page = Path(__file__).with_name("local_ai_tables.html").read_bytes()
        self.latest = b'{"tables":[]}'

    def publish(self, data):
        self.latest = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()

    def __enter__(self):
        view = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hosts = {f"127.0.0.1:{view.port}", f"localhost:{view.port}"}
                if self.headers.get("Host") not in hosts or self.path not in ("/", "/status"):
                    self.send_error(404)
                    return
                page = self.path == "/"
                body = view.page if page else view.latest
                self.send_response(200)
                self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                                 "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        print(f"Watch the table run at http://127.0.0.1:{self.port}/", flush=True)
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
