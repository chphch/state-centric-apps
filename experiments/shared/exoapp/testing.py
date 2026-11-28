"""Step 3, testing the tries (README.md, "LLM 단계"): every try of an item is run on the example writes and on the same
random writes (randomwrites.py), and what each leaves is compared.

    the baseline     each item's chosen or picked SQL, else its first try that keeps the conventions
    a variant        the baseline with one item's SQL swapped for another of its tries (a draft build: entries not yet
                     frozen and [unverified] marks are taken); it is built twice, empty
                     (for the examples: their given rows only) and, in a port, over the app's database (for the
                     random writes), and its behaviour is every example's outcome and stored rows and every random
                     write's outcome, with the rows left at the end (random() and uuids seeded, the clock frozen)
    agreed           every try behaves the same: the first is picked into the entry's sql
    diverged         the tries behave differently: reported with where, and nothing is picked (choose() decides)

On the candidate (the baseline with the picks) it also reports the checked examples that fail, the outcome of every
unchecked example (for the developer checking them), the refusal examples that another check refused before their
rule's (they pass, refused_by names the check), for each rule a counterexample: a random write taken after
which the rule's invariant finds a stored row breaking it that was not there before, shrunk by dropping the writes
it does not need and then the columns it does not need, and the effects of two changes that write the same column
of the same row in one write (the candidate is built traced, layer.trace_overlaps): what is left then depends on
the order the effects run in, by id, so each is a developer item. A report is JSON (`<version>.test.json`).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import compiled, compiling, examples as ex, layer, randomwrites, runtime, sqltext, timeforms
from .schema import StateSchema
from .sqltext import q

SEED = 7


def baseline(art: dict[str, Any], placeholder: bool = False) -> tuple[dict[str, Any], dict[str, str]]:
    """The artifact with every entry's SQL set: its own (chosen or picked), else its first valid try, else, with
    `placeholder`, SQL that does nothing (compiled.PLACEHOLDER: for testing a few items before the rest are
    written). Returns it and the entries that have none, with why."""
    out = copy.deepcopy(art)
    missing = {}
    for e in out["entries"]:
        if e.get("sql") is not None:
            continue
        tries = compiling.valid_tries(e)
        if tries:
            e["sql"] = tries[0]["sql"]
        elif placeholder:
            e["sql"] = copy.deepcopy(compiled.PLACEHOLDER[e["kind"]])
        elif e.get("required"):
            missing[f"{e['kind']} {e['id']}"] = "no try keeps the conventions" if e.get("tries") else "no try yet"
    return out, missing


def _digest(path: Path, tables: list[str]) -> str:
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = {t: sorted(json.dumps(r, default=str) for r in con.execute(f"SELECT * FROM {q(layer.BASE + t)}"))
                for t in tables}
    finally:
        con.close()
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:16]


def _now_utc(meta: dict[str, Any], now_local: str) -> str:
    return timeforms.utc_text(datetime.fromisoformat(now_local), ZoneInfo(meta["zone"]))


def invariants(schema: StateSchema, art: dict[str, Any]) -> dict[str, str]:
    return {e["id"]: e["sql"]["invariant"] for e in art["entries"]
            if e["kind"] == "check" and isinstance(e.get("sql"), dict) and isinstance(e["sql"].get("invariant"), str)}


def _violations(path: Path, meta: dict[str, Any], sql: str, names: dict[str, str], now_utc: str) -> set[Any] | str:
    con = runtime.open_tables(path, now_utc, local=False)
    try:
        return {r[0] for r in con.execute(sqltext.rewrite_tables(sql, names))}
    except sqlite3.Error as e:
        return f"the invariant does not run: {e}"
    finally:
        con.close()


def run_writes(full: Path, writes: list[str], meta: dict[str, Any], now_local: str, seed: int,
               rules: dict[str, str] | None = None, overlaps: list[dict[str, Any]] | None = None
               ) -> tuple[list[Any], list[dict[str, Any]]]:
    """The writes in turn on `full` (changed): each one's outcome, and, with `rules` (rule id -> invariant), each
    taken write after which a rule's invariant finds a stored row that was not breaking it before. On a traced
    layer, `overlaps` gets what layer.trace_overlaps finds after each write, with the write's number."""
    now_utc = _now_utc(meta, now_local)
    app = runtime.ExoApp(None, now_utc=now_utc, tables=full, seed=seed)
    names = {n.lower(): layer.BASE + n for n in [*meta["tables"], *meta.get("other_tables", {})]}
    before = {rid: _violations(full, meta, sql, names, now_utc) for rid, sql in (rules or {}).items()}
    outcomes, found = [], []
    for i, w in enumerate(writes):
        try:
            res = app.query(w)
            outcomes.append(["taken", res.get("rows_changed") if isinstance(res, dict) else len(res)])
        except Exception as e:  # noqa: BLE001 - a refusal is an outcome
            outcomes.append(["refused", str(e).removeprefix("SQL error: ")[:200]])
            continue
        if overlaps is not None:
            overlaps += [{**o, "seen_in": f"random write {i}"} for o in layer.trace_overlaps(full)]
        for rid, sql in (rules or {}).items():
            now = _violations(full, meta, sql, names, now_utc)
            if isinstance(now, set) and isinstance(before[rid], set) and now - before[rid]:
                found.append({"rule": rid, "write": i, "rows": sorted(now - before[rid])[:5]})
            before[rid] = now
    return outcomes, found


class _Built:
    def __init__(self, empty: Path, full: Path, meta: dict[str, Any]):
        self.empty, self.full, self.meta = empty, full, meta


def _build(schema: StateSchema, art: dict[str, Any], work: Path, *, source_db: Path | None, zone: str,
           trace: bool = False) -> _Built:
    work.mkdir(parents=True, exist_ok=True)
    empty = work / "empty.db"
    ex.empty_layer(schema, art, empty, zone=zone, source_db=source_db, trace=trace)
    full = work / "full.db"
    if source_db is not None:
        layer.build(schema, art, full, zone=zone, source_db=source_db, require_frozen=False, allow_unverified=True,
                    trace=trace)
    else:
        shutil.copy(empty, full)
    return _Built(empty, full, runtime.read_meta(empty))


def behaviour(schema: StateSchema, art: dict[str, Any], examples: list[dict[str, Any]], writes: list[str], *,
              source_db: Path | None, zone: str, now_local: str, seed: int, work: Path) -> dict[str, Any]:
    """What one artifact does: every example's outcome and stored rows, every random write's outcome, the rows left
    at the end; or why it does not build."""
    try:
        built = _build(schema, art, work, source_db=source_db, zone=zone)
    except layer.BuildError as e:
        return {"builds": False, "problems": e.problems}
    tables = [t.name for t in schema.tables]
    outcome_of = {}
    for e in examples:
        r = ex.run(built.empty, e, work, seed)
        outcome_of[e["id"]] = {"passed": r["passed"], "taken": r["taken"], "message": (r["message"] or "")[:200],
                               "set_up": r["set_up"], "problems": r["problems"], "rows": r.get("rows") or {}}
    full = work / "random.db"
    shutil.copy(built.full, full)
    outcomes, _ = run_writes(full, writes, built.meta, now_local, seed)
    return {"builds": True, "examples": outcome_of, "writes": outcomes, "end": _digest(full, tables)}


def _behaviour_job(args: tuple[Any, ...]) -> dict[str, Any]:
    schema, art, examples, writes, source_db, zone, now_local, seed, work = args
    try:
        return behaviour(schema, art, examples, writes, source_db=source_db, zone=zone, now_local=now_local,
                         seed=seed, work=Path(work))
    finally:
        shutil.rmtree(work, ignore_errors=True)


_ID = re.compile(r"\b[A-Za-z_]\w*\.(?:[CR]\d+|access|key\.[^\s:;,)]+)")


def refusal(message: str) -> str:
    """What refused a write, without the words a try wrote for it: the message's first clause and the ids it
    names (two tries that refuse the same write with reasons worded apart behave the same)."""
    head = re.split(r"[:(]", message, maxsplit=1)[0].strip()
    return head + " " + ",".join(sorted(set(_ID.findall(message))))


def _outcome(taken: Any, message: str) -> Any:
    return ["taken", message] if taken else ["refused", refusal(message or "")]


def _sig(b: dict[str, Any]) -> str:
    if not b["builds"]:
        return "does not build"
    # an example's outcome and the rows it leaves in every table it changes (examples.left_rows): two tries that
    # take a write alike but store different rows behave differently
    core = {"examples": {k: [_outcome(v["taken"], v["message"]), v["set_up"], v.get("rows") or {}]
                         for k, v in b["examples"].items()},
            "writes": [o if o[0] == "taken" else ["refused", refusal(o[1])] for o in b["writes"]], "end": b["end"]}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def _differences(a: dict[str, Any], b: dict[str, Any], limit: int = 4) -> list[str]:
    if not (a["builds"] and b["builds"]):
        return ["builds" if a["builds"] else f"does not build: {a.get('problems', [])[:2]}",
                "builds" if b["builds"] else f"does not build: {b.get('problems', [])[:2]}"]
    out = []
    for k in a["examples"]:
        x, y = a["examples"][k], b["examples"].get(k)
        if y is None or _outcome(x["taken"], x["message"]) != _outcome(y["taken"], y["message"]):
            out.append(f"example {k}: {'taken ' + x['message'][:60] if x['taken'] else 'refused: ' + x['message'][:80]}"
                       f" / {y and ('taken ' + y['message'][:60] if y['taken'] else 'refused: ' + y['message'][:80])}")
        elif (x.get("rows") or {}) != (y.get("rows") or {}):
            xr, yr = x.get("rows") or {}, y.get("rows") or {}
            differ = sorted(t for t in set(xr) | set(yr) if xr.get(t) != yr.get(t))
            t = differ[0]
            only_x = [r for r in xr.get(t, []) if r not in yr.get(t, [])][:1]
            only_y = [r for r in yr.get(t, []) if r not in xr.get(t, [])][:1]
            out.append(f"example {k}: taken by both, leaving other rows in {', '.join(differ)}: "
                       f"{only_x[0][:120] if only_x else '(none)'} / {only_y[0][:120] if only_y else '(none)'}")
    for i, (x, y) in enumerate(zip(a["writes"], b["writes"], strict=False)):
        if (x if x[0] == "taken" else ["refused", refusal(x[1])]) != (y if y[0] == "taken" else ["refused", refusal(y[1])]):
            out.append(f"random write {i}: {x} / {y}")
    if a["end"] != b["end"]:
        out.append("the rows left at the end differ")
    return out[:limit] + ([f"… {len(out) - limit} more"] if len(out) > limit else [])


def _overlap_items(overlaps: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The overlaps found, one per table, column and changes, with how often and where; and a developer item for
    each: the changes' sentences should say which value the app keeps."""
    groups: dict[tuple[Any, ...], dict[str, Any]] = {}
    for o in overlaps:
        g = groups.setdefault((o["table"], o["column"], tuple(o["changes"])),
                              {"table": o["table"], "column": o["column"], "changes": o["changes"], "in": "do",
                               "times": 0, "same_value": True, "seen_in": []})
        g["times"] += 1
        g["same_value"] = g["same_value"] and o["same_value"]
        if len(g["seen_in"]) < 3:
            g["seen_in"].append(o["seen_in"])
    out = sorted(groups.values(), key=lambda g: (not any(w.startswith("fill ") for w in g["changes"]),
                                                 g["same_value"], g["table"], g["column"]))
    items = []
    for g in out:
        what = "the row's deletion" if g["column"] == "*" else f"{g['table']}.{g['column']}"
        seen = f"({g['times']} time(s), e.g. {g['seen_in'][0]})"
        fills = [w for w in g["changes"] if w.startswith("fill ")]
        if fills:  # a fill that does what a change does: the work runs twice, or the change finds it done
            others = [w for w in g["changes"] if w not in fills]
            values = "a different value" if not g["same_value"] else "the same value"
            items.append(f"the {fills[0]} and {', '.join(others)} both write {what} of one row in one write {seen}, "
                         f"with {values}: a change's work is its effects', and a fill fills only what its column's text "
                         "says the app fills, so compile the fill again (or say in the column's text what the app "
                         "fills)")
            continue
        values = "the same value" if g["same_value"] else \
            f"different values, and {g['changes'][-1]}'s is left because effects run by id"
        items.append(f"{', '.join(g['changes'])} all write {what} of one row in one write {seen}, with {values}: say "
                     "in their sentences which one the app keeps, or that one of them leaves it alone")
    return out, items


def shrink(full: Path, writes: list[str], rule: str, invariant: str, meta: dict[str, Any], now_local: str,
           seed: int, work: Path) -> list[str]:
    """The fewest writes, ending with the last of `writes`, after which `rule` is still broken; then that last
    write with as few of its columns as still break it."""
    def breaks(seq: list[str]) -> bool:
        copy_ = work / "shrink.db"
        shutil.copy(full, copy_)
        try:
            _, found = run_writes(copy_, seq, meta, now_local, seed, {rule: invariant})
            return any(f["write"] == len(seq) - 1 for f in found)
        finally:
            copy_.unlink(missing_ok=True)

    seq = list(writes)
    if not breaks(seq):
        return seq
    i = len(seq) - 2
    while i >= 0:
        trial = seq[:i] + seq[i + 1:]
        if breaks(trial):
            seq = trial
        i -= 1
    last = seq[-1]
    if last.upper().startswith("INSERT") and ") VALUES (" in last and last.endswith(")"):  # fewer columns
        head, _, rest = last.partition("(")
        cols, _, tail = rest.partition(") VALUES (")
        values = tail[:-1]
        names = [c.strip() for c in cols.split(",")]
        vals = _split_values(values)
        if len(names) == len(vals):
            k = 0
            while k < len(names) and len(names) > 1:
                fewer_n, fewer_v = names[:k] + names[k + 1:], vals[:k] + vals[k + 1:]
                candidate = f"{head}({', '.join(fewer_n)}) VALUES ({', '.join(fewer_v)})"
                if breaks(seq[:-1] + [candidate]):
                    names, vals, seq = fewer_n, fewer_v, seq[:-1] + [candidate]
                else:
                    k += 1
    return seq


def _split_values(text: str) -> list[str]:
    """A VALUES list split at its top-level commas."""
    parts, depth, buf = [], 0, []
    for t in sqltext.tokens(text):
        if t.text == "(":
            depth += 1
        elif t.text == ")":
            depth -= 1
        if t.text == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(t.text)
    if buf:
        parts.append("".join(buf).strip())
    return parts


def test(schema: StateSchema, art: dict[str, Any], examples: list[dict[str, Any]], *, zone: str,
         source_db: Path | str | None = None, n_random: int = 150, seed: int = SEED, now_local: str = ex.NOW_LOCAL,
         workers: int = 1, work: Path | None = None, pick: bool = True, only: set[str] | None = None,
         placeholder: bool = False) -> dict[str, Any]:
    """Test every item's tries; with `pick`, put each agreeing item's first try into its entry's sql (in `art`).
    With `only` (item ids), test those items' tries on their own examples and on random writes to their tables;
    with `placeholder`, an item with no try gets SQL that does nothing. Returns the report."""
    source = Path(source_db) if source_db is not None else None
    own = tempfile.TemporaryDirectory(prefix="exoapp_test_") if work is None else None
    root = Path(own.name if own else work)
    try:
        base, missing = baseline(art, placeholder)
        report: dict[str, Any] = {"version": schema.version, "schema_sha256": schema.sha256,
                                  "random": {"seed": seed, "writes": n_random, "now": now_local},
                                  "missing": missing, "items": {}, "checked_failures": [], "unchecked": [],
                                  "counterexamples": [], "effect_overlaps": [], "developer_items": [],
                                  "refused_by_another": [], "baseline": None}
        if missing:
            report["baseline"] = "an item that must have SQL has none; nothing was run"
            return report
        cur = ex.current(schema, examples)
        usable = [e for e in cur if e.get("check") != "wrong" and (not only or e["item"] in only)]
        tables = sorted({e["table"] for e in art["entries"] if e["id"] in only}) if only else None
        try:
            ref = _build(schema, base, root / "ref", source_db=source, zone=zone)
        except layer.BuildError as e:
            report["baseline"] = {"does not build": e.problems}
            return report
        writes = randomwrites.generate(schema, ref.meta, n_random, seed, tables)
        report["random"]["sample"] = writes[:5]
        jobs, keys = [], []
        for e in art["entries"]:
            if only and e["id"] not in only:
                continue
            key = f"{e['kind']} {e['id']}"
            distinct: list[dict[str, Any]] = []
            for t in compiling.valid_tries(e):
                if not any(compiling.same(t["sql"], d["sql"]) for d in distinct):
                    distinct.append(t)
            entry_report = {"tries": [t["n"] for t in e.get("tries") or []],
                            "valid": [t["n"] for t in compiling.valid_tries(e)],
                            "distinct": [t["n"] for t in distinct]}
            report["items"][key] = entry_report
            if e.get("choice"):
                entry_report["status"] = f"chosen: try {e['choice']['try']}"
                continue
            if not distinct:
                entry_report["status"] = "no valid try" if e.get("tries") else "no try"
                continue
            if len(distinct) == 1:
                entry_report["status"] = "agreed (the same SQL)"
                continue
            for t in distinct:
                variant = copy.deepcopy(base)
                v_entry = next(x for x in variant["entries"] if x["kind"] == e["kind"] and x["id"] == e["id"])
                v_entry["sql"] = t["sql"]
                jobs.append((schema, variant, usable, writes, source, zone, now_local, seed,
                             str(root / f"v{len(jobs)}")))
                keys.append((key, t["n"]))
        if workers > 1 and jobs:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(_behaviour_job, jobs))
        else:
            results = [_behaviour_job(j) for j in jobs]
        by_item: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for (key, n), b in zip(keys, results, strict=True):
            by_item.setdefault(key, []).append((n, b))
        for key, runs in by_item.items():
            sigs = {n: _sig(b) for n, b in runs}
            entry_report = report["items"][key]
            if len(set(sigs.values())) == 1:
                entry_report["status"] = "agreed (the same behaviour)"
            else:
                first_n, first = runs[0]
                entry_report["status"] = "diverged"
                entry_report["differences"] = {f"try {first_n} / try {n}": _differences(first, b)
                                               for n, b in runs[1:] if sigs[n] != sigs[first_n]}
        if pick:
            for e in art["entries"]:
                status = report["items"].get(f"{e['kind']} {e['id']}", {}).get("status", "")
                if status.startswith("agreed") and not e.get("choice"):
                    first = compiling.valid_tries(e)[0]
                    e["sql"], e["picked"] = first["sql"], {"try": first["n"], "why": status}
                elif status == "diverged" and e.get("picked") and not e.get("choice"):
                    # picked by an earlier test that took its tries to agree: now the developer chooses
                    report.setdefault("unpicked", []).append(f"{e['kind']} {e['id']}")
                    e["sql"], e["frozen"] = None, False
                    e.pop("picked", None)
        # the candidate: the picks, and for a diverged item its first valid try
        cand, _ = baseline(art, placeholder)
        try:
            built = _build(schema, cand, root / "cand", source_db=source, zone=zone, trace=True)
        except layer.BuildError as e:
            report["baseline"] = {"candidate does not build": e.problems}
            return report
        overlaps: list[dict[str, Any]] = []
        for e in usable:
            r = ex.run(built.empty, e, root, seed)
            overlaps += [{**o, "seen_in": e["id"]} for o in r.get("overlaps", [])]
            row = {"id": e["id"], "item": e["item"], "expect": e["expect"], "passed": r["passed"],
                   "problems": r["problems"], "set_up": r["set_up"], "refused_by": r.get("refused_by")}
            if e["expect"] == "refuse" and r["passed"] and r.get("refused_by") != e["item"]:
                # refused, as it should be, but by another check first: the rule's own check was not reached
                report["refused_by_another"].append({"id": e["id"], "item": e["item"], "refused_by": r["refused_by"]})
            if e.get("check") == "ok":
                report.setdefault("checked_passed", 0)
                if r["passed"]:
                    report["checked_passed"] += 1
                else:
                    report["checked_failures"].append(row)
            else:
                report["unchecked"].append(row)
        rules = {k: v for k, v in invariants(schema, cand).items() if not only or k in only}
        full = root / "cand_random.db"
        shutil.copy(built.full, full)
        _, found = run_writes(full, writes, built.meta, now_local, seed, rules, overlaps)
        report["effect_overlaps"], report["developer_items"] = _overlap_items(overlaps)
        # two changes that give one column a value: a hint only, as both rarely hold at once (the traced writes
        # above name each write where they do, as developer items)
        report["value_overlap_hints"] = [o["problem"] for o in layer.value_overlaps(compiled.tables(schema, cand))]
        seen = set()
        for f in found:
            if f["rule"] in seen:
                continue
            seen.add(f["rule"])
            small = shrink(built.full, writes[:f["write"] + 1], f["rule"], rules[f["rule"]], built.meta, now_local,
                           seed, root)
            report["counterexamples"].append({"rule": f["rule"], "writes": small, "rows": f["rows"],
                                              "found_at": f["write"]})
        return report
    finally:
        if own:
            own.cleanup()
