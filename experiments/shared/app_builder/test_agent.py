"""Step 4's agent for a port (README.md, section 옮기기; REQUIREMENTS.md §논문 서술, the two-processes line): the user's
agent that solves a case's request on the port, as an agent does on the deployed app. runtime_tester.run_twin calls it
for every case that carries a request.

How one request is solved. The port's copy of the case gets our app server (../exoapp/server.py, the code step 3
deploys) in this process, on a free loopback port, with a token for the case's user. The agent is a model call
(test_agent, claude-opus-5-5, effort in ../exoapp/llmcalls.py EFFORT) that gets the state documentation step 3
registered as its system prompt and, each turn, the request with every statement it sent so far and what came back.
It answers with the next statements, which this loop sends to the server's POST /sql in one session as the user, in
order, stopping at the first error; or it says it is done (with its answer to the user). The loop stops there, or after
MAX_TURNS turns. The server is stopped and nothing of it outlives the solve.

What the comparison takes. An agent tries, reads and is refused on the way; a refused INSERT still draws a number from
its sequence, so the agent's copy holds ids the app's copy does not (the twin compares rows by primary key). So the
agent solves on a copy of its own, and only what it committed (committed: the statements of transactions that ended
in a COMMIT that was taken, and taken statements outside a transaction) is run again, without the agent, on the copy
the twin compares; that is also what 4e's replay runs. For the ids the agent reads back to hold in that run again, the
agent's copy gives back the numbers a transaction that took no effect drew from its sequences (Sequences): a refused
statement outside a transaction, a ROLLBACK, a COMMIT that did not commit. Without it, a refused INSERT moved the
agent's copy one number ahead, the agent rightly used the id its next INSERT returned, and the run without the agent
made that row with the id before it, so a later statement naming the id failed there (wger 2.0's setting.update and
workoutlog.update, 2026-11-27, which 4e then counted as the agent's planning).
"""
from __future__ import annotations

import json
import re
import secrets
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from exoapp import llmcalls

MAX_TURNS = 15
SHOWN = 3000  # characters of one result the agent reads back


def system_text(title: str, documentation: str) -> str:
    return f"""You are the agent of one user of {title}. The user asks you, in their own words, to do something with \
their data in the app. You act only by sending SQL statements to the app's server as that user; the server checks \
each statement against the app's rules and answers with the rows it read or wrote, or with an error that says why.

Each turn, answer with one JSON object and nothing else:
{{"sql": ["<statement>", ...]}} sends the statements in order, one statement per string; sending stops at the \
first one that fails, and you see what each did.
{{"done": true, "answer": "<what you did, or why it cannot be done>"}} ends your work on the request.

Statements that must take effect together go between "BEGIN" and "COMMIT". When a statement inside a transaction \
fails, send "ROLLBACK" before trying again. Refer to a row by what the user gave it (a name, a date), never by an id \
you guess: read it first. Do only what the user asked.

The app's documentation for agents:

{documentation}"""


def prompt_text(request: str, history: list[dict[str, Any]]) -> str:
    sent = "\n".join(json.dumps(h, ensure_ascii=False, default=str) for h in history) or "(nothing yet)"
    return (f"The user's request:\n{request}\n\nWhat you sent so far and what came back, one statement per line:\n"
            f"{sent}\n\nYour next JSON object.")


def shown(result: Any) -> Any:
    text = json.dumps(result, ensure_ascii=False, default=str)
    return result if len(text) <= SHOWN else text[:SHOWN] + f"... ({len(text)} characters in all)"


# ── the server on a copy ────────────────────────────────────────────────────────────────────────────────────────────
class CopyServer:
    """Our app server over database `db`, in a thread of this process, for one user's agent token. With
    auto_device, a stand-in for the user's device answers every runtime change the server hands it as applied (step 4
    of an app built from user stories tests stories, not a device; story_tester.py)."""

    def __init__(self, *, admin: str, user_password: str | None, db: str, schema_path: Path, rules_path: Path,
                 user: str, device_wait: float | None, log: Path | None, auto_device: bool = False):
        from exoapp import server  # noqa: PLC0415 - needs psycopg, which only the run's machine has
        self.token = secrets.token_urlsafe(24)
        self.device_token = secrets.token_urlsafe(24) if auto_device else None
        self._stop = threading.Event()
        self._dir = tempfile.TemporaryDirectory(prefix="test-agent-")
        tokens = Path(self._dir.name) / "tokens.json"
        devices = {server.token_hash(self.device_token): user} if self.device_token else {}
        tokens.write_text(json.dumps({"agent": {server.token_hash(self.token): user}, "device": devices}),
                          encoding="utf-8")
        conf = {"app": "test", "db": {"admin": admin, "dbname": db, "user_password": user_password},
                "schema": str(schema_path), "rules": str(rules_path), "tokens": str(tokens),
                "device_wait": device_wait or 10, "idle": 3600, "bodies": None, "worker": {},
                "run_dir": None, "log": str(log) if log else None}
        self.app = server.App(conf)
        self.httpd = server.make_server(self.app, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self._thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.2},
                                        name="test-agent-server", daemon=True)
        self._thread.start()
        self._device = None
        if self.device_token:
            self._device = threading.Thread(target=self._applies, name="test-agent-device", daemon=True)
            self._device.start()

    def _applies(self) -> None:
        """The device stand-in: fetches the runtime changes of the user's COMMITs and answers each as applied."""
        auth = {"Authorization": f"Bearer {self.device_token}"}
        while not self._stop.is_set():
            try:
                with urllib.request.urlopen(urllib.request.Request(f"{self.url}/device/next?wait=2", headers=auth),
                                            timeout=10) as r:
                    if r.status != 200:
                        continue
                    batch = json.loads(r.read())
                body = json.dumps({"id": batch["id"], "applied": True, "reason": None}).encode()
                urllib.request.urlopen(urllib.request.Request(
                    f"{self.url}/device/answer", data=body, method="POST",
                    headers={**auth, "Content-Type": "application/json"}), timeout=10).close()
            except Exception:  # noqa: BLE001 - a dropped poll is tried again until the server stops
                self._stop.wait(0.2)

    def sql(self, statement: str, session: str = "agent") -> dict[str, Any]:
        body = json.dumps({"sql": statement, "session": session}).encode()
        req = urllib.request.Request(f"{self.url}/sql", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": f"HTTP {e.code}: {e.read()[:500].decode(errors='replace')}"}

    def close(self) -> None:
        self._stop.set()
        if self._device is not None:
            self._device.join(timeout=15)
        self.httpd.shutdown()
        self.app.shutdown()
        self.httpd.server_close()
        self._dir.cleanup()


# ── what was committed ──────────────────────────────────────────────────────────────────────────────────────────────
def _word(statement: str) -> str:
    words = statement.strip().rstrip(";").split()
    return " ".join(words[:2]).upper() if words else ""


def committed_pairs(statements: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """The statements that took effect, each with what it answered (committed() without the answers): a transaction's
    when its COMMIT was taken and none of its statements was refused, and a taken statement outside a transaction. A
    transaction the agent left open took no effect."""
    out: list[tuple[str, Any]] = []
    tx: list[tuple[str, Any]] | None = None
    failed = False
    for s in statements:
        w, taken = _word(s["sql"]), s["outcome"] == "taken"
        pair = (s["sql"], s.get("result"))
        if tx is None:
            if w in ("BEGIN", "START TRANSACTION", "BEGIN TRANSACTION", "BEGIN WORK") and taken:
                tx, failed = [pair], False
            elif taken and w.split(" ")[0] not in ("COMMIT", "END", "ROLLBACK", "ABORT"):
                out.append(pair)
            continue
        head = w.split(" ")[0]
        if head in ("COMMIT", "END"):
            if taken and not failed:
                out += tx + [pair]
            tx = None
        elif head in ("ROLLBACK", "ABORT") and "TO" not in w:
            tx = None
        else:
            tx.append(pair)
            failed = failed or not taken
    return out


def committed(statements: list[dict[str, Any]]) -> list[str]:
    """The statements that took effect (committed_pairs)."""
    return [sql for sql, _ in committed_pairs(statements)]


def transaction_step(open_tx: bool, statement: str, taken: bool) -> tuple[bool, bool]:
    """(whether a transaction is open after `statement`, whether the transaction it ended took no effect), read as
    committed() reads them: a refused statement outside a transaction, a ROLLBACK (not ROLLBACK TO a savepoint) and a
    COMMIT that was not taken end a transaction that took no effect."""
    w = _word(statement)
    head = w.split(" ")[0] if w else ""
    if not open_tx:
        if head in ("BEGIN", "START") and taken:
            return True, False
        return False, not taken
    if head in ("COMMIT", "END"):
        return False, not taken
    if head in ("ROLLBACK", "ABORT") and "TO" not in w:
        return False, True
    return True, False


class Sequences:
    """The sequences of the agent's copy, read before a transaction and set back when it takes no effect (the
    module's docstring). Only the agent writes to its copy while it solves, so a number drawn in a transaction that
    took no effect is used by no row."""

    def __init__(self, admin: str, db: str):
        import psycopg  # noqa: PLC0415 - only the run's machine has it
        from psycopg.conninfo import make_conninfo  # noqa: PLC0415
        self.conn = psycopg.connect(make_conninfo(admin, dbname=db), autocommit=True)

    def values(self) -> dict[str, tuple[int | None, int]]:
        """Each sequence's last value (None when it has handed out none) and its start."""
        rows = self.conn.execute("SELECT format('%I.%I', schemaname, sequencename), last_value, start_value "
                                 "FROM pg_sequences").fetchall()
        return {name: (last, start) for name, last, start in rows}

    def set_back(self, before: dict[str, tuple[int | None, int]]) -> None:
        now = self.values()
        for name, (last, start) in before.items():
            if now.get(name, (last, start))[0] == last:
                continue
            if last is None:
                self.conn.execute("SELECT setval(%s::regclass, %s, false)", (name, start))
            else:
                self.conn.execute("SELECT setval(%s::regclass, %s, true)", (name, last))

    def close(self) -> None:
        self.conn.close()


def wrote(statements: list[str]) -> bool:
    """Whether any of `statements` changes rows (a read alone leaves the copy as it was)."""
    reads = ("SELECT", "WITH", "BEGIN", "START", "COMMIT", "END", "SHOW", "EXPLAIN", "TABLE", "VALUES")
    writes = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE)\b", re.IGNORECASE)  # a WITH that writes in its parts
    return any(_word(s).split(" ")[0] not in reads or (_word(s).startswith("WITH") and writes.search(s))
               for s in statements)


# ── the agent ───────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class TestAgent:
    """Solves requests on copies of a port: `schema_path` and `rules_path` are what step 3 deployed, `documentation`
    the state documentation it registered."""
    title: str
    schema_path: Path
    rules_path: Path
    documentation: str
    call: llmcalls.Call = llmcalls.claude
    effort: str = field(default_factory=lambda: llmcalls.EFFORT["test_agent"])
    max_turns: int = MAX_TURNS
    device_wait: float | None = None
    log_dir: Path | None = None
    auto_device: bool = False  # CopyServer's device stand-in (story tests); a port's twin run has no device

    def system(self) -> str:
        return system_text(self.title, self.documentation)

    def solve(self, *, admin: str, user_password: str | None, db: str, user: str, request: str,
              name: str) -> dict[str, Any]:
        """The agent's work on `request` as `user` on database `db`: every statement it sent with what came back,
        its answer, its turns and calls, and what it committed."""
        log = self.log_dir / f"{name}.server.jsonl" if self.log_dir else None
        srv = CopyServer(admin=admin, user_password=user_password, db=db, schema_path=self.schema_path,
                         rules_path=self.rules_path, user=user, device_wait=self.device_wait, log=log,
                         auto_device=self.auto_device)
        system = self.system()
        history: list[dict[str, Any]] = []
        calls: list[dict[str, Any]] = []
        answer, ended = None, "turns"
        seqs, open_tx, before = None, False, {}
        try:
            seqs = Sequences(admin, db)
            for _ in range(self.max_turns):
                prompt = prompt_text(request, history)
                try:
                    text, meta = self.call(prompt, system, self.effort)
                except Exception as e:  # noqa: BLE001 - a failed call ends the solve; the run records it
                    calls.append({"error": f"{type(e).__name__}: {e}"})
                    ended = "call failed"
                    break
                calls.append({k: (meta or {}).get(k) for k in ("effort", "cost_usd", "seconds", "usage", "commit",
                                                               "claude_version")}
                             | {"prompt_sha256": llmcalls.sha256(prompt), "system_sha256": llmcalls.sha256(system)})
                try:
                    move = llmcalls.parse_json(text)
                except Exception as e:  # noqa: BLE001 - told so, it answers again
                    history.append({"note": f"your last answer was not one JSON object ({e}); answer again"})
                    continue
                if isinstance(move, dict) and move.get("done"):
                    answer, ended = move.get("answer"), "done"
                    break
                sql = move.get("sql") if isinstance(move, dict) else None
                if isinstance(sql, str):
                    sql = [sql]
                if not isinstance(sql, list) or not sql or not all(isinstance(s, str) and s.strip() for s in sql):
                    history.append({"note": 'answer {"sql": [...]} or {"done": true, "answer": "..."}'})
                    continue
                for s in sql:
                    if not open_tx:
                        before = seqs.values()
                    out = srv.sql(s)
                    open_tx, no_effect = transaction_step(open_tx, s, bool(out.get("ok")))
                    if no_effect:
                        seqs.set_back(before)
                    if out.get("ok"):
                        history.append({"sql": s, "outcome": "taken", "result": shown(out.get("result"))})
                    else:
                        history.append({"sql": s, "outcome": "refused", "error": str(out.get("error"))[:1500]})
                        break
        finally:
            if seqs is not None:
                seqs.close()
            srv.close()
        statements = [h for h in history if "sql" in h]
        return {"statements": statements, "answer": answer, "ended": ended, "turns": len(calls), "calls": calls,
                "committed": committed(statements),
                "committed_results": [result for _, result in committed_pairs(statements)]}
