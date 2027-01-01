"""The state documentation (app builder step 3, part 3c; ../app_builder/README.md §state documentation): what the
framework registers with the user's agent, made from the state spec without a model, for the PostgreSQL app state
that pg.py builds and agent_interface.py serves.

What it keeps and leaves out. Kept: each table's one-line
description and its columns (meaning; type: the SQL type the deployed database has when the deployment gives it,
else the state schema's; who sets it), the write sentences (A2 on), the triggers, the
state constraints (each one under every table it reads: constraints_on), Keys, the SQL functions of the
minimal code library with their interfaces, and the Skills. Left out: each table's read sentence A1 and the columns
it hides (the agent's tables simply have no such rows and columns), the code that follows the state on the server
or the device (the agent never calls it; a table's own text says what the app does with its rows), Out of scope, and
every basis and [unverified] mark. The rule that decides it: what makes a statement fail stays, what the agent's
tables do not show goes.

The hidden columns are the translated read rule's `hidden` (pg.Rules), so the description is made after step 2, as
step 3 makes everything else. Added to what the state spec says: how to send statements and transactions, me(), the
time zone dates and times are in, the table's declarations in words (the column the app fills with the user who adds
a row, and that deleting a row keeps it with the time of the delete), that triggers run at COMMIT do so before the
constraints are checked, and, when the app has a runtime table, that its COMMIT waits for the device.
"""
from __future__ import annotations

from . import pg
from .agent_interface import device_tables
from .schema import AT_COMMIT_KO, Column, Statement, StateSchema, Table


def hidden_columns(t: Table, rules: pg.Rules) -> set[str]:
    return set(pg.hidden_columns(t, rules))


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _column_row(c: Column, sql_type: str | None = None) -> str:
    """A column's row: its SQL type in the database when the deployment gives it, with the state schema's type text
    after it where that says more than the type's word (a time's zone and whether it is a moment or a day)."""
    kind = c.type_text
    if sql_type:
        kind = sql_type if c.type_text == c.type else f"{sql_type} (the state schema's {c.type_text})"
    return f"| `{c.name}` | {_cell(kind)} | {', '.join(c.set_by)} | {_cell(c.holds.clean)} |"


def _sentence(s: Statement) -> str:
    return f"- `{s.id}` {s.text.clean}"


def usage(schema: StateSchema, typed: bool = False) -> list[str]:
    """How the agent reads and writes the app's state: statements, transactions, me()."""
    app = schema.name
    out = [
        f"You read and change {app}'s state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement "
        "that returns rows gives a list of dicts; a write without RETURNING gives {\"rows_changed\": n}. Only reads, "
        "writes, BEGIN, COMMIT and ROLLBACK are accepted.",
        "",
        f"- The tables are named `{app}.<table>`. Each shows only the rows you may see, without the columns the app "
        "keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.",
        "- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with "
        "`me()` to find your own.",
        "- A write the table's access sentences do not allow is refused with the sentence's id, never silently "
        "skipped.",
        "- A statement sent on its own is a transaction of its own. To make a change that spans several statements "
        "or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).",
        "- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A "
        "refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.",
        "- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a "
        "COMMIT fails because another transaction ran at the same time, run the whole transaction again.",
    ]
    if any(c.default is not None for t in schema.tables for c in t.columns):
        out.append("- A column whose type says `default x` has x in a new row whose INSERT leaves the column out (`now`: the current "
                   "time, `uuid`: a new uuid). One that gives NULL has NULL.")
    zone = zone_line(schema)
    if zone:
        out.append(zone)
    at_commit = [s for t in schema.tables for s in t.triggers if s.at_commit]
    if at_commit:
        # a state spec written in Korean begins them "COMMIT 할 때" (schema.AT_COMMIT_KO)
        korean = any(s.text.clean.startswith(AT_COMMIT_KO) for s in at_commit)
        begins = '"At COMMIT" or "COMMIT 할 때"' if korean else '"At COMMIT"'
        out.append(f"- A trigger that begins {begins} runs when you COMMIT, once for each unit your transaction "
                   "changed, before the state constraints are checked: what it writes is not there yet in the middle "
                   "of the transaction.")
    if typed:
        out.append("- A column's type is its SQL type in the database: write values of that type (true or false for "
                   "a boolean).")
    followed = device_tables(schema)
    if followed:
        one = len(followed) == 1
        out.append(f"- Your device follows {', '.join(followed)}. A COMMIT that changes {'it' if one else 'one of them'} "
                   "waits until the device has applied the change; if the device refuses, the whole transaction is "
                   "rolled back and you get its reason.")
    return out


def zone_line(schema: StateSchema) -> str | None:
    """The time zone the app's dates and times are in (**Time zone**), as the agent reads it."""
    zone = schema.time_zone
    if zone is None:
        return None
    local = ("a time without a zone, a date, and now() cast to either are local times there, and "
             "current_setting('TimeZone') names it")
    if zone.per_user:
        return (f"- Dates and times are in the time zone of the user you act for: {schema.name}.{zone.table}."
                f"{zone.column} of your row (its {zone.user_column} is you), else {zone.name}. Your statements run "
                f"in it: {local}.")
    return f"- Dates and times are in the time zone {zone.name}, which every statement runs in: {local}."


def declaration_lines(t: Table, hidden: set[str]) -> list[str]:
    """The table's declarations in words (**Owner**, **Delete**)."""
    out = []
    if t.owner and t.owner not in hidden:
        out.append(f"- When you add a row, the app sets `{t.owner}` to you (me()); do not give it.")
    elif t.owner:
        out.append("- When you add a row, the app records you as the user who added it.")
    if t.delete:
        out.append(f"- Deleting a row keeps it: the app sets `{t.delete}` to the time of the delete instead, and the "
                   "DELETE counts the row.")
    return out


def constraints_on(schema: StateSchema, rules: pg.Rules, t: Table) -> list[Statement]:
    """The state constraints a write to `t` may break at COMMIT, so the agent finds each under every table it reads:
    `t`'s own, then any other whose check reads `t`, in the state spec's order. Which tables a constraint reads is
    step 2's record of its translated SQL (tables_read: the tables its check is put on), not the tables its sentence
    names: a query that reads a table its sentence leaves unnamed (one that links two named tables) still refuses
    a write to that table. Translated rules without the record fall back to the sentence's tables for a constraint
    across tables."""
    out = list(t.constraints)
    others = [s for o in schema.tables if o is not t for s in o.constraints] + list(schema.across)
    for s in others:
        rule = rules.constraints.get(s.id)
        read = rule.tables_read if rule is not None else None
        if (t.qualified in read) if read is not None else (s.table == "across" and t.qualified in s.tables):
            out.append(s)
    return out


def table_section(schema: StateSchema, t: Table, rules: pg.Rules, types: dict[str, str] | None = None) -> list[str]:
    hidden = hidden_columns(t, rules)
    kind = "runtime, ui" if t.ui else t.state
    out = [f"## {t.qualified} ({kind})"]
    if t.one_line is not None and t.one_line.clean:
        out.append(t.one_line.clean)
    out += ["", "| column | type | set by | what it holds |", "|---|---|---|---|"]
    out += [_column_row(c, (types or {}).get(c.name)) for c in t.columns if c.name not in hidden]
    declared = declaration_lines(t, hidden)
    if declared:
        out += ["", "What the app does on every add and delete:"] + declared
    if t.access_writes:
        out += ["", "Writes you may make:"] + [_sentence(s) for s in t.access_writes]
    else:
        out += ["", "Writes you may make: none (you may only read this table)."]
    if t.triggers:
        out += ["", "What the app does with a write:"] + [_sentence(s) for s in t.triggers]
    constraints = constraints_on(schema, rules, t)
    if constraints:
        out += ["", "Checked at COMMIT:"] + [_sentence(s) for s in constraints]
    if t.keys:
        out += ["", "Keys (one row per key):", "", "| key | value form | default | what it does |", "|---|---|---|---|"]
        for k in t.keys:
            default = f"`{k.default}`" if k.default is not None else "none"
            out.append(f"| `{k.key}` | {_cell(k.value_form.clean)} | {default} | {_cell(k.does.clean)} |")
    return out


def describe(schema: StateSchema, rules: pg.Rules, types: dict[str, dict[str, str]] | None = None) -> str:
    """The state documentation of the app, as Markdown. `types`, when given, is each table's columns with the SQL
    type the deployed database has (deploy.py reads it there): a port keeps the app's own types, so its columns are
    boolean, timestamp and bytea where the state schema says bool, time and blob (Firefly III 6.7.9, 2026-11-25:
    an agent that read bool wrote 0 and 1, and the database refused most cases of the twin run)."""
    title = schema.app or schema.name
    out = [f"# {title}", ""] + usage(schema, typed=bool(types))
    for t in schema.tables:
        out += [""] + table_section(schema, t, rules, (types or {}).get(t.name))
    functions = [i for i in schema.app_code if i.side == "sql"]
    if functions:
        out += ["", "## SQL functions you may call in a statement"]
        out += [f"- `{i.name}({', '.join(i.args or [])})`: {i.text.clean}" for i in functions]
    if schema.skills:
        out += ["", "## Skills (steps saved from earlier requests)"]
        out += [f"- `{k.name}({', '.join(k.args)})`: {k.text.clean}" for k in schema.skills]
    return "\n".join(out) + "\n"
