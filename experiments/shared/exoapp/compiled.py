"""The compiled artifact: the SQL written from a state schema's sentences, one entry per item, which the layer
builder reads (layer.py). The LLM step writes it (each rule and change three times, tried on the checked example
writes, then frozen); this module says what an entry must hold, checks an artifact against its schema, and turns
it into what the builder needs per table. The format is in README.md, section "compiled artifact".

One JSON file per app version, next to the schema (`<version>.compiled.json`):

    {"format": "exoapp-compiled/1", "app": <schema name>, "version": <the title's version>,
     "schema_sha256": <the schema file's sha256, when the entries were written>,
     "entries": [{"kind", "id", "table", "column" | "key", "source", "source_sha256", "required",
                  "sql": {...} | null, "tries": [...], "frozen": bool}, ...]}

Items (items()), and the shape of each entry's "sql":

    check   a rule <table>.R<n>      {"checks": [{"ops": [...], "phase": "before" | "after",
                                                   "refuse_when": <SQL>, "message": <text, optional>}],
                                      "invariant": <SELECT rowid FROM <table> WHERE <a row breaks the rule>>}
                                      (the invariant is for testing.py; the layer does not use it)
    effect  a change <table>.C<n>    {"takes": {"INSERT": true | false | [<user columns>], "UPDATE": ...,
                                                "DELETE": true | false},
                                      "not_taken": {<op>: <why>},
                                      "effects": [{"op", "phase": "before" | "instead" | "after",
                                                   "do": [<statements>], "values": {<column>: <SQL>},
                                                   "skip_when": <SQL>, "report": <SQL>}],
                                      "checks": [...as a rule's...]}           (any of the four)
    fill    a column <table>.<col>   {"insert": <SQL> | null, "update": {"set": <SQL>, "when": <SQL> | null} | null,
                                      "store": <SQL> | null}   (store: a user's column, the value stored for the
                                      value a write gives it, when the column's text says the app rewrites it)
    access   <table>.access            {"read": <SQL> | null, "write": <SQL> | null, "hidden": [<columns>]}
    key     <table>.key.<key>        {"refuse_when": <SQL over NEW.value> | null}

The SQL is in the app's stored form and names the app's tables plainly, as the app's storage does (`tasks`, read
as every stored row); NEW and OLD are the written row in the stored form, every column of it (those the access line hides
too), and which row NEW is depends on where the SQL sits (prompts.CONVENTIONS, layer._stored_bodies): the write as
given in a fill, a value, a skip_when and a key check, and in an UPDATE's or a DELETE's phase before or instead;
the row to be stored (the fills, values and the storage's defaults applied, a key the storage numbers still NULL)
in an INSERT's phase before or instead; the row as stored (its key known, the fills on a change applied) in phase
after. {row} is the stored row being written (its rowid, in an UPDATE or DELETE and after an INSERT);
exoapp_now('<stored form>') is the clock, never SQL's 'now'; app code functions are called by the names its App
code section gives. Writes go to the app's tables only. The builder runs a table's checks and effects in the order
of their ids (C2 before C10; a change's checks before the rules'), each change's effects in the order it lists them.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import sqltext
from .schema import StateSchema, Table
from .timeforms import FORMS
from .timeforms import FUNCTIONS as LAYER_FUNCTIONS

FORMAT = "exoapp-compiled/1"
OPS = ("INSERT", "UPDATE", "DELETE")
KINDS = ("check", "effect", "fill", "access", "key")
ROW = "{row}"
_PHASES = {"check": ("before", "after"), "effect": ("before", "instead", "after")}


@dataclass(frozen=True)
class Item:
    """One thing of a state schema that compiled SQL is written for."""
    kind: str
    id: str
    table: str
    source: str  # the text the SQL is written from
    required: bool
    column: str | None = None
    key: str | None = None

    @property
    def source_sha256(self) -> str:
        return hashlib.sha256(self.source.encode()).hexdigest()


def items(schema: StateSchema) -> list[Item]:
    """Every item, in the schema's order: a fill for each column (required for a column the app sets, optional
    for a user's, whose default it gives), an effect for each change, a check for each rule, the table's access line,
    and a key check for each key."""
    out = []
    for t in schema.tables:
        for c in t.columns:
            out.append(Item("fill", f"{t.name}.{c.name}", t.name, f"{c.type_text} | {', '.join(c.set_by)} | "
                                                                  f"{c.holds.clean}", c.by_app, column=c.name))
        out += [Item("effect", s.id, t.name, s.text.clean, True) for s in t.changes]
        out += [Item("check", s.id, t.name, s.text.clean, True) for s in t.rules]
        out.append(Item("access", f"{t.name}.access", t.name, t.access.clean if t.access else "", True))
        out += [Item("key", f"{t.name}.key.{k.ident}", t.name,
                     f"{' or '.join(k.patterns) if k.family else k.key} | {k.value_form.clean} | {k.default} | "
                     f"{k.does.clean}", True, key=k.key)
                for k in t.keys]
    return out


def skeleton(schema: StateSchema) -> dict[str, Any]:
    """An artifact with an empty entry for every item, for the LLM step to fill."""
    entries = []
    for it in items(schema):
        entry: dict[str, Any] = {"kind": it.kind, "id": it.id, "table": it.table}
        if it.column:
            entry["column"] = it.column
        if it.key:
            entry["key"] = it.key
        entry.update({"source": it.source, "source_sha256": it.source_sha256, "required": it.required, "sql": None,
                      "tries": [], "frozen": False})
        entries.append(entry)
    return {"format": FORMAT, "app": schema.name, "version": schema.version, "schema_sha256": schema.sha256,
            "entries": entries}


PLACEHOLDER = {"fill": {"insert": None, "update": None}, "access": {"read": None, "write": None, "hidden": []},
               "key": {"refuse_when": None}, "check": {"checks": [{"ops": ["INSERT"], "refuse_when": "0"}]},
               "effect": {"takes": {"INSERT": True, "UPDATE": True, "DELETE": True}}}


def placeholder(schema: StateSchema) -> dict[str, Any]:
    """An artifact whose SQL does nothing of the app's: no fill, no check, no effect, every row seen, every write a
    table's changes could take taken. It tries a schema's build (its time columns, app code, tables, the port's
    database) before its SQL is written (cli.py smoke). It is never frozen, so only a draft build takes it."""
    art = skeleton(schema)
    for e in art["entries"]:
        e["sql"], e["placeholder"] = json.loads(json.dumps(PLACEHOLDER[e["kind"]])), True
    return art


def with_sql(art: dict[str, Any], sql: dict[str, Any], *, frozen: bool = False) -> dict[str, Any]:
    """`art` with each entry's sql taken from `sql`, keyed '<kind> <id>' (e.g. 'check sets.R1'): SQL written by
    hand rather than by the LLM step. Raises ValueError for a key that names no entry."""
    by_key = {f"{e['kind']} {e['id']}": e for e in art["entries"]}
    unknown = sorted(set(sql) - set(by_key))
    if unknown:
        raise ValueError(f"no entry for {unknown}")
    for key, value in sql.items():
        by_key[key]["sql"] = value
        by_key[key]["frozen"] = frozen
    return art


def load(path: Path | str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(art: dict[str, Any], path: Path | str) -> None:
    Path(path).write_text(json.dumps(art, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256(art: dict[str, Any]) -> str:
    """The artifact's content (its entries' SQL, not their try records), for the built layer's record."""
    core = [{k: e.get(k) for k in ("kind", "id", "sql", "frozen")} for e in art.get("entries", [])]
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()


# ── checking ─────────────────────────────────────────────────────────────────────────────────────────────────
def _sql_strings(kind: str, sql: Any) -> list[tuple[str, str, str]]:
    """Every SQL text of an entry, with where it sits and its context: (where, text, context) where context is
    'row' when {row} is meaningful there, 'access' for an access predicate, else ''."""
    out: list[tuple[str, str, str]] = []
    if not isinstance(sql, dict):
        return out

    def checks(prefix: str, xs: Any) -> None:
        for i, c in enumerate(xs if isinstance(xs, list) else []):
            if isinstance(c, dict) and isinstance(c.get("refuse_when"), str):
                ops, phase = c.get("ops") or [], c.get("phase", "before")
                row = "row" if phase == "after" or all(op != "INSERT" for op in ops) else ""
                out.append((f"{prefix}checks[{i}].refuse_when", c["refuse_when"], row))

    if kind == "check":
        checks("", sql.get("checks"))
        if isinstance(sql.get("invariant"), str):
            out.append(("invariant", sql["invariant"], ""))
    elif kind == "effect":
        checks("", sql.get("checks"))
        for i, e in enumerate(sql.get("effects") or [] if isinstance(sql.get("effects"), list) else []):
            if not isinstance(e, dict):
                continue
            row = "row" if e.get("op") != "INSERT" or e.get("phase", "after") == "after" else ""
            for j, s in enumerate(e.get("do") or [] if isinstance(e.get("do"), list) else []):
                if isinstance(s, str):
                    out.append((f"effects[{i}].do[{j}]", s, row))
            for col, v in (e.get("values") or {}).items() if isinstance(e.get("values"), dict) else ():
                if isinstance(v, str):
                    out.append((f"effects[{i}].values.{col}", v, "row" if e.get("op") == "UPDATE" else ""))
            for name in ("skip_when", "report"):
                if isinstance(e.get(name), str):
                    out.append((f"effects[{i}].{name}", e[name], "row" if name == "report" else ""))
    elif kind == "fill":
        for name in ("insert", "store"):
            if isinstance(sql.get(name), str):
                out.append((name, sql[name], ""))
        upd = sql.get("update")
        if isinstance(upd, dict):
            for name in ("set", "when"):
                if isinstance(upd.get(name), str):
                    out.append((f"update.{name}", upd[name], ""))
    elif kind == "access":
        for name in ("read", "write"):
            if isinstance(sql.get(name), str):
                out.append((name, sql[name], "access"))
    elif kind == "key" and isinstance(sql.get("refuse_when"), str):
        out.append(("refuse_when", sql["refuse_when"], ""))
    return out


def lint(schema: StateSchema, kind: str, where: str, text: str, context: str, app_functions: set[str],
         tables: set[str]) -> list[str]:
    """What is wrong with one SQL text of an entry, before SQLite reads it."""
    out = []
    if not text.strip():
        out.append(f"{where} is empty")
        return out
    for use in sqltext.clock_uses(text):
        out.append(f"{where} reads SQL's own clock ({use}): read the time with exoapp_now('<stored form>')")
    if sqltext.has_word(text, ROW) and context != "row":
        out.append(f"{where} uses {ROW}, which names the row being written only in an UPDATE or DELETE, and after "
                   "an INSERT")
    toks = sqltext.tokens(text)
    sig = [t for t in toks if t.kind not in ("ws", "comment")]
    for k, t in enumerate(sig[:-1]):
        if t.kind in ("word", "ident") and t.name.lower() == schema.name.lower() and sig[k + 1].text == ".":
            out.append(f"{where} names a table with the app's schema ({t.name}.): write the table's name alone")
            break
    first = sig[0].text.lower() if sig else ""
    if first in ("create", "drop", "alter", "attach", "detach", "pragma", "vacuum", "begin", "commit", "rollback",
                 "savepoint", "release", "reindex", "analyze"):
        out.append(f"{where} is a {first.upper()} statement; compiled SQL reads and writes rows")
    sig_index = [i for i, t in enumerate(toks) if t.kind not in ("ws", "comment")]
    before = {idx: toks[sig_index[k - 1]].text.lower() for k, idx in enumerate(sig_index) if k > 0}
    before2 = {idx: toks[sig_index[k - 2]].text.lower() for k, idx in enumerate(sig_index) if k > 1}
    for idx, name, _ in sqltext.table_references(text):
        low = name.lower()
        writes = (before.get(idx) in ("into", "update")
                  or (before.get(idx) == "from" and before2.get(idx) == "delete")
                  or (before2.get(idx) == "or" and before.get(idx) in _CONFLICT_WORDS))
        if writes and low not in tables and not low.startswith("_base_"):
            out.append(f"{where} writes {name}, which is not one of the app's tables: changes go to the app's "
                       "tables, never to a view")
        if context == "access" and (low.startswith("_exoapp_") or (low not in tables and not low.startswith("_base_"))):
            out.append(f"{where} reads {name}: an access predicate reads the app's tables")
    for args in sqltext.call_arguments(text, "exoapp_now"):  # SQLite takes any text here; only these run
        if len(args) != 1 or args[0] is None or args[0].kind != "string" or args[0].name[1:-1] not in FORMS:
            out.append(f"{where} calls exoapp_now with {'a form it does not take' if len(args) == 1 else 'no form'}: "
                       f"its one argument is a stored form, one of {', '.join(repr(f) for f in FORMS)}")
    for args in sqltext.call_arguments(text, "exoapp_day"):
        form_ok = len(args) == 3 and args[0] is not None and args[0].kind == "string" and args[0].name[1:-1] in FORMS
        at_ok = len(args) == 3 and (args[1] is None or (args[1].kind == "word" and args[1].text.upper() == "NULL")
                                    or (args[1].kind == "string"
                                        and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", args[1].name[1:-1])))
        if not (form_ok and at_ok):
            out.append(f"{where} calls exoapp_day otherwise than exoapp_day('<stored form>', '<HH:MM>' or NULL, "
                       f"<days from today>), the form one of {', '.join(repr(f) for f in FORMS)}")
    for args in sqltext.call_arguments(text, "exoapp_uuid"):
        if len(args) != 1 or args[0] is None or args[0].kind != "string" or args[0].name[1:-1] not in ("v4", "v7"):
            out.append(f"{where} calls exoapp_uuid with something but 'v4' or 'v7'")
    calls = sqltext.function_calls(text)
    if context == "access":
        custom = sorted(calls & (set(LAYER_FUNCTIONS) | app_functions))
        if custom:
            out.append(f"{where} calls {', '.join(custom)}: an access predicate is read by plain SQLite connections (the "
                       "grader's), so it uses SQLite's own functions only")
        if any(t.kind == "word" and t.text.upper() in ("NEW", "OLD") for t in sig):
            out.append(f"{where} reads NEW or OLD: an access predicate is a condition on the stored row's own columns")
    return out


_CONFLICT_WORDS = {"rollback", "abort", "replace", "fail", "ignore"}


def _shape(kind: str, sql: Any, table: Table) -> list[str]:
    """What is wrong with the shape of an entry's sql, for its kind."""
    out: list[str] = []
    if not isinstance(sql, dict):
        return ["sql is an object"]
    allowed = {"check": {"checks", "invariant"}, "effect": {"takes", "not_taken", "effects", "checks"},
               "fill": {"insert", "update", "store"}, "access": {"read", "write", "hidden"}, "key": {"refuse_when"}}[kind]
    extra = set(sql) - allowed
    if extra:
        out.append(f"sql has {sorted(extra)}; a {kind} has {sorted(allowed)}")
    columns = {c.name: c for c in table.columns}

    def checks(xs: Any, required: bool) -> None:
        if xs is None and not required:
            return
        if not isinstance(xs, list) or (required and not xs):
            out.append("checks is a list of at least one check")
            return
        for i, c in enumerate(xs):
            if not isinstance(c, dict):
                out.append(f"checks[{i}] is an object")
                continue
            bad = set(c) - {"ops", "phase", "refuse_when", "message"}
            if bad:
                out.append(f"checks[{i}] has {sorted(bad)}")
            ops = c.get("ops")
            if not isinstance(ops, list) or not ops or any(op not in OPS for op in ops):
                out.append(f"checks[{i}].ops is a list of {', '.join(OPS)}")
            if c.get("phase", "before") not in _PHASES["check"]:
                out.append(f"checks[{i}].phase is before or after")
            if not isinstance(c.get("refuse_when"), str):
                out.append(f"checks[{i}].refuse_when is SQL: when the write breaks the rule")
            if c.get("message") is not None and not isinstance(c["message"], str):
                out.append(f"checks[{i}].message is text")

    if kind == "check":
        checks(sql.get("checks"), True)
        inv = sql.get("invariant")
        if inv is not None and (not isinstance(inv, str) or not inv.strip().upper().startswith(("SELECT", "WITH"))):
            out.append("invariant is a SELECT of the rowids of the rule's table that break the rule")
    elif kind == "effect":
        if not any(sql.get(k) for k in ("takes", "not_taken", "effects", "checks")):
            out.append("an effect has takes, not_taken, effects or checks")
        takes = sql.get("takes") or {}
        if not isinstance(takes, dict) or set(takes) - set(OPS):
            out.append(f"takes maps {', '.join(OPS)} to what it takes")
        else:
            for op, v in takes.items():
                if op == "DELETE":
                    if not isinstance(v, bool):
                        out.append("takes.DELETE is true or false")
                elif isinstance(v, list):
                    for col in v:
                        c = columns.get(col)
                        if c is None or not c.by_user:
                            out.append(f"takes.{op} lists {col!r}, which is not a column the user sets")
                elif not isinstance(v, bool):
                    out.append(f"takes.{op} is true, false or a list of the columns the user may write")
        nt = sql.get("not_taken") or {}
        if not isinstance(nt, dict) or set(nt) - set(OPS) or any(not isinstance(v, str) or not v.strip()
                                                                    for v in nt.values()):
            out.append(f"not_taken maps {', '.join(OPS)} to why the app does not take it")
        elif isinstance(takes, dict):
            for op in nt:
                if takes.get(op):
                    out.append(f"{op} is both taken and not taken")
        effects = sql.get("effects")
        if effects is not None and not isinstance(effects, list):
            out.append("effects is a list")
        for i, e in enumerate(effects or [] if isinstance(effects, list) else []):
            if not isinstance(e, dict):
                out.append(f"effects[{i}] is an object")
                continue
            bad = set(e) - {"op", "phase", "do", "values", "skip_when", "report"}
            if bad:
                out.append(f"effects[{i}] has {sorted(bad)}")
            op, phase = e.get("op"), e.get("phase", "after")
            if op not in OPS:
                out.append(f"effects[{i}].op is one of {', '.join(OPS)}")
            if phase not in _PHASES["effect"]:
                out.append(f"effects[{i}].phase is before, instead or after")
            do = e.get("do")
            if do is not None and (not isinstance(do, list) or any(not isinstance(s, str) for s in do)):
                out.append(f"effects[{i}].do is a list of SQL statements")
            values = e.get("values")
            if values is not None:
                if not isinstance(values, dict) or any(not isinstance(v, str) for v in values.values()):
                    out.append(f"effects[{i}].values maps columns to SQL")
                else:
                    if op == "DELETE":
                        out.append(f"effects[{i}].values: a delete writes no values")
                    if phase == "instead":
                        out.append(f"effects[{i}].values: an effect instead of the write writes its own rows")
                    for col in values:
                        if col not in columns:
                            out.append(f"effects[{i}].values names {col!r}, not a column of {table.qualified}")
            for name in ("skip_when", "report"):
                if e.get(name) is not None and not isinstance(e[name], str):
                    out.append(f"effects[{i}].{name} is SQL")
            if e.get("report") is not None and phase != "instead":
                out.append(f"effects[{i}].report is for an effect instead of the write")
            if not (do or values or e.get("skip_when")):
                out.append(f"effects[{i}] has do, values or skip_when")
        checks(sql.get("checks"), False)
    elif kind == "fill":
        for name in ("insert", "store"):
            if sql.get(name) is not None and not isinstance(sql[name], str):
                out.append(f"{name} is SQL or null")
        upd = sql.get("update")
        if upd is not None:
            if not isinstance(upd, dict) or set(upd) - {"set", "when"} or not isinstance(upd.get("set"), str) \
                    or (upd.get("when") is not None and not isinstance(upd["when"], str)):
                out.append("update is {\"set\": <SQL>, \"when\": <SQL> | null}, or null")
    elif kind == "access":
        for name in ("read", "write"):
            if sql.get(name) is not None and not isinstance(sql[name], str):
                out.append(f"{name} is SQL or null")
        hidden = sql.get("hidden") or []
        if not isinstance(hidden, list) or any(h not in columns for h in hidden):
            out.append(f"hidden lists columns of {table.qualified}")
    elif kind == "key":
        if sql.get("refuse_when") is not None and not isinstance(sql["refuse_when"], str):
            out.append("refuse_when is SQL over NEW.value, or null")
    return out


def problems(schema: StateSchema, art: dict[str, Any], *, require_frozen: bool = True,
             app_functions: set[str] | None = None, tables: set[str] | None = None) -> list[str]:
    """What keeps `art` from building `schema`: entries missing, unknown, duplicated, written for an earlier text
    (their source_sha256), misshapen, failing the lint, or (with require_frozen) not frozen. `tables` are the
    app's table names compiled SQL may name (the schema's, and in a port the app's other tables)."""
    out: list[str] = []
    if not isinstance(art, dict) or art.get("format") != FORMAT:
        return [f"the compiled artifact's format is {FORMAT!r}"]
    if art.get("app") != schema.name:
        out.append(f"the compiled artifact is for the app {art.get('app')!r}, the schema for {schema.name!r}")
    if schema.version is not None and art.get("version") != schema.version:
        out.append(f"the compiled artifact is for version {art.get('version')!r}, the schema is {schema.version!r}")
    want = {(it.kind, it.id): it for it in items(schema)}
    names = {t.name.lower() for t in schema.tables} | {n.lower() for n in (tables or set())}
    funcs = {f.lower() for f in (app_functions or set())}
    seen: set[tuple[str, str]] = set()
    for i, e in enumerate(art.get("entries") or []):
        if not isinstance(e, dict):
            out.append(f"entries[{i}] is an object")
            continue
        key = (e.get("kind"), e.get("id"))
        where = f"{key[0]} {key[1]}"
        if key in seen:
            out.append(f"{where}: the entry comes twice")
            continue
        seen.add(key)
        it = want.get(key)
        if it is None:
            out.append(f"{where}: no such item in the schema (a removed or renamed id?)")
            continue
        if e.get("source_sha256") != it.source_sha256:
            out.append(f"{where}: written for another text of the item; write it again from the current text")
        if e.get("sql") is None:
            if it.required:
                out.append(f"{where}: no SQL yet")
            continue
        table = schema.table(it.table)
        out += [f"{where}: {p}" for p in _shape(it.kind, e["sql"], table)]
        for path, text, context in _sql_strings(it.kind, e["sql"]):
            out += [f"{where}: {p}" for p in lint(schema, it.kind, path, text, context, funcs, names)]
        if require_frozen and not e.get("frozen"):
            out.append(f"{where}: not frozen")
    for key, it in want.items():
        if it.required and key not in seen:
            out.append(f"{it.kind} {it.id}: no entry")
    return out


# ── what the builder reads, per table ───────────────────────────────────────────────────────────────────────
@dataclass
class Check:
    id: str
    ops: tuple[str, ...]
    phase: str
    refuse_when: str
    message: str


@dataclass
class Effect:
    id: str
    op: str
    phase: str
    do: list[str]
    values: dict[str, str]
    skip_when: str | None
    report: str | None


@dataclass
class Fill:
    id: str
    column: str
    insert: str | None
    update_set: str | None
    update_when: str | None
    store: str | None = None  # a user's column: the value stored for the value a write gives it


@dataclass
class TableSQL:
    takes: dict[str, set[str] | bool | None]  # INSERT, UPDATE: the user columns taken (None: not taken); DELETE
    granted_by: dict[str, list[str]] = field(default_factory=dict)
    not_taken: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    effects: list[Effect] = field(default_factory=list)
    fills: dict[str, Fill] = field(default_factory=dict)
    read: str | None = None
    write: str | None = None
    hidden: list[str] = field(default_factory=list)
    key_checks: dict[str, str | None] = field(default_factory=dict)


def tables(schema: StateSchema, art: dict[str, Any]) -> dict[str, TableSQL]:
    """The artifact per table, as the builder reads it (after problems() found none)."""
    by_key = {(e["kind"], e["id"]): e for e in art.get("entries") or []}
    statement_text = {s.id: s.text.clean for s in schema.statements()}
    out: dict[str, TableSQL] = {}
    for t in schema.tables:
        ts = TableSQL(takes={"INSERT": None, "UPDATE": None, "DELETE": False},
                      granted_by={op: [] for op in OPS}, not_taken={op: [] for op in OPS})
        users = {c.name for c in t.columns if c.by_user}
        for s in t.changes:
            sql = by_key[("effect", s.id)]["sql"] or {}
            for op, v in (sql.get("takes") or {}).items():
                if not v:
                    continue
                ts.granted_by[op].append(s.id)
                if op == "DELETE":
                    ts.takes["DELETE"] = True
                else:
                    have = ts.takes[op] or set()
                    ts.takes[op] = have | (users if v is True else set(v))
            for op, why in (sql.get("not_taken") or {}).items():
                ts.not_taken[op].append((s.id, why))
            for e in sql.get("effects") or []:
                ts.effects.append(Effect(id=s.id, op=e["op"], phase=e.get("phase", "after"), do=list(e.get("do") or []),
                                         values=dict(e.get("values") or {}), skip_when=e.get("skip_when"),
                                         report=e.get("report")))
            ts.checks += _checks(s.id, sql.get("checks"), statement_text[s.id])
        for s in t.rules:
            sql = by_key[("check", s.id)]["sql"] or {}
            ts.checks += _checks(s.id, sql.get("checks"), statement_text[s.id])
        for c in t.columns:
            e = by_key.get(("fill", f"{t.name}.{c.name}"))
            sql = (e or {}).get("sql")
            if sql is None:
                continue
            upd = sql.get("update") or {}
            ts.fills[c.name] = Fill(id=f"{t.name}.{c.name}", column=c.name, insert=sql.get("insert"),
                                    update_set=upd.get("set"), update_when=upd.get("when"),
                                    store=sql.get("store") if c.by_user else None)
        access = (by_key.get(("access", f"{t.name}.access")) or {}).get("sql") or {}
        ts.read, ts.write, ts.hidden = access.get("read"), access.get("write"), list(access.get("hidden") or [])
        for k in t.keys:
            sql = (by_key.get(("key", f"{t.name}.key.{k.ident}")) or {}).get("sql") or {}
            ts.key_checks[k.key] = sql.get("refuse_when")
        # what is left after two effects write one column depends on which runs last: by id, not by where a
        # sentence sits in the file (a stable sort keeps each change's own order)
        ts.effects.sort(key=lambda e: id_order(e.id))
        ts.checks.sort(key=lambda c: id_order(c.id))
        out[t.name] = ts
    return out


def id_order(item_id: str) -> tuple[str, str, int, str]:
    """The order of ids: by table, then changes before rules, then by number (tasks.C2 before tasks.C10)."""
    table, _, rest = item_id.rpartition(".")
    m = re.fullmatch(r"([CR])(\d+)", rest)
    return (table, m.group(1), int(m.group(2)), "") if m else (table, "~", 0, rest)


def _checks(sid: str, xs: Any, sentence: str) -> list[Check]:
    return [Check(id=sid, ops=tuple(c["ops"]), phase=c.get("phase", "before"), refuse_when=c["refuse_when"],
                  message=c.get("message") or f"{sid}: {sentence}") for c in xs or []]
