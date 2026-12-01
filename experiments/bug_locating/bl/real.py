"""The Backend on PostgreSQL (casablanca): versions of a ported app built over its own tables the way the app builder's
step 3 and step 4 build them (../../shared/exoapp/pg.py emit over a copy of the app's database, the agent interface of
../../shared/exoapp/agent_interface.py as each user). Run it on casablanca, with psycopg.

A *start state* is a database that holds only the app's own tables and data (the raw template, or a snapshot made by
snapshot_after); our app state is built over a copy of it for each version. A built copy of a version is kept (keyed by
what makes the version, and the start state) and copied again for each replay, with the clock stopped at the request's
time and the user's login settings made again (runtime_tester.prepare_copy).

examples_pass and retranslate run the app builder's step 2 (../../shared/app_builder/rule_checker.py) on a state spec of
their own in a work folder: the version's spec and translated rules, the rule's examples, the app's database setup.
Their model calls are the app builder's, in its own calls.jsonl, which is copied to ours.

A replay of a version whose state spec has `· server` functions runs them after the statements, as the deployed
server's worker does (_drain), so the end state holds what they wrote back; a version whose server functions cannot be
bound does not build (_bindings).

The device a runtime table's COMMIT waits for is a stand-in that applies every change; an app with runtime tables the
experiment studies (state-code link bugs on device code) needs a device of its own, which this does not have."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from . import common
from .version import Version

SHARED = common.SHARED
for p in (SHARED / "app_builder", SHARED, common.EXPERIMENTS / "story_success" / "harness"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

CANCEL_TEXT = (("serialization_failure", "Another transaction ran at the same time"), ("deadlock", "deadlock"),
               ("timeout", "did not answer"))
RIVAL_LOCK_TIMEOUT = "3s"  # a concurrency bug's rival transaction (replay's `rival`) waits no longer for a row lock


def _error_kind(text: str) -> str | None:
    return next((k for k, needle in CANCEL_TEXT if needle.lower() in text.lower()), None)


def shown(result: Any, limit: int = 1500) -> str:
    """What a statement gave back, as one text: the rows (sorted keys), cut at `limit` characters with the hash of the
    whole, so two runs' results compare by content and the agent reads them."""
    text = json.dumps(result, default=str, sort_keys=True, ensure_ascii=False)
    if len(text) <= limit:
        return text
    return text[:limit] + f"... ({len(text)} characters, sha256 {common.sha256_text(text)[:12]})"


class RealBackend:
    def __init__(self, app_json: Path, three: Path, *, port: int, password_file: Path, template: str,
                 examples: Path | None, out: Path, now: str = "2026-01-05T10:00:00", user: str | None = None):
        import runtime_tester as RT  # noqa: PLC0415
        from exoapp import pg, schema as S  # noqa: PLC0415
        self.RT, self.pg, self.S = RT, pg, S
        self.app_json = Path(app_json).resolve()
        self.d = json.loads(self.app_json.read_text(encoding="utf-8"))
        dep = self.d["deploy"]
        self.three, self.template, self.out, self.now = Path(three), template, Path(out), now
        self.examples = examples
        self.app = self.d["name"]
        self.prefix, self.title = self.d["prefix"], self.d.get("title") or self.d["name"]
        self.base, self.owner = dep.get("base", "public"), dep["owner"]
        self.users = [str(u) for u in dep["users"]]
        self.user = str(user or self.users[0])
        self.device_wait = dep.get("device_wait", 10)
        self.bodies = (self.app_json.parent / dep["bodies"]) if dep.get("bodies") else None
        self.rule_checker = self.d.get("rule_checker") or {}
        self.port, self.password_file = port, Path(os.path.expanduser(str(password_file)))  # HarnessSolver's cluster
        password = self.password_file.read_text().strip()
        self.admin = f"host=127.0.0.1 port={port} user=postgres password={password} dbname=postgres"
        self.dsn = f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"
        self.cluster = RT.Cluster(self.admin, user_password=RT.users_password(password))
        self.parsed: dict[str, tuple[Any, Any]] = {}
        self.built: dict[tuple[str, str], str] = {}
        self.dbs: list[str] = []
        self.hashes: dict[str, str] = {}
        self.llm_calls = 0
        import threading  # noqa: PLC0415
        self.build_lock = threading.RLock()
        self.bodies_loaded: dict[str, Any] = {}  # _bindings: the server-side bodies of each library, loaded once

    # ── versions ────────────────────────────────────────────────────────────────────────────────────────────────
    def clean(self) -> Version:
        library = {}
        if self.bodies and self.bodies.is_dir():
            library = {p.name: p.read_text(encoding="utf-8") for p in sorted(self.bodies.glob("*")) if p.is_file()}
        v = Version("clean", (self.three / "schema.md").read_text(encoding="utf-8"),
                    json.loads((self.three / "rules.compiled.json").read_text(encoding="utf-8")), {}, library,
                    self.template, {"app": self.app})
        v.doc = self.render_doc(v)
        return v

    def _parsed(self, v: Version) -> tuple[Any, Any]:
        key = common.sha256_text(v.schema + common.canonical(v.rules))
        if key not in self.parsed:
            self.parsed[key] = (self.S.parse(v.schema), self.pg.load_rules(json.loads(json.dumps(v.rules))))
        return self.parsed[key]

    def _new_db(self, template: str, prefix: str) -> str:
        name = f"bl_{prefix}_{uuid.uuid4().hex[:10]}"
        self.cluster.copy(template, name)
        self.dbs.append(name)
        return name

    def _start_db(self, v: Version, initial: str | None, trace: bool = False) -> str:
        """The version's app state built over a copy of the start state, kept for replays. With trace the state is
        built with pg.emit(trace=True), what the server's trace needs (../../shared/exoapp/README.md, section trace)."""
        raw = initial or v.initial or self.template
        key = (v.digest() + ("+trace" if trace else ""), raw)
        with self.build_lock:  # step 2's workers share the backend: each version is built once
            return self._build(v, raw, key, trace)

    def _build(self, v: Version, raw: str, key: tuple[str, str], trace: bool) -> str:
        if key not in self.built:
            schema, rules = self._parsed(v)
            db = self._new_db(raw, "built")
            if trace:
                with self.cluster.connect(db) as c:
                    c.execute(self.pg.emit(schema, rules, base=self.base, create=False, owner=self.owner, trace=True))
                    for u in sorted(set(self.users)):
                        c.execute(self.pg.user_sql(schema.name, u, password=self.cluster.user_password))
            else:
                self.RT.build_port(self.cluster, db, schema, rules, base=self.base, owner=self.owner,
                                   users=self.users)
            self.built[key] = db
        return self.built[key]

    def render_doc(self, version: Version) -> dict[str, Any]:
        from exoapp import agent_description as AD  # noqa: PLC0415
        import deploy  # noqa: PLC0415
        schema, rules = self._parsed(version)
        db = self._start_db(version, version.initial or self.template)
        with self.cluster.connect(db) as c:
            types = deploy.column_types(c, self.prefix)
        usage = "\n".join(AD.usage(schema, typed=bool(types)))
        functions = [i for i in schema.app_code if i.side == "sql"]
        if functions:
            usage += "\n\nSQL functions you may call in a statement:\n" + "\n".join(
                f"- `{i.name}({', '.join(i.args or [])})`: {i.text.clean}" for i in functions)
        if schema.skills:
            usage += "\n\nSkills (steps saved from earlier requests):\n" + "\n".join(
                f"- `{k.name}({', '.join(k.args)})`: {k.text.clean}" for k in schema.skills)
        tables = [{"name": t.qualified, "summary": t.one_line.clean if t.one_line is not None and t.one_line.clean else "",
                   "doc": "\n".join(AD.table_section(schema, t, rules, types.get(t.name)))} for t in schema.tables]
        # the same documentation as one Markdown text in the framework's own layout (agent_description.describe), the
        # form the debugging process compares with the state spec
        return {"usage": usage, "tables": tables, "markdown": AD.describe(schema, rules, types)}

    # ── running statements ──────────────────────────────────────────────────────────────────────────────────────
    def _hash(self, db: str) -> str:
        import capture  # noqa: PLC0415
        return common.sha256_text(common.canonical(capture.table_hashes(self.cluster, db, self.base)))

    def _device(self, changes: list[dict[str, Any]]) -> tuple[bool, str | None]:
        return True, None

    def _iface(self, v: Version, db: str, user: str, trace: Any = None):
        from exoapp.agent_interface import AgentInterface  # noqa: PLC0415
        schema, rules = self._parsed(v)
        info = self.cluster.conninfo(db, user=self.pg.role_name(schema.name, user))
        return AgentInterface(info, schema, rules, device=self._device, device_wait=self.device_wait, trace=trace)

    def _clock(self, db: str, now: str) -> None:
        if not now:
            return
        with self.cluster.connect(db) as c:
            c.execute("DELETE FROM exoapp_sys.clock")
            c.execute("INSERT INTO exoapp_sys.clock (frozen) VALUES (%s)", [dt.datetime.fromisoformat(now)])

    def facts(self, version: Version, user: str) -> str:
        """The start state, for the request writer: the user, the time of the requests, and each table's rows (a few of
        them) as the user sees them."""
        schema, rules = self._parsed(version)
        db = self._start_db(version, version.initial)
        lines = [f"User {user}. Requests are made at {self.now} (the app's local time)."]
        iface = self._iface(version, db, user)
        try:
            for t in schema.tables:
                if t.state != "stored":
                    continue
                try:
                    rows = iface.apis.sql.execute(f"SELECT * FROM {t.qualified} LIMIT 4")
                except Exception:  # noqa: BLE001 - a table the user may not read has no rows to show
                    continue
                if isinstance(rows, list) and rows:
                    lines.append(f"{t.qualified} ({len(rows)} rows shown): " + json.dumps(rows, default=str)[:700])
        finally:
            iface.close()
        return "\n".join(lines)

    def replay(self, version: Version, statements: list[str], user: str, now: str, *, initial: str | None = None,
               rival: list[str] | None = None, rival_at: str | None = None, checks: list[str] | None = None,
               trace: Path | None = None, request_id: str | None = None, keep: str | None = None) -> dict[str, Any]:
        """With `trace` (a file) the version is built with the trace on and the server's trace of this run is appended
        to the file, its events' session being `request_id` (the rival's, common.rival_session). With `keep` the run's
        database is not dropped but kept under that name (the state the trace describes, which the debugging process
        copies and rewinds). `rival_at` (common.RIVAL_AT) is when the rival runs; the result's `rival` lists what each
        of its statements did."""
        from exoapp.agent_interface import SQLError  # noqa: PLC0415
        from exoapp import trace as tracing  # noqa: PLC0415
        now = now or self.now
        try:
            bindings = self._bindings(version)  # server-side code that cannot be bound: the server does not start
            start = self._start_db(version, initial, trace=trace is not None)
        except Exception as e:  # noqa: BLE001 - a version that does not build
            return {"statements": [], "state_hash": None, "start_hash": None, "check_rows": [],
                    "error": f"{type(e).__name__}: {str(e)[:300]}"}
        db = self._new_db(start, "run")
        iface = rival_iface = None
        try:
            schema, _ = self._parsed(version)
            self.RT.prepare_copy(self.cluster, db, schema, self.users)
            self._clock(db, now)
            start_hash = self._hash(db)
            sink = None
            if trace is not None:
                sink = tracing.Sink(trace)
                sink.bind(*self._parsed(version))
            iface = self._iface(version, db, user, sink.context(user, request_id or "request") if sink else None)
            rival_iface = self._iface(version, db, user, sink.context(user, common.rival_session(request_id))
                                      if sink else None) if rival else None
            out, rival_done, in_tx, rival_out = [], False, False, []
            after_commit = (rival_at or common.RIVAL_AT[0]) == "after commit"
            if rival_iface is not None:  # a rival that would wait on the request's row locks gives up instead
                rival_iface.conn.execute(f"SET lock_timeout = '{RIVAL_LOCK_TIMEOUT}'")

            def run_rival() -> None:
                for r in rival:
                    one = {"sql": r, "outcome": "taken", "error": None}
                    try:
                        rival_iface.apis.sql.execute(r)
                    except SQLError as e:
                        one.update(outcome="refused", error=str(e).strip()[:600])
                    rival_out.append(one)
                if rival_iface.open:
                    try:
                        rival_iface.apis.sql.execute("ROLLBACK")
                    except SQLError:
                        pass

            for sql in statements:
                head = (sql.strip().split(None, 1) or [""])[0].upper()
                rec: dict[str, Any] = {"sql": sql, "outcome": "taken", "result": None, "error": None, "error_kind": None}
                try:
                    rec["result"] = shown(iface.apis.sql.execute(sql))
                except SQLError as e:
                    rec.update(outcome="refused", error=str(e).strip()[:600], error_kind=_error_kind(str(e)))
                out.append(rec)
                if after_commit:
                    # the rival commits right after the request's transaction committed: a COMMIT the request took,
                    # or a write the request sent outside a transaction (its own transaction)
                    ends = head in ("COMMIT", "END") and in_tx
                    if head in ("BEGIN", "START"):
                        in_tx = True
                    elif head in ("COMMIT", "END", "ROLLBACK", "ABORT"):
                        in_tx = False
                    if rival_iface is not None and not rival_done and rec["outcome"] == "taken" and (
                            ends or (not in_tx and head not in ("BEGIN", "START", "ROLLBACK", "ABORT")
                                     and common.writes(sql))):
                        rival_done = True
                        run_rival()
                elif head in ("BEGIN", "START"):
                    in_tx = True
                elif rival_iface is not None and not rival_done and in_tx and head not in ("COMMIT", "END"):
                    # the rival commits right after the transaction's first statement, which took its snapshot:
                    # the transaction's later writes of the same rows are then cancelled (a serialization failure)
                    rival_done = True
                    run_rival()
            if iface.open:
                try:
                    iface.apis.sql.execute("ROLLBACK")
                except SQLError:
                    pass
            server_code = self._drain(version, db, bindings, sink)
            rows = []
            for c in checks or []:
                try:
                    got = iface.apis.sql.execute(c)
                    rows.append([list(r.values()) for r in got] if isinstance(got, list) else [])
                except SQLError as e:
                    rows.append([["error", str(e)[:200]]])
            got = {"statements": out, "state_hash": self._hash(db), "start_hash": start_hash, "check_rows": rows}
            if rival:
                got["rival"] = rival_out
            if server_code is not None:
                got["server_code"] = server_code
            return got
        finally:
            for i in (iface, rival_iface):
                if i is not None:
                    try:
                        i.close()
                    except Exception:  # noqa: BLE001
                        pass
            if keep:
                self.cluster.drop(keep)
                with self.cluster.connect() as c:
                    c.execute(f"ALTER DATABASE {self.pg.ident(db)} RENAME TO {self.pg.ident(keep)}")
            else:
                self.cluster.drop(db)
            self.dbs.remove(db)

    def _bindings(self, version: Version) -> list[Any] | None:
        """The version's `· server` functions bound to their bodies (version.library), as the deployed server binds
        them when it starts (../../shared/exoapp/server.py); None when the state spec has none. A function that cannot
        be bound (its line names no table of the spec, or no body) raises server_worker.BindError: that server does not
        start, so the version does not build. The bodies are loaded once per library."""
        from exoapp import server_worker  # noqa: PLC0415
        schema, _ = self._parsed(version)
        if not any(i.side == "server" for i in schema.app_code):
            return None
        key = common.sha256_text(common.canonical(version.library))
        with self.build_lock:
            if key not in self.bodies_loaded:
                folder = Path(tempfile.mkdtemp(prefix="bl-bodies-"))
                for name, text in version.library.items():
                    (folder / name).write_text(text, encoding="utf-8")
                self.bodies_loaded[key] = server_worker.load_bodies(folder)
        return server_worker.bind(schema, self.bodies_loaded[key])

    def _drain(self, version: Version, db: str, bindings: list[Any] | None, sink: Any) -> list[dict[str, Any]] | None:
        """The server side of the minimal code library after the request (README §채점과 판정: the end state includes
        what that code wrote back to the state): every committed queue row with no outcome, run as the deployed
        server's worker runs it (../../shared/app_builder/runtime_tester.py drain_queues, here with the trace's sink,
        so the trace holds each run), pass after pass until a pass finds none. Retries do not wait. A worker that
        fails (the table it follows has no column its PENDING reads) leaves the rows as they are, as the deployed
        worker does, and says why. None when the version has no server-side code."""
        if bindings is None:
            return None
        import dataclasses  # noqa: PLC0415
        from exoapp.server_worker import Worker  # noqa: PLC0415
        schema, _ = self._parsed(version)
        # a body that writes a file of its own (Firefly III's send_notification) writes it here, not in the cwd
        os.environ.setdefault("EXOAPP_RUN_DIR", str(self.out / "server_code"))
        Path(os.environ["EXOAPP_RUN_DIR"]).mkdir(parents=True, exist_ok=True)
        out: list[dict[str, Any]] = []
        try:
            with Worker(self.cluster.conninfo(db), schema, bindings, base=self.base, role=self.owner, backoff=0.0,
                        name="bl-replay", trace=sink) as w:
                for _ in range(5):
                    got = w.run_once()
                    out += [json.loads(json.dumps(dataclasses.asdict(o), default=str)) for o in got]
                    if not got:
                        break
        except Exception as e:  # noqa: BLE001 - the worker's error is what the server's log would show
            out.append({"error": f"{type(e).__name__}: {str(e)[:300]}"})
        return out

    def make_trace(self, steps: list[dict[str, Any]], path: Path, keep: str | None = None) -> Path:
        """The trace of the steps, each `{"version", "initial", "user", "now", "statements", "request_id", "rival"}`,
        run in turn on the server's interface with the trace on and appended to `path`. A step is a request run on its
        own copy of the state it names (`initial`): to show a request that follows an earlier one's rows, the step
        names the start state that holds them. The last step's database is kept as `keep`."""
        Path(path).unlink(missing_ok=True)
        for i, st in enumerate(steps):
            self.replay(st["version"], st["statements"], st["user"], st["now"], initial=st.get("initial"),
                        rival=st.get("rival"), rival_at=st.get("rival_at"), trace=Path(path),
                        request_id=st["request_id"], keep=keep if i == len(steps) - 1 else None)
        return Path(path)

    def spec_of(self, version: Version) -> tuple[Any, Any]:
        """The version's state spec and translated rules as exoapp reads them (what the debugging process takes)."""
        return self._parsed(version)

    def snapshot_after(self, version: Version, statements: list[str], user: str, now: str, name: str, *,
                       initial: str | None = None) -> str:
        """The app's own tables as they are after the statements, kept as a start state called `name`: a copy of the
        raw template with the data of the run's database put in (the version's own app state is not kept, so any
        version can be built over it)."""
        from exoapp.agent_interface import SQLError  # noqa: PLC0415
        start = self._start_db(version, initial)
        run = self._new_db(start, "snap")
        iface = None
        try:
            schema, _ = self._parsed(version)
            self.RT.prepare_copy(self.cluster, run, schema, self.users)
            self._clock(run, now or self.now)
            iface = self._iface(version, run, user)
            for sql in statements:
                try:
                    iface.apis.sql.execute(sql)
                except SQLError:
                    pass
            if iface.open:
                iface.apis.sql.execute("ROLLBACK")
            iface.close()
            iface = None
            self.cluster.drop(name)
            self.cluster.copy(self.template, name)  # kept: not in self.dbs, the later sessions start from it
            self._copy_data(run, name)
            return name
        finally:
            if iface is not None:
                iface.close()
            self.cluster.drop(run)

    def snapshot_after_owner(self, version: Version, statements: list[str], now: str, name: str, *,
                             initial: str | None = None) -> tuple[str | None, list[dict[str, Any]]]:
        """Backend.snapshot_after_owner: the statements on the cluster's admin connection (the owner of the app's
        tables, so no access sentence applies; the triggers and the deferred state-constraint checks still run), in
        one transaction. A refusal is returned, never passed over: snapshot_after, which runs a user's request,
        passes over a refused statement, and a developer's correction refused that way read as "not fixed" with no
        reason (the preview of 2026-11-28, wger_2_0_trial-stale-01)."""
        import psycopg  # noqa: PLC0415
        start = self._start_db(version, initial)
        run = self._new_db(start, "snap")
        try:
            schema, _ = self._parsed(version)
            self.RT.prepare_copy(self.cluster, run, schema, self.users)
            self._clock(run, now or self.now)
            errors: list[dict[str, Any]] = []
            with self.cluster.connect(run) as c:
                sql = None
                try:
                    with c.transaction():
                        for sql in statements:
                            c.execute(sql)
                        sql = "COMMIT"
                except psycopg.Error as e:
                    errors.append({"sql": sql, "error": f"{type(e).__name__}: {e}"[:400]})
            if errors:
                return None, errors
            self.cluster.drop(name)
            self.cluster.copy(self.template, name)  # kept as snapshot_after keeps it
            self._copy_data(run, name)
            return name, []
        finally:
            self.cluster.drop(run)
            self.dbs.remove(run)

    def _copy_data(self, src: str, dst: str) -> None:
        """The rows of every table of the app's schemas, and the sequences' positions, from `src` into `dst` (which has
        the same tables): bulk COPY with the foreign keys off for the session."""
        import capture  # noqa: PLC0415
        with self.cluster.connect(src) as a, self.cluster.connect(dst) as b:
            tables = [rel for _, rel in capture.base_tables(a, self.base)]
            b.execute("SET session_replication_role = replica")
            if tables:
                b.execute("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE")
            for rel in tables:
                with a.cursor().copy(f"COPY {rel} TO STDOUT (FORMAT binary)") as out, \
                        b.cursor().copy(f"COPY {rel} FROM STDIN (FORMAT binary)") as inn:
                    for chunk in out:
                        inn.write(chunk)
            for schema, seq, last in a.execute(
                    "SELECT schemaname, sequencename, last_value FROM pg_sequences WHERE schemaname = ANY(%s) AND "
                    "last_value IS NOT NULL", [capture.schemas(self.base)]).fetchall():
                b.execute("SELECT setval(%s, %s)", [f'"{schema}"."{seq}"', last])

    # ── the app builder's step 2 ────────────────────────────────────────────────────────────────────────────────
    def _rc_files(self, v: Version, only: list[str] | None, work: Path) -> list[str]:
        """A state spec of its own in `work` and the arguments that make rule_checker run on it as a port."""
        work.mkdir(parents=True, exist_ok=True)
        (work / "spec.md").write_text(v.schema, encoding="utf-8")
        common.write_json(work / "spec.compiled.json", v.rules)
        rows = []
        if self.examples and self.examples.exists():
            rows = [json.loads(x) for x in self.examples.read_text(encoding="utf-8").splitlines() if x.strip()]
        keep = [r for r in rows if only is None or r.get("rule") in only]
        (work / "spec.examples.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep),
                                                  encoding="utf-8")
        args = ["--base", self.rule_checker.get("base", self.base), "--out", str(work)]
        if self.rule_checker.get("setup"):
            args += ["--setup", str(self.app_json.parent / self.rule_checker["setup"])]
        if self.rule_checker.get("me_type"):
            args += ["--me-type", self.rule_checker["me_type"]]
        return args

    def _rc(self, work: Path, command: str, args: list[str], extra: list[str], log: Any) -> int:
        """One rule_checker command on the work folder; the calls it made (the rows it added to the folder's
        calls.jsonl, which keeps every command's) are copied to `log` once. Returns how many it made."""
        env = {**os.environ, "EXOAPP_CLAUDE": os.environ.get("EXOAPP_CLAUDE", "claude")}
        cmd = [sys.executable, "-I", str(SHARED / "app_builder" / "rule_checker.py"), str(work / "spec.md"), command,
               *args, *extra]
        calls = work / "calls.jsonl"
        before = len(common.read_jsonl(calls))
        done = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=7200)
        (work / f"{command}.log").write_text(done.stdout + "\n" + done.stderr, encoding="utf-8")
        made = common.read_jsonl(calls)[before:]
        if log is not None:
            for row in made:
                common.append_jsonl(log, {"call": f"app builder {row.get('step')}", **row})
        self.llm_calls += len(made)
        if done.returncode != 0:
            raise RuntimeError(f"rule_checker {command} failed ({done.returncode}): {done.stderr[-400:]}")
        return len(made)

    def stamp(self, version: Version) -> dict[str, Any]:
        rules = json.loads(json.dumps(version.rules))
        rules["schema_sha256"] = self.S.parse(version.schema).sha256
        return rules

    def related_rules(self, v: Version, rule_ids: list[str]) -> list[str]:
        """The rules whose examples a change of `rule_ids` can reach, besides those rules: each rule with an example
        whose statements name a table the changed rules are on (a rule's table is its id's head; a state constraint
        across tables is on the tables its check reads, tables_read). The examples only write through statements (their
        given rows are loaded with no rule on), so an example whose statements name none of those tables meets none of
        the changed rules' triggers, write checks or constraint checks."""
        tables: set[str] = set()
        for rid in rule_ids:
            head = rid.split(".", 1)[0]
            if head != "across" and "." in rid:
                tables.add(head)
            entry = (v.rules.get("rules") or {}).get(rid) or {}
            tables |= {t.split(".")[-1] for t in entry.get("tables_read") or []}
        if not tables or not (self.examples and self.examples.exists()):
            return sorted(rule_ids)
        word = re.compile(r"\b(?:\w+\.)?(" + "|".join(re.escape(t) for t in sorted(tables)) + r")\b")
        out = set(rule_ids)
        for line in self.examples.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            text = " ".join(str(s) for s in e.get("statements") or []) + " " + str(e.get("call") or "")
            if word.search(text):
                out.add(e["rule"])
        return sorted(out)

    def examples_pass(self, version: Version, rule_id: str) -> dict[str, Any]:
        """Run the rule's examples (all of them, as the app builder wrote them) on the version's rules."""
        work = self.out / "step2" / f"examples-{version.name}-{rule_id}".replace("/", "_")
        args = self._rc_files(version, [rule_id], work)
        try:
            self._rc(work, "run", args, ["--dsn", self.dsn], None)
        except RuntimeError as e:
            return {"passed": False, "detail": str(e)[:300]}
        runs = common.read_json(work / "spec.runs.json")
        status = runs["rules"].get(rule_id)
        return {"passed": status == "passed", "detail": f"{rule_id}: {status}"}

    def retranslate(self, version: Version, rule_ids: list[str], log: Any, stored_only: bool = False) -> Version:
        """Translate the changed sentences again, write their examples again and fix until they pass (the app builder's
        steps 2a, 2b and 2d for those rules, README §3단계), then make the documentation again.

        Only the changed rules are translated and get new examples (--only), and every run of the examples runs only
        theirs and those of the rules their change can reach (related_rules, --run-only); the other rules keep the
        results the bug-free version's step 2 gave them. The work folder is named by what goes in (the state spec,
        the translated rules, the rules to translate), and one whose translation finished is used again: the same
        changed sentence (a bug's retries, a rerun, two sessions' fixes that put the same sentence back) is translated
        once. The result names its folder and the calls it made (`meta.retranslated`). With stored_only a translation
        that is not stored is an error instead of a new one (bundle.remake: the version must be the one a bug used)."""
        key = common.sha256_text(version.schema + common.canonical(version.rules) + "|" + ",".join(sorted(rule_ids)))
        work = self.out / "step2" / f"retranslate-{key[:16]}"
        done_file = work / "done.json"
        if done_file.exists():
            done = common.read_json(done_file)
            if done.get("key") == key:
                v = version.copy(version.name)
                v.rules = common.read_json(work / "spec.compiled.json")
                v.doc = self.render_doc(v)
                v.meta = {**v.meta, "retranslated": {"work": str(work), "calls": 0, "reused": True}}
                return v
        if stored_only:
            raise SystemExit(f"no stored translation of {', '.join(rule_ids)} for this spec ({work})")
        if work.exists():  # an interrupted translation: begun again from the version
            import shutil  # noqa: PLC0415
            shutil.rmtree(work)
        args = self._rc_files(version, None, work)
        ids = ",".join(rule_ids)
        reach = ",".join(self.related_rules(version, rule_ids))
        n = self._rc(work, "translate", args, ["--only", ids, "--force"], log)
        n += self._rc(work, "examples", args, ["--only", ids, "--force"], log)
        n += self._rc(work, "fix", args, ["--only", ids, "--run-only", reach, "--rounds", "2", "--dsn", self.dsn], log)
        v = version.copy(version.name)
        v.rules = common.read_json(work / "spec.compiled.json")
        v.doc = self.render_doc(v)
        common.write_json(done_file, {"key": key, "rules": rule_ids, "run_only": reach.split(","), "calls": n,
                                      "status": {r: (v.rules.get("rules", {}).get(r) or {}).get("status")
                                                 for r in rule_ids}})
        v.meta = {**v.meta, "retranslated": {"work": str(work), "calls": n, "reused": False}}
        return v

    def close(self) -> None:
        for db in list(self.dbs):
            try:
                self.cluster.drop(db)
            except Exception:  # noqa: BLE001
                pass
        self.dbs = []
