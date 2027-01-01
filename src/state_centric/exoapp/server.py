"""The app's server (app builder step 3, the server part; ../app_builder/README.md, step 3): one process per deployed
app that puts its PostgreSQL app state (pg.py) on HTTP for the user's agent, the user's GUI and the user's device, and
runs the server side of the minimal code library (server_worker.py). ../app_builder/deploy.py writes its configuration
and starts it; nothing here makes the database.

    python3 -I -m exoapp.server CONFIG     CONFIG: the deployment's server.json (below), readable by its owner only

Every request but /health carries `Authorization: Bearer <token>`. tokens.json maps the SHA-256 of each token to the
app user it speaks for, separately for agents and devices, so the server never holds a token itself.

    POST /sql            {"sql": "...", "params": [...] | {...} | null, "session": "<name>" | null}
                         -> {"ok": true, "result": ...} | {"ok": false, "error": "..."}
    POST /sql            {"statements": [{"sql": "...", "params": ...}, ...], "rollback": true | false}
                         -> {"ok": true, "results": [...]} | {"ok": false, "error": "...", "at": <index> | null}
    GET  /changes?since=N&wait=S   which tables were written since change N: {"seq": M, "changes": [{"seq": ...,
                         "tables": ["<app>.<table>", ...], "source": "..." | null}, ...]}, after at most S seconds (60)
                         when there is none yet; without `since`, the last change's number at once
    GET  /files/<function>/<argument>   the file whose path that SQL function returns for the argument
    GET  /device/next?wait=S   the next runtime changes for the device's user: {"id": "...", "changes": [...]}, or 204
                         after S seconds (at most 60) with nothing to apply
    POST /device/answer  {"id": "...", "applied": true | false, "reason": "..." | null} -> {"ok": true}; 409 when the
                         COMMIT that sent the changes stopped waiting for them
    GET  /health         the app, its schema's and rules' hashes, how many connections, sessions and devices there are,
                         the worker

The agent side. Each (user, session) gets its own AgentInterface (agent_interface.py) on the user's login role, made on
its first statement and closed after `idle` seconds without one (an open transaction is rolled back then), so a
transaction the agent opens with BEGIN lasts across requests of that session. Requests of one session run one at a
time. An error the interface raises (SQLError: a refusal, a failed statement, a refused COMMIT) is the answer to the
request, {"ok": false, ...}, not an HTTP error. Values go out as JSON: numeric as text (no precision is lost), times
as ISO 8601 text, bytes as base64 text, and NaN and the infinities, which JSON does not have, as the texts NaN, Infinity
and -Infinity, as PostgreSQL itself puts them into JSON.

The GUI side. A client that knows its statements beforehand sends them together, `statements`: one transaction
(agent_interface.py, A batch) on a connection that a pool of the user's lends to the request, so several requests of one
user run at the same time and none waits for a session (What a save waits for, below). `results` holds what each statement gives, as `result` does. When
one fails nothing of the request is kept, `at` is its index and `error` what an agent reads; when the COMMIT is refused
`at` is null. `rollback` runs the statements and undoes them.

A database that goes away, as when it restarts, costs a client no more than time where nothing is in doubt. A request
that finds its connection ended gets a new one, waiting up to CONNECT_WAIT seconds for the database to answer, and a batch
or a statement outside BEGIN that lost its connection before its COMMIT was sent runs once more. One whose COMMIT was on
the way is told that it may have been committed, and an agent in the middle of a transaction that the transaction is gone.

What a save waits for. An agent thinks between two statements of its transaction, a minute perhaps, and an open transaction
is in the way of others in two ways. They wait for a row that it has changed. And once it has changed any, PostgreSQL has to
take whatever commits meanwhile for running at the same time: from some hundreds on it undoes one writer after the other for
that, and beyond ten for each connection it may have (its table of transactions is full then), every one, until the old
transaction is over. So the older one gives way: when something has waited for GIVES_WAY seconds for a row that an agent's
transaction holds, or more than BEHIND writing transactions have begun since it wrote first, the server undoes that
transaction, and the agent reads why with its next statement and runs it again (agent_interface.py, Giving way). One that has
only read is in nobody's way. Short transactions are in each other's way too, now and then, and are run again; one that has
met another several times runs while no other does (turns.py), so none is refused for what others save. The batches that
write have connections of their own, `pool` of them beside as many for those that read, so that long reads do not take them
all; and a statement ends after LONGEST seconds.

Changes. Every commit that wrote a table, whoever made it (a batch, a session, the worker), gets the next number, and
/changes tells which tables it wrote, the triggers' writes included, and its `source`: the request's X-Source header,
else its session's name (none for a batch), or the server function whose outcome it was. A client reads the number
first, then its data, then asks for what came after that number; it learns of a change once the change can be read. It
learns that a table was written, not which rows, so a user also hears of commits to rows they do not see; another user's
commit has a null source. The last CHANGES_KEPT changes are kept, in memory. When `since` is older than those, or was
given out before the server started, the answer has no changes and `"reset": true`: the client reads everything again
and goes on from `seq`.

Files. /files runs one of the SQL functions that server.json lists, as the user, with the argument, and sends the file
whose path it returns; a relative path is one under `root`. NULL, a path outside `root` (links followed) and a file
that is not there are all 404. The answer takes one byte range (Range, If-Range), carries an ETag and Last-Modified for
If-None-Match and If-Modified-Since, and names the type by the file's extension. The bytes are other people's: browsers
are told not to guess another type (nosniff), and a type that can hold a script (HTML, SVG, XML) comes with
`Content-Security-Policy: sandbox`, so it runs none and has no origin.

Acting for another. A trainer may have to do something in a member's place, with what the member may see and change, and a
member who was added a minute ago counts. So server.json may name an SQL function of the state spec, `acts_for`, that says for the id of a
user whether the one who asks may act for them. A request to /sql, or for a file, with the header X-Acts-For: <id> then runs on the other
user's login: me() is the other one, and so are the rows and the writes that the rules allow. The function is asked as the user whose token
the request brought, before every request, so a right that is taken away is gone at once. A login role is made for a user who has none
yet. The sessions are apart from the other user's own, and a commit counts as one of the user who asked (/changes). Somebody may act for
many, one after the other, so only the connections of the last ACTED_FOR of them are kept. Without `acts_for`
such a request is refused. It is a header and not a part of the body, so a server in front of this one that passes the bodies of a page on
decides by itself who may ask for it.

The device side. A COMMIT that changed a table the user's device follows (agent_interface.device_tables) hands the
changes to the device hub, which keeps them for the user's device until it fetches them with /device/next and waits for
its /device/answer, at most `device_wait` seconds (the interface's own limit; it has no default). The changes go to the
devices of the user whose statement made them. A device that answers after the COMMIT gave up gets 409 and undoes what
it applied; a device that applied the changes and then lost the connection before answering is not caught up with the
table (how a device that reconnects matches the table is not decided). At start the server rolls back what a previous
run left prepared (the `exoapp_` transactions of its database): no device can answer them any more, and until they end
they hold their rows locked.

Connections. `connections` are open at the same time at most, so that no client can use up the files that this process may
have open. A request's head has to be there within `arrives` seconds, those since the answer before it or since the
connection was made included, and the body of one that brought its token in that time and what it takes at SLOWEST bytes a
second; else the connection is closed, however the bytes drip. So is one whose client takes nothing of its answer for
STALLED seconds, and after its answer one that brought no token that counts. When all are open, a new one takes the place of
the one that has waited longest for its request; while a request that brought its token is under way, such as one that
waits for a change, its connection keeps its place.

The server side. When `bodies` names a folder with a body for each `· server` function (server_worker.load_bodies),
a worker for each of their queue tables serves it in a thread of this process, on a connection of its own, so that a long
action of one function holds up no other's (`worker.one`: one worker for all, which runs their rows in turn, for bodies
that must not run at the same time); without it, rows of those queues wait and /health
names the functions that have no body. A body may keep its records under the environment variable EXOAPP_RUN_DIR,
the deployment's run folder.

server.json:
    {"app": "<prefix>", "listen": "127.0.0.1", "port": 18182,
     "db": {"admin": "<a superuser's conninfo>", "dbname": "<database>", "user_password": "<the users' roles'>"},
     "schema": "<state schema .md>", "rules": "<translated rules .compiled.json>", "tokens": "<tokens.json>",
     "device_wait": 10, "idle": 900, "bodies": "<folder>" | null,
     "worker": {"base": "<schema of the full tables>", "role": "<their owner>", "one": false}, "run_dir": "<folder>",
     "log": "<requests .jsonl>",
     "max_body": 1048576, "max_sessions": 16, "pool": 8, "connections": 256, "arrives": 20,
     "files": {"root": "<folder>", "functions": ["<SQL function>", ...]}, "acts_for": "<SQL function>"}
The last two lines are optional: the bytes of one request's body, the open sessions of one user, the connections the
batches of one user share, the open HTTP connections of all clients, the seconds a request may take to arrive (their
defaults shown), the functions /files may run (none), and who may act for whom (nobody).

The trace. With `"trace": "<trace .jsonl>"` in server.json (and the database built with pg.emit(trace=True),
deploy.py `trace`) every agent interface and the worker write what they did to that file (trace.py; README.md, section
trace); `"documentation": "<state documentation file>"` names the file the framework registered with the user's agent,
whose sha256 each transaction's begin event carries. A device's answer may carry `did`, what the device's code says it
did (POST /device/answer {"id": ..., "applied": ..., "reason": ..., "did": ...}).

Standard library and psycopg 3.2 only.
"""
from __future__ import annotations

import base64
import collections
import contextlib
import datetime as dt
import decimal
import email.utils
import hashlib
import io
import json
import math
import mimetypes
import os
import re
import select
import signal
import socket
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import pg, server_worker
from . import schema as S
from . import trace as tracing
from .agent_interface import AgentInterface, DeviceAnswer, SQLError, device_tables, only_reads
from .turns import Turns

MAX_BODY = 1 << 20  # bytes of one request body, unless server.json says otherwise
MAX_WAIT = 60.0  # seconds a /device/next or /changes may wait
MAX_SESSIONS = 16  # open sessions per user, unless server.json says otherwise
REAP_EVERY = 30.0  # seconds between looks for idle sessions
POOL = 8  # connections the batches of one user that read share, and those that write, unless server.json says otherwise
POOL_WAIT = 60.0  # seconds a batch waits for one of them
TAKES_LONG = 2.0  # seconds after which one that is lent does not count for the others any more
CONNECT_WAIT = 10.0  # seconds a request waits for a database that does not answer
GIVES_WAY = 1.0  # seconds that others wait for a row that an agent's open transaction has changed
BEHIND = 500  # writing transactions that may begin while an agent's that has written is open
LOOK_EVERY = 0.25  # seconds between looks at the agents' open transactions
LONGEST = 110.0  # seconds that a statement may take
ACTED_FOR = 6  # others whose connections are kept for a user who acts for them
WORKER_ENDS = 2.0  # seconds a shutdown waits for the workers, which may be running a server function
CHANGES_KEPT = 1000  # the commits /changes remembers
LOGGED_SQL = 4000  # characters of each statement of a batch that the request log keeps
CONNECTIONS = 256  # open HTTP connections, unless server.json says otherwise
ARRIVES = 20.0  # seconds a request may take to arrive, its body at SLOWEST not counted, unless server.json says otherwise
SLOWEST = 16 << 10  # bytes of a body that have to come in a second
STALLED = 60.0  # seconds after which an answer of which the client takes nothing is given up
PIECE = 1 << 18  # bytes of an answer that are sent at a time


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


def as_json(body: Any) -> str:
    """The body of an answer. A client that meets a NaN in it can read none of it, so no value of a row may put one there."""
    try:
        return json.dumps(body, ensure_ascii=False, allow_nan=False, default=to_json)
    except ValueError:
        return json.dumps(_spelled(body), ensure_ascii=False, allow_nan=False, default=to_json)


def _spelled(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, dict):
        return {k: _spelled(v) for k, v in value.items()}
    return [_spelled(v) for v in value] if isinstance(value, (list, tuple)) else value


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

    def next(self, user: str, wait: float, gone: Callable[[], bool] = lambda: False) -> Batch | None:
        """The next changes for one of the user's devices, waited for. A device that is `gone` by the time they come does not
        get them: they stay for the one that asks next, as a device does that has started again."""
        deadline = time.monotonic() + wait
        with self.cv:
            while True:
                self.seen[user] = time.time()
                if self.queued[user]:
                    return None if gone() else self.queued[user].popleft()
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


# ── what changed ─────────────────────────────────────────────────────────────────────────────────────────────────
class Changes:
    """The commits that wrote a table, numbered (module docstring, Changes). The numbers go up from the milliseconds of
    the server's start, so a number that an earlier run gave out is lower than any of this one's and is known to be old."""

    def __init__(self, kept: int = CHANGES_KEPT):
        self.cv = threading.Condition()
        self.seq = self.floor = int(time.time() * 1000)  # floor: every change after it is kept
        self.kept: collections.deque[tuple[dict[str, Any], str | None]] = collections.deque()  # each with its user
        self.most = kept

    def add(self, tables: list[str], source: str | None, user: str | None = None) -> None:
        with self.cv:
            self.seq += 1
            self.kept.append(({"seq": self.seq, "tables": tables, "source": source}, user))
            if len(self.kept) > self.most:
                self.floor = self.kept.popleft()[0]["seq"]
            self.cv.notify_all()

    def since(self, user: str, seq: int | None, wait: float) -> dict[str, Any]:
        deadline = time.monotonic() + wait
        with self.cv:
            while seq == self.seq and (left := deadline - time.monotonic()) > 0:
                self.cv.wait(left)
            if seq is None:
                return {"seq": self.seq, "changes": []}
            if not self.floor <= seq <= self.seq:
                return {"seq": self.seq, "changes": [], "reset": True}
            return {"seq": self.seq, "changes": [
                change if by in (None, user) else {**change, "source": None}
                for change, by in self.kept if change["seq"] > seq]}


# ── files ────────────────────────────────────────────────────────────────────────────────────────────────────────
_TYPES = mimetypes.MimeTypes()  # Python's own table: the machine's /etc/mime.types does not change what is sent
for _ext, _type in ((".epub", "application/epub+zip"), (".xhtml", "application/xhtml+xml"), (".webp", "image/webp"),
                    (".avif", "image/avif"), (".md", "text/markdown"), (".opus", "audio/ogg"), (".m4a", "audio/mp4")):
    _TYPES.add_type(_type, _ext)


def content_type(name: str) -> str:
    """The Content-Type of a file of that name. HTML and XML say their own encoding, which a charset here would
    override; other text is sent as UTF-8."""
    kind, encoding = _TYPES.guess_type(name)
    if encoding is not None:
        return "application/gzip" if encoding == "gzip" else "application/octet-stream"
    if kind is None:
        return "application/octet-stream"
    return f"{kind}; charset=utf-8" if kind.startswith("text/") and not scripted(kind) else kind


def scripted(kind: str) -> bool:
    """Whether a browser may run a script that a file of that type holds."""
    return kind == "text/html" or kind.endswith(("/xml", "+xml"))


def byte_range(header: str, size: int) -> tuple[int, int] | None:
    """The first and last byte that a Range header asks for of a file of `size` bytes; None for a header that is to be
    ignored (another unit, several ranges, not a range). ValueError when the file has none of those bytes."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.replace(" ", ""))
    if m is None or not (m[1] or m[2]):
        return None
    if not m[1]:  # the last bytes
        first, last = max(0, size - int(m[2])), size - 1
    else:
        first, last = int(m[1]), min(int(m[2] or size), size - 1)
        if m[2] and int(m[2]) < first:
            return None
    if first > last:
        raise ValueError(f"no bytes {header} in {size}")
    return first, last


# ── the agents' sessions and the batches' connections ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Login:
    """On whose login role a request runs, `user`, and whose token it brought, `by`: another one's when that one acts for this one."""
    user: str
    by: str

    def noted(self) -> dict[str, str]:
        """Both for the request log."""
        return {"user": self.user, **({"by": self.by} if self.by != self.user else {})}


@dataclass
class Session:
    iface: AgentInterface
    lock: threading.Lock = field(default_factory=threading.Lock)
    last: float = field(default_factory=time.monotonic)


class Pool:
    """The connections of one user's batches, each an AgentInterface that is lent to one request at a time, `size` at
    most; a request beyond that waits for one. Those that have been lent for TAKES_LONG do not count, up to as many again, so
    that a few long reads do not keep everything else waiting. The one given back last is lent first, so those only a busy
    moment needed stay unused after it, and the reaper closes them."""

    def __init__(self, make: Callable[[], AgentInterface], size: int):
        self.make, self.size = make, size
        self.cv = threading.Condition()
        self.free: list[tuple[AgentInterface, float]] = []  # each with when it was given back
        self.lent: dict[AgentInterface, float] = {}  # each with when it was lent
        self.count = 0  # the free ones, the lent ones and those being made

    @contextlib.contextmanager
    def lend(self) -> Iterator[AgentInterface]:
        iface = self._take()
        self.lent[iface] = time.monotonic()
        try:
            yield iface
        finally:
            del self.lent[iface]
            self._give(iface)

    def _full(self) -> bool:
        now = time.monotonic()
        long = sum(now - since > TAKES_LONG for since in list(self.lent.values()))
        return self.count - min(long, self.size) >= self.size

    def _take(self) -> AgentInterface:
        deadline = time.monotonic() + POOL_WAIT
        while True:
            with self.cv:
                while not self.free and self._full():
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise SQLError(f"this user's {self.size} connections were all busy for {POOL_WAIT:g} s: send "
                                       "the request again")
                    self.cv.wait(min(left, TAKES_LONG / 4))
                iface = self.free.pop()[0] if self.free else None
                if iface is None:
                    self.count += 1
            if iface is None:
                try:
                    return self.make()
                except BaseException:
                    self._forget()
                    raise
            if iface.alive():
                return iface
            self._drop(iface)

    def _give(self, iface: AgentInterface) -> None:
        if not iface.idle:  # broken, or left halfway
            self._drop(iface)
            return
        with self.cv:
            self.free.append((iface, time.monotonic()))
            self.cv.notify()

    def _forget(self) -> None:
        with self.cv:
            self.count -= 1
            self.cv.notify()

    def _drop(self, iface: AgentInterface) -> None:
        self._forget()
        close(iface)

    def reap(self, idle: float) -> None:
        """Close the connections unused for `idle` seconds."""
        now = time.monotonic()
        with self.cv:
            old = [iface for iface, given in self.free if now - given >= idle]
            self.free = [(iface, given) for iface, given in self.free if now - given < idle]
        for iface in old:
            self._drop(iface)


def close(iface: AgentInterface) -> None:
    try:
        iface.close()
    except Exception:  # noqa: BLE001 - a broken connection is closed all the same
        pass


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
        self.max_body = int(conf.get("max_body") or MAX_BODY)
        self.max_sessions = int(conf.get("max_sessions") or MAX_SESSIONS)
        self.pool_size = int(conf.get("pool") or POOL)
        self.max_connections = int(conf.get("connections") or CONNECTIONS)
        self.arrives = float(conf.get("arrives") or ARRIVES)
        self.connections: Callable[[], int] = lambda: 0  # how many are open now (make_server)
        self.files_root, self.file_functions = self._files(conf.get("files"))
        self.acts_for = self._acts_for(conf.get("acts_for"))
        self.made: set[str] = set()  # the users who have got a login role here (_make_login)
        self.making = threading.Lock()
        self.hub = DeviceHub(self.device_wait)
        self.changes = Changes()
        self.turns = Turns()
        self.followed = device_tables(self.schema)
        self.rules_sha = hashlib.sha256(Path(conf["rules"]).read_bytes()).hexdigest()
        self.trace_sink: tracing.Sink | None = None
        if conf.get("trace"):
            self.trace_sink = tracing.Sink(conf["trace"], documentation=conf.get("documentation"))
            self.trace_sink.bind(self.schema, self.rules)
        self.sessions: dict[tuple[Login, str], Session] = {}
        self.pools: dict[tuple[Login, bool], Pool] = {}  # by login, and whether for the batches that only read
        self.sessions_lock = threading.Lock()  # guards both
        self.log_lock = threading.Lock()
        self.stop = threading.Event()
        self.started = time.time()
        self.rolled_back_at_start = self._roll_back_prepared()
        self._find_broken()
        self.workers: list[server_worker.Worker] = []
        self.stopped: dict[str, str] = {}  # the functions of a worker that stopped -> why
        self.worker_state = self._make_workers()
        self.worker_threads = [threading.Thread(target=self._serve_worker, args=(w,), name="exoapp-worker", daemon=True)
                               for w in self.workers]
        for t in self.worker_threads:
            t.start()
        threading.Thread(target=self._reap, name="exoapp-reaper", daemon=True).start()
        threading.Thread(target=self._keep_the_way_free, name="exoapp-way", daemon=True).start()

    # the pieces
    def conninfo(self, user: str | None = None) -> str:
        kw: dict[str, Any] = {"dbname": self.db["dbname"]}
        if user is not None:
            kw["user"] = pg.role_name(self.schema.name, user)
            if self.db.get("user_password"):  # a server that trusts local logins (a test's) needs none
                kw["password"] = self.db["user_password"]
        return self._make_conninfo(self.db["admin"], **kw)

    def _files(self, files: dict[str, Any] | None) -> tuple[Path | None, list[str]]:
        """What server.json's `files` says: the folder and the SQL functions of the state spec that name files in it."""
        if not files:
            return None, []
        if not isinstance(files, dict) or not files.get("root"):
            raise SystemExit('files is {"root": "<folder>", "functions": ["<SQL function>", ...]}')
        known = {i.name for i in self.schema.app_code if i.side == "sql"}
        names = [str(f) for f in files.get("functions") or []]
        if unknown := [f for f in names if f not in known]:
            raise SystemExit(f"files.functions: {', '.join(unknown)} is not an SQL function of the state spec")
        return Path(files["root"]).expanduser().resolve(), names

    def _acts_for(self, name: str | None) -> str | None:
        """What server.json's `acts_for` says: an SQL function of the state spec."""
        if name and not any(i.name == name and i.side == "sql" for i in self.schema.app_code):
            raise SystemExit(f"acts_for: {name} is not an SQL function of the state spec")
        return name or None

    def login(self, by: str, other: str | None) -> Login:
        """The login a request runs on: that of its token's user, or that of `other`, for whom the state lets this user act
        (module docstring, Acting for another). SQLError when it does not."""
        if other is None:
            return Login(by, by)
        if self.acts_for is None:
            raise SQLError("in this app nobody acts for another user")
        [[row]] = self._lent(Login(by, by), [(f"SELECT {pg.ident(self.schema.name)}.{pg.ident(self.acts_for)}(x.v) AS may, x.v::text AS who "
                                              f"FROM (SELECT CAST(%s AS {self.rules.me_type}) AS v) x", [other])])
        if not row["may"]:
            raise SQLError(f"you may not act for the user {other}")
        who = Login(row["who"], by)
        if who.user != by:
            self._make_login(who.user)
            self._let_go(who)
        return who

    def _make_login(self, user: str) -> None:
        """The login role of a user whom the state has had for a short while only."""
        import psycopg

        with self.making:
            if user not in self.made:
                with psycopg.connect(self.conninfo(), autocommit=True) as c:
                    c.execute(pg.user_sql(self.schema.name, user, password=self.db.get("user_password")))
                self.made.add(user)

    def _roll_back_prepared(self) -> list[str]:
        """Roll back what a previous run of this server left prepared (module docstring, The device side)."""
        import psycopg

        gone: list[str] = []
        with psycopg.connect(self.conninfo(), autocommit=True) as c:
            for (gid,) in c.execute("SELECT gid FROM pg_prepared_xacts WHERE database = current_database() "
                                    "AND starts_with(gid, 'exoapp_')").fetchall():
                c.execute(f"ROLLBACK PREPARED {pg.literal(gid)}")
                gone.append(gid)
        return gone

    def _find_broken(self) -> None:
        """Have the database look again for the state constraints that rows loaded past the checks may break: a commit that
        need not takes a fraction of the time (narrow.py). It is no more than that, so another's work beside it may win."""
        import psycopg

        with psycopg.connect(self.conninfo(), autocommit=True) as c:
            if c.execute("SELECT to_regprocedure('exoapp_sys.find_broken()')").fetchone()[0] is None:
                return  # an app state that an earlier version of the framework built
            with contextlib.suppress(psycopg.errors.SerializationFailure), c.transaction():
                c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
                c.execute("SELECT exoapp_sys.find_broken()")

    def _make_workers(self) -> dict[str, Any]:
        """The workers of the state spec's server functions, if it has any with a body; what /health says of them."""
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
        self.workers = [server_worker.Worker(self.conninfo(), self.schema, some, base=w.get("base"), role=w.get("role"),
                                             name=f"{self.schema.name}-server", trace=self.trace_sink,
                                             changed=self.changes.add, turns=self.turns)
                        for some in ([bindings] if w.get("one") else server_worker.by_queue(bindings))]
        return {"running": True, "functions": functions}

    def _serve_worker(self, worker: server_worker.Worker) -> None:
        functions = ", ".join(b.function for b in worker.bindings)
        try:
            worker.serve(self.stop, poll=30.0, told=lambda lost: self.record(
                {"kind": "worker", "functions": functions, "ok": lost is None, **({"error": lost} if lost else {})}))
        except Exception as e:  # noqa: BLE001 - the server keeps serving the agent; /health says the worker stopped
            if self.stop.is_set():
                return  # shutdown closed the worker's connection under it
            self.stopped[functions] = f"{type(e).__name__}: {e}"
            self.record({"kind": "worker", "functions": functions, "ok": False, "error": self.stopped[functions]})
        finally:
            worker.close()

    def _reap(self) -> None:
        while not self.stop.wait(REAP_EVERY):
            now = time.monotonic()
            with self.sessions_lock:
                old = [k for k, s in self.sessions.items() if now - s.last > self.idle and not s.lock.locked()]
                gone = [self.sessions.pop(k) for k in old]
                pools = list(self.pools.values())
            for s in gone:
                close(s.iface)
            for pool in pools:
                pool.reap(self.idle)

    # who is in the way: each of these sessions whose transaction has written, how many writing transactions have begun since,
    # and how long something has waited for it
    _IN_THE_WAY = """SELECT a.pid, a.backend_xid::text, age(a.backend_xid),
          (SELECT coalesce(max(extract(epoch FROM clock_timestamp() - l.waitstart)), 0)::float8 FROM pg_locks l
            WHERE NOT l.granted AND a.pid = ANY (pg_blocking_pids(l.pid)))
        FROM pg_stat_activity a WHERE a.pid = ANY (%s) AND a.backend_xid IS NOT NULL"""

    def _keep_the_way_free(self) -> None:
        """Undo the agents' transactions that are in the way of others (module docstring, What a save waits for)."""
        import psycopg

        conn = None
        while not self.stop.wait(LOOK_EVERY):
            with self.sessions_lock:
                open_ = {s.iface.conn.info.backend_pid: s for s in self.sessions.values() if s.iface.open and not s.iface.conn.closed}
            if not open_:
                continue
            try:
                conn = conn or psycopg.connect(self.conninfo(), autocommit=True)
                for pid, xid, behind, waits in conn.execute(self._IN_THE_WAY, [list(open_)]).fetchall():
                    why = ("something else that was to be saved waited for a row that this one had changed" if waits >= GIVES_WAY else
                           f"more than {BEHIND} others were saved since it had begun to write" if behind > BEHIND else None)
                    if why is not None:
                        self._out_of_the_way(open_[pid], why, conn, pid, xid)
            except psycopg.Error:  # the database is away: again with the next look
                with contextlib.suppress(Exception):
                    conn.close()
                conn = None

    def _out_of_the_way(self, s: Session, why: str, conn: Any, pid: int, xid: str) -> None:
        if s.lock.acquire(blocking=False):  # it thinks
            try:
                if s.iface.open and s.iface.conn.info.backend_pid == pid:
                    s.iface.give_way(why)
            finally:
                s.lock.release()
        else:  # a statement of it runs
            s.iface.shall_give_way = why
            conn.execute("SELECT pg_cancel_backend(pid) FROM pg_stat_activity WHERE pid = %s AND backend_xid::text = %s AND state = 'active'",
                         [pid, xid])
        self.record({"kind": "gave way", "why": why})

    def record(self, entry: dict[str, Any]) -> None:
        path = self.conf.get("log")
        if not path:
            return
        line = json.dumps({"t": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"), **entry},
                          ensure_ascii=False, default=to_json)
        with self.log_lock, open(path, "a", encoding="utf-8", errors="backslashreplace") as f:  # a client's text may hold anything
            f.write(line + "\n")

    def _interface(self, who: Login, name: str) -> AgentInterface:
        """A new interface on a connection of its own, waited for when the database does not answer."""
        import psycopg

        deadline, wait = time.monotonic() + CONNECT_WAIT, 0.1
        while True:
            try:
                iface = AgentInterface(self.conninfo(who.user), self.schema, self.rules,
                                       device=self.hub.callback(who.user) if self.followed else None,
                                       device_wait=self.device_wait if self.followed else None,
                                       trace=self.trace_sink.context(who.user, name) if self.trace_sink else None,
                                       changed=lambda tables, source: self.changes.add(tables, source, who.by), turns=self.turns)
                iface.conn.execute(f"SET statement_timeout = {round(1000 * LONGEST)}")
                return iface
            except psycopg.OperationalError:
                if self.stop.is_set() or time.monotonic() + wait > deadline:
                    raise
            time.sleep(wait)
            wait *= 2

    def _let_go(self, who: Login) -> None:
        """Close the idle connections of those for whom this user has acted before this one, but for the last few."""
        last: dict[Login, float] = {}  # when each was used last
        with self.sessions_lock:
            for (w, _), s in self.sessions.items():
                last[w] = max(last.get(w, 0.0), math.inf if s.lock.locked() or s.iface.open else s.last)
            for (w, _), pool in self.pools.items():
                last[w] = max([last.get(w, 0.0), math.inf if pool.lent else 0.0, *(given for _, given in pool.free)])
            others = sorted((w for w in last if w.by == who.by != w.user and w != who), key=lambda w: last[w], reverse=True)
            old = {w for w in others[ACTED_FOR - 1:] if last[w] < math.inf}
            gone = [self.sessions.pop(k) for k in list(self.sessions) if k[0] in old]
            pools = [pool for (w, _), pool in self.pools.items() if w in old]
        for s in gone:
            close(s.iface)
        for pool in pools:
            pool.reap(0)

    def session(self, who: Login, name: str) -> Session:
        key = (who, name)
        with self.sessions_lock:
            s = self.sessions.get(key)
            if s is not None:
                return s
            if sum(1 for w, _ in self.sessions if w.by == who.by) >= self.max_sessions:
                raise SQLError(f"this user has {self.max_sessions} open sessions: finish one (COMMIT or ROLLBACK, then "
                               "stop sending to it) or reuse one")
        iface = self._interface(who, name)
        with self.sessions_lock:
            s = self.sessions.setdefault(key, Session(iface))
        if s.iface is not iface:
            close(iface)
        return s

    def pool(self, who: Login, reads: bool = False) -> Pool:
        with self.sessions_lock:
            if (who, reads) not in self.pools:
                self.pools[who, reads] = Pool(lambda: self._interface(who, "batch"), self.pool_size)
            return self.pools[who, reads]

    def _lent(self, who: Login, statements: list[tuple[Any, Any]], rollback: bool = False,
              source: str | None = None) -> list[Any]:
        """The results of a batch on a connection of the user's pool, run once more on another one when the database ended
        the first before the batch was to commit."""
        reads = all(isinstance(sql, str) and only_reads(sql) for sql, _ in statements)
        for last in (False, True):
            with self.pool(who, reads).lend() as iface:
                iface.source = source
                try:
                    return iface.batch(statements, rollback=rollback)
                except Exception:
                    if last or iface.committing or not iface.conn.closed:
                        raise
                finally:
                    iface.calls.clear()  # the request log keeps them
        raise AssertionError  # not reached

    # what the requests do
    def batch(self, who: Login, statements: list[tuple[Any, Any]], *, rollback: bool = False,
              source: str | None = None) -> dict[str, Any]:
        """The statements in one transaction, on a connection of the user's pool (module docstring, The GUI side)."""
        started = time.monotonic()
        entry: dict[str, Any] = {"kind": "batch", **who.noted(), "source": source, "sql": [
            s[:LOGGED_SQL] if isinstance(s, str) else s for s, _ in statements], "rollback": rollback}
        try:
            results = self._lent(who, statements, rollback, source)
            out: dict[str, Any] = {"ok": True, "results": results}
            entry["rows"] = [len(r) if isinstance(r, list) else r for r in results]
        except SQLError as e:
            out = {"ok": False, "error": str(e), "at": e.at}
        except Exception as e:  # noqa: BLE001 - a lost connection, which the pool drops
            out = {"ok": False, "error": f"the server lost its connection to the database, or got none "
                                         f"({type(e).__name__}: {str(e).strip()}): a request that writes may have been "
                                         "committed, so read before you send it again", "at": None}
        entry.update(ok=out["ok"], ms=round(1000 * (time.monotonic() - started)))
        if not out["ok"]:
            entry.update(error=out["error"], at=out["at"])
        self.record(entry)
        return out

    def file(self, who: Login, function: str, argument: str) -> Path | None:
        """The file that one of the files.functions names for the argument, asked on this login; None when it names none,
        or one that is not a file under files.root. SQLError when the function fails."""
        if self.files_root is None or function not in self.file_functions:
            return None
        [[row]] = self._lent(who, [(f"SELECT {pg.ident(self.schema.name)}.{function}(%s) AS path", [argument])])
        if row["path"] is None:
            return None
        try:
            path = (self.files_root / str(row["path"])).resolve()
            return path if path.is_relative_to(self.files_root) and path.is_file() else None
        except (OSError, ValueError):  # a path no file system takes
            return None

    def sql(self, who: Login, body: dict[str, Any], source: str | None = None) -> dict[str, Any]:
        name = str(body.get("session") or "default")
        started = time.monotonic()
        entry: dict[str, Any] = {"kind": "sql", **who.noted(), "session": name, "sql": body.get("sql")}
        try:
            s = self.session(who, name)
            with s.lock:
                s.last = time.monotonic()
                try:
                    for last in (False, True):  # as _lent does for a batch
                        within = s.iface.open
                        if not within and not s.iface.alive():  # nothing of the session went with the connection
                            close(s.iface)
                            s.iface = self._interface(who, name)
                        s.iface.source = source or name
                        try:
                            result = s.iface.execute(body.get("sql"), body.get("params"))
                            break
                        except Exception:
                            if last or within or s.iface.committing or not s.iface.conn.closed:
                                raise
                finally:
                    s.iface.calls.clear()  # the request log keeps them
                    s.last = time.monotonic()
            out = {"ok": True, "result": result}
        except SQLError as e:
            out = {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001 - a lost connection: the session is dropped and the next one is new
            with self.sessions_lock:
                gone = self.sessions.pop((who, name), None)
            if gone is not None:
                close(gone.iface)
            out = {"ok": False, "error": f"the server lost this session, or could not open it ({type(e).__name__}: "
                                         f"{str(e).strip()}); anything not committed is gone, start again"}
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
            sessions, connections = len(self.sessions), sum(p.count for p in self.pools.values())
        worker = self.worker_state
        if self.stopped:
            worker = {**worker, "running": False, "stopped": "; ".join(f"{who}: {why}" for who, why in self.stopped.items())}
        elif lost := next((w.lost for w in self.workers if w.lost), None):
            worker = {**worker, "running": False, "waiting for the database": lost}
        out = {"app": self.schema.name, "schema": self.schema.sha256[:12],
               "rules": self.rules_sha[:12],
               "device follows": self.followed, "connections": self.connections(), "sessions": sessions, "batch connections": connections,
               "changes": self.changes.seq, "devices": self.hub.devices(),
               "worker": worker, "up_seconds": round(time.time() - self.started)}
        if self.trace_sink is not None:
            out["trace"] = str(self.trace_sink.path)
        return out

    def shutdown(self) -> None:
        self.stop.set()
        with self.sessions_lock:
            gone = list(self.sessions.values())
            self.sessions.clear()
            pools = list(self.pools.values())
        for s in gone:
            close(s.iface)
        for pool in pools:
            pool.reap(0)
        for worker in self.workers:
            with contextlib.suppress(Exception):
                worker.close()  # which ends its wait for work
        deadline = time.monotonic() + WORKER_ENDS
        for t in self.worker_threads:
            t.join(max(0.0, deadline - time.monotonic()))


# ── HTTP ─────────────────────────────────────────────────────────────────────────────────────────────────────────
class Arriving(io.RawIOBase):
    """The bytes that come on a connection; TimeoutError from `until` on (time.monotonic()), however slowly they drip."""

    def __init__(self, connection: socket.socket):
        self.connection, self.until = connection, 0.0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        left = self.until - time.monotonic()
        if left <= 0:
            raise TimeoutError("the request did not arrive in time")
        self.connection.settimeout(left)
        try:
            return self.connection.recv_into(buffer)
        finally:
            self.connection.settimeout(STALLED)


class Handler(BaseHTTPRequestHandler):
    app: App  # set on a subclass per server (make_server)
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # the head and the body go out in two writes; the second must not wait for an ACK
    unread = 0  # bytes of the request's body that are still on the connection
    known = False  # whether the request brought a token that counts

    def log_message(self, fmt: str, *args: Any) -> None:  # the app's own log has every request
        pass

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(STALLED)
        self.arriving = Arriving(self.connection)
        self.rfile.close()
        self.rfile = io.BufferedReader(self.arriving, 1 << 16)

    def handle_one_request(self) -> None:
        self.known, self.arriving.until = False, time.monotonic() + self.app.arrives
        self.server.waits(self.connection)
        super().handle_one_request()  # which closes the connection on a TimeoutError

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        length = self.headers.get("Content-Length") or "0"
        if self.headers.get("Transfer-Encoding") or not length.isdecimal():  # where the body ends is not known
            self.close_connection = True
            self._send(HTTPStatus.LENGTH_REQUIRED, {"error": "send the body with a Content-Length"})
            return False
        self.unread = int(length)
        return True

    def _send(self, status: int, body: Any | None = None) -> None:
        data = b"" if body is None else as_json(body).encode("utf-8")
        self._skip_body()
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            for at in range(0, len(data), PIECE):
                self.wfile.write(memoryview(data)[at:at + PIECE])

    def _skip_body(self) -> None:
        """What an answer given before the body was read (no token, too large) leaves on the connection is read and
        thrown away: the client is still sending it, and the next request starts after it. A body far beyond the limit,
        or of somebody without a token, is not waited for; the connection closes instead."""
        if not self.known:
            self.close_connection = True
            self.unread = min(self.unread, PIECE)
        if self.unread > 4 * self.app.max_body:
            self.close_connection = True
        else:
            while self.unread > 0 and (got := len(self.rfile.read(min(self.unread, 1 << 20)))):
                self.unread -= got
        self.unread = 0

    def _user(self, table: dict[str, str]) -> str | None:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        return table.get(token_hash(auth[len("Bearer "):].strip()))

    def _allowed(self, table: dict[str, str], kind: str) -> str | None:
        """The user the request's token speaks for; without one the request is answered here and None returned."""
        user = self._user(table)
        if user is None:
            self._send(HTTPStatus.UNAUTHORIZED, {"error": f"{kind} token is needed"})
            return None
        self.known = True
        self.arriving.until += self.unread / SLOWEST
        self.server.answers(self.connection)
        return user

    def _body(self, shape: str) -> dict[str, Any] | None:
        """The request's body, a JSON object; one that is not, or is too large, is answered here and None returned."""
        n, self.unread = self.unread, 0
        if n > self.app.max_body:
            self.unread = n
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": f"the body is {n} bytes, and this server takes "
                                                                      f"{self.app.max_body} (server.json, max_body)"})
            return None
        try:
            body = json.loads(self.rfile.read(n)) if n > 0 else None
        except (ValueError, UnicodeDecodeError):
            body = None
        if not isinstance(body, dict):
            self._send(HTTPStatus.BAD_REQUEST, {"error": f"send a JSON object: {shape}"})
            return None
        return body

    def _gone(self) -> bool:
        """Whether the client has closed the connection on which it waits for its answer."""
        said = select.poll()
        said.register(self.connection, select.POLLIN)
        try:
            return bool(said.poll(0)) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def _wait(self, query: dict[str, list[str]], default: float) -> float:
        try:
            return min(MAX_WAIT, max(0.0, float(query.get("wait", [default])[0])))
        except ValueError:
            return default

    def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/health":
            self._send(HTTPStatus.OK, self.app.health())
        elif url.path == "/device/next":
            if (user := self._allowed(self.app.device_tokens, "a device")) is None:
                return
            batch = self.app.hub.next(user, self._wait(query, 25.0), self._gone)
            if batch is None:
                self._send(HTTPStatus.NO_CONTENT)
                return
            self.app.record({"kind": "device-next", "user": user, "id": batch.id, "changes": len(batch.changes)})
            self._send(HTTPStatus.OK, {"id": batch.id, "changes": batch.changes})
        elif url.path == "/changes":
            if (user := self._allowed(self.app.agents, "an agent")) is None:
                return
            since = query.get("since", [None])[0]
            if since is not None and not re.fullmatch(r"\d{1,18}", since):
                self._send(HTTPStatus.BAD_REQUEST, {"error": "since is the number a change or an answer had as `seq`"})
                return
            self._send(HTTPStatus.OK, self.app.changes.since(user, None if since is None else int(since),
                                                             self._wait(query, 0.0)))
        elif url.path.startswith("/files/"):
            self._file(url.path)
        else:
            self._send(HTTPStatus.NOT_FOUND, {"error": f"no {url.path}"})

    def do_HEAD(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path.startswith("/files/"):
            self._file(path)
        else:
            self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "HEAD is for /files"})

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/sql":
            if (user := self._allowed(self.app.agents, "an agent")) is None:
                return
            body = self._body('{"sql": "...", "params": ...} or {"statements": [{"sql": "...", "params": ...}, ...]}')
            if body is None:
                return
            source = self.headers.get("X-Source") or None
            source = source and source[:200]
            other = self.headers.get("X-Acts-For")
            try:
                who = self.app.login(user, other)
            except Exception as e:  # noqa: BLE001 - the state says no, or the database does not answer
                why = str(e) if isinstance(e, SQLError) else f"the server got no connection to the database ({type(e).__name__}: {str(e).strip()})"
                self.app.record({"kind": "acts for", "user": user, "for": other, "ok": False, "error": why})
                self._send(HTTPStatus.OK, {"ok": False, "error": why, **({"at": None} if "statements" in body else {})})
                return
            if "statements" not in body:
                self._send(HTTPStatus.OK, self.app.sql(who, body, source))
                return
            statements, rollback = body["statements"], body.get("rollback") or False
            if not isinstance(statements, list) or not all(isinstance(x, dict) and "sql" in x for x in statements) \
                    or not isinstance(rollback, bool) or body.get("session") is not None:
                self._send(HTTPStatus.BAD_REQUEST, {"error": 'send {"statements": [{"sql": "...", "params": ...}, ...], '
                                                             '"rollback": true|false}, without a session'})
                return
            self._send(HTTPStatus.OK, self.app.batch(who, [(x["sql"], x.get("params")) for x in statements],
                                                     rollback=rollback, source=source))
        elif url.path == "/device/answer":
            if (user := self._allowed(self.app.device_tokens, "a device")) is None:
                return
            body = self._body('{"id": "...", "applied": true|false, "reason": ...}')
            if body is None:
                return
            if not isinstance(body.get("id"), str) or not isinstance(body.get("applied"), bool):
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
        else:
            self._send(HTTPStatus.NOT_FOUND, {"error": f"no {url.path}"})

    def _file(self, path: str) -> None:
        """GET and HEAD of /files/<function>/<argument> (module docstring, Files)."""
        if (user := self._allowed(self.app.agents, "an agent")) is None:
            return
        try:
            who = self.app.login(user, self.headers.get("X-Acts-For"))
        except SQLError as e:
            self._send(HTTPStatus.FORBIDDEN, {"error": str(e)})
            return
        function, _, argument = path.removeprefix("/files/").partition("/")
        try:
            found = self.app.file(who, function, unquote(argument, errors="strict")) if "/" not in argument else None
        except (SQLError, UnicodeDecodeError) as e:  # an argument the function does not take
            self._send(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return
        if found is None:
            self._send(HTTPStatus.NOT_FOUND, {"error": "no such file"})
            return
        try:
            f = open(found, "rb")
        except OSError:  # deleted since, or not readable by this process
            self._send(HTTPStatus.NOT_FOUND, {"error": "no such file"})
            return
        with f:
            stat = os.fstat(f.fileno())
            etag, modified = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"', email.utils.formatdate(stat.st_mtime, usegmt=True)
            first, last, status = 0, stat.st_size - 1, HTTPStatus.OK
            if self._unchanged(etag, stat.st_mtime):
                status = HTTPStatus.NOT_MODIFIED
            elif (wanted := self.headers.get("Range")) and self.headers.get("If-Range", etag) in (etag, modified):
                try:
                    if (span := byte_range(wanted, stat.st_size)) is not None:
                        (first, last), status = span, HTTPStatus.PARTIAL_CONTENT
                except ValueError:
                    status = HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE
            sent = last - first + 1 if status in (HTTPStatus.OK, HTTPStatus.PARTIAL_CONTENT) else 0
            self._skip_body()
            self.send_response(status)
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", modified)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, no-cache")  # a copy is asked about before each use
            if status == HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE:
                self.send_header("Content-Range", f"bytes */{stat.st_size}")
            elif status != HTTPStatus.NOT_MODIFIED:
                kind = content_type(found.name)
                self.send_header("Content-Type", kind)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(found.name, safe='')}")
                if scripted(kind):
                    self.send_header("Content-Security-Policy", "sandbox")
                if status == HTTPStatus.PARTIAL_CONTENT:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{stat.st_size}")
            if status != HTTPStatus.NOT_MODIFIED:
                self.send_header("Content-Length", str(sent))
            self.end_headers()
            if sent and self.command != "HEAD":
                self.connection.sendfile(f, first, sent)

    def _unchanged(self, etag: str, mtime: float) -> bool:
        """Whether the copy the client names in If-None-Match, or without it in If-Modified-Since, is the file."""
        if (tags := self.headers.get("If-None-Match")) is not None:
            return tags.strip() == "*" or etag in [t.strip().removeprefix("W/") for t in tags.split(",")]
        since = self.headers.get("If-Modified-Since")
        try:
            return since is not None and int(mtime) <= email.utils.parsedate_to_datetime(since).timestamp()
        except (TypeError, ValueError):
            return False


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # connections a page opens at once wait here, not at the client

    def __init__(self, address: tuple[str, int], handler: type[Handler], room: int):
        self.room = room
        self.open: dict[socket.socket, float | None] = {}  # since when each has waited for a request; None: it is being answered
        self.open_lock = threading.Lock()
        super().__init__(address, handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        with self.open_lock:
            gone = None
            if full := len(self.open) >= self.room:
                waiting = [(since, c) for c, since in self.open.items() if since is not None]
                gone = min(waiting, key=lambda w: w[0])[1] if waiting else None
            if gone is not None:
                del self.open[gone]
            if not full or gone is not None:
                self.open[request] = time.monotonic()
        if gone is not None:
            with contextlib.suppress(OSError):
                gone.shutdown(socket.SHUT_RDWR)  # its thread reads the end of it, and closes it
        elif full:
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def shutdown_request(self, request: Any) -> None:
        with self.open_lock:
            self.open.pop(request, None)
        super().shutdown_request(request)

    def waits(self, connection: socket.socket) -> None:
        self._mark(connection, time.monotonic())

    def answers(self, connection: socket.socket) -> None:
        self._mark(connection, None)

    def _mark(self, connection: socket.socket, since: float | None) -> None:
        with self.open_lock:
            if connection in self.open:
                self.open[connection] = since

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # a client that went away is not an error of ours
            super().handle_error(request, client_address)


def make_server(app: App, listen: str, port: int) -> Server:
    """The HTTP server of one app (port 0: any free port, as a test uses)."""
    httpd = Server((listen, port), type("AppHandler", (Handler,), {"app": app}), app.max_connections)
    app.connections = lambda: len(httpd.open)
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
