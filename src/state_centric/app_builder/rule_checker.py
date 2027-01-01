"""Step 2 of the app builder, the Translator (README.md §단계 2): each state rule of a
state spec translated into SQL once, examples of it written by a call that never sees that SQL, every example run on
PostgreSQL 16 with all the rules on, and the failed ones read by a call that wrote neither, to find what to fix.

    python3 -I rule_checker.py APP_JSON translate [--only ID,...] [--force]   2a: each rule's entry, each SQL function
    python3 -I rule_checker.py APP_JSON examples [--only ID,...] [--force]    2b: each rule's examples
    python3 -I rule_checker.py APP_JSON twin-examples [--triage PATH]        step 4's translation finds join the
                                                                            examples (twin_examples); then fix
    python3 -I rule_checker.py APP_JSON story-examples [--triage PATH]       on a story-built app, each of step 4's
                                                                            translation finds goes to its rule's
                                                                            example writer (story_examples); then fix
    python3 -I rule_checker.py APP_JSON run (--dsn DSN | --docker)      2c: every example, each in a fresh database
    ... fix (--dsn DSN | --docker) [--rounds 2] [--only ID,...]         2d: run, find what to fix, fix, run again,
                                                                            then 2e: what still fails, in words;
                                                                            --only reviews and fills only those
        [--run-only ID,...]                                                 run (and fix): only those rules' examples
                                                                            run, the others keep their results
    ... all (--dsn DSN | --docker) [--rounds 2]                         translate, examples, then fix
(run, fix and all need psycopg.
--docker starts a throwaway postgres:16 container on runs.HOST: directly when this runs there, through an ssh
tunnel from anywhere else.)

APP_JSON is an app's app.json (port.py's Config): each command is a new run of step 2 (runs.py), which reads the
state spec from step 1's latest run and starts from a copy of step 2's latest run, and a port's database settings come
from app.json's rule_checker field unless --setup, --base, --tables or --me-type names them. Every example runs in the
state spec's time zone (its **Time zone** line, which step 3 deploys the app in and step 4 runs the port in; with a
zone per user, each example's session in its user's). A path to a state spec (.md) instead runs on that file, with the
outputs beside it or in --out. What the step keeps (<version>…):

    <version>.compiled.json   the translated rules (format exoapp-compiled/2, ../exoapp/README.md §translated rules),
                              each entry with its sentence's sha256, its examples' results and its status, and a
                              state constraint's with the tables its check reads in 2c's build (tables_read); an SQL
                              function stays its CREATE FUNCTION text in functions, its notes in function_notes
    <version>.examples.jsonl  the examples, one per line (format below)
    <version>.runs.json       the last run: each example's outcome (2c)
    <version>.fixes.jsonl     each verdict of 2d and what was done with it, and each new translation a round undid
                              because it broke rules that passed before (kept in that entry's broke, with the
                              examples it broke, for its next review and translation)
    <version>.failures.json   each rule that still fails after the last round, in words for the developer (2e): a
                              summary and each failed example's situation, write, expected and actual outcome
    <version>.prompts.jsonl   every prompt and system text once by its sha256
    calls.jsonl               every call of the run: step, rule, usage, cost, seconds, the code and CLI it ran with

The calls (all claude-opus-5-5 through ../eval/llm.py, effort in llmcalls.EFFORT): translate (2a), rule_examples
(2b), confirm_unviolable (2b: a claim that no write breaks a rule, read by a call that did not make it), find_fix (2d),
explain_failure (2e: after the last round, each rule that still fails told in words by a call that sees neither its
translation nor 2d's verdicts, so that the developer reviews failures without reading SQL).
Each puts what all its calls share — the instructions, the format, the whole state spec, the tables — in the system
prompt, and the rule in the prompt: the first call of a batch runs alone and writes the shared part to the prompt
cache, the rest read it from there (run_warm). A batch of one runs with caching off.

An example (one JSON object; the id is "<rule>#<n>"):
    {"id", "rule", "kind": "refuse", "as": <user id>, "given": {"<app>.<table>": [{column: value}, …]},
     "statements": ["<SQL>", …], "by": "<the rule's own id>", "why"}
                     (passes only when the refusal names the rule it tests: a write another rule refuses first
                     never reaches that rule's check)
    kind "accept": … "after": {"<app>.<table>": [{columns that matter}]}, "gone": {"<app>.<table>": [{key}]}
    kind "read":   … "statements": ["SELECT …"], "rows": [[value, …], …]   (every row returned; order free)
    kind "function": "call": "SELECT <app>.<f>(…)", "value": <expected>, "tolerance": <number, optional>
                     (a set-returning function returns any number of rows: a list value is its rows, order free;
                     with an "as", the call runs as that user, as an agent's statement calls the function, else as
                     the superuser)
    kind "unviolable": "claim": "kept_by_rule" | "allows_all_visible", "because": "<rule id>" or ["<rule id>", …],
                     "why", and, once the confirming call has read it, "confirmed": {"agree": true | false, "why",
                     "path" (refused: the write that nothing the claim names stops)}; a claim made again after a
                     refusal also has "answers": [{"refusal": <n>, "blocked_by": "<id or function>" | […], "how"}]
                     for the rule's "claim_refusals" (every example of the rule carries them, set by 2b, not the
                     writer)
    kind "broken":   "given": {…}, "violations": ["<key>", …]   (no user, no statement: a state constraint's check)
Some rules no write can break, so no refused example exists: a state constraint that other rules keep every breaking write away from ("kept_by_rule", because names them: a
trigger that changes the write so that the state keeps it, or an access write sentence that refuses the write before
the commit, as Firefly III's account_piggy_bank.A2 refuses every raise that would put a piggy bank over the target
across.S10 bounds it by), and a write sentence that allows every row the read sentence lets the user see
("allows_all_visible", because names the A1 sentence). The example writer may then write the claim instead of the
refused example; a call that saw the sentences, the claim and its reason but none of the examples' SQL confirms it or
not (confirm_claims). A "kept_by_rule" claim also comes with a broken example: a state that breaks the constraint,
loaded without any rule (no trigger, no access check), which the constraint's check must find, exactly the rows in
violations; the constraint stays, as the net for a write the other rules miss. "trigger_kept", the claim's name in
examples written before 2026-11-27 (its because a trigger), is read as "kept_by_rule". A confirming call that does not
agree names the write that nothing the claim names stops; the rule's rewritten examples carry each such refusal, and a
claim made again answers each one (what stops that write, named in because too: a rule, or an SQL function a named rule
calls) or the writer gives the claim up for a refused example through that write; the next confirming call checks the
answered writes first, and a claim that leaves one unanswered fails without a call. So a claim converges instead of
being refused and confirmed in turn (refusal_of, refusals_of, unanswered).
2c runs each one in a fresh database copied from a template that pg.emit built with every rule: the given rows are
loaded into the full tables as a migration loads them (no trigger, no check), the clock is frozen at CLOCK, every
session runs in the app's time zone, and the statements run as the user in one transaction that then commits. An
access refusal is SQLSTATE 42501 and names the access sentences (a column the user may not set gives PostgreSQL's
own "permission denied for table <t>", which counts as a refusal by that table's write sentences); a state-constraint
refusal is 23514 at COMMIT and names the constraints. Any other error is an error, not a refusal. A broken example
runs no statement: its given rows are loaded the same way, and the constraint's translated violation query (its view in
exoapp_sys.constraints) must return the keys in violations and no others. A rule passes when every one of its examples
passes and none of the kinds it needs is missing (coverage_problems; a read that calls a function counts as its
call): a confirmed "allows_all_visible" claim stands in
for the refused write, a confirmed "kept_by_rule" claim with a passing broken example does; a claim not confirmed fails
with the confirming call's reason and leaves the refused example missing, as if the claim had not been made.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
sys.path[:0] = [str(SHARED), str(HERE)]  # python -I leaves the script's folder off sys.path
import runs  # noqa: E402
from exoapp import agent_interface, llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

llm = llmcalls.llm
FORMAT_DOC = SHARED / "exoapp" / "README.md"  # §translated rules: the format the translation follows
CLOCK = "2026-11-24 10:00:00+00"  # every example runs at this time (exoapp_sys.clock)
CLOCK_TEXT = "2026-11-24T10:00:00Z"
CLOCK_SENTENCE = f"the examples' clock reads {CLOCK_TEXT}."  # in RUN_RULES; run_rules adds the app's time zone
KINDS = {"A1": "read", "A": "write", "T": "trigger", "S": "constraint"}
KIND_WORDS = {"read": "access sentence that says which rows the user sees (a read rule)",
              "write": "access sentence that says what the user may write (a write rule)",
              "trigger": "trigger", "constraint": "state constraint",
              "declaration": "declaration of the table, which the frame carries out the same way on every table that "
                             "has it (not a translated rule)"}
ROLE_LOCK = threading.Lock()  # pg.user_sql grants a role; two databases granting the same one at once collide
ACCESS_ID = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\.A\d+\b")  # a table name may be camelCase (Zotero's itemData)
CONSTRAINT_ID = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\.S\d+\b")
DENIED_TABLE = re.compile(r"permission denied for (?:table|view|relation) \"?([A-Za-z_][A-Za-z0-9_]*)\"?")


# ── where things are kept ────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Files:
    """The state spec the step reads and the stem every output is named from (<dir>/<version>), the call log, and
    what the database needs: the PostgreSQL schema holding the full tables (None: <app>_app, named from the state spec,
    a new app), SQL that makes a port's own tables before pg.emit, the type of a user id, and a port's CREATE TABLE
    text for the translation (None: written from the state spec)."""
    schema: Path
    stem: Path
    calls: Path
    base: str | None = None
    setup_sql: Path | None = None
    me_type: str = "text"
    tables_sql: Path | None = None
    run: runs.Run | None = None  # an app's run of step 2, closed when the command ends
    owner: str | None = None  # a port: the app's database role that owns its tables (None: <app>_owner, pg.emit)
    language: str = "en"  # app.json's language: "ko" has the calls write their reasons in Korean (in_language)

    def __post_init__(self) -> None:
        self.stem.parent.mkdir(parents=True, exist_ok=True)

    def path(self, suffix: str) -> Path:
        return Path(str(self.stem) + suffix)

    @classmethod
    def from_app(cls, app_json: Path, command: str, given: dict[str, Any] | None = None) -> Files:
        """An app's files for one command: a new run of step 2 (runs.py) that reads the state spec from step 1's
        latest run. A port's database settings are app.json's rule_checker field ({"setup", "base", "me_type",
        "tables", "owner"}; setup and tables are files beside app.json), each replaced by the one the command names;
        owner is the app's role that owns its tables, as deploy.owner names it for step 3, when it is not pg.emit's
        default <app>_owner (ListenBrainz's belong to the role listenbrainz). The app's time zone is the state spec's
        (zone_of), not app.json's."""
        from port import Config  # noqa: PLC0415 - the app's paths, as step 1 keeps them
        if "time_zone" in ((json.loads(Path(app_json).read_text(encoding="utf-8")).get("deploy")) or {}):
            raise SystemExit(f"{app_json}: deploy.time_zone is gone: the time zone is the state spec's **Time zone** "
                             "line; remove it from app.json")
        cfg = Config.load(app_json)
        kw: dict[str, Any] = {}
        for key, value in (cfg.rule_checker or {}).items():
            if key in ("setup", "tables"):
                kw[f"{key}_sql"] = cfg.home / value
            elif key in ("base", "me_type", "owner"):
                kw[key] = value
            else:
                raise SystemExit(f"{app_json}: rule_checker has an unknown key {key!r}")
        kw.update({k: v for k, v in (given or {}).items() if v is not None})
        run = cfg.open_run("step2", command)
        return cls(cfg.file(".md"), run.file(cfg.version), run.file("calls.jsonl"), run=run, language=cfg.language,
                   **kw)

    @classmethod
    def beside(cls, schema_path: Path, out: Path | None = None, **kw: Any) -> Files:
        schema_path = Path(schema_path)
        out = Path(out) if out else schema_path.parent
        return cls(schema_path, out / schema_path.stem, out / "calls.jsonl", **kw)


def zone_of(schema: S.StateSchema) -> str | None:
    """The database's time zone for the state spec's examples: its **Time zone**, or, with a zone per user, the zone
    of a user whose row has none (each example's session then takes its user's: statements_as). None: UTC (a fragment)."""
    return schema.time_zone.name if schema.time_zone is not None else None


def kind_of(s: S.Statement) -> str:
    if s.kind == "A":
        return "read" if s.number == 1 else "write"
    return KINDS[s.kind]


def rules_of(schema: S.StateSchema) -> list[S.Statement]:
    return schema.statements()


def sql_functions(schema: S.StateSchema) -> list[S.AppCodeItem]:
    return [i for i in schema.app_code if i.side == "sql"]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def context_sha(schema: S.StateSchema, own: str | None, text: str) -> str:
    """The sha256 of the parts of the state spec a translation of `text` leans on beyond the text itself: its own table
    and every table it names (each one's columns, keys, Owner and Delete, not its rules), the SQL functions it names,
    and the time zone. translate does a rule or function again when this changes, as when its sentence changes: a
    findings round that added keys to a Keys list "below" an unchanged sentence left the old SQL deployed, refusing
    every new key (Immich red-line user_preferences.S1, 2026-12-04)."""
    names = ([own] if own else []) + S.named_tables(text, schema.name)
    parts: list[Any] = []
    for name in dict.fromkeys(names):
        t = schema.table(name)
        if t is None:
            continue
        parts.append({"table": t.name, "state": t.state, "ui": t.ui,
                      "one_line": t.one_line.clean if t.one_line else None,
                      "columns": [[c.name, c.type_text, c.note, c.key, list(c.set_by), c.holds.clean, c.hidden]
                                  for c in t.columns],
                      "keys": [[k.key, k.patterns, k.value_form.clean, k.default, k.does.clean] for k in t.keys],
                      "keys_columns": list(t.keys_columns), "owner": t.owner, "delete": t.delete})
    for f in schema.app_code:
        if re.search(rf"\b{re.escape(f.name)}\b", text):
            parts.append({"function": f.name, "args": f.args, "text": f.text.clean})
    tz = schema.time_zone
    parts.append({"time_zone": [tz.name, tz.table, tz.column, tz.user_column] if tz else None})
    return sha(json.dumps(parts, ensure_ascii=False, sort_keys=True))


def table_word(s: S.Statement, schema: S.StateSchema) -> str:
    return "across tables" if s.id.startswith("across.") else f"{schema.name}.{s.table}"


# ── the artifacts ────────────────────────────────────────────────────────────────────────────────────────────────
def load_compiled(files: Files, schema: S.StateSchema) -> dict[str, Any]:
    p = files.path(".compiled.json")
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("format") == pg.FORMAT:
            data.setdefault("functions", {})
            data.setdefault("function_notes", {})
            return data
    return {"format": pg.FORMAT, "schema_sha256": schema.sha256, "me_type": files.me_type, "rules": {},
            "functions": {}, "function_notes": {}}


def save_compiled(files: Files, data: dict[str, Any]) -> None:
    files.path(".compiled.json").parent.mkdir(parents=True, exist_ok=True)
    files.path(".compiled.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load_examples(files: Files) -> list[dict[str, Any]]:
    p = files.path(".examples.jsonl")
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_examples(files: Files, examples: list[dict[str, Any]]) -> None:
    files.path(".examples.jsonl").parent.mkdir(parents=True, exist_ok=True)
    files.path(".examples.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in examples),
                                             encoding="utf-8")


def log_call(files: Files, step: str, key: str, answer: llmcalls.Answer) -> None:
    """One line per call in runs/calls.jsonl: what ran, what it cost, and with which code and CLI."""
    meta = answer.meta or {}
    usage = meta.get("usage") or {}
    record = {"step": step, "id": key, "when": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
              "model": llm.MODEL, "models": meta.get("models"), "effort": meta.get("effort"),
              "cache": meta.get("cache", True), "usage": usage, "cost_usd": meta.get("cost_usd"),
              "seconds": meta.get("seconds"), "prompt_sha256": answer.prompt_sha256,
              "system_sha256": answer.system_sha256, "error": answer.error,
              **{k: meta.get(k) for k in ("commit", "uncommitted", "claude_version")}}
    files.calls.parent.mkdir(parents=True, exist_ok=True)
    with files.calls.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def timed(call: llmcalls.Call) -> llmcalls.Call:
    def run(prompt: str, system: str, effort: str) -> tuple[str, dict[str, Any]]:
        t0 = time.monotonic()
        text, meta = call(prompt, system, effort)
        return text, {**meta, "seconds": round(time.monotonic() - t0, 1)}
    return run


def run_warm(jobs: list[llmcalls.Job], call: llmcalls.Call, workers: int,
             uncached: llmcalls.Call | None = None) -> dict[Any, llmcalls.Answer]:
    """Each job's answer by its key. Jobs that share a system prompt: the first runs alone and writes it to the
    prompt cache, the rest run after it and read it. A job whose system prompt no other job shares runs through
    `uncached` (caching off), since nothing would read its cache entry back."""
    groups: dict[str, list[llmcalls.Job]] = {}
    for job in jobs:
        groups.setdefault(job.system, []).append(job)
    first, later = [], []
    for group in groups.values():
        if len(group) == 1 and uncached is not None:
            group[0].call = timed(uncached)
        first.append(group[0])
        later += group[1:]
    t_call = timed(call)
    answers = llmcalls.run_all(first, t_call, workers) + llmcalls.run_all(later, t_call, workers)
    return {a.key: a for a in answers}


def default_uncached(call: llmcalls.Call) -> llmcalls.Call:
    return llmcalls.claude_uncached if call is llmcalls.claude else call


# ── what every call is told ──────────────────────────────────────────────────────────────────────────────────────
def format_text() -> str:
    """../exoapp/README.md §translated rules, as written there (the format's one source)."""
    text = FORMAT_DOC.read_text(encoding="utf-8")
    m = re.search(r"^### translated rules\n(.*?)(?=^## )", text, re.DOTALL | re.MULTILINE)
    if not m:
        raise SystemExit(f"{FORMAT_DOC}: §translated rules not found")
    return m.group(1).strip()


_SETUP_TABLE = re.compile(r'^CREATE TABLE (\w+|"[^"]*")\.(\w+|"[^"]*") \((.*?)\n\);', re.M | re.S)


def port_tables_sql(schema: S.StateSchema, setup: str, base: str | None = None) -> str:
    """A port's tables as the app's own setup SQL makes them (pg_dump's CREATE TABLE blocks), under the agent's
    names, and the tables the app's database lacks as pg.emit adds them; only the tables the state spec describes.
    A table of another of the base schemas than the first is the state spec's <schema>__<table> (pg.base_schemas)."""
    schemas = pg.base_schemas(base) if base else []
    made = {}
    for m in _SETUP_TABLE.finditer(setup):
        nsp, rel = m.group(1).strip('"'), m.group(2).strip('"')
        made[f"{nsp}__{rel}" if schemas and nsp != schemas[0] else rel] = m.group(3)
    out = []
    for t in schema.tables:
        q = f"{schema.name}.{pg.ident(t.name)}"
        if t.name in made:
            # a column the app's table lacks, which pg.emit adds (an app built from user stories over a port)
            have = {m.group(1) or m.group(2) for m in re.finditer(r'^\s*(?:"([^"]+)"|(\w+))\s', made[t.name], re.M)}
            added = "".join(f",\n    {pg.ident(c.name)} {pg.port_type(c)}  -- added: the app's database lacks it"
                            for c in t.columns if c.name not in have)
            out.append(f"CREATE TABLE {q} ({made[t.name]}{added}\n);")
        else:
            out.append("-- added by the port: the app's database lacks it\n" + pg.port_table_text(t, q))
    return "\n".join(out)


def tables_sql(schema: S.StateSchema, files: Files) -> str:
    """The tables as PostgreSQL sees them, under the agent's names: a port's own CREATE TABLE text when given, else
    a port's tables from its setup SQL (port_tables_sql), else the columns pg.py makes for a new app."""
    if files.tables_sql is not None:
        return Path(files.tables_sql).read_text(encoding="utf-8")
    if is_port(files) and files.setup_sql is not None:
        return port_tables_sql(schema, Path(files.setup_sql).read_text(encoding="utf-8"), files.base)
    out = []
    for t in schema.tables:
        cols = []
        for c in t.columns:
            line = f"  {c.name} {pg.pg_type(c)}"
            if c.default is not None:
                line += f" DEFAULT { {'now': '(the current time)', 'uuid': '(a new uuid)'}.get(c.default, c.default) }"
            if c.type == "bool":
                line += f" CHECK ({c.name} IN (0, 1))"
            notes = [n for n in (("set by the app" if not c.by_user else ""),) if n]
            cols.append(line + (f"  -- {', '.join(notes)}" if notes else ""))
        keys = ", ".join(t.key_columns)
        body = ",\n".join(cols) + (f",\n  PRIMARY KEY ({keys})" if keys else "")
        out.append(f"CREATE TABLE {t.qualified} (\n{body}\n);")
    return "\n".join(out)


TYPES_NEW = "A bool column holds 0 or 1; a time column holds the stored form its type in the state spec says."
TYPES_PORT = ("The columns have the PostgreSQL types the table definitions show, which a port keeps from the app: a "
              "bool column is boolean (true or false), a time column a timestamp ('YYYY-MM-DD HH:MM:SS') or a date "
              "('YYYY-MM-DD'). Double-quote a column whose name is an SQL key word (\"end\", \"order\").")


# Firefly III 6.7.9, 2026-11-25: a trigger's IF (CASE … THEN … END) THEN without parentheses did not build, and
# three fix rounds blamed the regular expression's $ for ending the dollar-quoting instead.
PLPGSQL = ("In PL/pgSQL, IF and ELSIF read their condition up to the first THEN, so a condition that holds a CASE "
           "expression goes in parentheses: IF (CASE … END) THEN. The frame dollar-quotes every body with a tag the "
           "body does not hold, so a $ in a body (the end of a regular expression) quotes nothing.")


def is_port(files: Files | None) -> bool:
    return files is not None and files.base is not None


def clock_local(time_zone: str | None) -> dt.datetime:
    """The examples' clock as a session in `time_zone` (None: UTC) reads it: a time without a zone."""
    at = dt.datetime.fromisoformat(CLOCK_TEXT.replace("Z", "+00:00"))
    return (at.astimezone(ZoneInfo(time_zone)) if time_zone else at).replace(tzinfo=None)


def run_rules(files: Files | None = None, schema: S.StateSchema | None = None) -> str:
    """How a statement runs, as every prompt of step 2 states it; a port's columns keep the app's own types, and the
    state spec's time zone (its **Time zone**) is every session's, or with a zone per user each user's."""
    text = RUN_RULES.replace(TYPES_NEW, TYPES_PORT) if is_port(files) else RUN_RULES
    zone = schema.time_zone if schema is not None else None
    if zone is not None:
        if CLOCK_SENTENCE not in text:
            raise ValueError("RUN_RULES no longer states the clock as CLOCK_SENTENCE")
        local = ("(current_setting('TimeZone')): a time without a zone, a date, and now() cast to either are local "
                 "times there")
        if zone.per_user:
            said = (f"Every session runs in the time zone of its user: {schema.name}.{zone.table}.{zone.column} of "
                    f"the user's row (the row whose {zone.user_column} is the user), read when the transaction "
                    f"starts, else {zone.name} {local}; in {zone.name} the clock reads "
                    f"{clock_local(zone.name):%Y-%m-%d %H:%M:%S}.")
        else:
            said = (f"Every session runs in the app's time zone, {zone.name} {local}, where the clock reads "
                    f"{clock_local(zone.name):%Y-%m-%d %H:%M:%S}.")
        text = text.replace(CLOCK_SENTENCE, f"{CLOCK_SENTENCE} {said}")
    if schema is not None and any(c.default is not None for t in schema.tables for c in t.columns):
        text += "\n" + DEFAULTS
    return text


DEFAULTS = ("- A column whose type cell in the state spec ends with `default <value>` has that value (`now`: the current time in the column's "
            "form, `uuid`: a new uuid) in a new row whose INSERT leaves the column out, before any trigger of the table runs; an example's given rows get it, too. An INSERT that gives NULL leaves "
            "NULL there, and the rules then see NULL: no trigger puts the default in its place.")


RUN_RULES = f"""How a user's statement runs (the same for every rule and example):
- Every app user logs in as a database role of their own. me() is the id of the user whose statement runs; now() is \
the transaction's start time, and the examples' clock reads {CLOCK_TEXT}.
- Tables are named as the state spec names them (<app>.<table>). {TYPES_NEW}
- A statement meets the state rules in this order. Access, for each row it reaches: the read sentence (A1) decides \
which rows exist for that user at all — reading the others returns nothing, and a write to them changes nothing and is \
not refused — and the hidden columns do not exist in the user's table; a write to a visible row, or a new row, that \
no write sentence (A2, A3, …) allows, or a column no write sentence lets the user set, is refused, naming the access \
sentences. Access checks a statement's rows one at a time, as each is written, so a write sentence's condition that \
reads the tables sees the rows the same statement wrote before that row: when one UPDATE raises two rows, the second \
is checked against the state with the first already raised. Then the triggers, inside the same statement, run as the \
app: they are not access-checked, so a trigger \
may write rows the user cannot. Then, at COMMIT, first the triggers that begin "At COMMIT", each once for each unit \
(as its sentence names it) whose rows the transaction changed, as the app; what they write meets the other triggers, \
and a unit they change after it ran does not run again. Then the state constraints on the final state, whoever wrote \
it: a commit that leaves a row newly breaking one is refused, naming it; rows that already broke it before the \
transaction do not refuse it. A refusal undoes the whole transaction.
- A table's **Owner** `<column>` line: when the user adds a row, the app sets that column to the user (me()) before \
any trigger of the table runs, so the user's INSERT leaves the column out. Its **Delete** `<column>` line: when the \
user deletes a row the write sentences let them delete, the app keeps the row and sets that column to the \
transaction's time instead (the DELETE counts the row; one whose column is set already keeps its time), and a trigger \
about deleting such a row runs on that change of the column."""


def translate_system(schema: S.StateSchema, files: Files) -> str:
    return f"""You translate the state rules of one app's state spec into SQL for PostgreSQL 16. Each request \
names one rule, or one SQL function of the minimal code library; you answer with its entry as one JSON object and \
nothing else — no prose, no code fence.

The format of an entry, as the app builder defines it (in Korean). Follow it exactly.

<format>
{format_text()}
</format>

{run_rules(files, schema)}

What the translation must also respect:
- me() has type {files.me_type}. Write every table as the agent names it ({schema.name}.<table>); do not invent \
tables or columns — the state spec below is complete.
- An access condition, of a read sentence (A1) or a write sentence (A2, A3, …), decides from the app's true \
state: a subquery in it sees every row of the tables it reads, whoever they belong to and whether or not the user may \
see them; nothing narrows it to the user's rows. Where the sentence speaks of the user's rows, or of rows the user \
sees, write that into the subquery: … = me(), or that table's A1 condition, which may also leave out deleted rows. \
Where it speaks of other users' rows too, read every user's rows.
- A read sentence's condition is on a row of the rule's own table: inside a subquery, name that row's columns with \
the table's name ({schema.name}.<table> is the table; write <table>.<column>), since the subquery's tables may have \
columns of the same name. A write sentence's conditions are on the row being written, NEW or OLD (below), never \
named by the table's name.
- A write sentence: rows and check read NEW (insert), OLD and NEW (update) or OLD (delete). Every operation gives \
rows, true when the sentence puts no condition on the rows; access is checked before the triggers run, so rows never \
tests a column a trigger fills. Leave columns out when the sentence lets the user set every column the state spec \
marks `set by user`; never list a column the app sets. A condition a write must meet that compares the old and the new \
value belongs in check.
- A trigger part's body is PL/pgSQL statements. A BEFORE part may set NEW.<column> or skip the write with RETURN \
NULL; do not end with RETURN NEW, the frame adds it. A value the app fills (an id, the user, a time) is set in a \
BEFORE INSERT part, but for the column of a table's **Owner** line, which the frame fills. {PLPGSQL}
- A table's **Owner** and **Delete** lines are not rules to translate: the frame carries them out the same way on \
every table that has them. A trigger about deleting a row of a table with **Delete** `<column>` runs on that \
column's change: an update part `of` that column, `when` OLD.<column> IS NULL AND NEW.<column> IS NOT NULL, and its \
body reads the row as NEW.
- A trigger that begins "At COMMIT" translates to parts with timing "commit": each lists its units, one for each \
table whose changed rows make units, with the events and the key, SQL over NEW and OLD that gives the row's unit (NEW \
is NULL in a delete, OLD in an insert: coalesce(NEW.<column>, OLD.<column>)); its body runs once per unit with the \
unit's key in the text variable exoapp_unit (cast it to compare it with a column: exoapp_unit::bigint), after every \
statement of the transaction, and writes as the app.
- A state constraint's violations is a SELECT returning one column named ident (the row's key, as text), one row per \
row that breaks it, over the tables the sentence names. Tie every further table to the row by an equality of two \
columns that is a condition of its own (EXISTS (SELECT 1 FROM {schema.name}.<table> x WHERE x.id = t.x_id AND …)), and \
use WITH, LIMIT, a window function or IN (SELECT … GROUP BY …) only where nothing else says it: a commit then looks at \
the rows that changed and not at whole tables.
- Compare a column in its own type; when the two sides have different types, cast the other side (t.id = \
NEW.ref::bigint, never t.id::text = NEW.ref::text). PostgreSQL uses no index for a column that is cast, so the rule \
would read the whole table for every row written.
- Compare a column with a value that may be NULL as (t.c = x OR (t.c IS NULL AND x IS NULL)), not as t.c IS NOT \
DISTINCT FROM x where many rows are read: PostgreSQL uses no index for that and expects about one row to pass, so it \
joins the rows one by one.
- PostgreSQL expects a WITH RECURSIVE to yield far more rows than it does, and a join, IN or NOT EXISTS against it then \
prepares memory for millions of rows. Test against its rows as an array: t.id = ANY (ARRAY(SELECT r.id FROM r)), or \
t.id <> ALL (…) for the rows that are not in it.
- To compare text without regard to case and accents, fold both sides, and a text of plain ASCII, as most are, with \
lower() alone: CASE WHEN octet_length(t) = length(t) THEN lower(t) ELSE lower(regexp_replace(normalize(t, NFD), \
'[\\u0300-\\u036f]', '', 'g')) END. The long way takes ten times as long, seconds over a large table.
- Where the sentence leaves something open, translate what it says and leave the rest unconstrained.

<state spec>
{schema_text(schema)}
</state spec>

<tables>
{tables_sql(schema, files)}
</tables>"""


def schema_text(schema: S.StateSchema) -> str:
    return Path(schema.path).read_text(encoding="utf-8") if schema.path else ""


# A state spec written in Korean (app.json "language": "ko") begins a trigger run at COMMIT "COMMIT 할 때, … 마다 한
# 번," (../state_schema/README.md §한국어로 쓰는 state spec); the prompts above name only the English form.
KO_AT_COMMIT = ('This trigger runs at COMMIT: its sentence is in Korean, and "COMMIT 할 때, <tables> 의 row 가 바뀐 '
                '<unit>마다 한 번," is "At COMMIT, once for each <unit> whose rows in <tables> changed,".')


def in_language(system: str, files: Files | None) -> str:
    """A call's system prompt for the app's language: a Korean app's calls write their reasons in Korean."""
    if files is None or files.language != "ko":
        return system
    from port import KO_REASONS  # noqa: PLC0415
    return f"{system}\n\n{KO_REASONS}"


def translate_prompt(schema: S.StateSchema, s: S.Statement, feedback: str | None) -> str:
    kind = kind_of(s)
    out = [f"Translate the state rule {s.id} ({table_word(s, schema)}): a {KIND_WORDS[kind]}. Answer "
           f'{{"{kind}": …}}.', "", f"Sentence: {s.text.clean}"]
    if s.at_commit and s.text.clean.startswith(S.AT_COMMIT_KO):
        out += ["", KO_AT_COMMIT]
    if feedback:
        out += ["", feedback]
    out += ["", "Answer with one JSON object."]
    return "\n".join(out)


def function_prompt(schema: S.StateSchema, item: S.AppCodeItem, feedback: str | None) -> str:
    args = ", ".join(item.args or [])
    out = [f"Write the body of the SQL function {item.name}({args}) of the minimal code library, as one CREATE "
           f"FUNCTION statement in schema {schema.name}. What it does, from the state spec: {item.text.clean}",
           "", 'Answer {"function": "CREATE FUNCTION …"}.']
    if feedback:
        out[1:1] = ["", feedback]
    return "\n".join(out)


def examples_system(schema: S.StateSchema, files: Files | None = None) -> str:
    p = schema.name
    values = ("Values are JSON: a text, a number, true or false, or null; a time is text, 'YYYY-MM-DD HH:MM:SS' or "
              "'YYYY-MM-DD'." if is_port(files) else "Values are JSON: a text, a number or null.")
    tables = (f"""

<tables>
{tables_sql(schema, files)}
</tables>
The given rows go into these tables. A NOT NULL column without a default that a given row leaves out is filled with \
a neutral value (0, '', false, {{}}, the clock's time, or for a vector a vector of ones of the column's size), so give it a value wherever the rule depends on it, and leave a vector out unless its numbers matter."""
              if is_port(files) else "")
    return f"""You write test examples for the state rules of one app's state spec. Each request names one rule; you \
answer with a JSON list of examples and nothing else — no prose, no code fence. You never see how the rules are \
implemented: write each example from the sentence and the state spec alone, as the app's user would expect the app \
to behave.

How an example runs: a fresh database holds only its given rows, loaded into the full tables (hidden columns \
included) without running any trigger or check, and every rule of the state spec is on. The statements run as the user \
in "as", in one transaction, which then commits.

{run_rules(files, schema)}

Write, for the rule you are given:
- a read sentence (A1): one read by a user over given rows, some of which that user may see and some not; "rows" \
lists every row the read returns.
- a write sentence (A2, A3, …): one refused write and one accepted write, both of a kind the sentence speaks of \
(for a sentence about adding rows, inserts): the refused one is a write of that kind the sentence does not allow — \
a column it does not let the user set, a row outside it — since a write of another kind is another sentence's to \
refuse. Where users can see others' rows in this table, make the refused write one to a visible row the user may \
not write, when the sentence speaks of such rows.
- a trigger: one accepted write and, in "after", the rows it leaves (for one that begins "At COMMIT", the rows \
after the COMMIT).
- a declaration of a table (<table>.Owner, <table>.Delete), which the frame carries out: one accepted write that \
shows it — for Owner an INSERT that leaves the column out, with the row in "after" holding the user in it; for \
Delete a DELETE of a row the user may delete, with the row still in "after" holding the clock's time in that column.
- a state constraint: one refused write that breaks it and one accepted write that keeps it. For a constraint that \
reads several tables, make the accepted write a transaction of several statements whose state breaks the \
constraint midway but not at the end, where the state spec lets the user make such a change.
- an SQL function of the minimal code library: a few calls with the value each returns.
Where no write the user can make breaks the rule, there is no refused write to give: write an unviolable claim \
instead of the refused one, and only then. Two kinds of rule can have one. A write sentence that lets the user make \
its kind of write to every row the read sentence (A1) lets them see, with every column they may set and no condition \
on the write: claim "allows_all_visible", because the A1 id. A state constraint that other rules keep every \
breaking write away from, whatever the user writes: a trigger that changes such a write so that the state keeps the \
constraint, or an access write sentence that refuses such a write before the commit, so that no write reaches the \
constraint's check: claim "kept_by_rule", because the id of that rule, or a list of the ids when several rules share \
the work (every write that could break the constraint must be one of theirs to change or refuse); it also gets a \
broken example, a state that breaks the constraint, loaded without any rule, which its check must find. Another \
reader checks the claim against the state spec; where they do not agree, the rule fails as if it had no refused \
example.
Keep each example small: only the given rows it needs, each with its key columns, and another user's rows where the \
rule is about whose rows they are. A refused example tests its own rule: it passes only when the refusal names that \
rule, and its "by" is that rule's id. A write that another rule refuses first does not reach this rule, so it does \
not test it: find a write that reaches the rule, or, for a state constraint that other rules keep every breaking \
write away from, make the kept_by_rule claim above. In a port, the app's own database may keep a state constraint \
itself, with a unique index, a check, a foreign key or an enum type that the constraint's basis names: it refuses a \
breaking write with that index's, check's or type's name before the constraint's check runs, and that counts as the \
rule's refusal, so give that refused write where the user can make one; and a broken example of such a constraint \
passes when the database refuses to load its state with that name. {values}

Each example is one JSON object:
{{"kind": "refuse", "as": <user id>, "given": {{"{p}.<table>": [{{<column>: <value>, …}}, …]}}, "statements": ["<SQL>", …], "by": "<rule id>", "why": "<one sentence>"}}
{{"kind": "accept", "as": <user id>, "given": …, "statements": […], "after": {{"{p}.<table>": [{{<the columns that matter>}}]}}, "gone": {{"{p}.<table>": [{{<key>}}]}}, "why": …}}
  after: rows that must exist when it has committed (leave out a key the app assigns); gone: rows that must no longer exist; both optional
{{"kind": "read", "as": <user id>, "given": …, "statements": ["SELECT …"], "rows": [[<value>, …], …], "why": …}}
  rows: every row the read returns, each a list in the read's column order; the order of the rows does not matter
{{"kind": "function", "call": "SELECT {p}.<function>(…)", "value": <expected>, "tolerance": <optional number>, "why": …}}
{{"kind": "unviolable", "claim": "allows_all_visible" | "kept_by_rule", "because": "<id of the read sentence, or of the trigger or access sentence that keeps every breaking write away, or the name of an SQL function such a rule calls>" | ["<id>", …], "why": "<one sentence: why no write the user can make breaks the rule>", "answers": [{{"refusal": <n>, "blocked_by": "<id or function name, also in because>" | […], "how": "<one sentence>"}}]}}
  answers: only when the request lists earlier refusals of a claim for this rule, one for each by its number
{{"kind": "broken", "given": …, "violations": ["<key>", …], "why": …}}
  given: rows that break the constraint, with rows that keep it, loaded without running any trigger or access check; nothing else runs
  violations: the key, as text, of every given row that breaks it (the row the sentence is about), and of no other

<state spec>
{schema_text(schema)}
</state spec>{tables}"""


def twin_findings(examples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What step 4's twin test found for a rule, from its examples: a twin example's own (`twin`) and those an
    earlier rewrite carried on (`twin_findings`), each once."""
    out: list[dict[str, Any]] = []
    for e in examples:
        for t in ([e["twin"]] if e.get("twin") else []) + list(e.get("twin_findings") or []):
            if t not in out:
                out.append(t)
    return out


def twin_note(twins: list[dict[str, Any]]) -> str | None:
    """For the example writer: the app's own rows after a change step 4's twin test made on it, which a rewrite of the
    rule's examples keeps checking (Firefly III 6.7.9, 2026-11-25: a review that found a twin example's given rows
    short rewrote the examples, and the running balance the app computed was no longer checked). Only rows, not the
    triage's reasons, which may quote the translation."""
    if not twins:
        return None
    lines = ["Step 4 made these changes on the app itself. Keep an example that checks what the app did, with every "
             "row its statements need in given:"]
    for t in twins:
        rows = {k: t[k] for k in ("after", "gone") if t.get(k)}
        did = ("refused them" if t.get("kind") == "refuse" else
               f"took them, and afterwards had these rows: {json.dumps(rows, ensure_ascii=False, default=str)}")
        lines.append(f"- at case {t.get('case')}, the statements "
                     f"{json.dumps(t.get('statements') or [], ensure_ascii=False)}: the app {did}")
    return "\n".join(lines)


def story_findings(examples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What step 4 found on a user story for a rule (story_tester.py triage, cause "translation"; story_examples),
    from its examples, each once: a rewrite of the rule's examples carries them on, as twin findings."""
    out: list[dict[str, Any]] = []
    for e in examples:
        for s in e.get("story_findings") or []:
            if s not in out:
                out.append(s)
    return out


def story_note(found: list[dict[str, Any]]) -> str | None:
    """For the example writer: the situations in which step 4 found, on a user story, that the rule's translation may
    not do what its sentence says. Only who wrote what on which rows: not the triage's reason, which has read the
    translation, nor what came out, so the writer still decides the outcome from the sentence alone."""
    if not found:
        return None
    lines = ["Step 4 tested user stories on the app and found that this rule's translation may not do what its "
             "sentence says in the situations below. Besides your other examples, write one example of each "
             "situation: the same user, the given rows below (add any row its statements need), the same statements "
             "as one transaction, and the kind and outcome that the sentence gives for it (refuse, or accept with "
             "the rows the sentence says are left), whatever the app did:"]
    for s in found:
        lines.append(f"- {s.get('from') or 'step 4'}: as {s.get('as')!r} at {s.get('now')}, the statements "
                     f"{json.dumps(s.get('statements') or [], ensure_ascii=False)} on the given rows "
                     f"{json.dumps(s.get('given') or {}, ensure_ascii=False, default=str)}")
    return "\n".join(lines)


def examples_prompt(schema: S.StateSchema, rid: str, kind: str, sentence: str, note: str | None) -> str:
    where = rid.split(".")[0]
    out = [f"Write the examples for {rid} ({'across tables' if where == 'across' else schema.name + '.' + where}): a "
           f"{KIND_WORDS.get(kind, kind)}.", "", f"Sentence: {sentence}"]
    if S.is_at_commit(sentence) and sentence.startswith(S.AT_COMMIT_KO):
        out += ["", KO_AT_COMMIT]
    if note:
        out += ["", note]
    out += ["", "Answer with a JSON list."]
    return "\n".join(out)


# A claim, and the kind of rule it is for. trigger_kept is kept_by_rule's name in examples written before 2026-11-27,
# when only a trigger could make it (Firefly III 6.7.9's transaction_currency_user_group.S2); an access write sentence
# that refuses first can too (its across.S10, behind account_piggy_bank.A2).
CLAIMS = {"kept_by_rule": "constraint", "trigger_kept": "constraint", "allows_all_visible": "write"}
BROKEN_CLAIMS = {"kept_by_rule", "trigger_kept"}  # the claims a broken example must back
CLAIM_WORDS = {
    "kept_by_rule": "the rules named below keep this state constraint whatever the user writes: every write that "
                    "could leave a row breaking it is refused by one of them (an access write sentence, before the "
                    "commit) or changed by one of them (a trigger) so that the state keeps it",
    "trigger_kept": "a trigger keeps this state constraint whatever the user writes: every write that could leave a "
                    "row breaking it is changed by the trigger so that the state keeps it",
    "allows_all_visible": "this write sentence lets the user make its kind of write to every row the read sentence "
                          "(A1) lets them see, with every column they may set and no condition on the write, so the "
                          "sentence refuses no such write the user can make"}


def because_ids(claim: dict[str, Any]) -> list[str]:
    """The rules a claim names (because: one id, or a list of ids)."""
    raw = claim.get("because")
    items = raw if isinstance(raw, list) else [raw]
    return [str(x).strip() for x in items if x is not None and str(x).strip()]


# A refused claim, rewritten by a writer who never learns why, is refused or confirmed afresh each round: Firefly III's
# across.S10 (2026-11-27) went back and forth between a confirming call that named a write the claimed rules did not
# stop (the rule run's update_piggy) and a fix call that judged that write stopped (by piggy_journal_amount). So a
# refusal names its write (path), travels with the rule's rewritten examples (claim_refusals), a claim made again
# answers each one (answers), and the next confirming call checks the answered writes first.
def refusal_of(claim: dict[str, Any]) -> dict[str, Any] | None:
    """A confirming call's refusal of a claim: the write it named that no rule of the claim stops (its reason when it
    named none), its reason, and the rules the refused claim named."""
    c = claim.get("confirmed")
    if not isinstance(c, dict) or c.get("agree") is not False:
        return None
    why = str(c.get("why") or "").strip()
    path = str(c.get("path") or "").strip() or why
    return {"path": path, "why": why, "because": because_ids(claim)} if path else None


def refusals_of(examples: list[dict[str, Any]], sentence: str) -> list[dict[str, Any]]:
    """Every refusal a rule's claims met while its sentence stayed the same: those earlier rewrites carried on
    (claim_refusals) and the current claim's own, each write once, in the order they were met."""
    current = [e for e in examples if e.get("sentence_sha256") in (None, sha(sentence))]
    out: list[dict[str, Any]] = []
    for r in [r for e in current for r in (e.get("claim_refusals") or [])] + \
            [r for r in [refusal_of(c) for c in [claim_of(current)] if c] if r]:
        if isinstance(r, dict) and r.get("path") and all(x.get("path") != r["path"] for x in out):
            out.append(r)
    return out


def blocked_by(answer: dict[str, Any]) -> list[str]:
    """What an answer to a refusal says stops that write (blocked_by: one id or name, or a list)."""
    raw = answer.get("blocked_by")
    items = raw if isinstance(raw, list) else [raw]
    return [str(x).strip() for x in items if x is not None and str(x).strip()]


def unanswered(claim: dict[str, Any]) -> list[int]:
    """The earlier refusals a claim does not answer (their numbers, from 1 as claim_refusals lists them): an answer
    gives the refusal's number, says how, and names in blocked_by only rules or functions the claim's because names."""
    refusals = claim.get("claim_refusals") or []
    named = set(because_ids(claim))
    done = set()
    for a in claim.get("answers") or []:
        if not isinstance(a, dict) or not str(a.get("how") or "").strip() or not blocked_by(a):
            continue
        if set(blocked_by(a)) <= named:
            with contextlib.suppress(TypeError, ValueError):
                done.add(int(a.get("refusal")))
    return [n for n in range(1, len(refusals) + 1) if n not in done]


def refusal_note(refusals: list[dict[str, Any]]) -> str | None:
    """For the example writer: each earlier refusal of a claim for this rule, which a claim made again must answer."""
    if not refusals:
        return None
    lines = ["A reader who checks claims did not confirm an earlier claim that no write breaks this rule, naming a write "
             "that none of the claim's rules stops:"]
    for n, r in enumerate(refusals, 1):
        lines.append(f"({n}) {r['path']}" + (f" (its reason: {r['why']})" if r.get("why") and r["why"] != r["path"]
                                              else ""))
    lines.append("If you make the claim again, answer each of these in answers, by its number: name in blocked_by the "
                 "rule, or the SQL function a rule calls, that stops that write, name it in because too, and say in how "
                 "what stops it. Where nothing stops it, the rule can be broken that way: make no claim, and write the "
                 "refused example through that write.")
    return "\n".join(lines)


def confirm_system(schema: S.StateSchema, files: Files | None = None) -> str:
    return f"""You check claims about the state rules of one app's state spec. Testing a rule means giving a write \
the rule must refuse; someone who wrote such tests from the sentences claims that, for the rule you are given, no \
write the user can make breaks it, so no refused write exists. You never see the tests or any SQL: judge the claim \
from the sentences and the state spec alone. Answer one JSON object and nothing else: {{"agree": true | false, \
"why": "<one or two sentences>", "path": "<when you disagree: the one write the user can make that breaks the rule and \
that nothing the claim names stops, in words, naming the sentence or function it goes through>"}}.

Agree only when the claim holds for every write any user can make under the state spec: every write sentence of \
every table the rule concerns, inserts, updates and deletes, in any order within a transaction. Where one write the \
user can make would be refused by this rule, or would leave a row breaking it, disagree and name that write in \
words. A write that another rule refuses before the commit is not one the user can make, and a write a trigger \
changes counts as changed; so a claim that named rules keep every breaking write away holds only when each write \
that could break the constraint is refused or changed by one of the rules it names. A claim may also name an SQL \
function of the minimal code library; it stops a write only where a rule the claim names calls it. Where the sentence \
leaves it open, disagree: an open reading is a write to test. Where the request lists earlier refusals of a claim for \
this rule with the claimant's answers, check each of those writes first: agree only when what the answer names does \
stop it, and when a refused write still goes through, disagree with that write as path.

{run_rules(files, schema)}

<state spec>
{schema_text(schema)}
</state spec>"""


def confirm_prompt(schema: S.StateSchema, rid: str, kind: str, sentence: str, claim: dict[str, Any],
                   because: dict[str, str | None]) -> str:
    """`because`: each rule the claim names, with its sentence (None for an id that is no rule of the state spec)."""
    where = rid.split(".")[0]
    named = because or {"(none)": None}
    out = [f"The claim about {rid} ({'across tables' if where == 'across' else schema.name + '.' + where}): a "
           f"{KIND_WORDS.get(kind, kind)}.", "", f"Sentence: {sentence}", "",
           f"Claim ({claim.get('claim')}): {CLAIM_WORDS.get(claim.get('claim'), claim.get('claim'))}."]
    out += [f"Because of {i}" + (f": {s}" if s else " (not a rule or SQL function of the state spec)")
            for i, s in named.items()]
    out += [f"The claimant's reason: {claim.get('why') or '(none given)'}"]
    refusals = claim.get("claim_refusals") or []
    if refusals:
        answers = {}
        for a in claim.get("answers") or []:
            with contextlib.suppress(TypeError, ValueError, AttributeError):
                answers[int(a.get("refusal"))] = a
        out += ["", "Earlier readers did not confirm a claim for this rule, each naming a write that the claim's rules "
                "did not stop; the claimant answers each:"]
        for n, r in enumerate(refusals, 1):
            a = answers.get(n)
            out.append(f"({n}) {r.get('path')}" + (f" (its reason: {r['why']})" if r.get("why") and
                                                    r["why"] != r.get("path") else ""))
            out.append(f"    Answer: stopped by {', '.join(blocked_by(a))}: {a.get('how')}" if a else
                       "    Answer: none")
    out += ["", "Answer with one JSON object."]
    return "\n".join(out)


def fix_system(schema: S.StateSchema, files: Files) -> str:
    return f"""You review failed checks of an app's rule translations. Each request gives one state rule (or SQL \
function) with its sentence, its SQL translation, and its examples that failed, with what happened when they ran. \
The examples were written by someone who saw only the sentence and the state spec; the translation by someone who \
saw the sentence, the state spec and the format, not the examples. Decide where the fault lies:
- "sql": the translation does not do what the sentence says, and the examples are right.
- "function": an SQL function's body does not do what its description in the state spec says.
- "example": an example does not follow from the sentence and the state spec (a wrong expectation, a write the \
sentence does not cover, given rows that do not fit, a refusal expected where the rows are only absent for that \
user, a write to be accepted that another rule's sentence refuses, …).
A refused example passes only when the refusal names the rule it tests. One refused by another rule did not \
reach this rule's check, so it tested nothing of this translation: its fix is "example" — a write that reaches \
this rule, or, for a state constraint that other rules keep every breaking write away from, the claim below with a \
broken example.
A rule no write can break has no refused example: its examples claim so ("unviolable") and another reader, who \
saw neither the translation nor the examples, confirmed the claim or not. A claim not confirmed counts as a missing \
refused example, and its fix is "example" (a refused write, or a claim the sentences support). A "broken" example \
gives a state that breaks a state constraint, loaded without any rule (no trigger, no access check), and the keys of \
the rows that break it, which the translated violations query must return exactly.
The sentence itself is never the fault: this step checks the translation against the sentence, and whether the \
sentence fits the app is checked in a later step. Where a sentence (or a function's description) reads two ways and \
the translation and the examples took different readings, take the reading the rest of the state spec supports, fix \
the side that took the other one, and say in "why" which reading you took.
{PLPGSQL}
Answer one JSON object and nothing else: {{"fix": "sql" | "function" | "example", "rule": "<the id of \
the rule or the name of the function to fix, usually the one given>", "why": "<what is wrong, one or two \
sentences>", "note": "<sql or function: what the translation must do instead; example: what the examples got wrong, in \
terms of the sentence and the rows and without any SQL of the translation>"}}

How an example runs: a fresh database holds only its given rows, loaded without triggers or checks, every rule is \
on, the statements run as the user in one transaction that then commits.

{run_rules(files, schema)}

<format>
{format_text()}
</format>

<state spec>
{schema_text(schema)}
</state spec>"""


# ── 2a: translate ────────────────────────────────────────────────────────────────────────────────────────────────
def parse_entry(text: str | None, kind: str) -> tuple[Any, str | None]:
    """The entry body from an answer, and a problem if it is not one of the expected kind."""
    if text is None:
        return None, "no answer"
    try:
        obj = llmcalls.parse_json(text)
    except ValueError as e:
        return None, f"not JSON: {e}"
    if isinstance(obj, dict) and len(obj) == 1 and kind not in obj:
        (only,) = obj.values()
        if isinstance(only, dict) and kind in only:  # {"<rule id>": {"<kind>": …}}
            obj = only
    if not isinstance(obj, dict) or kind not in obj:
        return None, f"the answer is not a {kind} entry"
    return obj[kind], None


def fit_problems(schema: S.StateSchema, data: dict[str, Any]) -> dict[str, list[str]]:
    """pg.py's own reading of the rules: what does not load or does not fit the state spec, by rule id ("" for the
    rest)."""
    by: dict[str, list[str]] = {}
    ids = {s.id for s in rules_of(schema)} | {f.name for f in sql_functions(schema)}

    def head(p: str) -> str:
        h = re.split(r"[ :]", p.removeprefix("function "), maxsplit=1)[0]
        return h if h in ids else ""

    try:
        problems = pg.check(schema, pg.load_rules(_rules_only(data)))
    except pg.RulesError as e:
        problems = list(e.problems)
        # pg.check never ran: read the rest with the rules that did not load as their stand-ins, so that a problem
        # only pg.check sees is found too (ListenBrainz c3, 2026-11-27: twelve A2 entries with no operation hid
        # playlist_recording.T1's parts, and pg.emit then stopped run_examples on them)
        failing = {head(p) for p in problems} & set(data.get("rules", {}))
        if failing:
            kinds = {s.id: kind_of(s) for s in rules_of(schema)}
            trial = json.loads(json.dumps(data))
            for rid in failing:
                entry = trial["rules"][rid] if isinstance(trial["rules"][rid], dict) else {}
                trial["rules"][rid] = {kinds[rid]: fitting_stub(schema, rid, kinds[rid], entry.get(kinds[rid]))}
            try:
                more = pg.check(schema, pg.load_rules(_rules_only(trial)))
            except pg.RulesError as e2:
                more = e2.problems
            problems += [p for p in more if p not in problems and head(p) not in failing]
    for p in problems:
        by.setdefault(head(p), []).append(p)
    return by


def _rules_only(data: dict[str, Any]) -> dict[str, Any]:
    """The compiled artifact with only what pg.py reads in each entry."""
    rules = {}
    for rid, entry in data.get("rules", {}).items():
        rules[rid] = ({k: v for k, v in entry.items() if k in ("read", "write", "trigger", "constraint")}
                      if isinstance(entry, dict) else {})  # pg.load_rules reports an entry of no kind
    return {"format": data.get("format"), "schema_sha256": data.get("schema_sha256"),
            "me_type": data.get("me_type", "text"), "rules": rules,
            "functions": {k: (v["sql"] if isinstance(v, dict) else v) for k, v in data.get("functions", {}).items()}}


def translate(schema: S.StateSchema, files: Files, *, call: llmcalls.Call = llmcalls.claude,
              only: set[str] | None = None, force: bool = False, feedback: dict[str, str] | None = None,
              among: set[str] | None = None, workers: int = 6, effort: str | None = None) -> dict[str, Any]:
    """2a. Each rule (and SQL function) without a translation of its current sentence, or named in `only` or in
    `feedback`, gets one call; its entry replaces the old one. `among`, when given, leaves out every other rule and
    function and calls for nothing on its own."""
    effort = effort or llmcalls.EFFORT["translate"]
    data = load_compiled(files, schema)
    data["schema_sha256"], data["me_type"] = schema.sha256, files.me_type
    # A rule or SQL function step 1 removed leaves its entry behind, and pg.emit refuses rules the state spec has not
    # (Firefly III 6.7.9, 2026-11-25: ten rules the developer's answers removed stopped every example run).
    removed = sorted(set(data["rules"]) - {s.id for s in rules_of(schema)})
    removed_f = sorted(set(data["functions"]) - {f.name for f in sql_functions(schema)})
    for rid in removed:
        del data["rules"][rid]
    for name in removed_f:
        del data["functions"][name]
        data["function_notes"].pop(name, None)
    system = translate_system(schema, files)
    log = llmcalls.PromptLog(files.path(".prompts.jsonl"))
    log.add(system)
    feedback = feedback or {}
    jobs: list[llmcalls.Job] = []
    for s in rules_of(schema):
        old = data["rules"].get(s.id)
        due = (force or s.id in feedback or (only is not None and s.id in only)
               or old is None or old.get("sentence_sha256") != sha(s.text.clean)
               or old.get("context_sha256") not in (None, context_sha(schema, s.table, s.text.clean)))
        if ((only is not None and s.id not in only and s.id not in feedback) or not due
                or (among is not None and s.id not in among)):
            continue
        p = translate_prompt(schema, s, feedback.get(s.id))
        log.add(p)
        jobs.append(llmcalls.Job(("rule", s.id), p, system, effort))
    for f in sql_functions(schema):
        note = data["function_notes"].get(f.name) or {}
        due = (force or f.name in feedback or (only is not None and f.name in only)
               or f.name not in data["functions"] or note.get("text_sha256") != sha(f.text.clean)
               or note.get("context_sha256") not in (None, context_sha(schema, None, f.text.clean)))
        if ((only is not None and f.name not in only and f.name not in feedback) or not due
                or (among is not None and f.name not in among)):
            continue
        p = function_prompt(schema, f, feedback.get(f.name))
        log.add(p)
        jobs.append(llmcalls.Job(("function", f.name), p, system, effort))
    answers = run_warm(jobs, call, workers, default_uncached(call))
    summary = {"calls": len(jobs), "translated": [], "unusable": {}, "failed": {}}
    if removed or removed_f:
        summary["removed"] = removed + [f"function {n}" for n in removed_f]
    by_id = {s.id: s for s in rules_of(schema)}
    funcs = {f.name: f for f in sql_functions(schema)}
    before = {k: dict(v) for k, v in data["rules"].items()}  # each rule's entry before this call's answers
    for (what, key), a in answers.items():
        log_call(files, "2a translate", key, a)
        if a.error:  # a failed call is not an answer: the next run calls it again
            summary["failed"][key] = a.error
            continue
        if what == "rule":
            s = by_id[key]
            body, problem = parse_entry(a.text, kind_of(s))
            if problem:  # the old entry, if any, stays; a rule with none is reported untranslated below
                summary["unusable"][key] = problem
                continue
            old = before.get(key) or {}
            data["rules"][key] = {kind_of(s): body, "sentence": s.text.clean, "sentence_sha256": sha(s.text.clean),
                                  "context_sha256": context_sha(schema, s.table, s.text.clean), "status": "untested", **broke_of(old, old.get("sentence_sha256"), s.text.clean)}
        else:
            body, problem = parse_entry(a.text, "function")
            if problem or not isinstance(body, str):
                summary["unusable"][key] = problem or "the function is not a CREATE FUNCTION text"
                continue
            data["functions"][key] = body  # the format keeps a function as its CREATE FUNCTION text
            old = data["function_notes"].get(key) or {}
            data["function_notes"][key] = {"text": funcs[key].text.clean, "text_sha256": sha(funcs[key].text.clean),
                                           "context_sha256": context_sha(schema, None, funcs[key].text.clean),
                                           "status": "untested",
                                           **broke_of(old, old.get("text_sha256"), funcs[key].text.clean)}
        summary["translated"].append(key)
    fits = fit_problems(schema, data)
    # A new translation that does not fit the state spec never replaces one of the same sentence that does: pg.emit
    # builds every rule or none, so it would stop every example of every rule (Firefly III 6.7.9, 2026-11-25: a fix
    # round's re-translation of transaction_journals.T1 named transactions' columns, and the run ended with none run).
    kept = []
    for key in list(summary["translated"]):
        old = before.get(key)
        if (key in by_id and fits.get(key) and old is not None and not old.get("problems")
                and old.get("sentence_sha256") == sha(by_id[key].text.clean)):
            summary["unusable"][key] = "does not fit the state spec: " + "; ".join(fits[key])
            summary["translated"].remove(key)
            data["rules"][key] = old
            kept.append(key)
    if kept:
        summary["kept_earlier"] = kept
        fits = fit_problems(schema, data)
    for rid, entry in data["rules"].items():
        if fits.get(rid):
            entry["problems"] = fits[rid]
        else:
            entry.pop("problems", None)
    leftover = [p for rid, ps in fits.items() if rid not in data["rules"] for p in ps]
    if leftover:
        summary["other_problems"] = leftover
    save_compiled(files, data)
    summary["cost_usd"] = round(sum((a.meta or {}).get("cost_usd") or 0 for a in answers.values()), 4)
    return summary


# ── 2b: examples ─────────────────────────────────────────────────────────────────────────────────────────────────
def declaration_sentence(t: S.Table, part: str, column: str) -> str:
    """A table's declaration (**Owner**, **Delete**) as the sentence its examples are written from."""
    if part == "Owner":
        return f"When the user adds a row of {t.qualified}, the app sets {column} to the user who adds it (me())."
    return (f"When the user deletes a row of {t.qualified} that the write sentences let them delete, the app keeps the "
            f"row and sets {column} to the transaction's time (a row whose {column} is set already keeps it).")


def example_targets(schema: S.StateSchema) -> list[tuple[str, str, str]]:
    """(id, kind, sentence) of everything that gets examples: each rule, each SQL function, and each table's
    declaration (<table>.Owner, <table>.Delete: the frame's own SQL, run like a trigger's)."""
    out = [(s.id, kind_of(s), s.text.clean) for s in rules_of(schema)]
    out += [(f.name, "function", f"{f.name}({', '.join(f.args or [])}): {f.text.clean}") for f in sql_functions(schema)]
    out += [(f"{t.name}.{part}", "declaration", declaration_sentence(t, part, column))
            for t in schema.tables for part, column in t.declarations()]
    return out


def write_examples(schema: S.StateSchema, files: Files, *, call: llmcalls.Call = llmcalls.claude,
                   only: set[str] | None = None, force: bool = False, notes: dict[str, str] | None = None,
                   among: set[str] | None = None, workers: int = 6, effort: str | None = None,
                   stories: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """2b. Each rule without examples of its current sentence, or named in `only`, `notes` or `stories`, gets one call
    that sees the sentence and the state spec, never a translation; its examples replace the rule's old ones. `among`,
    when given, leaves out every other rule and function and calls for nothing on its own. `stories` are new
    situations from step 4's user-story tests (story_examples), told to the writer with those its examples carry."""
    effort = effort or llmcalls.EFFORT["rule_examples"]
    examples = load_examples(files)
    have: dict[str, list[dict[str, Any]]] = {}
    for e in examples:
        have.setdefault(e["rule"], []).append(e)
    system = in_language(examples_system(schema, files), files)
    log = llmcalls.PromptLog(files.path(".prompts.jsonl"))
    log.add(system)
    notes = notes or {}
    stories = stories or {}
    jobs = []
    twins_of: dict[str, list[dict[str, Any]]] = {}
    refused_of: dict[str, list[dict[str, Any]]] = {}
    stories_of: dict[str, list[dict[str, Any]]] = {}
    for rid, kind, sentence in example_targets(schema):
        old = have.get(rid, [])
        due = (force or rid in notes or rid in stories or (only is not None and rid in only) or not old
               or any(e.get("sentence_sha256") != sha(sentence) for e in old))
        if ((only is not None and rid not in only and rid not in notes and rid not in stories) or not due
                or (among is not None and rid not in among)):
            continue
        twins_of[rid] = twins = twin_findings(old)
        refused_of[rid] = refused = refusals_of(old, sentence)  # a claim made again answers each (refusal_note)
        stories_of[rid] = found = story_findings(old + [{"story_findings": stories.get(rid, [])}])
        note = "\n\n".join(x for x in (notes.get(rid), twin_note(twins), story_note(found), refusal_note(refused))
                           if x) or None
        p = examples_prompt(schema, rid, kind, sentence, note)
        log.add(p)
        jobs.append(llmcalls.Job((rid, kind, sentence), p, system, effort))
    answers = run_warm(jobs, call, workers, default_uncached(call))
    summary = {"calls": len(jobs), "written": {}, "unusable": {}, "failed": {}}
    for (rid, kind, sentence), a in answers.items():
        log_call(files, "2b examples", rid, a)
        if a.error:  # a failed call is not an answer: the rule stays without examples and is called again
            summary["failed"][rid] = a.error
            continue
        try:
            got = llmcalls.parse_json(a.text or "")
        except ValueError as e:
            summary["unusable"][rid] = f"not JSON: {e}"
            continue
        if isinstance(got, dict):
            got = got.get("examples", [got])
        if not isinstance(got, list) or not got:
            summary["unusable"][rid] = "the answer is not a list of examples"
            continue
        fresh = []
        for n, ex in enumerate(got, 1):
            if not isinstance(ex, dict):
                continue
            ex = {"id": f"{rid}#{n}", "rule": rid,
                  **{k: v for k, v in ex.items() if k not in ("id", "rule", "claim_refusals", "confirmed",
                                                              "story_findings")},
                  **({"twin_findings": twins_of[rid]} if twins_of.get(rid) else {}),
                  **({"story_findings": stories_of[rid]} if stories_of.get(rid) else {}),
                  **({"claim_refusals": refused_of[rid]} if refused_of.get(rid) else {}),
                  "sentence_sha256": sha(sentence)}
            fresh.append(ex)
        have[rid] = fresh
        summary["written"][rid] = len(fresh)
    order = [rid for rid, _, _ in example_targets(schema)]
    save_examples(files, [e for rid in order for e in have.get(rid, [])])
    summary["cost_usd"] = round(sum((a.meta or {}).get("cost_usd") or 0 for a in answers.values()), 4)
    # each claim that no write breaks a rule, new or not confirmed before, is read by a call that did not write it
    scope = among if among is not None else (None if only is None else set(only) | set(notes) | set(stories))
    summary["confirm"] = confirm_claims(schema, files, call=call, among=scope, workers=workers)
    return summary


def story_examples(schema: S.StateSchema, files: Files, triage: list[dict[str, Any]], *,
                   call: llmcalls.Call = llmcalls.claude, workers: int = 6) -> dict[str, Any]:
    """Step 4's finds, on an app built from user stories, that a translation does not do what its sentence says
    (story_tester.py triage, cause "translation", README.md §단계 4): each one's situation goes to the rule's example
    writer, which writes an example of it with the outcome its sentence gives, and the rule's examples carry it on.
    The next fix runs the translation on it and reviews a failing rule as any other. Unlike a port's twin examples
    (twin_examples), step 4 has no app whose rows say what should come out, and the call that named the cause has read
    the translation, so the outcome is the writer's, which reads only the sentence."""
    sentences = {rid for rid, _, _ in example_targets(schema)}
    found: dict[str, list[dict[str, Any]]] = {}
    summary: dict[str, Any] = {"rules": {}, "skipped": {}}
    for item in triage:
        if item.get("cause") != "translation":
            continue
        s = item.get("situation")
        if not isinstance(s, dict) or not s.get("statements"):
            summary["skipped"][item.get("id")] = item.get("situation_error") or "no situation with statements"
            continue
        rid = next((r for r in [s.get("rule"), *(s.get("rules") or []), *(item.get("rules") or [])]
                    if r in sentences), None)
        if rid is None:
            summary["skipped"][item.get("id")] = f"none of its rules {item.get('rules')} is in the state spec"
            continue
        kept = {k: s[k] for k in ("as", "now", "given", "statements", "criterion", "story", "from") if k in s}
        if kept not in found.setdefault(rid, []):
            found[rid].append(kept)
        summary["rules"][rid] = len(found[rid])
    if found:
        summary["examples"] = write_examples(schema, files, call=call, only=set(found), stories=found,
                                             workers=workers)
    return summary


def twin_examples(schema: S.StateSchema, files: Files, triage: list[dict[str, Any]]) -> dict[str, Any]:
    """Step 4's finds that a translation does not do what its sentence says (runtime_tester.triage, cause
    "translation"): each one's write, which step 4 drafted as an example of this step's format from the app's own rows
    before and after it, joins the examples of its rule, so the next run tries the translation on what the app
    actually did and a failing rule is reviewed and fixed as any other (README.md step 4, the SQL translation mistake).
    It carries where it came from (`from`), what the app did there (`twin`: the case, the kind, the statements and
    the app's rows after them) and the rule's current sentence's sha256, so the example writer does not replace it; a
    review that judges it wrong rewrites the rule's examples as for any example, and that rewrite is shown what the app
    did (write_examples, twin_note)."""
    examples = load_examples(files)
    sentences = {rid: s for rid, _, s in example_targets(schema)}
    summary: dict[str, Any] = {"added": {}, "skipped": {}}
    for item in triage:
        draft = item.get("example")
        if item.get("cause") != "translation" or not isinstance(draft, dict):
            continue
        rid = draft.get("rule") or (item.get("rules") or [None])[0]
        if rid not in sentences:
            summary["skipped"][item.get("case")] = f"its rule {rid!r} is not in the state spec"
            continue
        n = sum(e["rule"] == rid and e["id"].startswith(f"{rid}#twin") for e in examples) + 1
        ex = {"id": f"{rid}#twin{n}", "rule": rid, **{k: v for k, v in draft.items() if k not in ("id", "rule", "draft")},
              "twin": {"case": item.get("case"),
                       **{k: draft[k] for k in ("kind", "statements", "after", "gone") if draft.get(k)}},
              "sentence_sha256": sha(sentences[rid])}
        problems = example_problems(schema, ex)
        if problems:
            summary["skipped"][item.get("case")] = "; ".join(problems)
            continue
        examples.append(ex)
        summary["added"][rid] = summary["added"].get(rid, 0) + 1
    order = [rid for rid, _, _ in example_targets(schema)]
    save_examples(files, [e for rid in order for e in examples if e["rule"] == rid])
    return summary


def example_problems(schema: S.StateSchema, ex: dict[str, Any]) -> list[str]:
    """What makes an example unrunnable, before it runs."""
    p: list[str] = []
    kind = ex.get("kind")
    if kind not in ("refuse", "accept", "read", "function", "unviolable", "broken"):
        return [f"kind is refuse, accept, read, function, unviolable or broken, not {kind!r}"]
    if kind == "unviolable":
        if ex.get("claim") not in CLAIMS:
            p.append(f"an unviolable claim is {' or '.join(c for c in CLAIMS if c != 'trigger_kept')}, "
                     f"not {ex.get('claim')!r}")
        because = ex.get("because")
        if not because_ids(ex) or (isinstance(because, list) and len(because_ids(ex)) != len(because)):
            p.append("an unviolable claim names the rule that makes it so (because: an id, or a list of ids)")
        return p
    if kind == "function":
        if not str(ex.get("call", "")).strip().lower().startswith("select"):
            p.append("a function example's call is a SELECT")
        if "value" not in ex:
            p.append("a function example gives the value")
        return p
    if kind == "broken":
        if not ex.get("given"):
            p.append("a broken example gives the rows that break the constraint")
        if not isinstance(ex.get("violations"), list):
            p.append("a broken example lists the keys of the rows that break it (violations)")
    else:
        if ex.get("as") in (None, ""):
            p.append("an example names the user it runs as")
        stmts = ex.get("statements")
        if not isinstance(stmts, list) or not stmts or not all(isinstance(x, str) and x.strip() for x in stmts):
            p.append("statements is a list of one or more SQL statements")
    for part in ("given", "after", "gone"):
        tables = ex.get(part) or {}
        if not isinstance(tables, dict):
            p.append(f"{part} maps tables to rows")
            continue
        for name, rows in tables.items():
            t = schema.table(name)
            if t is None:
                p.append(f"{part}: {name} is not a table of the state spec")
                continue
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                p.append(f"{part}: {name} is a list of rows")
                continue
            for r in rows:
                for c in r:
                    if t.column(c) is None:
                        p.append(f"{part}: {name} has no column {c}")
                if part == "given":
                    missing = [k for k in t.key_columns if r.get(k) is None]
                    if missing:
                        p.append(f"given: a row of {name} lacks its key {', '.join(missing)}")
    if kind == "read" and not isinstance(ex.get("rows"), list):
        p.append("a read example lists the rows it returns")
    return p


def calls_function(name: str, example: dict[str, Any]) -> bool:
    """A read example whose statements call the SQL function name (e.g. `SELECT … FROM nb.suggest_foods(NULL, 10)`)."""
    call = re.compile(rf"(?<!\w){re.escape(name)}\s*\(")
    return example.get("kind") == "read" and any(call.search(str(s)) for s in example.get("statements") or [])


def coverage_problems(rid: str, kind: str, examples: list[dict[str, Any]]) -> list[str]:
    """What a rule's examples leave out: a read for A1, a refused and an accepted write for a write sentence and a
    constraint, an accepted write for a trigger, a call for a function. A read that calls the function counts as its
    call: a function that returns rows is tested by given rows and the rows a read over it returns,
    which one value cannot hold. A confirmed claim that no write breaks the rule stands in for the refused write:
    "allows_all_visible" alone, "kept_by_rule" with a broken example."""
    kinds = {e.get("kind") for e in examples}
    if kind == "function" and any(calls_function(rid, e) for e in examples):
        kinds.add("function")
    need = {"read": {"read"}, "write": {"refuse", "accept"}, "constraint": {"refuse", "accept"},
            "trigger": {"accept"}, "function": {"function"}, "declaration": {"accept"}}.get(kind, set())
    claim = claim_of(examples)
    if claim is not None and claim_verdict(kind, claim) == "pass":
        need = (need - {"refuse"}) | ({"broken"} if claim["claim"] in BROKEN_CLAIMS else set())
    return [f"{rid} has no {k} example" for k in sorted(need - kinds)]


def claim_of(examples: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A rule's claim that no write breaks it (its first unviolable example), or None."""
    return next((e for e in examples if e.get("kind") == "unviolable"), None)


def claim_verdict(kind: str, claim: dict[str, Any]) -> str:
    """"pass" for a claim the confirming call agreed with, else why it does not hold."""
    name = claim.get("claim")
    if name not in CLAIMS:
        return f"the unviolable claim {name!r} is not one of {', '.join(CLAIMS)}"
    if CLAIMS[name] != kind:
        return f"a {name} claim is for a {KIND_WORDS[CLAIMS[name]]}, not a {KIND_WORDS.get(kind, kind)}"
    confirmed = claim.get("confirmed")
    because = ", ".join(because_ids(claim)) or "no rule"
    left = unanswered(claim)
    if left:
        refusals = claim.get("claim_refusals") or []
        writes = "; ".join(f"({n}) {refusals[n - 1].get('path')}" for n in left)
        return (f"the claim that no write breaks it ({name}, because {because}) does not answer the earlier refusal"
                f"{'s' if len(left) > 1 else ''} {writes}: an answer names, also in because, what stops that write "
                "and how; the rule needs a refused example")
    if not isinstance(confirmed, dict):
        return (f"the claim that no write breaks it ({name}, because {because}) has not been confirmed "
                "yet: it stands for no refused example")
    if confirmed.get("agree") is not True:
        return (f"the claim that no write breaks it ({name}, because {because}) was not confirmed: "
                f"{confirmed.get('why') or 'no reason given'}; the rule needs a refused example")
    return "pass"


def confirm_claims(schema: S.StateSchema, files: Files, *, call: llmcalls.Call = llmcalls.claude,
                   among: set[str] | None = None, workers: int = 6, effort: str | None = None) -> dict[str, Any]:
    """2b's check of each claim that no write breaks a rule, not yet confirmed (of `among`, when given): one call that
    sees the sentences, the claim and its reason, never the examples or any SQL. Its answer is kept in the claim (confirmed); a failed call leaves
    the claim unconfirmed, to be called again."""
    effort = effort or llmcalls.EFFORT["confirm_unviolable"]
    examples = load_examples(files)
    targets = {rid: (kind, sentence) for rid, kind, sentence in example_targets(schema)}
    sentences = {s.id: s.text.clean for s in rules_of(schema)}
    sentences.update({f.name: f"the SQL function {f.name}({', '.join(f.args or [])}): {f.text.clean}"
                      for f in sql_functions(schema)})
    system = in_language(confirm_system(schema, files), files)
    log = llmcalls.PromptLog(files.path(".prompts.jsonl"))
    jobs = []
    unanswered_claims = []
    for e in examples:
        rid = e["rule"]
        if (e.get("kind") != "unviolable" or isinstance(e.get("confirmed"), dict) or rid not in targets
                or (among is not None and rid not in among) or e.get("claim") not in CLAIMS
                or CLAIMS[e["claim"]] != targets[rid][0]):
            continue
        if unanswered(e):  # no call: the claim fails as it stands (claim_verdict) and the rule's examples are redone
            unanswered_claims.append(e["id"])
            continue
        p = confirm_prompt(schema, rid, *targets[rid], e, {i: sentences.get(i) for i in because_ids(e)})
        log.add(p)
        jobs.append(llmcalls.Job(e["id"], p, system, effort))
    if jobs:
        log.add(system)
    answers = run_warm(jobs, call, workers, default_uncached(call))
    summary: dict[str, Any] = {"calls": len(jobs), "agreed": [], "disagreed": [], "unusable": {}, "failed": {},
                               **({"unanswered": unanswered_claims} if unanswered_claims else {})}
    by_id = {e["id"]: e for e in examples}
    for key, a in answers.items():
        log_call(files, "2b confirm", by_id[key]["rule"], a)
        if a.error:
            summary["failed"][key] = a.error
            continue
        try:
            got = llmcalls.parse_json(a.text or "")
        except ValueError as err:
            got, problem = None, f"not JSON: {err}"
        else:
            problem = None if isinstance(got, dict) and isinstance(got.get("agree"), bool) else "no agree"
        if problem:  # the claim stays unconfirmed and is asked again
            summary["unusable"][key] = problem
            continue
        by_id[key]["confirmed"] = {"agree": got["agree"], "why": str(got.get("why") or ""),
                                   **({"path": str(got["path"])} if not got["agree"] and got.get("path") else {})}
        summary["agreed" if got["agree"] else "disagreed"].append(key)
    if answers:
        save_examples(files, examples)
    summary["cost_usd"] = round(sum((a.meta or {}).get("cost_usd") or 0 for a in answers.values()), 4)
    return summary


# ── 2c: run ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _psycopg():
    try:
        import psycopg  # noqa: PLC0415
        from psycopg.conninfo import make_conninfo  # noqa: PLC0415
    except ImportError as e:
        raise SystemExit("2c needs psycopg: uv run --no-project --with 'psycopg[binary]' python -I rule_checker.py …") from e
    return psycopg, make_conninfo


def same(a: Any, b: Any, tolerance: float | None = None) -> bool:
    """Two values as an example and the database give them: numbers by value (within tolerance), the rest as text."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool):
        a = int(a)
    if isinstance(b, bool):
        b = int(b)
    na, nb = _number(a), _number(b)
    if (na is None) != (nb is None):  # a number written as text on one side
        na, nb = na if na is not None else _numeric_text(a), nb if nb is not None else _numeric_text(b)
    if na is not None and nb is not None:
        tol = tolerance if tolerance is not None else 1e-9 * max(1.0, abs(na), abs(nb))
        return abs(na - nb) <= tol
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        # a uuid[] column comes back as a list of UUIDs (ListenBrainz 2022's artist_mbids), compared as their text
        return (json.dumps(_plain(a), sort_keys=True, default=str)
                == json.dumps(_plain(b), sort_keys=True, default=str))
    times = _same_time(str(a), str(b))
    return times if times is not None else str(a) == str(b)


_TIME_TEXT = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?(?:\.0+)?(Z|[+-]\d{2}(?::?\d{2})?)?$")


def _time_text(v: str) -> str:
    """A time written with T or a space, with or without seconds, in one form: a timestamp column comes back as
    'YYYY-MM-DD HH:MM:SS' and an example may write '2026-01-02T03:04' for it. An offset is left out (_same_time)."""
    m = _TIME_TEXT.match(v)
    return f"{m.group(1)} {m.group(2)}{m.group(3) or ':00'}" if m else v


def _same_time(a: str, b: str) -> bool | None:
    """Whether two texts that are both times are the same time, None when either is not one. The database gives a
    `timestamp with time zone` with the offset of the session's zone, which is the app's (every example runs in it),
    while an example writes the same moment as that zone's wall time without one ('2026-01-01 00:00:00+00:00' and
    '2026-01-01 00:00:00': ListenBrainz v-2017-07-27's user.latest_import failed on that alone). With an offset on one
    side only, the wall times are compared; with one on both, the moments."""
    ma, mb = _TIME_TEXT.match(a), _TIME_TEXT.match(b)
    if not ma or not mb:
        return None
    if ma.group(4) and mb.group(4):
        return _moment(ma) == _moment(mb)
    return _time_text(a) == _time_text(b)


def _moment(m: re.Match[str]) -> dt.datetime:
    """The moment a _TIME_TEXT match with an offset (Z, +09, +0900 or +09:00) names, in UTC."""
    offset = m.group(4)
    if offset == "Z":
        offset = "+00:00"
    elif ":" not in offset:
        offset = f"{offset[:3]}:{offset[3:] or '00'}"
    text = f"{m.group(1)}T{m.group(2)}{m.group(3) or ':00'}{offset}"
    return dt.datetime.fromisoformat(text).astimezone(dt.timezone.utc)


def _number(v: Any) -> float | None:
    if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
        return float(v)
    return None


def _numeric_text(v: Any) -> float | None:
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def _plain(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def row_matches(want: dict[str, Any], row: dict[str, Any]) -> bool:
    return all(c in row and same(v, row[c]) for c, v in want.items())


def rows_equal(want: list[list[Any]], got: list[tuple[Any, ...]]) -> bool:
    """The rows a read returned against the rows the example lists, as multisets."""
    left = [list(r.values()) if isinstance(r, dict) else list(r) if isinstance(r, (list, tuple)) else [r]
            for r in want]
    right = [list(r) for r in got]
    if len(left) != len(right):
        return False
    unmatched = list(range(len(right)))
    for w in left:
        hit = next((i for i in unmatched if len(right[i]) == len(w) and all(same(x, y) for x, y in zip(w, right[i]))),
                   None)
        if hit is None:
            return False
        unmatched.remove(hit)
    return True


def refusal(schema: S.StateSchema, sqlstate: str | None, message: str) -> tuple[bool, list[str]]:
    """Whether an error is a rule's refusal, and the rule ids it names. 42501: access (the sentences it names, or for
    PostgreSQL's own column-privilege refusal the write sentences of that table); 23514: state constraints. In a port,
    the app's own database may keep a state constraint itself (a unique index, a check, a foreign key, an enum type)
    and refuse a breaking write before the constraint's check runs: such an error names its constraint, and it is
    the refusal of each state constraint whose basis names that constraint (ListenBrainz 2022's listen.S1, kept by
    the index listened_at_track_name_user_id_ndx_listen)."""
    if sqlstate == "42501":
        ids = sorted(set(ACCESS_ID.findall(message)))
        if not ids:
            m = DENIED_TABLE.search(message)
            t = schema.table(m.group(1)) if m else None
            ids = [s.id for s in t.access_writes] if t else []
        return True, ids
    if sqlstate == "23514":
        ids = sorted(set(CONSTRAINT_ID.findall(message)))
        return True, ids or kept_by_database(schema, message)
    if sqlstate in DATABASE_KEEPS:
        ids = kept_by_database(schema, message)
        return bool(ids), ids
    return False, []


# the errors with which an app's own database keeps a state constraint: unique, foreign key, not null, an enum's value
DATABASE_KEEPS = {"23505", "23503", "23502", "22P02"}


def kept_by_database(schema: S.StateSchema, message: str) -> list[str]:
    """The state constraints whose basis names the database constraint, index or type an error names (in quotes,
    as PostgreSQL writes it)."""
    named = set(re.findall(r'"([^"]+)"', message)) | set(re.findall(r"\benum ([\w.]+)", message))
    named |= {n.rsplit(".", 1)[-1] for n in named}
    return sorted({s.id for s in rules_of(schema) if s.kind == "S"
                   and any(b.rsplit("#", 1)[-1] in named for b in s.text.basis)})


def judge(schema: S.StateSchema, ex: dict[str, Any], outcome: dict[str, Any]) -> str | None:
    """None when the example passed, else why not."""
    kind = ex["kind"]
    if outcome.get("problems"):
        return "the example cannot run: " + "; ".join(outcome["problems"])
    if kind == "function":
        if outcome.get("error"):
            return f"the call failed: {outcome['error']}"
        want, tolerance = ex.get("value"), ex.get("tolerance")
        values = outcome["values"] if "values" in outcome else [outcome.get("value")]
        if len(values) == 1 and same(want, values[0], tolerance):
            return None
        if isinstance(want, list) and rows_equal([[w] for w in want], [(v,) for v in values]):
            return None  # a set-returning function: its rows, in any order, are the listed values
        return f"returned {values[0] if len(values) == 1 else values!r}, not {want!r}"
    if kind == "broken":
        if outcome.get("kept_by_database"):  # the app's database keeps the constraint: no such state can be (refusal)
            return None
        if outcome.get("error"):
            return f"the constraint's check failed: {outcome['error']}"
        if "violations" not in outcome:
            return "the constraint's check did not run"
        want = list(dict.fromkeys(str(v) for v in ex.get("violations") or []))
        got = list(dict.fromkeys(str(v) for v in outcome["violations"]))
        if rows_equal([[w] for w in want], [(g,) for g in got]):
            return None
        return f"the constraint's check found {sorted(got)}, not {sorted(want)}"
    state = outcome.get("result")
    if state == "error":
        return f"failed with an error that is not a refusal: {outcome.get('sqlstate')} {outcome.get('message')}"
    if kind == "refuse":
        if state != "refused":
            return "accepted, not refused"
        # A refused example tests its own rule (../README.md §단계 2.2): it passes only when that rule refuses it. A
        # write another rule refuses first never reaches this rule's check, so the rule's own translation would go
        # untested; for a state constraint that other rules keep every breaking write away from, the claim
        # kept_by_rule with its broken example stands in instead.
        rule = ex.get("rule") or ex.get("by")
        named = outcome.get("refused_by") or []
        if rule and rule not in named:
            by = ex.get("by")
            said = f" (its by names {by})" if by and by != rule else ""
            return (f"refused by {', '.join(named) or 'an unnamed check'}, not by {rule}, the rule it tests{said}: a "
                    f"refused example passes only when its own rule refuses it")
        return None
    if state != "accepted":
        return f"refused by {', '.join(outcome.get('refused_by') or []) or 'an unnamed check'}: {outcome.get('message')}"
    if kind == "read":
        return None if rows_equal(ex.get("rows") or [], outcome.get("rows") or []) else (
            f"returned {outcome.get('rows')}, not {ex.get('rows')}")
    for name, rows in (ex.get("after") or {}).items():
        have = outcome.get("tables", {}).get(name, [])
        for want in rows:
            if not any(row_matches(want, r) for r in have):
                return f"after: no row of {name} matches {want}"
    for name, rows in (ex.get("gone") or {}).items():
        have = outcome.get("tables", {}).get(name, [])
        for want in rows:
            if any(row_matches(want, r) for r in have):
                return f"gone: {name} still has a row matching {want}"
    return None


@dataclass
class Database:
    """A throwaway PostgreSQL 16 superuser connection (dsn) and the names a run's databases take."""
    dsn: str
    run: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def admin(self, db: str | None = None, autocommit: bool = True):
        psycopg, make_conninfo = _psycopg()
        return psycopg.connect(make_conninfo(self.dsn, dbname=db) if db else self.dsn, autocommit=autocommit)

    def user(self, db: str, role: str):
        psycopg, make_conninfo = _psycopg()
        return psycopg.connect(make_conninfo(self.dsn, dbname=db, user=role))

    def create(self, name: str, template: str | None = None) -> None:
        with self.admin() as c:
            for attempt in range(5):  # a template another copy is reading is busy for a moment
                try:
                    c.execute(f"CREATE DATABASE {name}" + (f" TEMPLATE {template}" if template else ""))
                    return
                except Exception as e:  # noqa: BLE001
                    if "is being accessed by other users" not in str(e) or attempt == 4:
                        raise
                    time.sleep(0.2 * (attempt + 1))

    def drop(self, name: str) -> None:
        with self.admin() as c:
            c.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")

    def settle(self, name: str, schema: S.StateSchema) -> None:
        """What every later session of database `name` runs with, the state spec's time zone among it. A copy made from a
        template does not keep the template's settings, so each example's copy gets them on its own."""
        with self.admin(name) as c:
            c.execute(pg.database_settings_sql(schema))


def _base(schema: S.StateSchema, files: Files) -> str:
    return files.base or f"{schema.name}_app"


def build_script(schema: S.StateSchema, data: dict[str, Any], files: Files) -> str:
    return pg.emit(schema, pg.load_rules(_rules_only(data)), base=_base(schema, files), create=files.base is None,
                   owner=files.owner)


def try_build(db: Database, schema: S.StateSchema, data: dict[str, Any], files: Files, name: str) -> dict | None:
    """Builds the app state in a new database `name`; None when it built, else PostgreSQL's error and where."""
    script = build_script(schema, data, files)
    db.create(name)
    try:
        with db.admin(name) as c:
            if files.setup_sql:
                c.execute(Path(files.setup_sql).read_text(encoding="utf-8"))
            try:
                c.execute(script)
            except Exception as e:  # noqa: BLE001 - the build's error is the finding
                diag = getattr(e, "diag", None)
                pos = getattr(diag, "statement_position", None) if diag else None
                return {"sqlstate": getattr(e, "sqlstate", None), "message": str(e).strip(), "position": pos,
                        "near": script[max(0, int(pos) - 300): int(pos) + 200] if pos else None, "script": script}
    except Exception:
        db.drop(name)
        raise
    return None


def stub(kind: str, body: Any, commit_table: str | None = None) -> Any:
    """A translation that builds whatever the rule says: used to find which rule breaks a build. commit_table is the
    table of a trigger run at COMMIT (commit_table_of), whose stand-in is then a commit part whatever its translation
    holds."""
    if kind == "read":
        return {"visible": "true", "hidden": list(body.get("hidden") or []) if isinstance(body, dict) else []}
    if kind == "write":
        ops = body if isinstance(body, dict) else {"insert": {}}
        return {op: {"rows": "true", **({"columns": spec["columns"]} if isinstance(spec, dict) and spec.get("columns")
                                         is not None else {})} for op, spec in ops.items() if op in pg.OPS} or {
            "insert": {"rows": "true"}}
    if kind == "trigger":
        # a trigger run at COMMIT stands in as commit parts with its own units (pg.check refuses an after part for
        # it, so a stand-in of another timing never built and find_culprit blamed nothing: ListenBrainz 2022)
        parts = body if isinstance(body, list) else []
        commit = [{"timing": "commit", "units": p["units"], "body": "NULL;"} for p in parts
                  if isinstance(p, dict) and str(p.get("timing", "")).lower() == "commit" and p.get("units")]
        if not commit and commit_table:
            # a translation with no commit part of its own (ListenBrainz c3's playlist_recording.T1 came back as a
            # before and an after part, and its after stand-in stopped the whole run in pg.emit): a commit part on
            # the rule's table whose key is NULL, which queues no unit
            commit = [{"timing": "commit", "units": [{"table": commit_table, "events": list(pg.OPS), "key": "NULL"}],
                       "body": "NULL;"}]
        return commit or [{"timing": "after", "events": ["insert"], "body": "NULL;"}]
    return {"violations": "SELECT NULL::text AS ident WHERE false"}


def commit_table_of(schema: S.StateSchema, rid: str) -> str | None:
    """The table (<app>.<table>) of a trigger sentence run at COMMIT, for its stand-in; None for any other rule."""
    t = next((x for x in schema.tables if rid.startswith(f"{x.name}.")), None)
    sentence = next((s for s in t.triggers if s.id == rid), None) if t is not None else None
    return t.qualified if sentence is not None and sentence.at_commit else None


def fitting_stub(schema: S.StateSchema, rid: str, kind: str, body: Any) -> Any:
    """The stand-in of a rule whose translation does not fit (run_examples): stub, with only the columns its table has
    and, for a write, the ones the user sets."""
    out = stub(kind, body, commit_table_of(schema, rid))
    t = next((x for x in schema.tables if rid.startswith(f"{x.name}.")), None)
    if t is None:
        return out
    if kind == "read":
        out["hidden"] = [c for c in out["hidden"] if t.column(c) is not None]
    elif kind == "write":
        for spec in out.values():
            if "columns" in spec:
                spec["columns"] = [c for c in spec["columns"] if (col := t.column(c)) is not None and col.by_user]
    return out


def find_culprit(db: Database, schema: S.StateSchema, data: dict[str, Any], files: Files,
                 failed: dict[str, Any]) -> str | None:
    """The rule (or SQL function) whose translation breaks the build: first the one the error's position points
    at, checked by building with it stubbed; else halves of the rules stubbed in turn."""
    ids = [s.id for s in rules_of(schema) if s.id in data["rules"]]
    kinds = {s.id: kind_of(s) for s in rules_of(schema)}

    def builds_with(stubbed: set[str], drop_functions: set[str] = frozenset()) -> bool:
        trial = json.loads(json.dumps(data))
        for rid in stubbed:
            k = kinds[rid]
            trial["rules"][rid] = {k: stub(k, trial["rules"][rid].get(k), commit_table_of(schema, rid))}
        for f in drop_functions:
            trial["functions"].pop(f, None)
        name = f"exoapp_rc_{db.run}_b{uuid.uuid4().hex[:6]}"
        try:
            return try_build(db, schema, trial, files, name) is None
        except pg.RulesError:
            return False
        finally:
            db.drop(name)

    near = failed.get("script", "")[: int(failed["position"])] if failed.get("position") else ""
    for name, f in data.get("functions", {}).items():
        sql = f["sql"] if isinstance(f, dict) else f
        at = failed.get("script", "").find(sql.strip().rstrip(";")[:80])
        if near and at >= 0 and at <= len(near) <= at + len(sql) + 2:
            return name
    guess = None
    for m in re.finditer(r"\b(?:[A-Za-z_][A-Za-z0-9_]*|across)\.[ATS]\d+\b", near):
        if m.group(0) in data["rules"]:
            guess = m.group(0)
    if guess and builds_with({guess}):
        return guess
    suspects = ids
    if not builds_with(set(suspects)):
        for name in data.get("functions", {}):
            if builds_with(set(), {name}):
                return name
        return None
    # the shortest prefix of the rules whose stand-ins let the build pass ends with a rule that breaks it. Several
    # broken rules are found one at a time, as outcomes_standing_in stands each in and builds again; halving the
    # rules found none when two broken rules sat in different halves (ListenBrainz 2022's two A1 conditions)
    lo, hi = 1, len(suspects)  # stood in, suspects[:hi] lets it build; with none stood in it does not
    while lo < hi:
        mid = (lo + hi) // 2
        if builds_with(set(suspects[:mid])):
            hi = mid
        else:
            lo = mid + 1
    return suspects[hi - 1] if suspects else None


MAX_UNBUILT = 5  # rules stood in because they do not build, before a run gives up


def outcomes_standing_in(db: Database, schema: S.StateSchema, files: Files, built: dict[str, Any],
                         to_run: list[dict[str, Any]], *, workers: int = 4, tag: str = "t",
                         tables_read: dict[str, list[str]] | None = None,
                         ) -> tuple[dict[str, Any] | None, dict[str, Any], dict[str, dict[str, Any]]]:
    """outcomes_on, with each rule whose translation PostgreSQL does not build (find_culprit) built as its stand-in
    and the build tried again, at most MAX_UNBUILT times: (the failure that stood, with its rule, or None; the
    outcomes; {rule: what PostgreSQL said of it}). The stood-in rules' examples do not run. A failure no rule is to
    blame for (an SQL function, or none found) still stops the run, as pg.emit builds every rule or none (Firefly III
    6.7.9, 2026-11-25: one trigger that did not build left all 326 rules unrun through three fix rounds)."""
    kinds = {s.id: kind_of(s) for s in rules_of(schema)}
    unbuilt: dict[str, dict[str, Any]] = {}
    while True:
        failed, outcomes = outcomes_on(db, schema, files, built, [e for e in to_run if e["rule"] not in unbuilt],
                                       workers=workers, tag=tag, tables_read=tables_read)
        if failed is None:
            return None, outcomes, unbuilt
        culprit = find_culprit(db, schema, built, files, failed)
        failed.pop("script", None)
        if culprit is None or culprit not in built["rules"] or len(unbuilt) >= MAX_UNBUILT:
            return {**failed, "rule": culprit}, {}, unbuilt
        unbuilt[culprit] = {k: failed.get(k) for k in ("sqlstate", "message", "near")}
        built = json.loads(json.dumps(built))
        k = kinds[culprit]
        built["rules"][culprit] = {k: fitting_stub(schema, culprit, k, built["rules"][culprit].get(k))}


def run_examples(schema: S.StateSchema, files: Files, dsn: str, *, workers: int = 4,
                 among: set[str] | None = None) -> dict[str, Any]:
    """2c. Every example in a fresh database copied from a template that holds the app state with every rule (and
    every user the examples run as); each rule's status and its examples' results go into the compiled artifact, the
    outcomes into <version>.runs.json. `among`, when given, runs only the examples of those rules and functions (every
    rule is still built); the other rules keep the status and results the artifact already holds (a caller that
    changed a few rules and knows which others their examples can reach: ../../bug_locating's bug versions)."""
    data = load_compiled(files, schema)
    examples = load_examples(files)
    if among is not None:
        examples = [e for e in examples if e["rule"] in among]
    db = Database(dsn)
    result: dict[str, Any] = {"run": db.run, "when": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                              "build": None, "examples": {}, "rules": {}}
    fits = fit_problems(schema, data)
    prepared = buildable(schema, data, fits)
    if prepared is None:
        result["build"] = {"problems": fits}
        return _finish(schema, files, data, examples, result, among)
    built, unfit = prepared
    for rid in unfit:
        data["rules"][rid]["problems"] = fits[rid]
    if unfit:
        result["stood_in"] = {rid: fits[rid] for rid in unfit}
    for entry in data["rules"].values():  # whether a rule builds is this run's finding
        if isinstance(entry, dict):
            entry.pop("build_error", None)
    read: dict[str, list[str]] = {}
    failed, outcomes, unbuilt = outcomes_standing_in(db, schema, files, built,
                                                     [e for e in examples if e["rule"] not in unfit], workers=workers,
                                                     tables_read=read)
    for rid, error in unbuilt.items():
        data["rules"][rid]["build_error"] = error
        result.setdefault("stood_in", {})[rid] = [f"does not build: {error.get('message')}"]
    for rid, entry in data["rules"].items():  # the tables each constraint's own translation reads, for step 3
        if isinstance(entry, dict) and "constraint" in entry:
            if failed is None and rid in read and rid not in unfit and rid not in unbuilt:
                entry["tables_read"] = read[rid]
            else:  # a stand-in's tables are not its translation's
                entry.pop("tables_read", None)
    if failed is not None:
        result["build"] = failed
        return _finish(schema, files, data, examples, result, among)
    result["examples"] = outcomes
    return _finish(schema, files, data, examples, result, among)


def buildable(schema: S.StateSchema, data: dict[str, Any],
              fits: dict[str, list[str]] | None = None) -> tuple[dict[str, Any], list[str]] | None:
    """(what pg.emit is given for `data`, the rules that stand in), or None when the rules cannot be built at all.
    A rule whose translation does not fit is built as its stand-in (stub) and its examples are not run: it is failed
    with its problems (_finish), and every other rule still runs, as pg.emit builds every rule or none (Firefly III
    6.7.9, 2026-11-25: one re-translation that named another table's columns stopped all 315 rules). A problem that
    belongs to no one rule (an SQL function, the state spec's version) still stops the run."""
    fits = fit_problems(schema, data) if fits is None else fits
    unfit = sorted(rid for rid, ps in fits.items() if ps and rid in data["rules"])
    if any(ps for rid, ps in fits.items() if rid not in unfit):
        return None
    if not unfit:
        return data, []
    kinds = {s.id: kind_of(s) for s in rules_of(schema)}
    built = json.loads(json.dumps(data))
    for rid in unfit:
        built["rules"][rid] = {kinds[rid]: fitting_stub(schema, rid, kinds[rid], built["rules"][rid].get(kinds[rid]))}
    return built, unfit


def outcomes_on(db: Database, schema: S.StateSchema, files: Files, built: dict[str, Any],
                to_run: list[dict[str, Any]], *, workers: int = 4, tag: str = "t",
                tables_read: dict[str, list[str]] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Builds the app state from `built` in a template and runs each example of `to_run` in a fresh copy of it:
    (None, {example id: outcome}), or (the build's failure, {}) when the rules do not build. Writes no file; a
    `tables_read` dict given gets each state constraint's tables read in the template that built (pg.tables_read)."""
    to_run = [e for e in to_run if e.get("kind") != "unviolable"]  # a claim has nothing to run (_finish judges it)
    template = f"exoapp_rc_{db.run}_{tag}"
    failed = try_build(db, schema, built, files, template)
    if failed is not None:
        db.drop(template)
        return failed, {}
    users = sorted({str(e["as"]) for e in to_run
                    if e.get("kind") not in ("function", "broken") and e.get("as") not in (None, "")})
    base = _base(schema, files)
    with db.admin(template) as c:
        for u in users:
            c.execute(pg.user_sql(schema.name, u))
        c.execute("INSERT INTO exoapp_sys.clock VALUES (%s)", (CLOCK,))
        fill = neutral_fill(c, base, zone_of(schema))
        if tables_read is not None:
            tables_read.clear()
            tables_read.update(pg.tables_read(c, schema, base))
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            outcomes = list(pool.map(lambda e: (e["id"], run_one(db, schema, template, base, e, fill)), to_run))
    finally:
        db.drop(template)
    return None, dict(outcomes)


def neutral_fill(c: Any, base: str, time_zone: str | None = None) -> dict[str, list[tuple[str, Any]]]:
    """Per table of the base schema, the NOT NULL columns without a default and the neutral value a given row that
    leaves one out gets: a port's own tables have such columns (Firefly III's transaction_journals.tag_count) that a
    rule's example rarely needs, and loading a row without them fails before any rule runs. A time without a zone and
    a date are the clock's in the app's `time_zone`."""
    local = clock_local(time_zone)
    schemas = pg.base_schemas(base)
    rows = c.execute("SELECT table_schema, table_name, column_name, data_type, (SELECT format_type(a.atttypid, "
                     "a.atttypmod) FROM pg_attribute a WHERE a.attrelid = format('%%I.%%I', table_schema, "
                     "table_name)::regclass AND a.attname = column_name) FROM information_schema.columns WHERE "
                     "table_schema = ANY(%s) AND is_nullable = 'NO' AND column_default IS NULL AND is_identity = 'NO' "
                     "AND is_generated = 'NEVER' ORDER BY table_schema, table_name, ordinal_position",
                     (schemas,)).fetchall()
    out: dict[str, list[tuple[str, Any]]] = {}
    for nsp, rel, column, dtype, shown in rows:
        table = rel if nsp == schemas[0] else f"{nsp}__{rel}"  # the state spec's name (schema.app_table)
        if dtype in ("smallint", "integer", "bigint", "numeric", "real", "double precision", "boolean"):
            value: Any = 0  # '0' reads as false in a boolean column
        elif dtype in ("text", "character varying", "character", "bytea"):
            value = ""
        elif dtype == "timestamp with time zone":
            value = CLOCK
        elif dtype.startswith("timestamp"):
            value = f"{local:%Y-%m-%d %H:%M:%S}"
        elif dtype == "date":
            value = f"{local:%Y-%m-%d}"
        elif dtype in ("json", "jsonb"):
            value = {}
        elif dtype == "uuid":
            value = "00000000-0000-0000-0000-000000000000"
        elif dtype == "USER-DEFINED" and neutral_vector(shown):
            value = neutral_vector(shown)
        else:
            continue
        out.setdefault(table, []).append((column, value))
    return out


def neutral_vector(shown: str | None) -> str | None:
    """The neutral value of a NOT NULL pgvecto.rs vector column, from its type as format_type shows it: ones, as many
    as the type's size ('vector(3)' -> '[1,1,1]'); None for another type. Immich v1.105.1's face and CLIP embeddings
    are vector(512), and an example writer that typed them out miscounted every time (539 to 588 numbers), so the
    given rows never loaded (step 2, 2026-11-27: asset_faces.T1, person.A2, person.A3)."""
    m = re.fullmatch(r"vector\((\d+)\)", shown or "")
    return "[" + ",".join(["1"] * int(m.group(1))) + "]" if m else None


def _read_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:  # no JSON: the column takes it as a JSON text
        return text


def seed_rows(c: Any, base: str, given: dict[str, list[dict[str, Any]]],
              fill: dict[str, list[tuple[str, Any]]] | None = None) -> dict[str, list[str]]:
    """An example's given rows into the full tables as a migration loads them (the caller has turned triggers off):
    PostgreSQL reads each value into its column's type (json_populate_record), so 1, true and 't' all fill a boolean
    and a time text a timestamp; a text for a json column is the JSON that it writes, as it is in an INSERT; a NOT NULL
    column without a default that a row leaves out gets its neutral value (neutral_fill). Returns the columns filled, per
    table."""
    filled: dict[str, set[str]] = {}
    for tname, rows in (given or {}).items():
        table = tname.split(".", 1)[-1]
        q = pg.base_rel(base, table)
        as_json = {n for (n,) in c.execute("SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(%s) AND atttypid IN "
                                           "('json'::regtype, 'jsonb'::regtype)", (q,)).fetchall()}
        for r in rows:
            row = {k: (int(v) if isinstance(v, bool) else _read_json(v) if k in as_json and isinstance(v, str) else v)
                   for k, v in r.items()}
            for column, value in (fill or {}).get(table, []):
                if column not in row:
                    row[column] = value
                    filled.setdefault(tname, set()).add(column)
            cols = ", ".join(pg.ident(x) for x in row)
            c.execute(f"INSERT INTO {q} ({cols}) SELECT {cols} FROM json_populate_record(NULL::{q}, %s::json)",
                      (json.dumps(row),))
        if rows:  # the next row that the database numbers itself comes after the given ones
            for (n,) in c.execute("SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(%s) AND attidentity <> ''", (q,)).fetchall():
                c.execute(f"SELECT setval(pg_get_serial_sequence(%s, %s), greatest(max({pg.ident(n)}), 1)) FROM {q}", (q, n))
    return {k: sorted(v) for k, v in filled.items()}


def run_one(db: Database, schema: S.StateSchema, template: str, base: str, ex: dict[str, Any],
            fill: dict[str, list[tuple[str, Any]]] | None = None) -> dict[str, Any]:
    problems = example_problems(schema, ex)
    if problems:
        return {"problems": problems}
    name = f"exoapp_rc_{db.run}_{uuid.uuid4().hex[:8]}"
    db.create(name, template)
    try:
        db.settle(name, schema)
        # a function example that names its user calls the function as that user, as an agent's statement does: a
        # function may read me() and the rows the user sees (ListenBrainz c3's external_playlists, whose me() did
        # not resolve in the superuser's session); one with no user calls it as the superuser
        as_user = ex["kind"] != "broken" and (ex["kind"] != "function" or ex.get("as") not in (None, ""))
        with db.admin(name) as c:
            if as_user:
                with ROLE_LOCK:  # the role's settings are per database
                    c.execute(pg.user_sql(schema.name, str(ex["as"])))
            c.execute("SET session_replication_role = replica")
            given = {schema.table(tname).qualified: rows for tname, rows in (ex.get("given") or {}).items()}
            try:
                filled = seed_rows(c, base, given, fill)
            except Exception as e:  # noqa: BLE001 - rows the example gives that the tables refuse are its fault
                # a port's database that keeps the broken example's constraint itself refuses the broken state (refusal)
                if (ex["kind"] == "broken" and getattr(e, "sqlstate", None) in DATABASE_KEEPS | {"23514"}
                        and ex.get("rule") in kept_by_database(schema, str(e))):
                    return {"kept_by_database": str(e).strip().splitlines()[0]}
                return {"problems": [f"the given rows do not load: {str(e).strip()}"]}
            if ex["kind"] == "function" and not as_user:
                return call_values(c, ex)
            if ex["kind"] == "broken":  # put in without any rule (replica, superuser): its check must find it
                return {**violations_of(c, ex["rule"]), **({"filled": filled} if filled else {})}
        if ex["kind"] == "function":
            conn = db.user(name, pg.role_name(schema.name, str(ex["as"])))
            try:
                return call_values(conn, ex)
            finally:
                with contextlib.suppress(Exception):
                    conn.rollback()
                conn.close()
        outcome = statements_as(db, schema, name, ex)
        if filled:
            outcome["filled"] = filled
        if outcome.get("result") == "accepted" and ex["kind"] == "accept":
            with db.admin(name) as c:
                tables = {}
                for tname in {**(ex.get("after") or {}), **(ex.get("gone") or {})}:
                    t = schema.table(tname)
                    cur = c.execute(f"SELECT * FROM {pg.base_rel(base, t.name)}")
                    cols = [d.name for d in cur.description]
                    tables[tname] = [dict(zip(cols, map(_jsonable, row))) for row in cur.fetchall()]
            outcome["tables"] = tables
        return outcome
    finally:
        db.drop(name)


def violations_of(c: Any, rid: str) -> dict[str, Any]:
    """The keys the state constraint `rid`'s translated violation query returns on the database's state, read as the
    owner through the view pg.emit made of it (exoapp_sys.constraints)."""
    row = c.execute("SELECT view::text FROM exoapp_sys.constraints WHERE id = %s", (rid,)).fetchone()
    if row is None:
        return {"error": f"{rid} has no state-constraint check in the database"}
    try:
        return {"violations": [_jsonable(r[0]) for r in c.execute(f"SELECT ident FROM {row[0]}").fetchall()]}
    except Exception as e:  # noqa: BLE001 - the query's error is the finding
        return {"error": str(e).strip()}


def call_values(c: Any, ex: dict[str, Any]) -> dict[str, Any]:
    """A function example's call on connection `c`: its values (a set-returning function gives any number of rows, its
    values in the first column), or the error it raised. A function that returns rows of several columns, whose
    example gives its value as objects (one, or a list of them), gives each row as an object of its columns, which the
    example's keys name: comparing only the first column left Immich c3's timeline_buckets, whose rows are
    (timeBucket, count), failing every fix round however its counts came out."""
    try:
        cur = c.execute(pg.clock_sql(ex["call"], bodies=False))
        rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        return {"error": str(e).strip()}
    columns = [d.name for d in cur.description or []]
    want = ex.get("value")
    objects = isinstance(want, dict) or (isinstance(want, list) and bool(want)
                                         and all(isinstance(w, dict) for w in want))
    if len(columns) > 1 and objects:
        values = [{k: _jsonable(v) for k, v in zip(columns, row)} for row in rows]
    else:
        values = [_jsonable(row[0]) for row in rows]
    return {"values": values, **({"value": values[0]} if len(values) == 1 else {})}


def statements_as(db: Database, schema: S.StateSchema, name: str, ex: dict[str, Any]) -> dict[str, Any]:
    """The example's statements as its user, in one transaction, then COMMIT. With a zone per user, the transaction
    runs in its user's, read when it starts, as the agent interface does; every read of PostgreSQL's clock in a
    statement reads the examples' frozen one (exoapp.now()), as the agent interface sends it (pg.clock_sql); and a statement
    that leaves a row which the user does not see runs as it does there (agent_interface.send)."""
    conn = db.user(name, pg.role_name(schema.name, str(ex["as"])))
    try:
        if schema.time_zone is not None and schema.time_zone.per_user:
            try:
                zone = conn.execute("SELECT exoapp.zone()").fetchone()[0]
                conn.execute(f"SET LOCAL TIME ZONE {pg.literal(zone)}")
            except Exception as e:  # noqa: BLE001 - a zone the user's row names that PostgreSQL does not know
                return _error(schema, e, "the user's time zone", conn)
        rows = None
        for i, stmt in enumerate(ex["statements"]):
            try:
                cur = agent_interface.send(conn, pg.clock_sql(stmt, bodies=False), writer=pg.writer_name(schema.name))
                rows = [tuple(map(_jsonable, r)) for r in cur.fetchall()] if cur.description else rows
            except Exception as e:  # noqa: BLE001
                return _error(schema, e, f"statement {i + 1}", conn)
        try:
            conn.commit()
        except Exception as e:  # noqa: BLE001
            return _error(schema, e, "COMMIT", conn)
        return {"result": "accepted", "rows": rows}
    finally:
        conn.close()


def _error(schema: S.StateSchema, e: Exception, where: str, conn: Any) -> dict[str, Any]:
    with contextlib.suppress(Exception):
        conn.rollback()
    sqlstate = getattr(e, "sqlstate", None)
    diag = getattr(e, "diag", None)
    message = (getattr(diag, "message_primary", None) or str(e)).strip()
    detail = getattr(diag, "message_detail", None) if diag else None
    is_refusal, ids = refusal(schema, sqlstate, f"{message} {detail or ''}")
    return {"result": "refused" if is_refusal else "error", "refused_by": ids, "sqlstate": sqlstate,
            "message": message, "detail": detail, "at": where}


def _jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dt.datetime):
        return v.isoformat(sep=" ")  # the 'YYYY-MM-DD HH:MM:SS' an example writes
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview)):
        return "\\x" + bytes(v).hex()  # bytea as PostgreSQL writes it, as an example's after does (wger_c2n's T1)
    return v


def _finish(schema: S.StateSchema, files: Files, data: dict[str, Any], examples: list[dict[str, Any]],
            result: dict[str, Any], among: set[str] | None = None) -> dict[str, Any]:
    """Each example judged, each rule's status written to the compiled artifact, the outcomes kept. A rule outside
    `among` (when given) did not run: its entry stays as it was and its status is the one it holds."""
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for e in examples:
        by_rule.setdefault(e["rule"], []).append(e)
    build = result.get("build")
    declared = {rid: (data.get("declarations") or {}).get(rid, {})
                for rid, kind, _ in example_targets(schema) if kind == "declaration"}
    if declared:  # only the declarations the state spec still makes
        data["declarations"] = declared
    else:
        data.pop("declarations", None)
    for rid, kind, _ in example_targets(schema):
        if kind == "function":  # the function's text stays in functions; what step 2 learns of it, in its notes
            entry = data["function_notes"].setdefault(rid, {}) if rid in data["functions"] else None
        elif kind == "declaration":  # the frame's SQL, not a translation: only what its examples found is kept
            entry = data.setdefault("declarations", {}).setdefault(rid, {})
        else:
            entry = data["rules"].get(rid)
        if not isinstance(entry, dict):
            result["rules"][rid] = "untranslated"
            continue
        if among is not None and rid not in among:  # not run this time: what it holds stands
            result["rules"][rid] = entry.get("status") or "not run"
            continue
        own = by_rule.get(rid, [])
        verdicts = {}
        if build is None and rid not in (result.get("stood_in") or {}):  # a stood-in rule's examples did not run
            for e in own:
                verdicts[e["id"]] = (claim_verdict(kind, e) if e.get("kind") == "unviolable"
                                     else judge(schema, e, result["examples"].get(e["id"], {})) or "pass")
        missing = coverage_problems(rid, kind, own)
        claim = claim_of(own)
        if claim is not None:  # the report shows each claim and whether it was confirmed
            confirmed = claim_verdict(kind, claim) == "pass"
            entry["unviolable"] = {"claim": claim.get("claim"), "because": claim.get("because"),
                                   "confirmed": confirmed, "why": (claim.get("confirmed") or {}).get("why")}
            result.setdefault("unviolable", {})[rid] = "confirmed" if confirmed else "not confirmed"
        else:
            entry.pop("unviolable", None)
        if build is not None:
            status = "not run"
        elif entry.get("problems") or entry.get("build_error"):
            status = "failed"
        elif missing or any(v != "pass" for v in verdicts.values()):
            status = "failed"
        else:
            status = "passed"
        entry.update({"examples": verdicts, "status": status, **({"coverage": missing} if missing else {})})
        if not missing:
            entry.pop("coverage", None)
        result["rules"][rid] = status
    save_compiled(files, data)
    files.path(".runs.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str) + "\n",
                                        encoding="utf-8")
    result["summary"] = summarize(result)
    return result


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    statuses = list(result["rules"].values())
    return {"rules": len(statuses), "passed": statuses.count("passed"), "failed": statuses.count("failed"),
            "not_run": statuses.count("not run"), "untranslated": statuses.count("untranslated"),
            "examples": len(result["examples"]), "build": None if not result.get("build") else (
                result["build"].get("rule") or "problems"),
            **({"stood_in": sorted(result["stood_in"])} if result.get("stood_in") else {}),
            **{f"unviolable_{state.replace(' ', '_')}": sorted(r for r, v in result["unviolable"].items() if v == state)
               for state in ("confirmed", "not confirmed") if state in (result.get("unviolable") or {}).values()}}


# ── 2d: find what to fix ─────────────────────────────────────────────────────────────────────────────────────────
def outcome_text(ex: dict[str, Any], outcome: dict[str, Any], verdict: str) -> str:
    """What happened, for the reviewer: the example's own verdict and the database's answer."""
    bits = [verdict]
    if outcome.get("result") in ("refused", "error"):
        bits.append(f"{outcome.get('sqlstate')} at {outcome.get('at')}: {outcome.get('message')}"
                    + (f" ({outcome.get('detail')})" if outcome.get("detail") else ""))
    elif ex.get("kind") == "read":
        bits.append(f"returned {outcome.get('rows')}")
    return "; ".join(bits)


def fix_requests(schema: S.StateSchema, data: dict[str, Any], examples: list[dict[str, Any]],
                 result: dict[str, Any]) -> list[tuple[str, str]]:
    """(rule, prompt) for each rule with a failed example, a missing kind of example, or a translation that does
    not fit or does not build."""
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for e in examples:
        by_rule.setdefault(e["rule"], []).append(e)
    sentences = {rid: s for rid, _, s in example_targets(schema)}
    kinds = {rid: k for rid, k, _ in example_targets(schema)}
    out = []
    build = result.get("build") or {}
    for rid, status in result["rules"].items():
        if status not in ("failed", "not run"):
            continue
        if status == "not run" and build.get("rule") not in (rid,) and not (build.get("problems") or {}).get(rid):
            continue
        entry = data_entry(data, rid)
        shown = {k: v for k, v in entry.items() if k in ("read", "write", "trigger", "constraint", "sql")}
        lines = [f"{'Function' if kinds[rid] == 'function' else 'Rule'} {rid}: a {KIND_WORDS.get(kinds[rid], kinds[rid])}.",
                 f"Sentence: {sentences[rid]}", f"Its translation: {json.dumps(shown, ensure_ascii=False)}"]
        if kinds[rid] == "declaration":
            lines[-1] = ("It has no translation: the frame's own SQL carries it out, the same on every table that "
                         "declares it. Answer \"example\" when the example is wrong, and \"sql\" only when the frame "
                         "does not do what the sentence says (it is then reported, not translated again).")
        if entry.get("problems") or (build.get("problems") or {}).get(rid):
            lines.append("The translation does not fit the state spec: "
                         + "; ".join(entry.get("problems") or build["problems"][rid]))
        if build.get("rule") == rid:
            lines.append(f"The rules did not build; with this rule's translation replaced the build passes. "
                         f"PostgreSQL said: {build.get('message')}. Near: …{build.get('near')}…")
        if entry.get("build_error"):
            error = entry["build_error"]
            lines.append(f"This translation does not build, so the others ran with a stand-in for it and its examples "
                         f"did not run. PostgreSQL said: {error.get('message')}. Near: …{error.get('near')}…")
        named: set[str] = set()
        failed = []
        for e in by_rule.get(rid, []):
            v = entry.get("examples", {}).get(e["id"])
            if v and v != "pass":
                o = result["examples"].get(e["id"], {})
                named |= set(o.get("refused_by") or []) - {rid}
                shown_ex = {k: v2 for k, v2 in e.items() if k not in ("sentence_sha256",)}
                failed.append(f"- {json.dumps(shown_ex, ensure_ascii=False)}\n  What happened: {outcome_text(e, o, v)}")
        for c in entry.get("coverage") or []:
            failed.append(f"- (missing) {c}")
        claim = claim_of(by_rule.get(rid, []))
        if claim is not None:
            head = (f"Its examples claim that no write can break it ({claim.get('claim')}, because "
                    f"{', '.join(because_ids(claim)) or 'no rule'}) instead of giving a refused write")
            if claim_verdict(kinds[rid], claim) == "pass":
                lines.append(head + "; a reader who saw neither the translation nor the examples confirmed it, so it "
                             "is tested without a refused write"
                             + (", by a state that breaks it (its broken example)."
                                if claim.get("claim") in BROKEN_CLAIMS else "."))
            else:
                lines.append(head + "; the claim does not stand (below), so it counts as a missing refused example.")
        if failed:
            lines += ["Failed examples:"] + failed
        broke = broke_lines(entry, examples)
        if broke:
            lines += ["An earlier re-translation of this was undone because it made these examples of other rules "
                      "fail; they pass with the translation above:"] + broke
        for other in sorted(named):
            oe = data["rules"].get(other)
            if oe:
                lines.append(f"Rule {other}, named in what happened, translated as: "
                             + json.dumps({k: v for k, v in oe.items() if k in ("read", "write", "trigger",
                                                                                 "constraint")}, ensure_ascii=False)
                             + f" (its sentence: {oe.get('sentence')})")
        lines += ["", "Answer with one JSON object."]
        out.append((rid, "\n".join(lines)))
    return out


def find_fixes(schema: S.StateSchema, files: Files, result: dict[str, Any], *, call: llmcalls.Call = llmcalls.claude,
               failed: dict[str, str] | None = None,
               only: set[str] | None = None, workers: int = 6, effort: str | None = None) -> dict[str, dict[str, Any]]:
    """2d. One call per failing rule (of `only`, when given), by a caller that wrote neither its translation nor its
    examples: where to fix."""
    effort = effort or llmcalls.EFFORT["find_fix"]
    data = load_compiled(files, schema)
    examples = load_examples(files)
    system = in_language(fix_system(schema, files), files)
    log = llmcalls.PromptLog(files.path(".prompts.jsonl"))
    log.add(system)
    jobs = []
    for rid, p in fix_requests(schema, data, examples, result):
        if only is not None and rid not in only:
            continue
        log.add(p)
        jobs.append(llmcalls.Job(rid, p, system, effort))
    answers = run_warm(jobs, call, workers, default_uncached(call))
    verdicts = {}
    for rid, a in answers.items():
        log_call(files, "2d find_fix", rid, a)
        if a.error:  # no verdict: the rule is reviewed again by the next round or run
            if failed is not None:
                failed[rid] = a.error
            continue
        try:
            v = llmcalls.parse_json(a.text or "")
        except ValueError:
            v = None
        if not isinstance(v, dict) or v.get("fix") not in ("sql", "function", "example"):
            v = {"fix": "unread", "rule": rid, "why": (a.text or a.error or "")[:500]}
        v.setdefault("rule", rid)
        verdicts[rid] = v
    return verdicts


def apply_fixes(schema: S.StateSchema, files: Files, verdicts: dict[str, dict[str, Any]], result: dict[str, Any],
                round_no: int, *, call: llmcalls.Call = llmcalls.claude, workers: int = 6) -> dict[str, Any]:
    """Each verdict carried out: re-translate with the failed examples (sql, function), or rewrite the examples with
    the reviewer's note (example). Nothing goes back to step 1: step 2 fixes its own failures (README.md §단계 2)."""
    data = load_compiled(files, schema)
    examples = load_examples(files)
    targets = {rid for rid, _, _ in example_targets(schema)}
    feedback: dict[str, str] = {}
    notes: dict[str, str] = {}
    declared = {rid for rid, kind, _ in example_targets(schema) if kind == "declaration"}
    frame: list[str] = []
    for rid, v in verdicts.items():
        target = v.get("rule") if v.get("rule") in targets else rid
        fx = v.get("fix")
        if fx in ("sql", "function") and target in declared:  # the frame's own SQL: nothing to translate again
            frame.append(target)
        elif fx in ("sql", "function"):
            failed = [f"- {json.dumps({k: x for k, x in e.items() if k != 'sentence_sha256'}, ensure_ascii=False)}\n"
                      f"  What happened: {outcome_text(e, result['examples'].get(e['id'], {}), str(data_entry(data, rid).get('examples', {}).get(e['id'])))}"
                      for e in examples if e["rule"] == rid
                      and data_entry(data, rid).get("examples", {}).get(e["id"], "pass") != "pass"]
            prev = data_entry(data, target)
            broke = broke_lines(prev, examples)
            feedback[target] = (
                "Your earlier translation of this did not hold up when its examples ran; translate it again so the "
                "examples' outcome follows the sentence.\nEarlier translation: "
                + json.dumps({k: x for k, x in prev.items() if k in ("read", "write", "trigger", "constraint", "sql")},
                             ensure_ascii=False)
                + ("\nFailed examples:\n" + "\n".join(failed) if failed else "")
                + (f"\nProblems: {'; '.join(prev.get('problems') or [])}" if prev.get("problems") else "")
                + ("\nA re-translation of this was undone because it made these examples of other rules fail; the new "
                   "translation must keep them passing:\n" + "\n".join(broke) if broke else "")
                + f"\nA reviewer's note: {v.get('note') or v.get('why')}")
        elif fx == "example":
            own = [{k: x for k, x in e.items() if k not in ("sentence_sha256", "id", "rule")}
                   for e in examples if e["rule"] == target]
            notes[target] = ("Your earlier examples for this rule were judged wrong by a reviewer who compared them "
                             "with the sentence.\nEarlier examples: " + json.dumps(own, ensure_ascii=False)
                             + f"\nWhat was wrong: {v.get('note') or v.get('why')}\nWrite them again.")
    with files.path(".fixes.jsonl").open("a", encoding="utf-8") as f:
        for rid, v in verdicts.items():
            f.write(json.dumps({"round": round_no, "failed": rid, **v}, ensure_ascii=False) + "\n")
    done: dict[str, Any] = {"sql": sorted(feedback), "example": sorted(notes),
                            **({"frame": sorted(frame)} if frame else {})}
    if feedback:
        done["translate"] = translate(schema, files, call=call, feedback=feedback, only=set(feedback), workers=workers)
    if notes:
        done["examples"] = write_examples(schema, files, call=call, notes=notes, only=set(notes), workers=workers)
    return done


def data_entry(data: dict[str, Any], rid: str) -> dict[str, Any]:
    """A rule's entry, or a function's text with its notes, as one dict."""
    if rid in data["rules"]:
        return data["rules"][rid]
    if rid in data.get("functions", {}):
        return {"sql": data["functions"][rid], **(data.get("function_notes", {}).get(rid) or {})}
    return dict(data.get("declarations", {}).get(rid) or {})


def broke_of(old: dict[str, Any], old_sha: str | None, text: str) -> dict[str, Any]:
    """What an undone translation broke (undo_regressions) stays with a new translation of the same sentence."""
    return {"broke": old["broke"]} if old.get("broke") and old_sha == sha(text) else {}


def broke_lines(entry: dict[str, Any], examples: list[dict[str, Any]]) -> list[str]:
    """The examples of other rules an undone translation of this one broke, each with what that translation did."""
    by_id = {e["id"]: e for e in examples}
    out = []
    for b in entry.get("broke") or []:
        e = by_id.get(b["example"])
        if e is None:  # rewritten since: its rule's new examples are what count now
            continue
        shown = {k: v for k, v in e.items() if k != "sentence_sha256"}
        out.append(f"- {json.dumps(shown, ensure_ascii=False)}\n  With the undone translation: {b['what']}")
    return out


def changed_translations(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """The rules and SQL functions whose translation differs between two compiled artifacts, results aside."""
    def body(e: dict[str, Any]) -> dict[str, Any]:
        return {k: e.get(k) for k in ("read", "write", "trigger", "constraint")}
    out = [rid for rid, e in after["rules"].items() if rid in before["rules"] and body(e) != body(before["rules"][rid])]
    return out + [name for name, text in after.get("functions", {}).items()
                  if name in before.get("functions", {}) and before["functions"][name] != text]


def undo_regressions(schema: S.StateSchema, files: Files, dsn: str, before: dict[str, Any], prev: dict[str, Any],
                     now: dict[str, Any], round_no: int, *, workers: int = 4) -> dict[str, list[str]]:
    """A fix round must not break a rule that passed before it (Firefly III 6.7.9, 2026-11-25: round 2 re-translated
    transaction_journals.T1 and T2, and five rules whose examples add journals failed, so 303 passing became 298).
    For the rules that passed in `prev` and fail in `now`, each of the round's new translations (`before` is the
    compiled artifact before the round) is put back as it was, alone, and the rules are built again to run those rules'
    failing examples; one whose putting back makes any of them pass is undone, and its entry keeps those examples in
    `broke`, which its next review and translation are shown. When no one of them does, all are tried together.
    Returns {undone rule or function: [the rules it broke]}."""
    broken = {r for r, s in now["rules"].items() if prev["rules"].get(r) == "passed" and s != "passed"}
    after = load_compiled(files, schema)
    changed = changed_translations(before, after) if broken else []
    probe = [e for e in load_examples(files) if e["rule"] in broken
             and data_entry(after, e["rule"]).get("examples", {}).get(e["id"], "pass") != "pass"]
    if not changed or not probe:
        return {}
    db = Database(dsn)

    def passing_with(keys: list[str]) -> set[str]:
        trial = json.loads(json.dumps(after))
        for k in keys:
            if k in before["rules"]:
                trial["rules"][k] = before["rules"][k]
            else:
                trial["functions"][k] = before["functions"][k]
        prepared = buildable(schema, trial)
        if prepared is None:
            return set()
        built, unfit = prepared
        failed, outcomes, _ = outcomes_standing_in(db, schema, files, built,
                                                   [e for e in probe if e["rule"] not in unfit], workers=workers,
                                                   tag=f"u{uuid.uuid4().hex[:6]}")
        return set() if failed is not None else {
            e["id"] for e in probe if e["id"] in outcomes and (judge(schema, e, outcomes[e["id"]]) or "pass") == "pass"}

    culprits = {k: got for k in changed if (got := passing_with([k]))}
    if not culprits and len(changed) > 1 and (got := passing_with(changed)):
        culprits = {k: got for k in changed}
    if not culprits:
        return {}
    data = load_compiled(files, schema)
    for k, ids in culprits.items():
        if k in before["rules"]:
            data["rules"][k] = holder = dict(before["rules"][k])
        else:
            data["functions"][k] = before["functions"][k]
            data["function_notes"][k] = holder = dict(before.get("function_notes", {}).get(k) or {})
        seen = {b["example"]: b for b in [*(holder.get("broke") or []), *(data_entry(after, k).get("broke") or [])]}
        for e in probe:
            if e["id"] in ids:
                verdict = data_entry(after, e["rule"])["examples"][e["id"]]
                seen[e["id"]] = {"example": e["id"], "rule": e["rule"],
                                 "what": outcome_text(e, now["examples"].get(e["id"], {}), verdict)}
        holder["broke"] = list(seen.values())
    save_compiled(files, data)
    with files.path(".fixes.jsonl").open("a", encoding="utf-8") as f:
        for k, ids in culprits.items():
            f.write(json.dumps({"round": round_no, "undone": k, "broke": sorted(ids)}, ensure_ascii=False) + "\n")
    return {k: sorted({e["rule"] for e in probe if e["id"] in ids}) for k, ids in culprits.items()}


def fix_loop(schema: S.StateSchema, files: Files, dsn: str, *, rounds: int = 2, call: llmcalls.Call = llmcalls.claude,
             only: set[str] | None = None, workers: int = 6, db_workers: int = 4,
             run_only: set[str] | None = None) -> dict[str, Any]:
    """2c then 2d, up to `rounds` times: run, find where each failure lies, fix it, and run again. A rule with no
    usable translation or no examples of its current sentence gets them first (2a, 2b), without a review. `only`,
    when given, limits the filling and the reviews to those rules and functions; every run still runs every example.
    A rule that still fails is reviewed again in the next round, and one still failing after the last round stays
    failed for the developer's review: nothing goes back to step 1 (README.md §단계 2). A round's new translation that
    makes a rule that passed before the round fail is undone (undo_regressions), and the examples run again.
    `run_only`, when given, makes every run run only the examples of those rules (and of `only`'s); the others keep
    their earlier results (run_examples' `among`). Without it, every run runs every example."""
    history = []
    among = None if run_only is None else set(run_only) | set(only or ())
    filled = {"translate": translate(schema, files, call=call, among=only, workers=workers),
              "examples": write_examples(schema, files, call=call, among=only, workers=workers)}
    confirmed = filled["examples"].get("confirm", {}).get("calls", 0)
    if filled["translate"]["calls"] or filled["examples"]["calls"] or confirmed:
        history.append({"filled": {**{k: v["calls"] for k, v in filled.items()}, "confirm": confirmed}})
    result = run_examples(schema, files, dsn, workers=db_workers, among=among)
    history.append({"run": result["summary"]})
    for n in range(1, rounds + 1):
        todo = {r for r, s in result["rules"].items() if s in ("failed", "not run") and (only is None or r in only)}
        if not todo:
            break
        failed_reviews: dict[str, str] = {}
        verdicts = find_fixes(schema, files, result, call=call, only=todo, workers=workers, failed=failed_reviews)
        if failed_reviews:
            history.append({"round": n, "failed_calls": failed_reviews})
        if not verdicts:
            break
        before = load_compiled(files, schema)
        done = apply_fixes(schema, files, verdicts, result, n, call=call, workers=workers)
        history.append({"round": n, "verdicts": {r: v.get("fix") for r, v in verdicts.items()},
                        "done": {k: v for k, v in done.items() if k in ("sql", "example")}})
        now = run_examples(schema, files, dsn, workers=db_workers, among=among)
        history.append({"run": now["summary"]})
        undone = undo_regressions(schema, files, dsn, before, result, now, n, workers=db_workers)
        if undone:
            history.append({"round": n, "undone": undone})
            now = run_examples(schema, files, dsn, workers=db_workers, among=among)
            history.append({"run": now["summary"]})
        result = now
    explained = explain_failures(schema, files, result, call=call, only=only, workers=workers)
    if explained["calls"]:
        history.append({"explained": explained})
    return {"history": history, "final": result["summary"], "rules": result["rules"]}


# ── 2e: the failures in words, for the developer ─────────────────────────────────────────────────────────────────
def explain_system(schema: S.StateSchema, files: Files | None) -> str:
    korean = files is not None and files.language == "ko"
    return f"""An app's developer wrote the state rules below in plain sentences. A checker turned each rule into code \
and tested it on example writes, and some rules still fail after the checker's own fixes. The developer reads no code \
and no SQL: tell the developer, for each failed example of a rule, which example it was, which rule made it fail, \
and how, so that the developer can judge whether the example expects what the developer meant.
Each request gives one rule: its sentence, its failed examples as the checker wrote and ran them, and what happened.
For each failed example write four short parts:
- "situation": the rows that were there before, as facts about the app's users and their things ("u1 has a family \
food Apple puree; u2 has one too").
- "write": what the user tried, as the user's action ("u1 adds the ingredient apple to Apple puree").
- "expected": what the rule's sentence says should happen, and why ("the write should go through: the user adds \
ingredients to their own foods").
- "actual": what happened instead, naming the rule that refused it by its id and saying in words what that rule \
says, or saying that nothing refused it, or that the write ended in an error that no rule explains (say what the \
error means for the user, such as a value nobody filled).
Use the words the state spec uses for its tables and columns and the users' ids; write no SQL, no SQL keyword, no \
error code and no table or column identifier. Do not guess why the code does this, and do not say how to fix it.
Also write "summary": one or two sentences on what fails for this rule, in the same words. A rule whose code could \
not be built or whose examples are missing gets only the summary, saying so in words.
Answer one JSON object and nothing else: {{"summary": "…", "examples": [{{"id": "<the example's id>", "situation": \
"…", "write": "…", "expected": "…", "actual": "…"}}, …]}}.{" Write every part in natural Korean: the developer reads Korean. Keep the users' ids, the rule ids, values and the JSON keys as they are." if korean else ""}

How an example runs: it starts from its given rows only, every rule is on, and the user's writes run in one \
transaction that then commits; {CLOCK_SENTENCE}

<state spec>
{schema_text(schema)}
</state spec>"""


def explain_requests(schema: S.StateSchema, data: dict[str, Any], examples: list[dict[str, Any]],
                     result: dict[str, Any], only: set[str] | None = None) -> list[tuple[str, str]]:
    """(rule, prompt) for each rule that still fails: its sentence, its failed examples and what happened, and the
    sentences of the rules that refused them. Not its translation nor 2d's verdict: the explanation says what was
    observed, in the sentences' words."""
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for e in examples:
        by_rule.setdefault(e["rule"], []).append(e)
    sentences = {rid: s for rid, _, s in example_targets(schema)}
    kinds = {rid: k for rid, k, _ in example_targets(schema)}
    out = []
    for rid, status in result["rules"].items():
        if status != "failed" or rid not in sentences or (only is not None and rid not in only):
            continue
        entry = data_entry(data, rid)
        lines = [f"Explain rule {rid}: a {KIND_WORDS.get(kinds[rid], kinds[rid])}.", f"Sentence: {sentences[rid]}"]
        if entry.get("problems") or entry.get("build_error"):
            lines.append("Its code could not be built, so its examples did not run.")
        for c in entry.get("coverage") or []:
            lines.append(f"Missing: {c}.")
        claim = claim_of(by_rule.get(rid, []))
        if claim is not None and claim_verdict(kinds[rid], claim) != "pass":
            lines.append(f"Its examples claimed that no write can break it, and a second reader did not agree: "
                         f"{(claim.get('confirmed') or {}).get('why') or 'no reason given'}")
        named: set[str] = set()
        failed = []
        for e in by_rule.get(rid, []):
            v = entry.get("examples", {}).get(e["id"])
            if v and v != "pass" and e.get("kind") != "unviolable":
                o = result["examples"].get(e["id"], {})
                named |= set(o.get("refused_by") or []) - {rid}
                shown = {k: x for k, x in e.items() if k not in ("sentence_sha256", "claim_refusals")}
                failed.append(f"- {json.dumps(shown, ensure_ascii=False, default=str)}\n"
                              f"  What happened: {outcome_text(e, o, v)}")
        if failed:
            lines += ["Failed examples:"] + failed
        for other in sorted(named):
            if other in sentences:
                lines.append(f"Rule {other}, which refused one of them, says: {sentences[other]}")
        lines += ["", "Answer with one JSON object."]
        out.append((rid, "\n".join(lines)))
    return out


def explain_failures(schema: S.StateSchema, files: Files, result: dict[str, Any], *,
                     call: llmcalls.Call = llmcalls.claude, only: set[str] | None = None, workers: int = 6,
                     effort: str | None = None) -> dict[str, Any]:
    """2e. One call per rule that still fails, by a caller that sees neither its translation nor 2d's verdicts: each
    failed example in words (situation, write, expected, actual), for the developer's review (README.md §단계 2,
    part 4). Kept in <version>.failures.json by rule; a rule whose call failed keeps its error instead."""
    effort = effort or llmcalls.EFFORT["explain_failure"]
    data = load_compiled(files, schema)
    system = explain_system(schema, files)
    log = llmcalls.PromptLog(files.path(".prompts.jsonl"))
    log.add(system)
    jobs = []
    for rid, p in explain_requests(schema, data, load_examples(files), result, only):
        log.add(p)
        jobs.append(llmcalls.Job(rid, p, system, effort))
    answers = run_warm(jobs, call, workers, default_uncached(call))
    out: dict[str, Any] = {}
    for rid, a in answers.items():
        log_call(files, "2e explain_failure", rid, a)
        try:
            v = llmcalls.parse_json(a.text or "") if not a.error else None
        except ValueError:
            v = None
        if isinstance(v, dict) and isinstance(v.get("examples", []), list):
            out[rid] = {"summary": str(v.get("summary") or ""), "examples": [x for x in v.get("examples") or []
                                                                             if isinstance(x, dict)]}
        else:
            out[rid] = {"error": (a.error or a.text or "")[:500]}
    files.path(".failures.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {"calls": len(jobs), "explained": sorted(r for r, v in out.items() if "error" not in v),
            "errors": sorted(r for r, v in out.items() if "error" in v)}


# ── a throwaway PostgreSQL 16 in docker ───────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def docker_pg(host: str = runs.HOST) -> Iterator[str]:
    """A postgres:16 container on HOST (runs.py), removed on the way out. A run on HOST reaches it directly; a run
    elsewhere reaches it through an ssh tunnel, closed on the way out too. Its port is drawn
    at random among those other users of the machine rarely take, and drawn again when docker finds it taken."""
    name = f"exoapp-rc-{uuid.uuid4().hex[:8]}"
    here = runs.ON_HOST
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]

    def on_host(command: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        args = ["bash", "-c", command] if here else [*ssh, host, command]
        return subprocess.run(args, check=check, capture_output=True, text=True)

    sock = Path(tempfile.gettempdir()) / f"exoapp-rc-{uuid.uuid4().hex[:8]}.sock"
    started = False
    try:
        for attempt in range(3):
            remote = random.randint(42000, 48999)
            # prepared transactions on, as deploy.py's servers have them: a COMMIT that changes a runtime table
            # waits for the device with PREPARE TRANSACTION (../exoapp/agent_interface.py), so step 4 needs them
            done = on_host(f"docker run -d --rm --name {name} -e POSTGRES_HOST_AUTH_METHOD=trust "
                           f"-p 127.0.0.1:{remote}:5432 postgres:16 -c max_prepared_transactions=50", check=False)
            if done.returncode == 0:
                break
            on_host(f"docker rm -f {name}", check=False)
            taken = "address already in use" in done.stderr or "already allocated" in done.stderr
            if not taken or attempt == 2:
                raise subprocess.CalledProcessError(done.returncode, done.args, done.stdout, done.stderr)
        started = True
        on_host(f"timeout 120 bash -c 'until docker exec {name} pg_isready -q -h 127.0.0.1 -U postgres; "
                f"do sleep 0.5; done'")
        if here:
            yield f"postgresql://postgres@127.0.0.1:{remote}/postgres"
            return
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            local = s.getsockname()[1]
        subprocess.run([*ssh, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN",
                        "-L", f"{local}:127.0.0.1:{remote}", host], check=True, capture_output=True, text=True)
        yield f"postgresql://postgres@127.0.0.1:{local}/postgres"
    finally:
        if not here:
            subprocess.run([*ssh, "-S", str(sock), "-O", "exit", host], capture_output=True, text=True, check=False)
            sock.unlink(missing_ok=True)
        if started:
            on_host(f"docker stop {name}", check=False)


# ── the command ──────────────────────────────────────────────────────────────────────────────────────────────────
def files_for(target: str, args: argparse.Namespace) -> Files:
    given = {"base": args.base, "setup_sql": Path(args.setup) if args.setup else None, "me_type": args.me_type,
             "tables_sql": Path(args.tables) if args.tables else None}
    p = Path(target)
    if p.suffix == ".md":
        return Files.beside(p, Path(args.out) if args.out else None,
                            **{k: v for k, v in given.items() if v is not None})
    return Files.from_app(p, args.command, given)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rule_checker", description=__doc__.split("\n\n")[0])
    ap.add_argument("target", help="an app's app.json, or a state spec (.md)")
    ap.add_argument("command", choices=["translate", "examples", "twin-examples", "story-examples", "run", "fix",
                                        "all"])
    ap.add_argument("--triage", help="twin-examples: step 4's triage.json; story-examples: step 4's "
                                     "<version>.story_triage.jsonl (default: step 4's latest run's)")
    ap.add_argument("--only", help="comma-separated rule ids or SQL function names")
    ap.add_argument("--run-only", help="run and fix: run only these rules' (and --only's) examples, comma-separated; "
                                       "the others keep their earlier results (default: every example)")
    ap.add_argument("--force", action="store_true", help="call again for rules that already have an answer")
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--workers", type=int, default=6, help="model calls at once")
    ap.add_argument("--db-workers", type=int, default=4, help="examples at once")
    ap.add_argument("--dsn", help="a throwaway PostgreSQL 16 superuser connection")
    ap.add_argument("--docker", action="store_true", help="start a throwaway postgres:16 container for the run")
    ap.add_argument("--out", help="with a .md target: where the outputs go (default: beside it)")
    ap.add_argument("--base", help="a port: the PostgreSQL schema holding the app's own tables")
    ap.add_argument("--setup", help="a port: SQL that makes the app's own tables before pg.emit")
    ap.add_argument("--tables", help="a port: the app's CREATE TABLE text, shown to the translation")
    ap.add_argument("--me-type", choices=pg.ME_TYPES, help="the type of a user id (default text)")
    args = ap.parse_args(argv)
    if args.command in ("run", "fix", "all") and not args.dsn and not args.docker:
        raise SystemExit("run, fix and all need --dsn or --docker")
    files = files_for(args.target, args)
    with files.run if files.run is not None else contextlib.nullcontext():
        schema = S.load(files.schema)
        only = set(args.only.split(",")) if args.only else None
        run_only = set(args.run_only.split(",")) if args.run_only else None
        if args.command in ("translate", "all"):
            print(json.dumps({"translate": translate(schema, files, only=only, force=args.force,
                                                     workers=args.workers)}, ensure_ascii=False, indent=1))
        if args.command in ("examples", "all"):
            print(json.dumps({"examples": write_examples(schema, files, only=only, force=args.force,
                                                         workers=args.workers)}, ensure_ascii=False, indent=1))
        if args.command == "twin-examples":
            if args.triage:
                path = Path(args.triage)
            elif files.run is not None and (four := runs.latest(files.run.app, files.run.version, "step4")):
                path = four / "triage.json"
            else:
                raise SystemExit("twin-examples needs --triage, or an app whose step 4 has a run with triage.json")
            items = json.loads(path.read_text(encoding="utf-8"))
            items = list(items.values()) if isinstance(items, dict) else items
            print(json.dumps({"twin-examples": twin_examples(schema, files, items), "from": str(path)},
                             ensure_ascii=False, indent=1))
        if args.command == "story-examples":
            if args.triage:
                path = Path(args.triage)
            elif files.run is not None and (four := runs.latest(files.run.app, files.run.version, "step4")):
                path = four / f"{files.run.version}.story_triage.jsonl"
            else:
                raise SystemExit("story-examples needs --triage, or an app whose step 4 has a run")
            if not path.exists():
                raise SystemExit(f"story-examples: no {path}")
            items = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
            print(json.dumps({"story-examples": story_examples(schema, files, items, workers=args.workers),
                              "from": str(path)}, ensure_ascii=False, indent=1, default=str))
        if args.command in ("run", "fix", "all"):
            with (contextlib.nullcontext(args.dsn) if args.dsn else docker_pg()) as dsn:
                if args.command == "run":
                    out = run_examples(schema, files, dsn, workers=args.db_workers,
                                       among=None if run_only is None else run_only | (only or set()))
                    print(json.dumps({"run": out["summary"], "rules": out["rules"]}, ensure_ascii=False, indent=1))
                else:
                    print(json.dumps(fix_loop(schema, files, dsn, rounds=args.rounds, only=only,
                                              workers=args.workers, db_workers=args.db_workers, run_only=run_only),
                                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
