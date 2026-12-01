"""Step 4 of the app builder for a port (README.md, step 4 and section 옮기기; Figure 5's Runtime tester) on
PostgreSQL: the twin copies (part 4p) and finding what to fix (part 4e). The half of step 4 for an app built from user
stories (criteria turned into test code and run, 4a–4e) is story_tester.py.

4p, twin copies. One database holds the start state (a template). Two copies are made from it: the app's copy, which
the app's own server changes through its API, and the port's copy, over whose tables pg.emit(create=False) builds our
app state, which our agent interface (../exoapp/agent_interface.py) changes as each case's user. A case is one change
asked for both ways: the API calls, and the request the user's agent solves on the port (test_agent.py: the agent
works through our server on a copy of its own, and what it committed is run again on the port's copy; a case without
a request sends its statements as they are). The cases run in turn on both
sides, so a later case sees what earlier ones left. After each case (and, with the server-side bodies bound, after the port's queue rows
have run: drain_queues) the stored rows of the state spec's tables are compared, row by row by primary key, or by the
natural key the run matches a table by (run_twin's match), and column by column, leaving out the columns the run is
told to ignore (an id the app draws at random, a time its clock stamps when the two clocks are not the same moment)
and the app's bookkeeping rows it is told to drop; a text holding a JSON object or array compares by what it holds
(same_value). A case taken on one side and
refused on the other is a difference too. Each difference is reported with the first case after which it appeared.
Runtime tables are not compared: a ported app keeps its runtime state outside its database.

Expected differences. Where a developer answer (step 1's questions) makes the port do on purpose what the app's API
path does not, the run is given that difference as expected and reports it apart from the failures, with the answer
that makes it deliberate. The list is a JSON file, an array of objects (load_expected):

    {"table": "<table>", "column": "<column>", "key": {<primary key>}, "only": "app" | "port", "rule": "<rule id>",
     "case": "<case name>", "app_error": "<text>", "answer": "<where>"}

`answer` is required: where the developer said so (e.g. "6.7.9.answers.md 10"). A row difference is expected when its
table is `table` and, when given, its column is `column`, its row's key holds `key` (part of a key names every row
with those values: {"name": "import_hash_v2"}) and the side that alone has the row is `only`; `rule` then only names
the rule that makes it. With `case`, `table` may be "*", any table: a write
whose effect the port leaves out on purpose reaches tables a list would miss (Firefly III's purge removes deleted rows
of a dozen tables and, through their foreign keys, the rows under them). A case taken on one side only is expected when `rule` is given and a statement the port refused
names that rule (and `table`, when given, is the rule's table), or, the other way round, when `app_error` is given
and the app refused one of the case's calls with an error that holds that text while the port took the change. With
`case`, an entry is expected only at that case: a row difference that first appears there, a one-sided case of that
name. That keeps a difference one write makes deliberate (answer 10's refill of the native amounts when
convert_to_primary is set) from hiding the same column's faults everywhere else.

4e, find what to fix (REQUIREMENTS.md §논문 서술, the two-processes line; README.md step 4). For a case at which a
difference first appears: (1) replay, without any agent, the statements the port side ran, on a fresh port copy of the
same start (the template, then every earlier case's statements), and compare with the app side's rows after that case.
A difference that does not come back came from the run, not from the statements (an agent that wrote other statements
at test time, a device or a worker that answered otherwise), and goes back to the agent side with no model call.
(2) A call that wrote neither the app, the rules nor the case reads the case, the statements and what each did, the
differences, the sentences of the tables involved, their translated rules and the code that follows them, and names
the cause: the statements do not make the API's change (back to the case or the agent description), the sentence does
not say what the app does (step 1), the translation does not do what its sentence says (step 2: the write goes back as
a draft example in step 2's format, so step 2 keeps owning whether a translation is right), or a server- or
device-side function of the minimal code library (step 3).

    report = run_twin(cases, api, cluster=Cluster(admin_conninfo), template="<db>", schema=..., rules=...,
                      base="public", owner="<app's db role>", ignore={"*": {"updated_at"}},
                      expected=load_expected("<version>.twin_expected.json"), now=...)
    verdict = triage(report, "<case>", cluster=..., template=..., schema=..., rules=..., base=..., owner=...)

The app's side is an adapter (AppAPI): start(db, now) serves that database with its clock at `now` when it can,
call(operation, arguments) makes one API call and raises when the app refuses, stop(). An app's adapter lives in its
folder (apps/<app>/). Needs psycopg 3 (`uv run --no-project --with 'psycopg[binary]'`) and a PostgreSQL 16 superuser;
an app with a runtime table also needs the interface's `device` and `device_wait`.
"""
from __future__ import annotations

import base64
import contextlib
import dataclasses
import datetime as dt
import decimal
import hashlib
import json
import re
import sys
import threading
import uuid
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
for _p in (SHARED, HERE):  # exoapp, and test_agent beside this file
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import applock  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

CAUSES = ("statements", "agent", "sentence", "translation", "server_code", "device_code")
BACK_TO = {
    "run": "the agent side: the run's statements are not the ones replayed (step 4 runs the case again; a test-time "
           "agent's statements, a device's or a worker's answer)",
    "statements": "the case: its statements or its request do not ask for the API's change (step 4: the case)",
    "agent": "nothing to fix yet: the agent planned the request wrongly though the request and the state "
             "documentation tell how (counted and reported, REQUIREMENTS.md §논문 서술, the two-processes line)",
    "sentence": "step 1: the state spec's sentence does not say what the app does",
    "translation": "step 2: the translation does not do what its sentence says; the write goes back as an example",
    "server_code": "step 3: the server-side function of the minimal code library",
    "device_code": "step 3: the device-side function of the minimal code library",
}
MAX_ROWS = 200  # per table, in a draft example's given rows and in the evidence a triage call reads


# ── the cases, the app's side and the cluster ───────────────────────────────────────────────────────────────────────
@dataclass
class Case:
    name: str
    user: str  # the app user both sides act for: the API's token user, me() on the port
    api: list[tuple[str, dict[str, Any]]]
    sql: list[str]  # statements sent as they are, when the case has no request (the hand-written smoke cases)
    request: str | None = None  # what the user asks their agent: with run_twin's agent, the port side solves it


_REF = re.compile(r"\{\{(\d+)((?:\.[A-Za-z0-9_\-]+)+)\}\}")


def resolve_refs(value: Any, responses: list[Any]) -> Any:
    """A case's later API call may use what an earlier call of the case returned: "{{<i>.<path>}}" (i from 0, the
    path by keys and list indices, "{{0.data.id}}") is that value, as it is when it is the whole string and as text
    inside a longer one (an operation's path). ValueError names a reference that no earlier response holds."""
    if isinstance(value, dict):
        return {k: resolve_refs(v, responses) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_refs(v, responses) for v in value]
    if not isinstance(value, str) or "{{" not in value:
        return value

    def get(m: re.Match) -> Any:
        i = int(m.group(1))
        node = responses[i] if i < len(responses) else None
        if node is None:
            raise ValueError(f"{m.group(0)}: call {i} of the case returned nothing or has not run")
        try:
            for part in m.group(2).strip(".").split("."):
                node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ValueError(f"{m.group(0)}: call {i}'s response has no {m.group(2).strip('.')}") from None
        return node

    whole = _REF.fullmatch(value)
    return get(whole) if whole else _REF.sub(lambda m: str(get(m)), value)


@dataclass(frozen=True)
class Expected:
    """A difference a developer answer makes deliberate (the module's docstring, section Expected differences)."""
    answer: str
    table: str | None = None
    column: str | None = None
    key: dict[str, Any] | None = None
    rule: str | None = None
    case: str | None = None  # only at this case: a difference first seen there, a one-sided case of that name
    app_error: str | None = None  # the app refused, with this text in its error, a change the port took
    only: str | None = None  # a row that only this side ("app" or "port") has

    def in_case(self, name: str | None) -> bool:
        return self.case is None or name == self.case

    def matches_app_refusal(self, calls: list[dict[str, Any]]) -> bool:
        return self.app_error is not None and any(c["outcome"] == "refused" and self.app_error in c.get("error", "")
                                                  for c in calls)

    def matches_row(self, d: dict[str, Any]) -> bool:
        return (self.table is not None and (d["table"] == self.table or (self.table == "*" and self.case is not None))
                and (self.column is None or d.get("column") == self.column)
                and (self.key is None or all(d["key"].get(k) == v for k, v in self.key.items()))
                and (self.only is None or d.get("only") == self.only))

    def matches_refusal(self, statements: list[dict[str, Any]]) -> bool:
        if self.rule is None or (self.table is not None and self.rule.split(".")[0] != self.table):
            return False
        pattern = re.compile(rf"(?<![\w.]){re.escape(self.rule)}(?![\w])")
        return any(s["outcome"] == "refused" and pattern.search(s.get("error", "")) for s in statements)

    def because(self) -> dict[str, Any]:
        return {k: v for k, v in dataclasses.asdict(self).items() if v is not None}


def load_expected(source: Path | str | list[dict[str, Any]]) -> list[Expected]:
    """The expected differences: a JSON file holding an array, or the array itself."""
    items = source if isinstance(source, list) else json.loads(Path(source).read_text(encoding="utf-8"))
    out, problems = [], []
    fields = {f.name for f in dataclasses.fields(Expected)}
    for n, item in enumerate(items, 1):
        found = []
        extra = set(item) - fields
        if extra:
            found.append(f"item {n}: unknown field(s) {', '.join(sorted(extra))}")
        if not str(item.get("answer") or "").strip():
            found.append(f"item {n}: no answer (where the developer made this difference deliberate)")
        if not item.get("table") and not item.get("rule") and not item.get("app_error"):
            found.append(f"item {n}: names no table, rule or app_error")
        if item.get("table") == "*" and not item.get("case"):
            found.append(f"item {n}: table * (any table) holds only at one case")
        if item.get("only") not in (None, "app", "port"):
            found.append(f"item {n}: only is app or port, not {item.get('only')!r}")
        if found:
            problems += found
        else:
            out.append(Expected(**item))
    if problems:
        raise ValueError("expected differences: " + "; ".join(problems))
    return out


def split_expected(diffs: list[dict[str, Any]], expected: list[Expected],
                   first_seen: dict[str, str] | None = None) -> tuple[list[dict], list[dict]]:
    """(the differences no answer explains, the expected ones each with what makes it deliberate). `first_seen` maps a
    difference (diff_id) to the case it first appeared at, for the entries that hold only at one case."""
    failures, deliberate = [], []
    first_seen = first_seen or {}
    for d in diffs:
        e = next((e for e in expected if e.matches_row(d) and e.in_case(first_seen.get(diff_id(d)))), None)
        if e is None:
            failures.append(d)
        else:
            deliberate.append({**d, "because": e.because()})
    return failures, deliberate


class AppAPI(Protocol):
    """An app's side of a twin run. Two methods are optional: reset() after the served database was made again, and
    settle() (see settle below)."""
    def start(self, db: str, now: dt.datetime | None) -> None: ...

    def call(self, operation: str, arguments: dict[str, Any]) -> Any: ...

    def stop(self) -> None: ...


def settle(api: Any) -> None:
    """Wait until the app has finished the work its calls left running in the background, so the rows read next are
    the ones the app ends with: the adapter's optional settle() (Immich v1.6.0_10-dev writes an upload's exif row in a
    queue job after the call has answered; ListenBrainz's listens reach the database through RabbitMQ). An adapter
    without it has nothing to wait for."""
    fn = getattr(api, "settle", None)
    if callable(fn):
        fn()


def users_password(superuser_password: str) -> str:
    """The password of the app users' login roles on one PostgreSQL server. A login role belongs to the server, not to
    a database, and keeps the password it was made with, so every tool that makes roles there (a twin run, step 3's
    deployment, deploy.py) derives the same one from the server's superuser password."""
    return hashlib.sha256(f"app-users:{superuser_password}".encode()).hexdigest()[:32]


@dataclass
class Cluster:
    """A PostgreSQL 16 server reached as a superuser: `admin` is a conninfo string or URI. The app users' login roles
    get `user_password` when the server asks for one (a throwaway server that trusts local logins needs none)."""
    admin: str
    user_password: str | None = None

    def conninfo(self, db: str, user: str | None = None, password: str | None = None) -> str:
        from psycopg.conninfo import make_conninfo
        kw: dict[str, Any] = {"dbname": db}
        if user:
            kw["user"] = user
            secret = password if password is not None else self.user_password
            if secret:
                kw["password"] = secret
        return make_conninfo(self.admin, **kw)

    def connect(self, db: str | None = None):
        import psycopg
        return psycopg.connect(self.conninfo(db) if db else self.admin, autocommit=True)

    def copy(self, template: str, name: str) -> None:
        with self.connect() as c:
            c.execute(f"CREATE DATABASE {pg.ident(name)} TEMPLATE {pg.ident(template)}")

    def drop(self, name: str) -> None:
        with self.connect() as c:
            c.execute(f"DROP DATABASE IF EXISTS {pg.ident(name)} WITH (FORCE)")


def build_port(cluster: Cluster, db: str, schema: S.StateSchema, rules: pg.Rules, *, base: str, owner: str,
               users: Iterable[str], now: dt.datetime | None = None) -> None:
    """Our app state over the app's own tables in `db` (pg.emit with create=False), a login role per user, the
    clock stopped at `now` when given, and every later session in the state spec's time zone (pg.emit sets it, as
    for the deployment)."""
    with cluster.connect(db) as c:
        c.execute(pg.emit(schema, rules, base=base, create=False, owner=owner))
        for u in sorted(set(users)):
            c.execute(pg.user_sql(schema.name, u, password=cluster.user_password))
        if now is not None:
            c.execute("INSERT INTO exoapp_sys.clock (frozen) VALUES (%s)", [now])


# ── rows and their comparison ────────────────────────────────────────────────────────────────────────────────────────
def _primary_key(c: Any, rel: str) -> list[str]:
    """The primary key's columns of table `rel` (schema-qualified), in key order; empty when it has none."""
    return [r[0] for r in c.execute(
        "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
        "AND a.attnum = ANY(i.indkey) WHERE i.indrelid = to_regclass(%s) AND i.indisprimary "
        "ORDER BY array_position(i.indkey::int2[], a.attnum)", [rel]).fetchall()]


def compared_tables(cluster: Cluster, db: str, schema: S.StateSchema, base: str) -> list[tuple[str, list[str]]]:
    """The state spec's stored tables that `db` holds in `base` (one schema or several, pg.base_schemas), each with
    its primary key's columns (empty: none)."""
    out = []
    with cluster.connect(db) as c:
        for t in schema.tables:
            if t.state != "stored":
                continue
            rel = pg.base_rel(base, t.name)
            if c.execute("SELECT to_regclass(%s)", [rel]).fetchone()[0] is None:
                continue
            key = _primary_key(c, rel)
            out.append((t.name, key))
    return out


def base_tables(cluster: Cluster, db: str, base: str) -> list[tuple[str, list[str]]]:
    """Every table `db` holds in `base` (one schema or several, pg.base_schemas), each with its primary key's columns
    (empty: none), under the state spec's name (schema__table outside the default schema): what the app's own writes
    can reach, described in the state spec or not (step 1's API writes, api_writes.py)."""
    out = []
    schemas = pg.base_schemas(base)
    with cluster.connect(db) as c:
        found = c.execute(
            "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p') AND NOT c.relispartition "
            "ORDER BY array_position(%s::text[], n.nspname::text), c.relname", [schemas, schemas]).fetchall()
        names = [rel if nsp == schemas[0] else f"{nsp}__{rel}" for nsp, rel in found]
        for name in names:
            rel = pg.base_rel(base, name)
            key = _primary_key(c, rel)
            out.append((name, key))
    return out


def call_api(api: AppAPI, calls: list[tuple[str, Any]]) -> tuple[list[dict[str, Any]], list[Any]]:
    """A case's API calls on the app in turn, each with an earlier call's response named in it resolved
    (resolve_refs): what each call did, and the responses (None for a call refused or not made). The app's refusal is
    an outcome, not an error."""
    out: list[dict[str, Any]] = []
    responses: list[Any] = []
    for op, arguments in calls:
        try:  # an earlier call's response named in this one (resolve_refs)
            op, arguments = resolve_refs(op, responses), resolve_refs(arguments, responses)
        except ValueError as e:
            responses.append(None)
            out.append({"operation": op, "arguments": arguments, "outcome": "unresolved", "error": str(e)})
            continue
        try:
            responses.append(api.call(op, arguments))
            out.append({"operation": op, "arguments": arguments, "outcome": "taken"})
        except Exception as e:  # noqa: BLE001 - the app's refusal is an outcome
            responses.append(None)
            out.append({"operation": op, "arguments": arguments, "outcome": "refused", "error": str(e).strip()[:600]})
    return out, responses


def norm(value: Any) -> Any:
    """A value as JSON holds it, so both sides' rows compare by value and a report can be written."""
    if isinstance(value, decimal.Decimal):
        return format(value.normalize(), "f") if value == value.to_integral_value() else str(value.normalize())
    if isinstance(value, dt.datetime) and value.tzinfo is not None:
        # a `timestamp with time zone` is an instant that each side reads in its own session's zone (a port's
        # database runs in the state spec's zone, the app's copy in its server's), so it compares in UTC
        return value.astimezone(dt.timezone.utc).isoformat()
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return value.total_seconds()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (dict, list)):
        return json.loads(json.dumps(value, sort_keys=True, default=str))
    return value


Rows = dict[str, dict[str, dict[str, Any]]]  # table -> row key (JSON text) -> row


def dropped(row: dict[str, Any], rules: dict[str, list[Any]] | None) -> bool:
    """Whether a row is one the run leaves out: every column `rules` names holds one of its values."""
    return bool(rules) and all(row.get(col) in values for col, values in rules.items())


def snapshot(cluster: Cluster, db: str, base: str, tables: list[tuple[str, list[str]]],
             drop: dict[str, dict[str, list[Any]]] | None = None) -> Rows:
    """Every row of the compared tables, keyed by its key (the primary key, or the columns the run matches the table
    by; the whole row for a table without one), without the rows `drop` leaves out."""
    out: Rows = {}
    drop = drop or {}
    with cluster.connect(db) as c:
        for name, key in tables:
            cur = c.execute(f"SELECT * FROM {pg.base_rel(base, name)}")
            cols = [d.name for d in cur.description]
            out[name] = _keyed(({k: norm(v) for k, v in zip(cols, r, strict=True)} for r in cur.fetchall()), key,
                               drop.get(name))
    return out


def _keyed(rows: Iterable[dict[str, Any]], key: list[str], drop: dict[str, list[Any]] | None = None
           ) -> dict[str, dict[str, Any]]:
    """Rows keyed as snapshot keys a table: by the `key` columns' values, or by the whole row and its count when there
    is no key, leaving out the rows `drop` names."""
    out: dict[str, dict[str, Any]] = {}
    copies: dict[str, int] = {}  # a table without a key: equal rows told apart by their count
    for row in rows:
        if dropped(row, drop):
            continue
        if key:
            named = {c: row[c] for c in key}
            k = json.dumps(named, sort_keys=True, default=str)
            if k in out:  # rows the key does not tell apart (a deleted one and a live one): by their count
                copies[k] = copies.get(k, 1) + 1
                k = json.dumps({**named, "copy": copies[k]}, sort_keys=True, default=str)
        else:
            whole = json.dumps(row, sort_keys=True, default=str)
            copies[whole] = copies.get(whole, 0) + 1
            k = json.dumps({"row": row, "copy": copies[whole]}, sort_keys=True, default=str)
        out[k] = row
    return out


def extra_rows(api: Any) -> Rows:
    """Rows the app keeps outside PostgreSQL, under the name of the port's table that holds them, each value as
    snapshot gives it (norm): the adapter's optional extra_rows() (ListenBrainz v-2017-07-27 keeps its listens in
    InfluxDB, and the port in a table of its own). An adapter without it keeps everything in PostgreSQL."""
    fn = getattr(api, "extra_rows", None)
    if not callable(fn):
        return {}
    return {t: {k: {c: norm(v) for c, v in row.items()} for k, row in rows.items()} for t, rows in fn().items()}


def outside_tables(cluster: Cluster, db: str, base: str, names: Iterable[str], report: "Report"
                   ) -> dict[str, list[str]]:
    """The port's tables in `db` that hold the rows the app keeps outside PostgreSQL (extra_rows), each with the
    columns those rows are matched by: the run's natural key (report.match; the table's primary key is then not
    compared, as in matched_tables), else its primary key. A name the port has no table for is refused: the app's rows
    would meet nothing and every one would read as missing from the port."""
    out: dict[str, list[str]] = {}
    with cluster.connect(db) as c:
        for name in names:
            rel = pg.base_rel(base, name)
            if c.execute("SELECT to_regclass(%s)", [rel]).fetchone()[0] is None:
                raise ValueError(f"the adapter gives rows of {name!r}, which the port has no table for in {base}")
            key = _primary_key(c, rel)
            natural = report.match.get(name)
            if natural:
                report.ignore.setdefault(name, set()).update(key)
            out[name] = list(natural) if natural else key
    return out


def _ignored(ignore: dict[str, set[str]], table: str) -> set[str]:
    return set(ignore.get("*", set())) | set(ignore.get(table, set()))


def key_defaults(schema: S.StateSchema) -> dict[str, list[Any]]:
    """Each Keys table's key column, value column and the default of each single key that has one: in the state
    schema a key without a row reads as its default (../state_schema/README.md, Keys)."""
    out: dict[str, list[Any]] = {}
    for t in schema.tables:
        found = {k.key: k.default for k in t.keys if k.default is not None and not k.patterns}
        if t.has_keys and found:
            out[t.name] = [t.keys_columns[0], t.keys_columns[1], found]
    return out


def _is_default(value: Any, text: str) -> bool:
    """Whether a stored value is a key's default as the state spec writes it (the stored text, JSON in a json
    column)."""
    if value == text:
        return True
    try:
        want = json.loads(text)
        return (json.loads(value) if isinstance(value, str) else value) == want
    except (TypeError, ValueError):
        return False


def compare_rows(app: Rows, port: Rows, ignore: dict[str, set[str]] | None = None,
                 presence: dict[str, set[str]] | None = None,
                 defaults: dict[str, list[Any]] | None = None) -> list[dict[str, Any]]:
    """Where the two sides' rows differ: a row only one side has, or a column whose values differ. A column in
    `presence` is compared only for being NULL or not (deleted_at: whether the row is deleted, not when); a dotted
    name in it, column.key.key, does the same for a value inside the column's JSON (ListenBrainz 2022 keeps the
    MessyBrainz ids each side draws at random in listen.data's additional_info), and the rest of the JSON is compared
    as same_value compares it. A row of a
    Keys table that only one side has and that holds its key's default (`defaults`, key_defaults) is no difference:
    the other side's missing key reads as that default (Firefly III's AppConfiguration::get writes a missing key's
    default row as it reads it, which the port, where a missing key is its default, has no reason to do)."""
    ignore, presence, defaults = ignore or {}, presence or {}, defaults or {}
    out = []
    for table in sorted(set(app) | set(port)):
        a, b = app.get(table, {}), port.get(table, {})
        skip, null_only = _ignored(ignore, table), _ignored(presence, table)
        nested: dict[str, list[list[str]]] = {}
        for name in null_only:
            col, *path = name.split(".")
            if path:
                nested.setdefault(col, []).append(path)
        for k in sorted(set(a) | set(b)):
            x, y = a.get(k), b.get(k)
            key = json.loads(k)
            if x is None or y is None:
                row, keyed = x if y is None else y, defaults.get(table)
                if keyed and row.get(keyed[0]) in keyed[2] and _is_default(row.get(keyed[1]), keyed[2][row[keyed[0]]]):
                    continue
                out.append({"table": table, "key": key, "only": "port" if x is None else "app"})
                continue
            for col in sorted((set(x) | set(y)) - skip):
                if col in null_only:
                    if (x.get(col) is None) != (y.get(col) is None):
                        out.append({"table": table, "key": key, "column": col, "app": x.get(col),
                                    "port": y.get(col)})
                    continue
                if col in nested:
                    if _set_at(x.get(col), nested[col]) != _set_at(y.get(col), nested[col]):
                        out.append({"table": table, "key": key, "column": col, "app": x.get(col),
                                    "port": y.get(col)})
                    continue
                if not same_value(x.get(col), y.get(col)):
                    out.append({"table": table, "key": key, "column": col, "app": x.get(col),
                                "port": y.get(col)})
    return out


def _set_at(value: Any, paths: list[list[str]]) -> Any:
    """A JSON value (or a text that holds one) with the value at each path replaced by whether it is set (not NULL
    and not empty text), for compare_rows' presence: a path the value does not reach changes nothing."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    value = json.loads(json.dumps(value, default=str))  # a copy the masks may change
    for path in paths:
        here = value
        for step in path[:-1]:
            here = here.get(step) if isinstance(here, dict) else None
        if isinstance(here, dict) and path[-1] in here:
            here[path[-1]] = here[path[-1]] not in (None, "")
    return value


def same_value(a: Any, b: Any) -> bool:
    """Whether two stored values are the same state: equal, or two texts that hold the same JSON object or array.
    The layout of such a text (key order, spacing, escapes) is its encoder's: Firefly III stores an audit entry's
    before and after as PHP's json_encode text, the port as PostgreSQL writes JSON (6.7.9, 2026-11-25). A JSON
    scalar stays compared as text: the app may compare those texts (recurrence meta, RecurringRepository)."""
    if a == b:
        return True
    if not (isinstance(a, str) and isinstance(b, str)):
        return False
    try:
        x, y = json.loads(a), json.loads(b)
    except ValueError:
        return False
    return isinstance(x, (dict, list)) and x == y


def diff_id(d: dict[str, Any]) -> str:
    """A difference's identity across cases: where it is, not what the values are."""
    return json.dumps([d["table"], d["key"], d.get("column"), d.get("only")], sort_keys=True, default=str)


# ── 4p: the twin run ────────────────────────────────────────────────────────────────────────────────────────────────
def _transaction_left_open(statements: list[str]) -> bool:
    open_ = False
    for s in statements:
        word = (re.match(r"\s*(\w+)", s) or [None, ""])[1].upper()
        if word in ("BEGIN", "START"):
            open_ = True
        elif word in ("COMMIT", "END", "ROLLBACK", "ABORT"):
            open_ = False
    return open_


def _shown(result: Any) -> str:
    if isinstance(result, list):
        return f"{len(result)} rows"
    return json.dumps(result, default=str)[:200]


# An id the app draws at random (a 32-character hex string or a UUID) differs between the agent's own copy and the
# port's copy the agent's statements are run on again, and the agent writes the id its own copy gave a row into the
# statements that follow ("... WHERE id = '<id>'"). The ids a statement's answer holds are read in order, in the agent's
# answer and in the replay's, and where they differ the agent's id is put for the replay's in the statements after.
RANDOM_ID = re.compile(r"\b[0-9a-f]{32}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def _ids(result: Any) -> list[str]:
    return RANDOM_ID.findall(json.dumps(result, default=str))


def run_statements(iface: Any, statements: list[str], asked: list[Any] | None = None) -> list[dict[str, Any]]:
    """Each statement through the agent interface, with what it did; a transaction the case leaves open is rolled
    back, so the next case starts clean. `asked` (an agent's committed statements: their answers in its own copy, test_agent's
    committed_results) lets a random id the agent got from its own copy stand for the one this copy drew (RANDOM_ID):
    "sent" and "asked" of an entry are the agent's statement and answer, which a replay gives again."""
    out = []
    swap: dict[str, str] = {}
    for i, s in enumerate(statements):
        sent = RANDOM_ID.sub(lambda m: swap.get(m.group(0), m.group(0)), s) if swap else s
        extra = {"sent": s, "asked": asked[i]} if asked is not None and i < len(asked) else {}
        try:
            raw = iface.apis.sql.execute(sent)
            out.append({"sql": sent, "outcome": "taken", "result": _shown(raw), **extra})
            if extra and extra["asked"] is not None:
                theirs, ours = _ids(extra["asked"]), _ids(raw)
                if len(theirs) == len(ours):
                    swap.update({a: b for a, b in zip(theirs, ours, strict=True) if a != b})
        except Exception as e:  # noqa: BLE001 - a refusal is an outcome to compare
            out.append({"sql": sent, "outcome": "refused", "error": str(e).strip()[:600], **extra})
    if _transaction_left_open(statements):
        try:
            iface.apis.sql.execute("ROLLBACK")
        finally:
            out.append({"sql": "ROLLBACK", "outcome": "taken", "result": "the case left its transaction open"})
    return out


@dataclass
class Report:
    app: str
    base: str
    ignore: dict[str, set[str]]
    deliberate: list[Expected] = field(default_factory=list)  # the expected differences the run was given
    cases: list[dict[str, Any]] = field(default_factory=list)
    differences: list[dict[str, Any]] = field(default_factory=list)  # failures at the end, each with its first case
    expected: list[dict[str, Any]] = field(default_factory=list)  # expected ones at the end, with why and first case
    taken_differently: list[str] = field(default_factory=list)  # cases no answer explains
    expected_taken_differently: list[dict[str, Any]] = field(default_factory=list)
    start: Rows = field(default_factory=dict)  # the app side's rows before the first case
    after: dict[str, Rows] = field(default_factory=dict)  # the app side's rows after each case
    first_seen: dict[str, str] = field(default_factory=dict)  # each difference (diff_id) -> the case it appeared at
    match: dict[str, list[str]] = field(default_factory=dict)  # tables matched by these columns, not the primary key
    drop: dict[str, dict[str, list[Any]]] = field(default_factory=dict)  # rows left out of the comparison
    presence: dict[str, set[str]] = field(default_factory=dict)  # columns compared only for being NULL or not
    defaults: dict[str, list[Any]] = field(default_factory=dict)  # Keys tables: a missing key reads as its default
    time_zone: str | None = None  # the state spec's: every session of the port's copies runs in it (build_port)
    isolated: bool = False  # every case ran from the start state (run_twin)
    outside: dict[str, list[str]] = field(default_factory=dict)  # tables the app keeps outside PostgreSQL -> match key

    def summary(self) -> dict[str, Any]:
        return {"app": self.app, "base": self.base, "ignore": {k: sorted(v) for k, v in self.ignore.items()},
                "match": self.match, "drop": self.drop,
                "presence": {k: sorted(v) for k, v in self.presence.items()}, "defaults": self.defaults,
                "time_zone": self.time_zone, "isolated": self.isolated, "outside": self.outside,
                "cases": self.cases, "differences": self.differences, "expected": self.expected,
                "taken_differently": self.taken_differently,
                "expected_taken_differently": self.expected_taken_differently}


class _Interfaces:
    """One agent interface per user on the port's copy, made when first needed and closed at the end."""

    def __init__(self, cluster: Cluster, db: str, schema: S.StateSchema, rules: pg.Rules, device: Any,
                 device_wait: float | None):
        self.cluster, self.db, self.schema, self.rules = cluster, db, schema, rules
        self.device, self.device_wait, self.made = device, device_wait, {}

    def __call__(self, user: str):
        if user not in self.made:
            from exoapp.agent_interface import AgentInterface
            info = self.cluster.conninfo(self.db, user=pg.role_name(self.schema.name, user))
            self.made[user] = AgentInterface(info, self.schema, self.rules, device=self.device,
                                             device_wait=self.device_wait)
        return self.made[user]

    def close(self) -> None:
        for i in self.made.values():
            try:
                i.conn.close()
            except Exception:  # noqa: BLE001
                pass
        self.made = {}  # made again when next needed


def _copies(prefix: str) -> tuple[str, str, str]:
    h = uuid.uuid4().hex[:8]
    return f"{prefix}_app_{h}", f"{prefix}_port_{h}", h


def drain_queues(cluster: Cluster, db: str, schema: S.StateSchema, bindings: list[Any], *, base: str, owner: str,
                 passes: int = 5) -> list[dict[str, Any]]:
    """The server side of the minimal code library on a port copy (../exoapp/server_worker.py): every committed queue
    row with no outcome yet, run as the deployed server's worker runs it, pass after pass until a pass finds none (at
    most `passes`, since an outcome may queue another row). Retries do not wait. The outcomes, for the report."""
    from exoapp.server_worker import Worker  # noqa: PLC0415
    out: list[dict[str, Any]] = []
    with Worker(cluster.conninfo(db), schema, bindings, base=base, role=owner, backoff=0.0,
                name="twin-worker") as w:
        for _ in range(passes):
            got = w.run_once()
            out += [dataclasses.asdict(o) for o in got]
            if not got:
                break
    return out


def matched_tables(tables: list[tuple[str, list[str]]], report: Report) -> list[tuple[str, list[str]]]:
    """The compared tables with the run's natural keys (report.match) in place of their primary keys, whose columns
    are then left out of the comparison (report.ignore)."""
    out = []
    for name, key in tables:
        natural = report.match.get(name)
        if natural:
            report.ignore.setdefault(name, set()).update(key)
            out.append((name, list(natural)))
        else:
            out.append((name, key))
    return out


def solve_on_copy(agent: Any, cluster: Cluster, source: str, case: Case, schema: S.StateSchema,
                  lock: threading.Lock | None = None) -> dict[str, Any]:
    """The agent's work on `case.request` (test_agent.TestAgent.solve) on a copy of `source` of its own, dropped
    afterwards; a solve that breaks is a solve that committed nothing, with the reason. `lock` serializes the copying
    when several solves copy one source at once."""
    _, db, _ = _copies("agent")
    with lock or contextlib.nullcontext():
        cluster.copy(source, db)
    try:
        prepare_copy(cluster, db, schema, [case.user])
        return agent.solve(admin=cluster.admin, user_password=cluster.user_password, db=db, user=case.user,
                           request=case.request, name=case.name)
    except Exception as e:  # noqa: BLE001 - recorded on the case, which then shows what the port did not do
        return {"statements": [], "answer": None, "ended": f"failed: {type(e).__name__}: {e}", "turns": 0,
                "calls": [], "committed": []}
    finally:
        cluster.drop(db)


def run_twin(cases: list[Case], api: AppAPI, *, cluster: Cluster, template: str, schema: S.StateSchema,
             rules: pg.Rules, base: str, owner: str, ignore: dict[str, set[str]] | None = None,
             expected: list[Expected] | None = None, now: dt.datetime | None = None, device: Any = None,
             device_wait: float | None = None, prefix: str = "twin", keep: bool = False,
             bindings: list[Any] | None = None, match: dict[str, list[str]] | None = None,
             drop: dict[str, dict[str, list[Any]]] | None = None,
             presence: dict[str, set[str]] | None = None,
             isolated: bool = False, agent: Any = None, agent_workers: int = 6) -> Report:
    """Every case through the app's API on one copy of `template` and through our agent interface on another,
    comparing the stored rows after each case; the differences `expected` explains are reported apart from the
    failures. With `bindings` (server_worker.bind), the port's queue rows are run after each case's statements
    (drain_queues), as the app does its jobs before its API call returns. keep=True leaves both copies (their names are
    in the report's first case) for a look afterwards; otherwise they are dropped.

    `match` names, per table, the columns its rows are matched by instead of the primary key: a table where the app
    adds rows the port does not (a preference the app writes as it reads it), so the ids the two sides draw part ways;
    the primary key of such a table is then not compared. Rows the app keeps outside PostgreSQL (extra_rows) are
    compared with the port's table of the same name, matched by its `match` or primary key (outside_tables). `drop` leaves out the rows whose columns hold the values it
    names (the app's bookkeeping, {"preferences": {"name": ["lastActivity"]}}), and `presence` compares a column only
    for being NULL or not. Each is the run's own setting, kept in the report, and needs its reason where it is set.

    isolated=True runs every case from the start: before each case after the first, the app's copy is made again from
    `template` (the api's optional reset() then lets the app forget what it cached) and the port's from its first
    build, so a case's differences are its own and nothing an earlier case left carries into a later one (Firefly III
    6.7.9, 2026-11-25: on one pair of copies, a case that changed the user's primary currency, or a row one side
    lacked, shifted the values and ids of every later case, and triage read those as the later cases' faults).

    `agent` (test_agent.TestAgent) solves every case that carries a request, each on a copy of its own (solve_on_copy:
    of the port's start, or, on one pair of copies, of where the earlier cases left the port's copy); what it committed
    is then run on the port's copy as the case's statements. Isolated, the solves are independent of one another and
    run `agent_workers` at a time before the first case. A case refused on the port is one where the agent committed no
    write and a statement of its was refused."""
    from test_agent import wrote  # noqa: PLC0415
    ignore = {k: set(v) for k, v in (ignore or {}).items()}
    if agent is None and any(c.request for c in cases):
        raise ValueError("cases with a request need an agent (test_agent.TestAgent)")
    names = [c.name for c in cases]
    if len(set(names)) != len(names):
        raise ValueError("every case needs its own name: the rows after each case are kept by name")
    app_db, port_db, _ = _copies(prefix)
    report = Report(schema.name, base, ignore, list(expected or []), match=dict(match or {}),
                    drop=dict(drop or {}), presence={k: set(v) for k, v in (presence or {}).items()},
                    defaults=key_defaults(schema),
                    time_zone=schema.time_zone.name if schema.time_zone else None, isolated=isolated)
    port_start = f"{port_db}_start"  # isolated: the port's copy as first built, each case's start
    held = contextlib.ExitStack()  # the original app is this run's until it ends: no other run uses or stops it
    held.enter_context(applock.holding(applock.key_for_dsn(cluster.admin), purpose=f"twin run {prefix}"))
    try:
        cluster.copy(template, app_db)
        cluster.copy(template, port_db)
    except BaseException:
        held.close()
        raise
    ifaces = None
    try:
        build_port(cluster, port_db, schema, rules, base=base, owner=owner, users=[c.user for c in cases], now=now)
        if isolated:
            cluster.copy(port_db, port_start)
        solved: dict[str, dict[str, Any]] = {}
        if agent is not None and isolated:  # every solve starts from the port's start: all of them first
            lock = threading.Lock()
            with ThreadPoolExecutor(max_workers=agent_workers) as ex:
                futures = {c.name: ex.submit(solve_on_copy, agent, cluster, port_start, c, schema, lock)
                           for c in cases if c.request}
                solved = {n: f.result() for n, f in futures.items()}
        tables = matched_tables(compared_tables(cluster, app_db, schema, base), report)
        report.start = snapshot(cluster, app_db, base, tables, report.drop)
        ifaces = _Interfaces(cluster, port_db, schema, rules, device, device_wait)
        seen: dict[str, str] = {}
        api.start(app_db, now)
        try:
            outside = extra_rows(api)  # what the app keeps outside PostgreSQL, matched with the port's own tables
            if outside:
                report.outside = outside_tables(cluster, port_db, base, outside, report)
                report.start.update({t: _keyed(rows.values(), report.outside[t], report.drop.get(t))
                                     for t, rows in outside.items()})
            for case in cases:
                if isolated and report.cases:  # both copies back to the start state
                    ifaces.close()
                    cluster.drop(app_db)
                    cluster.copy(template, app_db)
                    cluster.drop(port_db)
                    cluster.copy(port_start, port_db)
                    prepare_copy(cluster, port_db, schema, [c.user for c in cases])
                    ifaces = _Interfaces(cluster, port_db, schema, rules, device, device_wait)
                    if callable(getattr(api, "reset", None)):
                        api.reset()
                    seen = {}  # a case's differences are its own
                calls, _ = call_api(api, case.api)
                settle(api)  # the app's background work for these calls ends before its rows are read
                attempt = None
                if case.request:
                    attempt = solved.get(case.name)
                    if attempt is None:  # one pair of copies: from where the earlier cases left the port's copy
                        ifaces.close()
                        attempt = solve_on_copy(agent, cluster, port_db, case, schema)
                    ran = run_statements(ifaces(case.user), attempt["committed"], attempt.get("committed_results"))
                else:
                    ran = run_statements(ifaces(case.user), case.sql)
                worked = drain_queues(cluster, port_db, schema, bindings, base=base, owner=owner) if bindings else []
                app_rows = snapshot(cluster, app_db, base, tables, report.drop)
                port_rows = snapshot(cluster, port_db, base, tables, report.drop)
                if report.outside:
                    app_rows.update({t: _keyed(rows.values(), report.outside[t], report.drop.get(t))
                                     for t, rows in extra_rows(api).items()})
                    port_rows.update(snapshot(cluster, port_db, base, list(report.outside.items()), report.drop))
                diffs = compare_rows(app_rows, port_rows, report.ignore, report.presence, report.defaults)
                for d in diffs:
                    seen.setdefault(diff_id(d), case.name)
                now_diff, now_expected = split_expected(diffs, report.deliberate, seen)
                app_refused = any(c["outcome"] != "taken" for c in calls)
                seen_refusals = attempt["statements"] if attempt is not None else ran  # the agent's own outcomes
                if attempt is not None:
                    port_refused = (not wrote(attempt["committed"])
                                    and any(s["outcome"] == "refused" for s in attempt["statements"]))
                else:
                    port_refused = any(s["outcome"] == "refused" for s in ran)
                taken_differently, because = app_refused != port_refused, None
                if taken_differently:
                    because = next((e.because() for e in report.deliberate if e.in_case(case.name)
                                    and (e.matches_refusal(seen_refusals) if port_refused
                                         else e.matches_app_refusal(calls))),
                                   None)
                    if because is None:
                        report.taken_differently.append(case.name)
                    else:
                        report.expected_taken_differently.append({"case": case.name, "because": because})
                report.after[case.name] = app_rows
                agent_part = {} if attempt is None else {"agent": {
                    "request": case.request, "ended": attempt["ended"], "answer": attempt["answer"],
                    "turns": attempt["turns"], "sent": attempt["statements"],
                    "cost_usd": round(sum((c.get("cost_usd") or 0) for c in attempt["calls"]), 4)}}
                report.cases.append({"case": case.name, "user": case.user, "api": calls, "statements": ran,
                                     **agent_part, **({"worker": worked} if worked else {}),
                                     "differences": now_diff, "expected": now_expected,
                                     "new": [d for d in now_diff if seen[diff_id(d)] == case.name],
                                     "taken_differently": taken_differently and because is None,
                                     **({"taken_differently_expected": because} if because else {}),
                                     **({"copies": [app_db, port_db]} if keep and not report.cases else {})})
            if isolated:  # every case's own differences, each first seen at its case
                report.differences = [{**d, "first_case": c["case"]} for c in report.cases for d in c["differences"]]
                report.expected = [{**d, "first_case": c["case"]} for c in report.cases for d in c["expected"]]
            else:
                report.first_seen = dict(seen)
                last = report.cases[-1] if report.cases else {"differences": [], "expected": []}
                report.differences = [{**d, "first_case": seen[diff_id(d)]} for d in last["differences"]]
                report.expected = [{**d, "first_case": seen[diff_id(d)]} for d in last["expected"]]
        finally:
            api.stop()
    finally:
        try:
            if ifaces is not None:
                ifaces.close()
            cluster.drop(port_start)
            if not keep:
                cluster.drop(app_db)
                cluster.drop(port_db)
        finally:
            held.close()
    return report


def prepare_copy(cluster: Cluster, db: str, schema: S.StateSchema, users: Iterable[str]) -> None:
    """What a copy of a built port lacks, since PostgreSQL keeps it per database and CREATE DATABASE ... TEMPLATE does
    not copy it: each user's login settings there (pg.user_sql: the search_path that finds me() and the app's now(),
    the default isolation) and the state spec's time zone (Firefly III 6.7.9, 2026-11-25: the first isolated run's
    copies answered every me() with 42883, function me() does not exist)."""
    with cluster.connect(db) as c:
        if (zone := pg.database_zone_sql(schema)):
            c.execute(zone)
        for u in sorted(set(users)):
            c.execute(pg.user_sql(schema.name, u, password=cluster.user_password))


# ── 4e: finding what to fix ─────────────────────────────────────────────────────────────────────────────────────────
def replay(report: Report, case_name: str, *, cluster: Cluster, template: str, schema: S.StateSchema,
           rules: pg.Rules, base: str, owner: str, now: dt.datetime | None = None, device: Any = None,
           device_wait: float | None = None, bindings: list[Any] | None = None) -> dict[str, Any]:
    """The statements the port side ran, from the first case to `case_name` (an isolated run's: that case's alone), on
    a fresh port copy with no agent (and, with `bindings`, its queues run after each case as in the run), compared with
    the app side's rows after that case: whether the differences that first appeared at that case come back
    (reproduced)."""
    k = [c["case"] for c in report.cases].index(case_name)
    ran = report.cases[k:k + 1] if report.isolated else report.cases[:k + 1]
    _, db, _ = _copies("replay")
    cluster.copy(template, db)
    ifaces = None
    try:
        users = [c["user"] for c in ran]
        build_port(cluster, db, schema, rules, base=base, owner=owner, users=users, now=now)
        ifaces = _Interfaces(cluster, db, schema, rules, device, device_wait)
        outcomes = []
        for c in ran:
            kept = [s for s in c["statements"] if not (s["sql"] == "ROLLBACK" and s.get("result") ==
                                                       "the case left its transaction open")]
            outcomes = run_statements(ifaces(c["user"]), [s.get("sent", s["sql"]) for s in kept],
                                      [s.get("asked") for s in kept] if any("asked" in s for s in kept) else None)
            if bindings:
                drain_queues(cluster, db, schema, bindings, base=base, owner=owner)
        # the tables the run compared: those the app's database holds (the template), not the port's own tables that
        # build_port adds, which the app side has no rows of (Immich v1.6.0_10-dev's background_tasks, 2026-11-27:
        # its queue rows came back as differences only the replay saw)
        tables = (matched_tables(compared_tables(cluster, template, schema, base), report)
                  + list(report.outside.items()))
        found = compare_rows(report.after[case_name], snapshot(cluster, db, base, tables, report.drop), report.ignore,
                             report.presence, report.defaults)
        first_seen = {diff_id(d): case_name for d in found} if report.isolated else report.first_seen
        diffs, _ = split_expected(found, report.deliberate, first_seen)
    finally:
        if ifaces is not None:
            ifaces.close()
        cluster.drop(db)
    return {"reproduced": reproduced(report.cases[k], diffs, outcomes), "differences": diffs, "statements": outcomes}


def reproduced(run_case: dict[str, Any], diffs: list[dict[str, Any]], outcomes: list[dict[str, Any]]) -> bool:
    """Whether a replay brings the case's difference back: the differences that first appeared at the case are among
    the replay's, and its statements end as they did in the run. The differences earlier cases left need not come
    back, since replaying those cases can shift them (Firefly III 6.7.9, 2026-11-25: requiring every difference to come
    back sent a missing sentence, the exchange rates the app adds with a new user, to the agent side as the run's)."""
    same_rows = {diff_id(d) for d in run_case["new"]} <= {diff_id(d) for d in diffs}
    return same_rows and [o["outcome"] for o in outcomes] == [s["outcome"] for s in run_case["statements"]]


TRIAGE_SYSTEM = """You find what to fix after a twin test of a ported app. The same change was made twice on copies \
of one database: once through the app's own API, which is the reference for what the app does, and once as SQL \
statements sent through our agent interface, which runs them over the app's tables under state rules (access \
sentences A, triggers T and state constraints S, each written in the state spec and translated into SQL). After the \
change the two copies' rows differ, or one side refused the change and the other took it. The statements were \
replayed without any agent and the difference came back, so it is not the run's.

Name the cause, one of:
- "statements": the statements do not make the change the API calls made (wrong rows, columns or values, a missing \
or extra statement) and the rules did what they say, because the case asks for something else: its statements, or \
the request a user's agent solved, do not ask for what the API calls did (a request that leaves a step out, or a \
call the app refused for a reason the request does not share).
- "agent": a user's agent solved the request, the request asks for what the API calls did, and the state spec's \
sentences tell how to do it, but the agent planned it wrongly (it misread the request or the sentences, chose other \
rows or values, left a step out or stopped early, or did not recover from a refusal it could have recovered from). \
The rules did what they say.
- "sentence": the statements make the API's change and the translated SQL does what its sentence says, but the \
sentence does not say what the app does (the API side shows what the app does). This is also the cause when a \
user's agent did what the request asks as the state spec's sentences describe the tables, and the rows still differ \
because a sentence describes something the app does otherwise (a column note that has a link's two ends the other \
way round) or leaves out what the app does by itself (a row or value the app fills that no trigger fills, so the \
column's default or nothing is left), or because no write the sentences allow can make the change (the agent was \
refused or found no way): the agent cannot know more than the sentences say.
- "translation": the statements make the API's change and the sentence says what the app does, but the translated \
SQL of that rule does not do what its sentence says.
- "server_code" or "device_code": the differing rows are the ones a server-side or device-side function of the \
minimal code library writes, and that function did not run or wrote other values.

Answer one JSON object and nothing else: {"cause": "<one of the six>", "rules": ["<rule id>", ...], "why": "<one or \
two sentences naming the evidence>"}. rules names the state rules involved (empty for "statements" and "agent"). \
For "agent", why also says in a few words what kind of planning mistake it was."""


DECLARED = {"Owner": "the app fills it with the user who adds the row",
            "Delete": "a user's delete sets it to the time instead of removing the row"}


def _table_text(t: S.Table) -> str:
    """A table's entry as 4e's call reads it: its columns, its declarations (without them the call took wger 2.0's
    user_id, set by the app through **Owner**, for a column no trigger fills, 2026-11-27) and its state rules."""
    lines = [f"## {t.qualified} · {t.state}", "| column | type | set by | what it holds |"]
    lines += [f"| {c.name} | {c.type_text} | {', '.join(c.set_by)} | {c.holds.clean} |" for c in t.columns]
    lines += [f"**{d}** `{c}`: {DECLARED[d]}" for d, c in t.declarations()]
    lines += [f"- {s.id} {s.text.clean}" for s in t.state_rules()]
    return "\n".join(lines)


def _rule_entries(rules: pg.Rules, compiled: dict[str, Any] | None, ids: list[str]) -> dict[str, Any]:
    if compiled is not None:
        raw = compiled.get("rules", compiled)
        return {i: raw[i] for i in ids if i in raw}
    out = {}
    for i in ids:
        for part in (rules.read, rules.write, rules.triggers, rules.constraints):
            if i in part:
                v = part[i]
                out[i] = dataclasses.asdict(v) if dataclasses.is_dataclass(v) else v
    return out


def involved(schema: S.StateSchema, case: dict[str, Any], diffs: list[dict[str, Any]]) -> list[S.Table]:
    """The tables a triage call reads: those whose rows differ and those a refusal names a rule of."""
    names = {d["table"] for d in diffs}
    for s in case["statements"] + (case.get("agent") or {}).get("sent", []):
        for rid in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\.[ATS]\d+\b", s.get("error", "")):
            names.add(rid)
    return [t for t in schema.tables if t.name in names]


def evidence(schema: S.StateSchema, rules: pg.Rules, case: dict[str, Any], diffs: list[dict[str, Any]],
             compiled: dict[str, Any] | None = None) -> str:
    tables = involved(schema, case, diffs)
    ids = [s.id for t in tables for s in t.state_rules()]
    ids += [s.id for t in tables for s in schema.across_reading(t.name) if s.id not in ids]
    code = [i for i in schema.app_code if i.follows and any(i.follows.split(".")[-1] == t.name for t in tables)]
    agent = case.get("agent")
    solved = ([f"## The user's request, which the agent solved on a copy of its own (it ended: {agent['ended']}; "
               f"its answer: {agent['answer']!r})", agent["request"],
               "## Everything the agent sent, in order, and what came back",
               json.dumps(agent["sent"], indent=1, default=str)[:20000]] if agent else [])
    parts = [f"# Case {case['case']} (as user {case['user']})", "## The app's API calls and what the app did",
             json.dumps(case["api"], indent=1, default=str), *solved,
             "## The statements " + ("the agent committed, run again" if agent else "sent")
             + " through our agent interface and what each did",
             json.dumps(case["statements"], indent=1, default=str),
             "## Where the copies differ after this case (app: the app's copy; port: ours)",
             json.dumps(diffs[:100], indent=1, default=str),
             "# The state spec's entries of the tables involved", *[_table_text(t) for t in tables],
             *(["## State constraints across tables that read them",
                *[f"- {s.id} {s.text.clean}" for t in tables for s in schema.across_reading(t.name)]]
               if any(schema.across_reading(t.name) for t in tables) else []),
             "# Their translated rules (step 2's SQL)", json.dumps(_rule_entries(rules, compiled, ids), indent=1),
             "# Minimal code library functions that follow these tables",
             "\n".join(f"- {i.name} · {i.side}: {i.text.clean}" for i in code) or "(none)"]
    return "\n\n".join(parts)


def _draft_example(report: Report, case: dict[str, Any], verdict: dict[str, Any], diffs: list[dict[str, Any]],
                   schema: S.StateSchema) -> dict[str, Any]:
    """The write as a draft step-2 example (rule_checker.py's format): the rows before the case of the tables whose
    rows differ, the case's statements as one transaction (the runner commits it), and the app's rows after."""
    k = [c["case"] for c in report.cases].index(case["case"])
    before = report.start if k == 0 or report.isolated else report.after[report.cases[k - 1]["case"]]
    after = report.after[case["case"]]
    tables = sorted({d["table"] for d in diffs})
    p = schema.name
    taken = all(c["outcome"] == "taken" for c in case["api"])
    stmts = [s["sql"] for s in case["statements"] if (re.match(r"\s*(\w+)", s["sql"]) or [None, ""])[1].upper()
             not in ("BEGIN", "START", "COMMIT", "END", "ROLLBACK", "ABORT")]
    ex: dict[str, Any] = {"draft": True, "kind": "accept" if taken else "refuse", "as": case["user"],
                          "given": {f"{p}.{t}": list(before.get(t, {}).values())[:MAX_ROWS] for t in tables},
                          "statements": stmts, "why": verdict.get("why", ""),
                          "from": f"step 4 twin, case {case['case']}"}
    if verdict.get("rules"):
        ex["rule"] = verdict["rules"][0]
    if taken:
        keys = {(d["table"], json.dumps(d["key"], sort_keys=True)) for d in diffs}
        ex["after"] = {f"{p}.{t}": [r for k2, r in after.get(t, {}).items()
                                    if (t, json.dumps(json.loads(k2), sort_keys=True)) in keys]
                       for t in tables}
    elif verdict.get("rules"):
        ex["by"] = verdict["rules"][0]
    return ex


def triage(report: Report, case_name: str, *, cluster: Cluster, template: str, schema: S.StateSchema,
           rules: pg.Rules, base: str, owner: str, now: dt.datetime | None = None, device: Any = None,
           device_wait: float | None = None, compiled: dict[str, Any] | None = None,
           call: llmcalls.Call | None = None, effort: str | None = None,
           bindings: list[Any] | None = None) -> dict[str, Any]:
    """Where the difference first seen at `case_name` goes back to: the run (no call), or the cause a call names."""
    case = next(c for c in report.cases if c["case"] == case_name)
    if not case["new"] and not case["taken_differently"]:
        return {"case": case_name, "cause": None, "why": "no difference first appears at this case"}
    again = replay(report, case_name, cluster=cluster, template=template, schema=schema, rules=rules, base=base,
                   owner=owner, now=now, device=device, device_wait=device_wait, bindings=bindings)
    if not again["reproduced"]:
        return {"case": case_name, "reproduced": False, "cause": "run", "rules": [],
                "why": "replayed without an agent, the statements do not leave the same rows or outcomes",
                "back_to": BACK_TO["run"], "replay": again}
    diffs = case["new"] or case["differences"]
    prompt = evidence(schema, rules, case, diffs, compiled)
    effort = effort or llmcalls.EFFORT["twin_triage"]
    text, meta = (call or llmcalls.claude_uncached)(prompt, TRIAGE_SYSTEM, effort)
    try:
        answer = llmcalls.parse_json(text)
    except Exception as e:  # noqa: BLE001
        return {"case": case_name, "reproduced": True, "cause": None, "why": f"unreadable answer: {e}",
                "answer": text, "meta": meta}
    cause = answer.get("cause") if isinstance(answer, dict) else None
    if cause not in CAUSES:
        return {"case": case_name, "reproduced": True, "cause": None, "why": f"unknown cause {cause!r}",
                "answer": answer, "meta": meta}
    verdict = {"case": case_name, "reproduced": True, "cause": cause, "rules": list(answer.get("rules") or []),
               "why": answer.get("why", ""), "back_to": BACK_TO[cause],
               "meta": {k: meta.get(k) for k in ("model", "effort", "cost_usd", "usage") if k in meta}}
    if cause == "translation":
        verdict["example"] = _draft_example(report, case, verdict, diffs, schema)
    return verdict
