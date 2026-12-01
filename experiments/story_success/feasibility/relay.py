"""A model endpoint that is not a model: the run's worker (../harness/worker.py, through pooled_model.py) posts its
conversation here as it would to a serve job, and the reply it gets back is the next assistant message that a
controller (oracle.py) hands over. Everything else of a run is the real one: the runner (../harness/state_runner.py or
api_runner.py) copies the start state, starts our server or leases the app's instance, runs worker.py in the sandbox,
captures the end state, and the run is graded as any other (../scripts/story_grade.py).

What pooled_model.py needs and gets: a state folder with endpoints.json listing one healthy endpoint (this one, on
casablanca's loopback, where the sandbox reaches it: the container shares the host's network and worker.py lets the
agent's code connect to loopback only); POST <url>/chat/completions with {"model", "messages": [{role, content}],
...}; an answer {"choices": [{"message": {"role": "assistant", "content": ...}}], "usage": {...}}. No assign.json
and no slots folder are written, so none of the serve jobs' cache and load handling applies. A reply is given within
pooled_model's CALL_TIMEOUT (1800 s), or the worker sends the call again (the same conversation; the controller is
asked again only for a new turn).

    relay = Relay(state_folder)          # starts listening; writes state_folder/endpoints.json
    messages = relay.next_call(timeout, done)   # the next conversation the worker sends, or None once done is set
    relay.reply(text)                    # the assistant message for that call
    relay.close()

Standard library only.
"""
from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

STAMP = "relay"
REPLY_WAIT = 1700  # seconds a call waits for the controller's reply (under pooled_model's CALL_TIMEOUT, 1800)


class Relay:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.calls: "queue.Queue[tuple[list[dict[str, Any]], dict[str, Any]]]" = queue.Queue()
        self.pending: dict[str, Any] | None = None  # the call waiting for its reply: {"event", "text", "key"}
        self.lock = threading.Lock()
        self.last_key: str | None = None  # the conversation of the last call answered (a re-sent call is the same)
        self.last_text: str | None = None
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # quiet: the run's own logs say what happened
                pass

            def do_POST(self) -> None:  # noqa: N802 - http.server's name
                if not self.path.rstrip("/").endswith("/chat/completions"):
                    self.send_error(404)
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                text = relay._answer(body.get("messages") or [])
                if text is None:
                    self.send_error(503, "no reply from the controller")
                    return
                out = json.dumps({"id": f"relay-{int(time.time() * 1000)}", "object": "chat.completion",
                                  "model": body.get("model"),
                                  "choices": [{"index": 0, "finish_reason": "stop",
                                               "message": {"role": "assistant", "content": text}}],
                                  "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        state = {"endpoints": [{"url": f"http://127.0.0.1:{self.port}/v1", "healthy": True, "stamp": STAMP,
                                "gpu": None}]}
        tmp = self.folder / "endpoints.json.tmp"
        tmp.write_text(json.dumps(state) + "\n", encoding="utf-8")
        tmp.replace(self.folder / "endpoints.json")

    @staticmethod
    def _key(messages: list[dict[str, Any]]) -> str:
        return json.dumps([[m.get("role"), m.get("content")] for m in messages], ensure_ascii=False)

    def _answer(self, messages: list[dict[str, Any]]) -> str | None:
        """Called by the HTTP thread of one worker call: hands the conversation to the controller and waits for its
        reply. A call the worker sends again after a timeout (the same conversation) gets the reply already given."""
        key = self._key(messages)
        with self.lock:
            if key == self.last_key and self.last_text is not None:
                return self.last_text
            if self.pending is not None and self.pending["key"] == key:
                pending, new = self.pending, False  # the same call sent again: wait for the reply already asked for
            else:
                pending, new = {"event": threading.Event(), "text": None, "key": key}, True
                self.pending = pending
        if new:
            self.calls.put((messages, pending))
        if not pending["event"].wait(REPLY_WAIT):
            return None
        return pending["text"]

    def next_call(self, timeout: float, done: threading.Event | None = None) -> list[dict[str, Any]] | None:
        """The conversation of the worker's next call; None when `done` is set first (the run ended) or after
        timeout seconds."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                messages, pending = self.calls.get(timeout=0.5)
            except queue.Empty:
                if done is not None and done.is_set():
                    return None
                continue
            with self.lock:
                self.pending = pending
            return messages
        return None

    def reply(self, text: str) -> None:
        with self.lock:
            pending = self.pending
            if pending is None:
                raise RuntimeError("no call is waiting for a reply")
            pending["text"] = text
            self.last_key, self.last_text = pending["key"], text
            self.pending = None
        pending["event"].set()

    def close(self) -> None:
        with self.lock:
            pending = self.pending
        if pending is not None and not pending["event"].is_set():
            pending["event"].set()  # a call still waiting gets no reply (503) rather than hanging
        self.server.shutdown()
        self.server.server_close()
