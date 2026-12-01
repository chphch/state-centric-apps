"""The container's HTTP door to the Zotero in it (apps/zotero/zotero_env.py explains the environment). Listens on
0.0.0.0:8000 and answers only a caller that holds the token (the header `Authorization: Token <t>`, BRIDGE_TOKEN in the
container's environment); the app itself has no credential.

    POST /bridge        {"code": "...", "args": ...}  runs the code on the Zotero object as an outside extension would
                        (the bridge extension's protocol, bridge/components/zotero-bridge.js), answers its JSON line
    any /connector/*, /translate/*   forwarded to the app's own HTTP server on 127.0.0.1:23119 (the release's connector API; it has
                        no credential of its own and listens on the loopback only)
    GET /ping           200 "ZoteroProxy" without a token (the start script waits for it)

Standard library only (the image's python3).
"""
import http.server
import json
import os
import socket
import threading
import urllib.request

TOKEN = os.environ.get("BRIDGE_TOKEN", "")
BRIDGE = ("127.0.0.1", 23200)
LOCK = threading.Lock()  # the app runs one call at a time: it is a single process whose calls run on its main thread


def bridge(payload: bytes) -> bytes:
    with LOCK, socket.create_connection(BRIDGE, timeout=600) as s:
        s.sendall(payload.replace(b"\n", b" ") + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            d = s.recv(65536)
            if not d:
                break
            buf += d
        return buf


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def authorized(self) -> bool:
        return bool(TOKEN) and self.headers.get("Authorization", "") == f"Token {TOKEN}"

    def send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self) -> None:
        if self.path == "/ping":
            return self.send(200, b"ZoteroProxy", "text/plain")
        if not self.authorized():
            return self.send(401, b'{"error":"token required"}')
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        if self.path == "/bridge" and self.command == "POST":
            try:
                return self.send(200, bridge(body))
            except OSError as e:
                return self.send(502, json.dumps({"ok": False, "error": f"bridge: {e}"}).encode())
        if self.path.startswith(("/connector/", "/translate/")):
            req = urllib.request.Request("http://127.0.0.1:23119" + self.path, data=body if self.command != "GET" else None,
                                         method=self.command, headers={k: v for k, v in self.headers.items()
                                                                       if k.lower() in ("content-type", "x-zotero-version")})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return self.send(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
            except urllib.error.HTTPError as e:
                return self.send(e.code, e.read(), e.headers.get("Content-Type", "text/plain"))
            except OSError as e:
                return self.send(502, str(e).encode(), "text/plain")
        self.send(404, b'{"error":"no such route"}')

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = handle_any


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
