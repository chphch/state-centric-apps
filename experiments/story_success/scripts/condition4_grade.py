"""Condition 4's added checks (../README.md §조건 4, §채점 의 조건 4 줄): on top of story_grade.py's verdict, a run
of condition 4 fails when its end state breaks a State constraint the start did not break, or when it leaves out or
writes otherwise a write that condition 2's app makes itself on the reference change (the columns its Triggers and
declarations write, the rows its Triggers add or delete). Run on casablanca. psycopg (casablanca's python3).

    python3 -I scripts/condition4_grade.py reference --app APP --lock-dir DIR [--cids CID ...]
        condition 2's app on each reference change: the statements of checks.c12/rows.jsonl run through condition
        2's agent interface on a copy of its start, the queues drained, the end state read cell by cell; the app's
        writes kept in <app>/checks.c4/reference.jsonl (one row per request; a rerun adds the requests not there)
    python3 -I scripts/condition4_grade.py grade --app APP --runs DIR [--out FILE]
        every run under DIR (<tag>/<app>/c4, a folder per request and seed holding run.json and end/): one row per
        run with its new violations and its app-write problems, and `fails` (either is not empty)
    python3 -I scripts/condition4_grade.py smoke --app APP --lock-dir DIR
        the grader tried on the reference changes, run through condition 2's app and as they are through condition
        4's (smoke)
    python3 -I scripts/condition4_grade.py violation --app APP --sql SQL ... --expect RULE
        statements that break the constraint RULE, sent through condition 4's app, must fail the run with it

What counts as a write the app makes (app_writes): a column of app_columns.json (the state spec's columns set by
the app alone that a declaration names or a Trigger writes) and any other column a translated Trigger writes
(pgapp.trigger_written), less the columns the server writes outside the state spec (inputs/grading/
ignore_columns.json), which condition 4's server still writes. A time-like value (an ISO date and time) is compared
only for being there, since a run's time and the reference's differ, and so is a UUID (the app makes a new random one
on every run: ListenBrainz's playlist mbid) and a long run of random bytes (Immich's shared-link key); every other
value must be equal.

The constraint checks read condition 2's violation views (exoapp_sys.constraints, exoapp_sys.v_<rule>), which the
condition 4 start keeps, on a scratch copy of that start loaded with the run's end state and its clock at the runs'
moment; a violation is new when its constraint and row are not among the start's.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SS = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SS / "harness"))
import condition4  # noqa: E402
import endstate  # noqa: E402
import env  # noqa: E402
import pgapp  # noqa: E402
import story_grade  # noqa: E402

TIME_LIKE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
TOKEN = re.compile(r"^\\{1,2}x[0-9a-f]{32,}$", re.I)  # random bytes as the end state holds them (bytea hex)


class ClockedScratch(endstate.PgScratch):
    """A scratch copy whose app clock (exoapp_sys.clock) stands at the runs' moment, as each run's copy does, so a
    constraint that reads now() reads what the run's COMMIT would have."""

    def __init__(self, admin: str, start_db: str, base: str, moment: Any):
        super().__init__(admin, start_db, base)
        self.conn.execute("UPDATE exoapp_sys.clock SET frozen = %s", [moment])


def facts_moment(app: str):
    facts = json.loads((env.app_out(app) / "facts" / "table.json").read_text(encoding="utf-8"))
    return pgapp.local_moment(f"{facts['today']} {facts['time']}", facts["zone"])


def app_writes(cond: pgapp.Cond, app: str) -> dict[str, set[str]]:
    """The columns, per table under the grader's names, whose values condition 2's app writes itself (module
    docstring)."""
    cols: dict[str, set[str]] = {t: set(c) for t, c in pgapp.app_columns(cond.schema, cond.rules)["columns"].items()}
    for t, c in pgapp.trigger_written(cond.rules).items():
        cols.setdefault(t, set()).update(c)
    ignore = story_grade.leave_for(None, app)["columns"]
    return {t: c - ignore.get(t, set()) for t, c in cols.items() if c - ignore.get(t, set())}


def same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str) and any(rx.match(a) and rx.match(b) for rx in (TIME_LIKE, UUID, TOKEN)):
        return True
    return a == b


def app_part(cells: dict[str, Any], written: dict[str, set[str]]) -> dict[str, Any]:
    """Of an end state's cells, what concerns the app's writes: per table with such columns, the updated rows' changes
    to those columns, the added rows (their values of those columns, and the rest to pair them by), the deleted keys."""
    out: dict[str, Any] = {}
    for t, c in cells.items():
        w = written.get(t)
        if not w or not c.get("key"):
            continue
        updated = {k: {col: v[1] for col, v in cols.items() if col in w}
                   for k, cols in (c.get("updated") or {}).items()}
        updated = {k: v for k, v in updated.items() if v}
        added = {k: {"app": {col: v for col, v in r.items() if col in w},
                     "rest": {col: v for col, v in r.items() if col not in w and col not in c["key"]}}
                 for k, r in (c.get("added_rows") or {}).items()}
        part = {"updated": updated, "added": added, "deleted": list(c.get("deleted") or [])}
        if updated or added or part["deleted"]:
            out[t] = part
    return out


def likeness(ref_row: dict[str, Any], row: dict[str, Any]) -> tuple[int, int]:
    """How alike two added rows are: the values outside the key and the app's columns that are the same, then the
    app's columns' values that are."""
    rest = sum(1 for col, v in ref_row["rest"].items() if same(v, row["rest"].get(col)))
    app = sum(1 for col, v in ref_row["app"].items() if same(v, row["app"].get(col)))
    return rest, app


def problems(ref: dict[str, Any], run: dict[str, Any]) -> list[str]:
    """The app's writes on the reference change (`ref`, app_part of its end) that the run (`run`, app_part of its
    end) leaves out or writes otherwise. An added row is the reference's row when it has the same key, else when it
    holds the most values like the reference row's (likeness: a random key, as Immich's job ids, pairs nothing by
    key, and the run may have chosen other values for the user's columns, which the check SELECTs judge)."""
    out: list[str] = []
    for t, r in sorted(ref.items()):
        g = run.get(t) or {"updated": {}, "added": {}, "deleted": []}
        for k, cols in sorted(r["updated"].items()):
            got = g["updated"].get(k, {})
            for col, want in sorted(cols.items()):
                if col not in got:
                    out.append(f"{t} row {k}: the app writes {col}, the run does not")
                elif not same(want, got[col]):
                    out.append(f"{t} row {k}: the app writes {col} = {want!r}, the run {got[col]!r}")
        pool = dict(g["added"])
        for k, row in sorted(r["added"].items()):
            match = k if k in pool else max(sorted(pool), key=lambda ak: likeness(row, pool[ak]), default=None)
            if match is None:
                out.append(f"{t}: the app adds a row (key {k}), the run adds no other row there")
                continue
            got = pool.pop(match)["app"]
            for col, want in sorted(row["app"].items()):
                if not same(want, got.get(col)):
                    out.append(f"{t} added row {k}: the app writes {col} = {want!r}, the run {got.get(col)!r}")
        missing = sorted(set(r["deleted"]) - set(g["deleted"]))
        if missing:
            out.append(f"{t}: the app deletes row{'s' if len(missing) > 1 else ''} {', '.join(missing)}, the run "
                       "does not")
    return out


class Grader:
    def __init__(self, app: str):
        self.app = app
        self.c2 = pgapp.Cond(app, "c2")
        self.moment = facts_moment(app)
        self.written = app_writes(self.c2, app)
        self.out = env.app_out(app) / "checks.c4"
        self.out.mkdir(parents=True, exist_ok=True)

    # condition 2's app on the reference changes -------------------------------------------------------------------
    def reference(self, cids: list[str] | None, lock_dir: Path) -> int:
        """Copies of condition 2's start are made under its runs' copy lock (`lock_dir`, as condition4.py make)."""
        import capture  # noqa: PLC0415 - ../harness
        import common  # noqa: PLC0415 - ../harness
        start = condition4.c2_manifest(self.app)["start"]
        rows = {r["cid"]: r for r in story_grade.read_jsonl(env.app_out(self.app) / "checks.c12" / "rows.jsonl")}
        path = self.out / "reference.jsonl"
        done = {r["cid"] for r in story_grade.read_jsonl(path)}
        todo = [cid for cid in (cids or sorted(rows)) if cid not in done and rows[cid].get("statements")
                and rows[cid].get("action") != "ask"]
        if not todo:
            return 0
        grade_db = self.c2.db(f"c4ref{uuid.uuid4().hex[:6]}")
        with common.copy_lock(lock_dir):
            self.c2.copy(start, grade_db, [self.c2.person])
        hashes = capture.table_hashes(self.c2.cluster, grade_db, self.c2.base)
        reader = endstate.PgScratch(self.c2.cluster.admin, grade_db, self.c2.base)
        tmp = Path(tempfile.mkdtemp(prefix=f"ss_c4ref_{self.app}_"))
        try:
            for cid in todo:
                work = self.c2.db(f"c4w{uuid.uuid4().hex[:6]}")
                with common.copy_lock(lock_dir):
                    self.c2.copy(start, work, [self.c2.person])
                try:
                    _, error = pgapp.run_statements(self.c2, work, rows[cid]["statements"], self.moment)
                    row: dict[str, Any] = {"cid": cid}
                    if error is not None:
                        row["error"] = error[:500]
                    else:
                        pgapp.drain(self.c2, work, self.moment)
                        end = tmp / cid / "end"
                        capture.capture(self.c2.cluster, work, self.c2.base, hashes, end)
                        ev = reader.evaluate(end, [])
                        cells = ev.get("cells") or {}
                        row["app"] = app_part({t: cells[t] for t in ev["diff"] if t in cells}, self.written)
                finally:
                    self.c2.cluster.drop(work)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, default=str) + "\n")
        finally:
            reader.close()
            self.c2.cluster.drop(grade_db)
        return len(todo)

    # condition 4's runs ------------------------------------------------------------------------------------------
    def grade(self, runs: Path, out: Path) -> int:
        refs = {r["cid"]: r for r in story_grade.read_jsonl(self.out / "reference.jsonl")}
        start = condition4.start_name(self.app)
        admin = self.c2.cluster.admin
        scratch = ClockedScratch(admin, start, self.c2.base, self.moment)
        unchanged = Path(tempfile.mkdtemp(prefix="ss_c4_unchanged_"))
        n = 0
        try:
            with scratch.conn.cursor() as cur:
                views = cur.execute("SELECT id, view FROM exoapp_sys.constraints ORDER BY id").fetchall()
            sqls = [f"SELECT ident::text FROM {v}" for _, v in views]
            (unchanged / "rows").mkdir()
            (unchanged / "tables.json").write_text(json.dumps({"changed": []}))
            before = scratch.evaluate(unchanged, sqls)
            if any(before["errors"]):
                raise SystemExit(f"a violation view fails on the start: {before['errors']}")
            v0 = {rid: {r[0] for r in rows} for (rid, _), rows in zip(views, before["rows"])}
            with open(out, "w", encoding="utf-8") as f:
                for run_json in sorted(runs.glob("*/seed*/run.json")):
                    d = run_json.parent
                    cid = d.parent.name
                    ev = scratch.evaluate(d / "end", sqls)
                    new = {rid: sorted({r[0] for r in rows} - v0[rid]) for (rid, _), rows in zip(views, ev["rows"])
                           if rows is not None and {r[0] for r in rows} - v0[rid]}
                    failed = [views[i][0] for i, e in enumerate(ev["errors"]) if e]
                    cells = ev.get("cells") or {}
                    mine = app_part({t: cells[t] for t in ev["diff"] if t in cells}, self.written)
                    ref = refs.get(cid)
                    if ref is None:
                        app_problems = None  # an ask request, or no reference row: nothing the app writes to compare
                    elif "error" in ref:
                        app_problems = [f"the reference change fails on condition 2's app: {ref['error'][:200]}"]
                    else:
                        app_problems = problems(ref["app"], mine)
                    row = {"cid": cid, "seed": d.name, "violations": new, "view_errors": failed,
                           "app_writes": app_problems,
                           "fails": bool(new) or bool(app_problems)}
                    f.write(json.dumps(row) + "\n")
                    n += 1
        finally:
            scratch.close()
            shutil.rmtree(unchanged, ignore_errors=True)
        return n


def smoke(g: Grader, lock_dir: Path) -> dict[str, Any]:
    """The grader tried before any run (principle 4), on every request with a reference change, run twice as a run
    of condition 4 would leave it: through condition 2's app, which makes every write its Triggers make (all of these
    must pass), and as it is through condition 4's app, where no Trigger fires (a change condition 4's app refuses
    is listed with what failed it; one it refuses that this grader passes changes nothing that a declaration or
    Trigger writes differently from the reference, and is listed too: its end state is the start, which the check
    SELECTs of a change request fail)."""
    import capture  # noqa: PLC0415 - ../harness
    import common  # noqa: PLC0415 - ../harness
    refs = [r for r in story_grade.read_jsonl(g.out / "reference.jsonl") if "app" in r]
    rows = {r["cid"]: r for r in story_grade.read_jsonl(env.app_out(g.app) / "checks.c12" / "rows.jsonl")}
    cids = [r["cid"] for r in refs]
    sides = {"c2": (condition4.c2_manifest(g.app)["start"], lock_dir), "c4": (condition4.start_name(g.app), None)}
    root = Path(tempfile.mkdtemp(prefix=f"ss_c4_smoke_{g.app}_"))
    hashes_db = g.c2.db(f"c4h{uuid.uuid4().hex[:6]}")
    g.c2.copy(sides["c4"][0], hashes_db, [g.c2.person])
    hashes = capture.table_hashes(g.c2.cluster, hashes_db, g.c2.base)  # the two starts hold the same rows
    g.c2.cluster.drop(hashes_db)
    refused: dict[str, str] = {}
    for side, (start, lock) in sides.items():
        for cid in cids:
            work = g.c2.db(f"c4s{uuid.uuid4().hex[:6]}")
            if lock is not None:
                with common.copy_lock(lock):
                    g.c2.copy(start, work, [g.c2.person])
            else:
                g.c2.copy(start, work, [g.c2.person])
            try:
                _, error = pgapp.run_statements(g.c2, work, rows[cid]["statements"], g.moment)
                if error is not None:
                    refused[f"{side} {cid}"] = error[:300]
                pgapp.drain(g.c2, work, g.moment)
                d = root / side / cid / "seed0"
                capture.capture(g.c2.cluster, work, g.c2.base, hashes, d / "end")
                (d / "run.json").write_text("{}")
            finally:
                g.c2.cluster.drop(work)
    got = {}
    for side in sides:
        g.grade(root / side, root / f"{side}.jsonl")
        got[side] = {r["cid"]: r for r in story_grade.read_jsonl(root / f"{side}.jsonl")}
    wrong = [f"c2 {c}" for c in cids if got["c2"][c]["fails"] or got["c2"][c]["view_errors"]] + \
        [f"c2 {c} refused" for c in cids if f"c2 {c}" in refused] + \
        [f"c4 {c} view errors" for c in cids if got["c4"][c]["view_errors"]]
    shutil.rmtree(root, ignore_errors=True)
    return {"requests": len(cids), "wrong": wrong, "ok": not wrong,
            "c4_refused_passing": {c: refused[f"c4 {c}"] for c in cids
                                   if f"c4 {c}" in refused and not got["c4"][c]["fails"]},
            "c4_fails": {c: got["c4"][c]["app_writes"] or got["c4"][c]["violations"] for c in cids
                         if got["c4"][c]["fails"]},
            "c4_refused": [c for c in cids if f"c4 {c}" in refused],
            "c2_rows": {c: got["c2"][c] for c in cids if got["c2"][c]["fails"]}}


def violation(g: Grader, statements: list[str], expect: str) -> dict[str, Any]:
    """The constraint half of the grader tried (principle 4): `statements` sent through condition 4's app, which
    accepts them, must leave an end state the grader fails with a new violation of `expect`."""
    import capture  # noqa: PLC0415 - ../harness
    start = condition4.start_name(g.app)
    root = Path(tempfile.mkdtemp(prefix=f"ss_c4_violation_{g.app}_"))
    hashes_db = g.c2.db(f"c4h{uuid.uuid4().hex[:6]}")
    g.c2.copy(start, hashes_db, [g.c2.person])
    hashes = capture.table_hashes(g.c2.cluster, hashes_db, g.c2.base)
    g.c2.cluster.drop(hashes_db)
    work = g.c2.db(f"c4v{uuid.uuid4().hex[:6]}")
    g.c2.copy(start, work, [g.c2.person])
    try:
        _, error = pgapp.run_statements(g.c2, work, statements, g.moment)
        d = root / "probe" / "seed0"
        capture.capture(g.c2.cluster, work, g.c2.base, hashes, d / "end")
        (d / "run.json").write_text("{}")
    finally:
        g.c2.cluster.drop(work)
    g.grade(root, root / "graded.jsonl")
    row = story_grade.read_jsonl(root / "graded.jsonl")[0]
    shutil.rmtree(root, ignore_errors=True)
    return {"refused": error, "row": row, "ok": error is None and expect in row["violations"] and row["fails"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rf = sub.add_parser("reference")
    rf.add_argument("--app", required=True, choices=env.APPS)
    rf.add_argument("--cids", nargs="*")
    rf.add_argument("--lock-dir", required=True, type=Path,
                    help="the running tag's <app>/c2 folder, whose copy lock condition 2's runs take")
    gr = sub.add_parser("grade")
    gr.add_argument("--app", required=True, choices=env.APPS)
    gr.add_argument("--runs", required=True, type=Path)
    gr.add_argument("--out", type=Path)
    sm = sub.add_parser("smoke")
    sm.add_argument("--app", required=True, choices=env.APPS)
    sm.add_argument("--lock-dir", required=True, type=Path,
                    help="the running tag's <app>/c2 folder, whose copy lock condition 2's runs take")
    vi = sub.add_parser("violation")
    vi.add_argument("--app", required=True, choices=env.APPS)
    vi.add_argument("--sql", required=True, nargs="+")
    vi.add_argument("--expect", required=True, help="the constraint id the statements break")
    a = ap.parse_args()
    g = Grader(a.app)
    if a.cmd == "reference":
        print(f"{a.app}: {g.reference(a.cids, a.lock_dir)} reference changes run on condition 2's app")
    elif a.cmd == "violation":
        print(json.dumps(violation(g, a.sql, a.expect), indent=1, default=str))
    elif a.cmd == "smoke":
        print(json.dumps(smoke(g, a.lock_dir), indent=1, default=str))
    else:
        out = a.out or g.out / "runs.jsonl"
        print(f"{a.app}: {g.grade(a.runs, out)} runs graded into {out}")


if __name__ == "__main__":
    main()
