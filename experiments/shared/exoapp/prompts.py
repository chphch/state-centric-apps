"""What each `claude -p` call of the generator sees (llmcalls.py). The texts are the prompts themselves, in English
as the model reads them.

    compile    the state schema in its stored form (types as stored, who sets each column, every sentence and id,
               no basis and no [unverified] marks), the storage's CREATE TABLE statements, the app code functions,
               the SQL conventions (README.md, "SQL 을 쓰는 약속") and the one item to write
    examples   the description the agent reads (describe.py: the agent's local forms, no SQL), the moment the writes
               run at, and the one rule or change

The basis check's prompt is in basis.py (prompt()), laid out for the prompt cache.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from . import describe
from .schema import Column, StateSchema, Table

COMPILE_SYSTEM = (
    "You write SQLite SQL for ExoApp, a layer that turns an app's state schema into tables an agent reads and "
    "writes with SQL. You get the state schema, the storage's tables and one item, and you write the SQL that makes "
    "the stored rows behave as the item says. Answer with one JSON object only, with no prose around it.")

CONVENTIONS = """How the SQL runs:
- It runs inside SQLite triggers on the stored rows, in the stored form: every value as stored (a time as the
  stored form its type gives, e.g. epoch milliseconds). NEW and OLD have every column of the table's storage,
  those the access line hides among them, and stay the same while the write runs: a statement that changes the written
  row is seen by reading the table, not NEW.
- Which row NEW is depends on where the SQL sits:
  - a fill, an effect's "values" or "skip_when", a key's "refuse_when": the write as given. In an INSERT a column
    the write does not give is NULL; in an UPDATE a column it does not set holds its old value.
  - a check or an effect of an UPDATE in phase "before" or "instead": the write as given, as above, before the
    app fills anything on the change.
  - a check or an effect of an INSERT in phase "before" or "instead": the row to be stored, before it is written:
    the values the write gives, with each column's fill, the effects' values and the storage's defaults applied
    (a column the write leaves out holds the value the new row gets, not NULL). Its key is NULL when the storage
    numbers rows (an INTEGER PRIMARY KEY), and the table does not hold the row yet.
  - phase "after": the row as stored, with what the app fills on the change and the key of a new row.
  OLD is the row before the write (in an UPDATE or a DELETE), in every phase.
- A check in phase "before" sees the tables as they were before the write and its effects; in phase "after", as
  the write and every effect left them.
- Name the app's tables plainly, as the CREATE statements below name them (e.g. tasks), never with a schema
  prefix; a name means every stored row of that table.
- {row} is the rowid of the stored row being written: in an UPDATE or a DELETE anywhere, in an INSERT only in
  phase "after" (in an INSERT's phase "before", use NEW).
- The current time is exoapp_now('<form>'), where <form> is the stored form of the value, exactly one of
  'epoch ms', 'epoch s', 'ISO 8601 text in UTC' and 'ISO 8601 text in local time' (the first part of a time type,
  never the whole type: not 'epoch ms; day; day at 12:00').
- A day of the user's own calendar, in their zone, is exoapp_day('<form>', '<HH:MM>', <days from today>): that
  local day at that local time of day, in that form; NULL for the time of day is the day's start. For example
  today at noon is exoapp_day('epoch ms', '12:00', 0), and tomorrow's start exoapp_day('epoch ms', NULL, 1).
{app_dates}- Never use 'now', 'localtime', 'utc', CURRENT_TIMESTAMP, CURRENT_DATE or CURRENT_TIME. A new uuid is
  exoapp_uuid('v4') or exoapp_uuid('v7').
- Statements write the app's tables only. An effect does all that the app does along with the change: the
  effects of one table do not run another table's changes or rules. A foreign key in the CREATE statements (ON
  DELETE CASCADE and the rest) is kept by ExoApp, so do not write what it already does.
- A table's effects run in the order of their changes' ids (C2 before C10), each change's own in the order it
  lists them; when effects of two changes write the same column of the same row, the later one's value is left.
- Plain SQLite: no RETURNING, no CREATE, DROP, ALTER or PRAGMA, one statement per string."""

EXAMPLES_SYSTEM = (
    "You write example writes for one sentence of an app's state schema: SQL writes an agent makes on the app's "
    "tables, each with the state before it and what must happen. You see the tables as the agent sees them and "
    "never how they are implemented. Answer with one JSON object only, with no prose around it.")


def _column_line(c: Column) -> str:
    return f"- `{c.name}` — type: {c.type_text}; set by: {', '.join(c.set_by)}; holds: {c.holds.clean}"


def _table_text(t: Table) -> str:
    lines = [f"## {t.qualified} · {t.state}", t.one_line.clean if t.one_line else "", "Columns:"]
    lines += [_column_line(c) for c in t.columns]
    if t.changes:
        lines.append("Changes:")
        lines += [f"- {s.id} {s.text.clean}" for s in t.changes]
    if t.rules:
        lines.append("Rules:")
        lines += [f"- {s.id} {s.text.clean}" for s in t.rules]
    lines.append(f"Access: {t.access.clean if t.access else ''}")
    if t.keys:
        lines.append("Keys (one row each, in the columns key and value):")
        lines += [f"- `{k.key}` — value form: {k.value_form.clean}; default: "
                  f"{'none' if k.default is None else json.dumps(k.default)}; {k.does.clean}" for k in t.keys
                  if not k.family]
        lines += [f"- `{k.key}` — a family of keys, {' or '.join(k.patterns)}: each <table.column> that column of a "
                  "row of that table, each <one of …> one of its words; a member has no row until a write adds it; "
                  f"value form: {k.value_form.clean}; {k.does.clean}" for k in t.keys if k.family]
    return "\n".join(lines)


def schema_text(schema: StateSchema) -> str:
    """The state schema in its stored form: every table with its sentences and ids, no basis, no marks."""
    parts = [f"# {schema.app or schema.name} state schema — {schema.version or ''}".rstrip(" —")]
    parts += [_table_text(t) for t in schema.tables]
    functions = [(i, i.sql_function) for i in schema.app_code if i.sql_function]
    if functions:
        parts.append("App code functions SQL may call:\n" + "\n".join(
            f"- {name}({'...' if arity < 0 else ', '.join(f'arg{k + 1}' for k in range(arity))}): {item.text.clean}"
            for item, (name, arity) in functions))
    return "\n\n".join(parts)


def storage_ddl(schema: StateSchema, source_db: Path | None) -> str:
    """The storage's CREATE TABLE statements: the app's own (a port), with those the builder adds for the tables the
    app's database lacks, or those the builder makes (a new app)."""
    if source_db is None:
        return "\n".join(_create(t) for t in schema.tables)
    con = sqlite3.connect(f"{Path(source_db).resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                           "ORDER BY name").fetchall()
    finally:
        con.close()
    have = {name for name, _ in rows}
    return "\n".join([f"{sql};" for _, sql in rows if sql] + [_create(t) for t in schema.tables if t.name not in have])


def _create(t: Table) -> str:
    from .layer import _sql_type  # the builder's own types
    columns = [f'"{c.name}" {_sql_type(c)}' for c in t.columns]
    if t.key_columns:
        columns.append(f"PRIMARY KEY ({', '.join(chr(34) + k + chr(34) for k in t.key_columns)})")
    return f'CREATE TABLE "{t.name}" ({", ".join(columns)});'


_SHAPES = {
    "check": """Write the checks that refuse a write that breaks the rule, and a query that finds stored rows that break it:
{"checks": [{"ops": [the writes that can break the rule, of "INSERT", "UPDATE", "DELETE"],
             "phase": "before" (judged before the write is stored) or "after" (judged once the write and its effects are
             stored),
             "refuse_when": "<SQL condition, true when the write breaks the rule>"}],
 "invariant": "SELECT rowid FROM <the rule's table> WHERE <the row breaks the rule>"}
Refuse only a write that breaks this rule: the app takes every other write.""",
    "effect": """Write what the table takes and what the app does along with it, as the sentence says:
{"takes": {"INSERT": true, or the user columns a new row may be given; "UPDATE": true, or the user columns a change
           may set; "DELETE": true} (only the writes this sentence says the table takes),
 "not_taken": {"<INSERT, UPDATE or DELETE>": "<why the app does not take it>"} (a write the sentence says it does not take),
 "effects": [{"op": "INSERT" | "UPDATE" | "DELETE", "phase": "before" | "after" | "instead" (instead of the write itself),
              "do": ["<SQL statement>", ...], "values": {"<column>": "<SQL expression: the value the write stores>"},
              "skip_when": "<SQL condition under which the whole write is dropped: nothing of it is stored and
              nothing is said; only for a write the app ignores, such as adding a tag a task already has, never to
              leave out this effect (write the condition into the statements instead)>"}],
 "checks": [{"ops": [...], "phase": "before" | "after", "refuse_when": "<SQL condition>"}] (writes this change refuses)}
Leave out a part the sentence does not ask for.""",
    "fill": """For each column of the table, write what the app itself puts in that column, as the column's own text says:
{"<column>": {"insert": "<SQL expression over NEW, the write as given: the value a new row gets>" or null,
              "store": "<SQL expression over NEW: the value stored when the write gives this column one>" or null,
              "update": {"set": "<SQL expression>", "when": "<SQL condition over NEW and OLD>"} or null}, ...}
- insert: for a column the app sets, the value the app gives a new row (null: the storage's DEFAULT, or NULL); for a
  column the user sets, the value a new row has when the write gives none (null: no default beyond the storage's).
- store: only for a column the user sets whose own text says the app stores what the user writes otherwise than
  written (for example trimmed, or rounded down to the second); null when it is stored as written, and null when a
  change of the table says it (that change does it).
- update: only when the column's own text says the app sets it again when the row changes (for example a time of
  the last change); null otherwise.
Never write a change's work here. A change's effects do everything the change says, after or instead of the write,
so a fill that also does it (moves a date the change moves, resets a field the change resets, adds time the change
adds) makes it happen twice, or leaves the change nothing to do. The changes above are there to tell which work is
theirs. Give every column of the table.""",
    "access": """Write which rows the user sees and can change, and which columns the app hides:
{"read": "<SQL condition on a stored row: the user sees it>" or null (every row),
 "write": "<SQL condition on a stored row: the user can change or delete it>" or null (every row the user sees),
 "hidden": ["<column the app hides on purpose>", ...]}
Use the row's own columns by name and SQLite's own functions only (no function of ExoApp's or of the app code);
another table may be read with a subquery.""",
    "key": """For each key of the table, and each family of keys by the name it is listed under (the one with *), write a
condition on NEW.value (the text stored) that is true when the value is not of the key's value form (the
layer checks that a family member's key names rows that are there):
{"<key>": {"refuse_when": "<SQL over NEW.value>" or null}, ...}""",
}


_DATES = re.compile(r"\b(date|day|days|time|due|week|month|year|hour|minute|repeat|recur|start|today)\b", re.I)


def conventions(schema: StateSchema | None = None) -> str:
    """The SQL conventions, with the schema's own date functions (App code) beside ExoApp's time helpers."""
    dates = []
    for item in (schema.app_code if schema is not None else []):
        if item.sql_function and _DATES.search(item.text.clean):
            name, arity = item.sql_function
            shown = re.search(rf"`({re.escape(name)}\([^`]*\))`", item.text.clean)
            dates.append(shown.group(1) if shown else
                         f"{name}({'...' if arity < 0 else ', '.join(f'arg{k + 1}' for k in range(arity))})")
    app_dates = ("- The app's own date functions (App code, above) compute what the app computes, in the stored "
                 f"form: {'; '.join(dates)}.\n") if dates else ""
    return CONVENTIONS.replace("{app_dates}", app_dates)


def compile_prompt(schema: StateSchema, ddl: str, kind: str, table: Table, subject: str) -> tuple[str, str]:
    """The prompt and system text for one unit: `subject` names what to write (a sentence with its id, or the
    table's columns, access or keys)."""
    text = conventions(schema)
    prompt = "\n\n".join([
        "# The state schema", schema_text(schema),
        "# The storage's tables", ddl,
        "# " + text.split("\n", 1)[0], text.split("\n", 1)[1],
        f"# What to write, for {table.qualified}", subject, _SHAPES[kind]])
    return prompt, COMPILE_SYSTEM


def examples_prompt(schema: StateSchema, sentence_id: str, kind: str, now_local: str, zone: str,
                    hidden: dict[str, list[str]] | None = None, *, keys: dict[str, list[str]] | None = None,
                    links: dict[str, dict[str, str]] | None = None) -> tuple[str, str]:
    """The prompt for one rule's or change's examples: the agent's description only (with the storage's primary
    keys and links of a port, `keys` and `links`). A rule's examples are writes it refuses and writes close to it
    that it takes; a change's are writes the app takes and the rows they leave, never a refusal, which belongs to
    the rule that refuses it."""
    statement = next(s for s in schema.statements() if s.id == sentence_id)
    table = schema.table(statement.table)
    if kind == "rule":
        ask = ("Write at least two writes the app must refuse because they break this rule, and at least two the app "
               "must accept that come close to it and keep it. Each write breaks no other rule and is a write its "
               "table takes, so this rule is the only reason a refused write is refused.")
        shape = """{"examples": [{"given": {"<app>.<table>": [{"<column>": <value>, ...}, ...]},
               "write": "<one SQL statement on the agent's tables>",
               "expect": "refuse" | "accept",
               "after": {"<app>.<table>": [{"<column>": <value>, ...}, ...]},
               "why": "<one sentence>"}]}"""
        after = "after is for an accepted write"
    else:
        ask = ("Write at least two writes this change describes, each a write the app takes, with the rows left after "
               "it, so that what the change does shows in them. Write no write the app refuses: a write that a rule "
               "or this sentence refuses is an example of that rule, and those are written apart. Each write keeps "
               "every rule of the tables above.")
        shape = """{"examples": [{"given": {"<app>.<table>": [{"<column>": <value>, ...}, ...]},
               "write": "<one SQL statement on the agent's tables>",
               "expect": "accept",
               "after": {"<app>.<table>": [{"<column>": <value>, ...}, ...]},
               "why": "<one sentence>"}]}"""
        after = "after is required"
    shape += f"""
given holds every row the write and the app's checks read, table by table, each table named once (a table not
named is empty): give the columns that matter, with the key columns that other rows refer to. {after}: for each
table it names, every row of that table the user sees after the write, with the columns that show what happened;
leave out a value the app fills that cannot be known beforehand: a new uuid, and the number the app gives a new row
(write the new row without it; a row that names the new row may give the number you expect it to get).""" + (
        " A refused write has no after." if kind == "rule" else "")
    prompt = "\n\n".join([
        "# The app's tables, as the agent reads them",
        describe.render(describe.describe(schema, hidden, keys=keys, links=links)),
        "# How a write is written",
        f"A write is one SQL statement on the tables named {schema.name}.<table>. Times are the user's local "
        f"wall-clock text in the forms each column's type gives, in the zone {zone}. Every write runs at "
        f"{now_local}, local time.",
        f"# The {kind} of {table.qualified}", f"{statement.id} {statement.text.clean}",
        "# What to write", ask, shape])
    return prompt, EXAMPLES_SYSTEM
