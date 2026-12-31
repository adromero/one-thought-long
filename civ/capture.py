"""Loopback proxy that records the exact request bodies the CLI sends to the Messages API.

Used only by scripts/verify_session.py: point the CLI at it with ANTHROPIC_BASE_URL, and every
request body (system prompt, tool list, messages, model, effort) is kept for inspection, then
forwarded unchanged to the real API. Request headers are forwarded but never stored or printed,
since they carry credentials.
"""
from __future__ import annotations

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

UPSTREAM = "https://api.anthropic.com"
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
              "trailers", "transfer-encoding", "upgrade", "host", "content-length",
              "accept-encoding"}


class CaptureProxy:
    def __init__(self, upstream: str = UPSTREAM):
        self.upstream = urlsplit(upstream)
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _forward(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw) if raw else None
                except json.JSONDecodeError:
                    body = {"_unparsed_bytes": len(raw)}
                with proxy._lock:
                    proxy.requests.append({"method": self.command, "path": self.path, "body": body})
                headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
                conn = http.client.HTTPSConnection(proxy.upstream.hostname, proxy.upstream.port or 443,
                                                   timeout=600)
                try:
                    conn.request(self.command, self.path, body=raw, headers=headers)
                    resp = conn.getresponse()
                    data = resp.read()
                    self.send_response(resp.status, resp.reason)
                    for k, v in resp.getheaders():
                        if k.lower() not in HOP_BY_HOP:
                            self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                finally:
                    conn.close()

            do_POST = do_GET = do_PUT = do_DELETE = do_PATCH = _forward

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "CaptureProxy":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._server.shutdown()
        self._server.server_close()

    def message_requests(self) -> list[dict]:
        return [r["body"] for r in self.requests
                if r["path"].split("?")[0].endswith("/v1/messages") and isinstance(r["body"], dict)]
