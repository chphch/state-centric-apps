"""The app's server (app builder step 3, the server part; ../app_builder/README.md, step 3): one process per deployed
app that puts its PostgreSQL app state (pg.py) on HTTP for the user's agent and the user's device, and runs the
server side of the minimal code library (server_worker.py). ../app_builder/deploy.py writes its configuration and
starts it; nothing here makes the database.

    python3 -I -m exoapp.server CONFIG     CONFIG: the deployment's server.json (below), readable by its owner only

Every request but /health carries `Authorization: Bearer <token>`. tokens.json maps the SHA-256 of each token to the
app user it speaks for, separately for agents and devices, so the server never holds a token itself.

    POST /sql            {"sql": "...", "params": [...] | {...} | null, "session": "<name>" | null}
                         -> {"ok": true, "result": ...} | {"ok": false, "error": "..."}
    GET  /device/next?wait=S   the next runtime changes for the device's user: {"id": "...", "changes": [...]}, or 204
                         after S seconds (at most 60) with nothing to apply
    POST /device/answer  {"id": "...", "applied": true | false, "reason": "..." | null} -> {"ok": true}; 409 when the
                         COMMIT that sent the changes stopped waiting for them
    GET  /health         the app, its schema's and rules' hashes, how many sessions and devices there are, the worker

The agent side. Each (user, session) gets its own AgentInterface (agent_interface.py) on the user's login role, made on
its first statement and closed after `idle` seconds without one (an open transaction is rolled back then), so a
transaction the agent opens with BEGIN lasts across requests of that session. Requests of one session run one at a
time. An error the interface raises (SQLError: a refusal, a failed statement, a refused COMMIT) is the answer to the
request, {"ok": false, ...}, not an HTTP error. Values go out as JSON: numeric as text (no precision is lost), times
as ISO 8601 text, bytes as base64 text.

The device side. A COMMIT that changed a table the user's device follows (agent_interface.device_tables) hands the
changes to the device hub, which keeps them for the user's device until it fetches them with /device/next and waits for
its /device/answer, at most `device_wait` seconds (the interface's own limit; it has no default, research-radar
task-tree SP.108.8). The changes go to the devices of the user whose statement made them. A device that answers after
the COMMIT gave up gets 409 and undoes what it applied; a device that applied the changes and then lost the connection
before answering is not caught up with the table (how a device that reconnects matches the table is not decided:
REQUIREMENTS.md §논문 서술, the runtime state line).

The server side. When `bodies` names a folder with a body for each `· server` function (server_worker.load_bodies),
one worker serves their queue tables in a thread of this process; without it, rows of those queues wait and /health
names the functions that have no body. A body may keep its records under the environment variable EXOAPP_RUN_DIR,
the deployment's run folder.

server.json:
    {"app": "<prefix>", "listen": "127.0.0.1", "port": 18182,
     "db": {"admin": "<a superuser's conninfo>", "dbname": "<database>", "user_password": "<the users' roles'>"},
     "schema": "<state schema .md>", "rules": "<translated rules .compiled.json>", "tokens": "<tokens.json>",
     "device_wait": 10, "idle": 900, "bodies": "<folder>" | null,
     "worker": {"base": "<schema of the full tables>", "role": "<their owner>"}, "run_dir": "<folder>",
     "log": "<requests .jsonl>"}

The trace. With `"trace": "<trace .jsonl>"` in server.json (and the database built with pg.emit(trace=True),
deploy.py `trace`) every agent interface and the worker write what they did to that file (trace.py; README.md, section
trace); `"documentation": "<state documentation file>"` names the file the framework registered with the user's agent,
whose sha256 each transaction's begin event carries. A device's answer may carry `did`, what the device's code says it
did (POST /device/answer {"id": ..., "applied": ..., "reason": ..., "did": ...}).

Standard library and psycopg 3.2 only (casablanca's Anaconda python has them).
"""
from __future__ import annotations

import base64
import collections
import datetime as dt
import decimal
import hashlib
import json
import os
import signal
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import pg, server_worker
from . import schema as S
from . import trace as tracing
from .agent_interface import AgentInterface, DeviceAnswer, SQLError, device_tables

MAX_BODY = 1 << 20  # bytes of one request body
MAX_WAIT = 60.0  # seconds a device's /device/next may wait
MAX_SESSIONS = 16  # open sessions per user
REAP_EVERY = 30.0  # seconds between looks for idle sessions


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def to_json(value: Any) -> Any:
    """json.dumps's default for what PostgreSQL rows hold."""
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return value.total_seconds()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(f"{type(value).__name__} is not JSON")


# ── the device hub ────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Batch:
    """The runtime changes of one COMMIT, waiting for the device's answer."""
    user: str
    changes: list[dict[str, Any]]
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    done: threading.Event = field(default_factory=threading.Event)
    answer: DeviceAnswer | None = None


class DeviceHub:
    def __init__(self, wait: float):
        self.wait = wait
        self.cv = threading.Condition()
        self.queued: dict[str, collections.deque[Batch]] = collections.defaultdict(collections.deque)
        self.waiting: dict[str, Batch] = {}
        self.seen: dict[str, float] = {}  # user -> when one of the user's devices last asked

    def callback(self, user: str):
        """The device callback of one user's agent interface."""
        def device(changes: list[dict[str, Any]]) -> DeviceAnswer:
            batch = Batch(user, changes)
            with self.cv:
                self.queued[user].append(batch)
                self.waiting[batch.id] = batch
                self.cv.notify_all()
            answered = batch.done.wait(self.wait)
            with self.cv:
                self.waiting.pop(batch.id, None)
                if batch in self.queued[user]:
                    self.queued[user].remove(batch)
            if not answered or batch.answer is None:
                return DeviceAnswer(False, f"the device did not answer within {self.wait:g} s")
            return batch.answer
        return device

    def next(self, user: str, wait: float) -> Batch | None:
        deadline = time.monotonic() + wait
        with self.cv:
            while True:
                self.seen[user] = time.time()
                if self.queued[user]:
                    return self.queued[user].popleft()
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self.cv.wait(left)

    def answer(self, user: str, batch_id: str, applied: bool, reason: str | None, did: Any = None) -> bool:
        with self.cv:
            batch = self.waiting.get(batch_id)
            if batch is None or batch.user != user:
                return False
            batch.answer = DeviceAnswer(applied, reason, did)
        batch.done.set()
        return True

    def devices(self, within: float = MAX_WAIT + 10) -> int:
        now = time.time()
        with self.cv:
            return sum(1 for t in self.seen.values() if now - t <= within)


# ── the agent sessions ────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Session:
    iface: AgentInterface
    lock: threading.Lock = field(default_factory=threading.Lock)
    last: float = field(default_factory=time.monotonic)


class App:
    """What one deployed app serves; the HTTP handler calls into it."""

    def __init__(self, conf: dict[str, Any]):
        from psycopg.conninfo import make_conninfo

        self.conf = conf
        self.schema = S.load(conf["schema"])
        self.rules = pg.load_rules(conf["rules"])
        problems = pg.check(self.schema, self.rules)
        if problems:
            raise SystemExit("the rules do not fit the schema:\n" + "\n".join(problems))
        tokens = json.loads(Path(conf["tokens"]).read_text(encoding="utf-8"))
        self.agents: dict[str, str] = tokens["agent"]
        self.device_tokens: dict[str, str] = tokens["device"]
        self.db = conf["db"]
        self._make_conninfo = make_conninfo
        self.device_wait = float(conf["device_wait"])
        self.idle = float(conf.get("idle", 900))
        self.hub = DeviceHub(self.device_wait)
        self.followed = device_tables(self.schema)
        self.rules_sha = hashlib.sha256(Path(conf["rules"]).read_bytes()).hexdigest()
        self.trace_sink: tracing.Sink | None = None
        if conf.get("trace"):
            self.trace_sink = tracing.Sink(conf["trace"], documentation=conf.get("documentation"))
            self.trace_sink.bind(self.schema, self.rules)
        self.sessions: dict[tuple[str, str], Session] = {}
        self.sessions_lock = threading.Lock()
        self.log_lock = threading.Lock()
        self.stop = threading.Event()
        self.started = time.time()
        self.worker: server_worker.Worker | None = None
        self.worker_state = self._start_worker()
        threading.Thread(target=self._reap, name="exoapp-reaper", daemon=True).start()

    # the pieces
    def conninfo(self, user: str | None = None) -> str:
        kw: dict[str, Any] = {"dbname": self.db["dbname"]}
        if user is not None:
            kw["user"] = pg.role_name(self.schema.name, user)
            if self.db.get("user_password"):  # a server that trusts local logins (a test's) needs none
                kw["password"] = self.db["user_password"]
        return self._make_conninfo(self.db["admin"], **kw)

    def _start_worker(self) -> dict[str, Any]:
        functions = [i.name for i in self.schema.app_code if i.side == "server"]
        if not functions:
            return {"running": False, "functions": []}
        folder = self.conf.get("bodies")
        if not folder:
            return {"running": False, "without a body": functions}
        if self.conf.get("run_dir"):
            os.environ["EXOAPP_RUN_DIR"] = str(self.conf["run_dir"])
        bindings = server_worker.bind(self.schema, server_worker.load_bodies(folder))
        w = self.conf.get("worker") or {}
        self.worker = server_worker.Worker(self.conninfo(), self.schema, bindings, base=w.get("base"),
                                           role=w.get("role"), name=f"{self.schema.name}-server",
                                 trace=self.trace_sink)
        threading.Thread(target=self._serve_worker, name="exoapp-worker", daemon=True).start()
        return {"running": True, "functions": functions}

    def _serve_worker(self) -> None:
        try:
            self.worker.serve(self.stop, poll=30.0)
        except Exception as e:  # noqa: BLE001 - the server keeps serving the agent; /health says the worker stopped
            if self.stop.is_set():
                return  # shutdown closed the worker's connection under it
            self.worker_state = {**self.worker_state, "running": False, "stopped": f"{type(e).__name__}: {e}"}
            self.record({"kind": "worker", "ok": False, "error": self.worker_state["stopped"]})

    def _reap(self) -> None:
        while not self.stop.wait(REAP_EVERY):
            now = time.monotonic()
            with self.sessions_lock:
                old = [k for k, s in self.sessions.items() if now - s.last > self.idle and not s.lock.locked()]
                gone = [self.sessions.pop(k) for k in old]
            for s in gone:
                self._close(s)

    @staticmethod
    def _close(s: Session) -> None:
        try:
            s.iface.close()
        except Exception:  # noqa: BLE001 - a broken connection is closed all the same
            pass

    def record(self, entry: dict[str, Any]) -> None:
        path = self.conf.get("log")
        if not path:
            return
        line = json.dumps({"t": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"), **entry},
                          ensure_ascii=False, default=to_json)
        with self.log_lock, open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def session(self, user: str, name: str) -> Session:
        key = (user, name)
        with self.sessions_lock:
            s = self.sessions.get(key)
            if s is not None:
                return s
            if sum(1 for u, _ in self.sessions if u == user) >= MAX_SESSIONS:
                raise SQLError(f"this user has {MAX_SESSIONS} open sessions: finish one (COMMIT or ROLLBACK, then "
                               "stop sending to it) or reuse one")
        iface = AgentInterface(self.conninfo(user), self.schema, self.rules,
                               device=self.hub.callback(user) if self.followed else None,
                               device_wait=self.device_wait if self.followed else None,
                               trace=self.trace_sink.context(user, name) if self.trace_sink else None)
        with self.sessions_lock:
            s = self.sessions.setdefault(key, Session(iface))
        if s.iface is not iface:
            self._close(Session(iface))
        return s

    # what the requests do
    def sql(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        name = str(body.get("session") or "default")
        started = time.monotonic()
        entry: dict[str, Any] = {"kind": "sql", "user": user, "session": name, "sql": body.get("sql")}
        try:
            s = self.session(user, name)
            with s.lock:
                s.last = time.monotonic()
                try:
                    result = s.iface.execute(body.get("sql"), body.get("params"))
                finally:
                    s.iface.calls.clear()  # the request log keeps them
                    s.last = time.monotonic()
            out = {"ok": True, "result": result}
        except SQLError as e:
            out = {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001 - a lost connection: the session is dropped and the next one is new
            with self.sessions_lock:
                gone = self.sessions.pop((user, name), None)
            if gone is not None:
                self._close(gone)
            out = {"ok": False, "error": f"the server lost this session ({type(e).__name__}: {e}); "
                                         "anything not committed is gone, start again"}
        entry.update(ok=out["ok"], ms=round(1000 * (time.monotonic() - started)))
        if not out["ok"]:
            entry["error"] = out["error"]
        elif isinstance(out["result"], list):
            entry["rows"] = len(out["result"])
        else:
            entry["result"] = out["result"]
        self.record(entry)
        return out

    def health(self) -> dict[str, Any]:
        with self.sessions_lock:
            sessions = len(self.sessions)
        out = {"app": self.schema.name, "schema": self.schema.sha256[:12],
               "rules": self.rules_sha[:12],
               "device follows": self.followed, "sessions": sessions, "devices": self.hub.devices(),
               "worker": self.worker_state, "up_seconds": round(time.time() - self.started)}
        if self.trace_sink is not None:
            out["trace"] = str(self.trace_sink.path)
        return out

    def shutdown(self) -> None:
        self.stop.set()
        with self.sessions_lock:
            gone = list(self.sessions.values())
            self.sessions.clear()
        for s in gone:
            self._close(s)
        if self.worker is not None:
            try:
                self.worker.close()
            except Exception:  # noqa: BLE001
                pass


# ── HTTP ─────────────────────────────────────────────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    app: App  # set on a subclass per server (make_server)
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # the app's own log has every request
        pass

    def _send(self, status: int, body: Any | None = None) -> None:
        data = b"" if body is None else json.dumps(body, ensure_ascii=False, default=to_json).encode("utf-8")
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _user(self, table: dict[str, str]) -> str | None:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        return table.get(token_hash(auth[len("Bearer "):].strip()))

    def _body(self) -> dict[str, Any] | None:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if n <= 0 or n > MAX_BODY:
            return None
        try:
            body = json.loads(self.rfile.read(n))
        except (ValueError, UnicodeDecodeError):
            return None
        return body if isinstance(body, dict) else None

    def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
        url = urlparse(self.path)
        if url.path == "/health":
            self._send(HTTPStatus.OK, self.app.health())
            return
        if url.path == "/device/next":
            user = self._user(self.app.device_tokens)
            if user is None:
                self._send(HTTPStatus.UNAUTHORIZED, {"error": "a device token is needed"})
                return
            try:
                wait = min(MAX_WAIT, max(0.0, float(parse_qs(url.query).get("wait", ["25"])[0])))
            except ValueError:
                wait = 25.0
            batch = self.app.hub.next(user, wait)
            if batch is None:
                self._send(HTTPStatus.NO_CONTENT)
                return
            self.app.record({"kind": "device-next", "user": user, "id": batch.id, "changes": len(batch.changes)})
            self._send(HTTPStatus.OK, {"id": batch.id, "changes": batch.changes})
            return
        self._send(HTTPStatus.NOT_FOUND, {"error": f"no {url.path}"})

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/sql":
            user = self._user(self.app.agents)
            if user is None:
                self._send(HTTPStatus.UNAUTHORIZED, {"error": "an agent token is needed"})
                return
            body = self._body()
            if body is None:
                self._send(HTTPStatus.BAD_REQUEST, {"error": 'send a JSON object: {"sql": "...", "params": ...}'})
                return
            self._send(HTTPStatus.OK, self.app.sql(user, body))
            return
        if url.path == "/device/answer":
            user = self._user(self.app.device_tokens)
            if user is None:
                self._send(HTTPStatus.UNAUTHORIZED, {"error": "a device token is needed"})
                return
            body = self._body()
            if body is None or not isinstance(body.get("id"), str) or not isinstance(body.get("applied"), bool):
                self._send(HTTPStatus.BAD_REQUEST, {"error": 'send {"id": "...", "applied": true|false, "reason": ...}'})
                return
            reason = body.get("reason")
            reason = None if reason is None else str(reason)[:2000]
            did = body.get("did")
            taken = self.app.hub.answer(user, body["id"], body["applied"], reason, did)
            self.app.record({"kind": "device-answer", "user": user, "id": body["id"], "applied": body["applied"],
                             "reason": reason, "taken": taken, **({"did": did} if did is not None else {})})
            if taken:
                self._send(HTTPStatus.OK, {"ok": True})
            else:
                self._send(HTTPStatus.CONFLICT, {"ok": False, "error": "nothing waits for this answer: the COMMIT "
                                                 "stopped waiting and rolled back; undo what you applied"})
            return
        self._send(HTTPStatus.NOT_FOUND, {"error": f"no {url.path}"})


def make_server(app: App, listen: str, port: int) -> ThreadingHTTPServer:
    """The HTTP server of one app (port 0: any free port, as a test uses)."""
    httpd = ThreadingHTTPServer((listen, port), type("AppHandler", (Handler,), {"app": app}))
    httpd.daemon_threads = True
    return httpd


def serve(conf: dict[str, Any]) -> None:
    app = App(conf)
    httpd = make_server(app, conf.get("listen", "127.0.0.1"), int(conf["port"]))

    def stop(*_: Any) -> None:
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    app.record({"kind": "start", "health": app.health()})
    print(f"serving {app.schema.name} on {conf.get('listen', '127.0.0.1')}:{conf['port']}", flush=True)
    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        app.shutdown()
        httpd.server_close()
        app.record({"kind": "stop"})
        print("stopped", flush=True)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    serve(json.loads(Path(argv[1]).read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
