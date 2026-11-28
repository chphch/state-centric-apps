"""Step 1's second half (README.md, section 과정, 1단계, the table of what each shape of difference reads): from each
difference, follow the trace back to where the execution first departed from what was expected, and name the
candidates there: a kind of bug (or a few) and its place. Code only; no model.

    candidates(diffs, evaluated, ex, events, schema, rules, copies) -> list[candidate]

A candidate is {"id", "kinds", "place", "why", "differences", "ref"}; step 2 (confirm.py) adds its tests and verdict.
The statement candidate (kinds state_documentation and agent_planning) has no place until step 2's comparison of the
documentation names the item at fault.
"""
from __future__ import annotations

import re
from typing import Any

from exoapp import pg
from exoapp import trace as tracing

from . import checks as K
from . import db as D
from .model import Execution, history, key_columns, row_key

STATEMENT = ("state_documentation", "agent_planning")
RULE = ("rule_sentence", "rule_translation")
CODE = ("state_code_connection", "library_code")


# ── what the app's rules and code touch ──────────────────────────────────────────────────────────────────────────
def rule_sql(rules: pg.Rules, rid: str) -> str:
    """Every SQL text of a translated rule."""
    texts: list[str] = []
    if rid in rules.read:
        texts.append(rules.read[rid].visible)
    if rid in rules.write:
        for op in rules.write[rid].ops.values():
            texts += [op.rows, op.check or ""]
    if rid in rules.triggers:
        for p in rules.triggers[rid].parts:
            texts += [p.body, p.when or ""] + [u.key + " " + (u.when or "") for u in p.units]
    if rid in rules.constraints:
        texts.append(rules.constraints[rid].violations)
        texts += rules.constraints[rid].reads
    return "\n".join(texts)


def own_table(rid: str, schema: Any) -> str | None:
    t = schema.table(rid.split(".", 1)[0])
    return t.qualified if t is not None else None


def rule_reads(rules: pg.Rules, rid: str, schema: Any) -> list[str]:
    """The tables a rule's SQL reads, its own table first."""
    named = K.tables_in(rule_sql(rules, rid), schema)
    mine = own_table(rid, schema)
    return ([mine] if mine else []) + [t for t in named if t != mine]


def trigger_writes(rules: pg.Rules, rid: str, schema: Any) -> set[str]:
    """The tables a trigger writes: its own table when a part sets NEW's columns, and those its bodies insert into,
    update or delete from."""
    out: set[str] = set()
    rule = rules.triggers.get(rid)
    if rule is None:
        return out
    for p in rule.parts:
        if p.timing == "before" and re.search(r"\bNEW\.\w+\s*:=", p.body):
            if (mine := own_table(rid, schema)):
                out.add(mine)
        for m in re.finditer(rf"(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+{re.escape(schema.name)}\.\"?(\w+)", p.body,
                             re.I):
            t = schema.table(m.group(1))
            if t is not None:
                out.add(t.qualified)
    return out


def functions_called(rules: pg.Rules, rid: str) -> list[str]:
    text = rule_sql(rules, rid)
    return [name for name in rules.functions if re.search(rf"\b{re.escape(name)}\s*\(", text)]


def sql_functions_called(sql: str, schema: Any) -> list[str]:
    """The library's SQL functions (App code, side sql) that a statement calls, by name, outside its literals."""
    text = re.sub(r"'(?:[^']|'')*'", "''", sql or "")
    return [i.name for i in schema.app_code if i.side == "sql" and re.search(rf"\b{re.escape(i.name)}\s*\(", text)]


def code_following(schema: Any, table: str) -> list[Any]:
    bare = table.split(".")[-1]
    return [i for i in schema.app_code if i.side in ("server", "device") and i.follows
            and i.follows.split(".")[-1] == bare]


def code_writing(schema: Any, table: str, columns: set[str]) -> list[Any]:
    """Server code that follows `table` and, by its interface, writes one of `columns`: an app-set column of the
    table that its text names (send_message ... writes status and reason)."""
    t = schema.table(table)
    if t is None:
        return []
    app_set = {c.name for c in t.columns if c.by_app}
    out = []
    for item in code_following(schema, table):
        if item.side != "server":
            continue
        named = K.words_in(item.text.clean)
        if (columns & app_set & named):
            out.append(item)
    return out


def selected_words(sql: str) -> set[str]:
    """The words of a SELECT's select list (before its first FROM outside parentheses): the columns it gives."""
    text = re.sub(r"'(?:[^']|'')*'", "''", sql or "")
    m = re.search(r"\bSELECT\b", text, re.I)
    if not m:
        return set()
    depth, i = 0, m.end()
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and re.match(r"FROM\b", text[i:], re.I) and not re.match(r"\w", text[i - 1]):
            break
        i += 1
    return K.words_in(text[m.end():i])


def writer_kind(writer: str) -> tuple[str, str | None]:
    """statement, rule (its id), code (its function), declaration (its table) — what wrote a column."""
    if writer == "statement":
        return "statement", None
    if writer.startswith("code "):
        return "code", writer[5:]
    if writer.endswith(".Owner") or writer.endswith(".Delete"):
        return "declaration", writer.rsplit(".", 1)[0]
    return "rule", tracing.base_rule(writer)


def literal_for(sql: str, column: str) -> str | None:
    """The literal a simple statement gives a column: `SET col = <literal>` or INSERT's (cols) VALUES (literals)."""
    m = re.search(rf"\b{re.escape(column)}\s*=\s*('(?:[^']|'')*'|-?\d+(?:\.\d+)?)", sql or "", re.I)
    if m:
        return m.group(1).strip("'")
    m = re.search(r"\(([^()]*)\)\s*VALUES\s*\(([^()]*)\)", sql or "", re.I)
    if m:
        cols = [c.strip().strip('"') for c in m.group(1).split(",")]
        vals = [v.strip() for v in re.findall(r"'(?:[^']|'')*'|[^,]+", m.group(2))]
        if column in cols and len(vals) == len(cols):
            return vals[cols.index(column)].strip().strip("'")
    return None


# ── the candidates ───────────────────────────────────────────────────────────────────────────────────────────────
class Found:
    """Candidates by (kinds, place), each with every difference that named it and why."""

    def __init__(self) -> None:
        self.items: dict[tuple[tuple[str, ...], str | None], dict[str, Any]] = {}

    def add(self, kinds: tuple[str, ...], place: str | None, why: str, diff: dict[str, Any],
            **ref: Any) -> None:
        key = (tuple(kinds), place)
        c = self.items.get(key)
        if c is None:
            c = self.items[key] = {"id": f"k{len(self.items) + 1}", "kinds": list(kinds), "place": place, "why": [],
                                   "differences": [], "shapes": [], "ref": {}}
        if why not in c["why"]:
            c["why"].append(why)
        if diff["check"] not in c["differences"]:
            c["differences"].append(diff["check"])
            c["shapes"].append(diff.get("shape"))
        for k, v in ref.items():
            if v is not None:
                c["ref"].setdefault(k, v)

    def out(self) -> list[dict[str, Any]]:
        return [{**c, "why": " ".join(c["why"])} for c in self.items.values()]


def _statement_ref(ch_or_st: dict[str, Any]) -> dict[str, Any]:
    return {"line": ch_or_st.get("line"), "txn": ch_or_st.get("txn"), "n": ch_or_st.get("n"),
            "sql": ch_or_st.get("sql")}


def _statement_of(ex: Execution, line: int) -> dict[str, Any] | None:
    return next((s for s in ex.statements if s["line"] == line), None)


def old_version_rows(rows: dict[tuple[str, str], dict[str, Any]], current: dict[str, str],
                     tables: list[str]) -> list[dict[str, Any]]:
    """The rows of `tables` (as the history before the request left them) that a rule's earlier version wrote: a
    column whose last writer is a rule whose version then is not its version now."""
    out = []
    for (table, key), entry in rows.items():
        if table not in tables or entry["row"] is None:
            continue
        for col, w in entry["writers"].items():
            kind, rid = writer_kind(w["writer"])
            if kind == "rule" and w.get("version") and current.get(rid) and w["version"] != current[rid]:
                out.append({"table": table, "key": key, "column": col, "writer": rid, "version": w["version"],
                            "current_version": current[rid], "line": w["line"]})
    return out


def candidates(diffs: list[dict[str, Any]], evaluated: list[dict[str, Any]], ex: Execution,
               events: list[dict[str, Any]], schema: Any, rules: pg.Rules, copies: Any) -> list[dict[str, Any]]:
    found = Found()
    by_id = {c["id"]: c for c in evaluated}
    current = tracing.rule_versions(schema, rules)
    past = history(events, ex.first_line, schema)

    def rule_candidates(rid: str, why: str, d: dict[str, Any], **ref: Any) -> None:
        found.add(RULE, rid, why, d, rule=rid, **ref)
        for fn in functions_called(rules, rid):
            found.add(("library_code",), fn, f"The translated SQL of {rid} calls the SQL function {fn}.", d,
                      function=fn, rule=rid)
        olds = old_version_rows(past, current, rule_reads(rules, rid, schema))
        for o in olds:
            found.add(("leftover_rows",), o["writer"], f"{rid} reads {o['table']}, where row {o['key']} has "
                      f"{o['column']} written by {o['writer']} version {o['version']} (now {o['current_version']}).",
                      d, rows=[o])

    def statement_candidate(why: str, d: dict[str, Any], ref: dict[str, Any] | None) -> None:
        found.add(STATEMENT, None, why, d, statement=ref)

    def quiet_triggers(d: dict[str, Any], wanted: set[str]) -> None:
        """The triggers that write a table the check reads and met a row of the request without making the check's
        value: one that worked on none, or one that worked and wrote the value that was already there (or another
        one), as a wrong function it calls makes it (rule_candidates names that function too). A trigger that worked
        is a candidate only when its SQL names a column the check reads."""
        met = {r["rule"]: r for s in ex.statements for r in s.get("rules") or [] if r.get("kind") == "trigger"}
        for end in ex.ends.values():  # a trigger that runs at COMMIT is in the end's rules
            for r in (end.get("commit") or {}).get("rules") or []:
                if r.get("kind") == "trigger":
                    met.setdefault(r["rule"], r)
        for table in d["points_to"]["tables"]:
            for rid in [rid for rid in rules.triggers if table in trigger_writes(rules, rid, schema)]:
                r = met.get(rid)
                if r and r["looked_at"] > 0 and (r["worked_on"] == 0 or wanted & K.words_in(rule_sql(rules, rid))):
                    what = (f"looked at {r['looked_at']} row(s) and worked on none" if r["worked_on"] == 0 else
                            f"worked on {r['worked_on']} row(s), and no row the check reads changed")
                    rule_candidates(rid, f"The trigger {rid}, which writes {table}, {what}.", d)

    def refusal(d: dict[str, Any], err: dict[str, Any], st: dict[str, Any] | None, txn: str | None) -> None:
        """A write the app refused (or a transaction it rolled back) that the user expected to be taken."""
        end = ex.ends.get(txn or "") or {}
        ref = _statement_ref(st) if st else None
        kind = (err or {}).get("kind")
        dev = end.get("device") or {}
        if kind == "concurrency":
            found.add(("concurrency_timeout",), None, f"The transaction was cancelled by a concurrent one "
                      f"(SQLSTATE {err.get('sqlstate')}).", d, txn=txn, error=err)
            return
        if end.get("outcome") == "device_rejected" or kind == "device":
            tables = {c.get("table") for c in dev.get("sent") or []}
            fns = [i.name for t in tables if t for i in code_following(schema, t) if i.side == "device"]
            if dev.get("result") == "no_answer":
                found.add(("concurrency_timeout",), None, "The device did not answer in time, so the transaction "
                          "was turned back.", d, txn=txn, device=dev)
                for fn in fns:
                    found.add(("state_code_connection",), fn, f"The change to {', '.join(sorted(tables))} that {fn} "
                              "follows got no answer.", d, function=fn, txn=txn)
            else:
                for fn in fns:
                    found.add(("library_code",), fn, f"The device code {fn} refused the change: "
                              f"{dev.get('reason')}.", d, function=fn, txn=txn)
                statement_candidate("The statement asked the device for a change it refused.", d, ref)
            return
        if kind == "access":
            ids = list(err.get("rules") or [])
            if not ids:
                ids = re.findall(r"\b(\w+\.A\d+)\b", str(err.get("shown") or ""))
            for rid in dict.fromkeys(ids):
                rule_candidates(rid, f"The access sentence {rid} refused the statement.", d, statement=ref,
                                refused=True)
            statement_candidate("The access rules refused the statement, which may have been composed wrongly.", d,
                                ref)
            return
        if kind == "state constraint":
            for v in err.get("violations") or []:
                rid = v["rule"]
                rule_candidates(rid, f"The state constraint {rid} refused the COMMIT.", d, statement=ref,
                                refused=True)
                for row in violating_rows(rid, v.get("rows") or [], rules, schema):
                    entry = past.get((row["table"], row["key"]))
                    mine = [ch for ch in ex.changes(committed_only=False)
                            if ch["table"] == row["table"] and row_key(schema, ch["table"], ch.get("new") or
                                                                       ch.get("old") or {}) == row["key"]]
                    for ch in mine:
                        for w in (ch.get("by") or {}):
                            wk, wid = writer_kind(w)
                            if wk == "rule" and wid != rid:
                                rule_candidates(wid, f"Row {row['key']} of {row['table']}, which breaks {rid}, was "
                                                f"written by this request's trigger {wid}.", d, statement=ref)
                    if entry is not None and not mine:
                        writers = {w["writer"]: w for w in entry["writers"].values()}
                        rid_w = next((writer_kind(w)[1] for w, info in writers.items() if writer_kind(w)[0] == "rule"
                                      and info.get("version") and current.get(writer_kind(w)[1])
                                      and info["version"] != current[writer_kind(w)[1]]), None)
                        if rid_w is None:
                            rid_w = next((writer_kind(w)[1] for w in writers if writer_kind(w)[0] == "rule"), None)
                        found.add(("leftover_rows",), rid_w, f"Row {row['key']} of {row['table']}, which breaks {rid},"
                                  f" was written before this request (by {', '.join(sorted(writers))}).", d,
                                  rows=[{"table": row["table"], "key": row["key"]}])
            statement_candidate("The state constraints refused the transaction, whose statements may have been "
                                "composed wrongly.", d, ref)
            return
        if kind in ("database", "isolation"):
            table = (K.tables_in(str((st or {}).get("sql") or ""), schema) or [None])[0]
            col = re.search(r'column "?(\w+)"?', str(err.get("message") or ""))
            place = f"{table}.{col.group(1)}" if table and col else table
            found.add(("state_schema",), place, f"The database itself refused the statement: {err.get('message')}.",
                      d, statement=ref)
            statement_candidate("The database refused the statement, which may have been composed wrongly.", d, ref)
            return
        statement_candidate(f"The statement was refused ({kind or 'no reason recorded'}).", d, ref)

    for d in diffs:
        c = by_id[d["check"]]
        shape = d.get("shape")
        if d.get("cannot"):
            found.add(("state_schema",), None, f"No column of the state schema holds what the expected result "
                      f"needs: {d['cannot']}.", d)
            continue
        if shape == "acceptance_reversed":
            last = d["points_to"].get("statement")
            if d.get("expected"):  # expected taken, refused
                if last is None:
                    statement_candidate("The request sent no write.", d, None)
                    continue
                err = last.get("error") or {}
                refusal(d, err, _statement_of(ex, last["line"]), last.get("txn"))
            else:  # expected refused, taken: the rules that let it through
                if last is None:
                    continue
                st = _statement_of(ex, last["line"]) or {}
                end = ex.ends.get(last.get("txn") or "") or {}
                met = [r for r in st.get("rules") or [] if r.get("kind") == "access"]
                met += [r for r in (end.get("commit") or {}).get("rules") or [] if r.get("kind") == "constraint"]
                for r in met:
                    found.add(RULE, r["rule"], f"{r['rule']} let the statement through ({r['kind']}).", d,
                              rule=r["rule"], statement=_statement_ref(st), passed=True)
            continue
        if shape == "outside_effect":
            fn = d["function"]
            dels = d["points_to"]["deliveries"]
            if not dels or all(x.get("result") in (None, "no_answer") and not x.get("did") and x["side"] == "device"
                               for x in dels):
                found.add(("state_code_connection",), fn, f"The trace has no delivery to {fn} answered for this "
                          "request.", d, function=fn)
            else:
                found.add(("library_code",), fn, f"{fn} got the change and said it did: "
                          f"{'; '.join(str(x.get('did')) for x in dels)}.", d, function=fn, deliveries=dels)
            continue
        if shape == "wrong_answer":
            reads = d["points_to"]["reads"]
            stmts = [_statement_of(ex, r["line"]) or r for r in reads]
            last = _statement_ref(reads[-1]) if reads else None
            gave = [s for s in stmts if K.rows_give(s.get("rows"), c["value"], s.get("rows_returned"))]
            if gave:  # the reads returned the expected value: what the agent made of it differs
                statement_candidate(f"The agent's read returned the expected value {c['value']}, and the answer the "
                                    "agent made from it differs.", d, _statement_ref(gave[-1]))
                continue
            for s in stmts:
                for fn in sql_functions_called(str(s.get("sql") or ""), schema):
                    found.add(("library_code",), fn, f"The agent's read calls the SQL function {fn}, and what the "
                              "reads returned does not give the expected answer.", d, function=fn,
                              statement=_statement_ref(s))
            hidden = hidden_rows(reads, ex, schema, rules, copies)
            for table, h in hidden.items():
                rid = f"{table.split('.')[-1]}.A1"
                found.add(RULE, rid, f"The app keeps {h['hidden']} row(s) of {table} from the user, and with {rid} "
                          "off the agent's read returns something else.", d, rule=rid, hidden=h["hidden"],
                          statement=h["read"], read=True)
            data = (c.get("actual") or {}).get("data") or {}
            wrong_data = c.get("sql") and "value" in data and not K.same(data["value"], c["value"])
            # The value the agent read came from the tables its reads name: a row there that an earlier version of a
            # rule wrote may be the wrong value. The check's own SELECT may compute the expected answer from other
            # tables (the raw rows the cache was made from), so it neither names the place nor clears these tables.
            tables = list(dict.fromkeys(t for s in stmts for t in K.tables_in(str(s.get("sql") or ""), schema)))
            if c.get("sql"):
                tables += [t for t in K.tables_in(c["sql"], schema) if t not in tables]
            for table in tables:
                for o in old_version_rows(past, current, [table]):
                    found.add(("leftover_rows",), o["writer"], f"The rows the answer reads in {table} hold values "
                              f"an earlier version of {o['writer']} wrote.", d, rows=[o])
            statement_candidate("The data before the request does not give the expected answer either." if wrong_data
                                else "The agent's reads may have been composed wrongly.", d, last)
            continue
        # a state check: unwanted_change, wrong_value, missing_change
        changes = d["points_to"]["changes"]
        tried = d["points_to"]["tried"]
        sql_words = K.words_in(re.sub(r"'(?:[^']|'')*'", "''", c.get("sql", "")))
        columns = {col.name.lower() for t in d["points_to"]["tables"] if (tt := schema.table(t)) is not None
                   for col in tt.columns}
        value_cols = selected_words(c.get("sql", "")) & columns
        if d.get("before_differs"):
            for table in d["points_to"]["tables"]:
                for o in old_version_rows(past, current, [table]):
                    found.add(("leftover_rows",), o["writer"], f"Before the request, {table} row {o['key']} already "
                              f"held {o['column']} written by {o['writer']} version {o['version']}.", d, rows=[o])
        wanted = value_cols or sql_words
        for table in d["points_to"]["tables"]:
            for item in code_writing(schema, table, wanted):
                if not any(ch["source"] == "code" and ch.get("function") == item.name for ch in changes):
                    found.add(CODE, item.name, f"By its interface {item.name} writes "
                              f"{', '.join(sorted(wanted & K.words_in(item.text.clean)))} of {table}, and no run "
                              "of it wrote them for this request.", d, function=item.name)
        if changes:
            for ch in changes:
                by = ch.get("by") or {}
                touching = [w for w, cols in by.items() if set(map(str.lower, cols)) & value_cols]
                if not touching and ch["op"] in ("insert", "delete"):
                    touching = ["statement"] if "statement" in by else list(by)[:1]
                if not touching:
                    touching = [w for w, cols in by.items() if set(map(str.lower, cols)) & sql_words] or list(by)
                if "statement" in touching:  # the statement's own value is the difference: its triggers come after
                    touching = ["statement"] + [w for w in touching if writer_kind(w)[0] in ("code", "declaration")]
                for w in touching:
                    kind, wid = writer_kind(w)
                    if kind == "statement":
                        st = _statement_of(ex, ch["line"]) or ch
                        statement_candidate(f"The statement wrote {ch['op']} on {ch['table']} row "
                                            f"{row_key(schema, ch['table'], ch.get('new') or ch.get('old') or {})}.",
                                            d, _statement_ref(st))
                        for col in by.get("statement", []):
                            given = literal_for(str(st.get("sql") or ""), col)
                            stored = (ch.get("new") or {}).get(col)
                            if given is not None and not K.same(given, stored):
                                found.add(("state_schema",), f"{ch['table']}.{col}", f"The statement gave {col} "
                                          f"{given} but {stored} was stored, and no trigger wrote it.", d,
                                          statement=_statement_ref(st))
                    elif kind == "rule":
                        rule_candidates(wid, f"{w} wrote {', '.join(by[w])} of {ch['table']} row "
                                        f"{row_key(schema, ch['table'], ch.get('new') or ch.get('old') or {})} "
                                        "in this request.", d, statement=_statement_ref(_statement_of(ex, ch["line"])
                                                                                     or ch))
                    elif kind == "code":
                        found.add(CODE, wid, f"The code {wid} wrote {', '.join(by[w])} of {ch['table']}.", d,
                                  function=wid)
                    else:
                        found.add(("state_schema",), wid, f"The declaration {w} wrote {', '.join(by[w])}.", d)
            if d.get("shape") == "wrong_value" and value_cols and not any(
                    set(map(str.lower, cols)) & value_cols for ch in changes for cols in (ch.get("by") or {}).values()):
                quiet_triggers(d, value_cols)  # the request changed rows of the check's tables, none of its value
            continue
        # missing_change: nothing the request committed changed what the check reads
        refused = [t for t in dict.fromkeys(ch["txn"] for ch in tried) if t and not ex.committed(t)]
        refused += [s["txn"] for s in ex.statements if D.is_write(s.get("sql")) and not s.get("ok") and s.get("txn")
                    and set(K.tables_in(str(s.get("sql")), schema)) & set(d["points_to"]["tables"])
                    and s["txn"] not in refused]
        for txn in dict.fromkeys(refused):
            st = next((s for s in ex.statements if s.get("txn") == txn and not s.get("ok")), None)
            end = ex.ends.get(txn) or {}
            err = (st or {}).get("error") or end.get("error") or {}
            if not st:
                st = next((s for s in reversed(ex.statements) if s.get("txn") == txn), None)
            refusal(d, err, st, txn)
        if refused:
            continue
        quiet_triggers(d, wanted)
        for table in d["points_to"]["tables"]:
            targeted = [s for s in ex.statements if D.is_write(s.get("sql")) and table in
                        K.tables_in(str(s.get("sql")), schema) and s.get("ok") and s.get("rows_changed") == 0]
            for s in targeted:
                rid = f"{table.split('.')[-1]}.A1"
                found.add(RULE, rid, f"The statement on {table} changed no row; {rid} may hide the rows it meant.",
                          d, rule=rid, statement=_statement_ref(s))
        statement_candidate("No statement of the request made the change the user expected.", d,
                            _statement_ref(ex.statements[-1]) if ex.statements else None)
    return found.out()


def violating_rows(rid: str, idents: list[str], rules: pg.Rules, schema: Any) -> list[dict[str, Any]]:
    """The rows a state constraint's refusal names: when its query's ident is a table's key (`SELECT s.id AS ident
    FROM <app>.sets s`), the rows with those keys."""
    c = rules.constraints.get(rid)
    if c is None:
        return []
    m = re.search(rf"SELECT\s+(?:(\w+)\.)?(\w+)\s+AS\s+ident\s+FROM\s+{re.escape(schema.name)}\.\"?(\w+)\"?(?:\s+(?:AS\s+)?(\w+))?",
                  c.violations, re.I)
    if not m:
        return []
    alias, col, table, talias = m.group(1), m.group(2), m.group(3), m.group(4)
    t = schema.table(table)
    if t is None or (alias and talias and alias != talias):
        return []
    keys = key_columns(schema, t.qualified)
    if keys != [col]:
        return []
    return [{"table": t.qualified, "key": f"{col}={i}"} for i in idents]


def hidden_rows(reads: list[dict[str, Any]], ex: Execution, schema: Any, rules: pg.Rules, copies: Any
                ) -> dict[str, dict[str, Any]]:
    """The tables whose A1 changes what one of the agent's reads returns, on a copy of the state before the request
    (README.md, section trace: the rows A1 hides are counted after the report, not while the app runs). For each
    table a read names, A1 is turned off alone and the read sent again as the user; when it returns other rows (or,
    for a count or a sum, another value), the table is named with how many of its rows the user cannot see (those a
    superuser reads less those the user reads) and the first read it changed. A table whose A1 changes nothing the
    read returns is not named, however many rows it hides: the rows of other users that the app keeps from everyone
    else are hidden in every read."""
    out: dict[str, dict[str, Any]] = {}
    if not reads or copies is None:
        return out
    base = copies.base or f"{schema.name}_app"

    def result(db: str, sql: str) -> list[str] | None:
        iface = D.user_interface(copies.admin, db, schema, rules, ex.user)
        try:
            got = iface.execute(sql)
            return sorted(D.dumps(r) for r in got) if isinstance(got, list) else None
        except Exception:  # noqa: BLE001 - a read that fails now says nothing about hidden rows
            return None
        finally:
            iface.close()

    def count(db: str, t: str) -> int:
        every = D.rows(copies.admin, db, f"SELECT count(*) AS n FROM {t}", schema)[0]["n"]
        iface = D.user_interface(copies.admin, db, schema, rules, ex.user)
        try:
            seen = iface.execute(f"SELECT count(*) AS n FROM {t}")[0]["n"]
        finally:
            iface.close()
        return int(every) - int(seen)

    with copies.scratch() as db:
        for r in reads:
            tables = K.tables_in(str(r.get("sql")), schema)
            seen = result(db, r["sql"]) if tables else None
            if seen is None:
                continue
            for t in tables:
                if t in out:
                    continue
                rel = pg.base_rel(base, t.split(".")[-1])
                with D.connect(copies.admin, db) as c:
                    c.execute(f"ALTER TABLE {rel} DISABLE ROW LEVEL SECURITY")
                every = result(db, r["sql"])
                with D.connect(copies.admin, db) as c:
                    c.execute(f"ALTER TABLE {rel} ENABLE ROW LEVEL SECURITY")
                if every is not None and every != seen:
                    out[t] = {"hidden": count(db, t), "read": _statement_ref(r)}
    return out
