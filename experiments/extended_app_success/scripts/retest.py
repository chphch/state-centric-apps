"""The test after `choose`, run on casablanca: the same test as exoapp/cli.py `test`, without running again the items
whose result the choice cannot change (notes/track_f.md).

    python3 -I experiments/extended_app_success/scripts/retest.py <schema.md> --zone Z --workers N --placeholder
            [--mode off|tables|all]

What the full test spends its time on is the variant runs of the items whose tries are not the same SQL: each try
is run, with the rest of the artifact as the baseline has it, on every example and on the 150 random writes, to see
whether the tries behave alike. `choose` changes the SQL of the items it picks a try other than the first valid one
for, so the baseline changes, and a variant run of an item the change can reach may come out differently. Only the
items it cannot reach keep their report entry from the previous full report (`<stem>.test.json`, read before it is
overwritten), and the rest of the report is made as the full test makes it, from the same random writes (the writes
are drawn over every table, so they are the full test's; `test --only` draws them over the named items' tables and
reports on those items only, which is not the full test's report).

    off      the full test (no entry kept)
    tables   an item whose variant runs a change can reach is run again; the others keep their entry. A change reaches
             the tables its SQL (before and after) names and the table of the item, then every item that is on a
             reached table or whose tries name one, then the tables those name, and the tables a write links to, until
             nothing is added. With no change at all (every choice is the first valid try) nothing is reached.
    all      every item that agreed before keeps its entry, reached or not. Not proven: a changed SQL could make two
             tries of an item behave differently that behaved alike before (the full test would then report it).

The report is the full test's JSON, written to the same place, the artifact saved with its picks as the full test
saves it; how the entries were kept is written to `<stem>.retest.json`.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import copy
import hashlib
import json
import os
import pickle
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

EXP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXP / "shared"))
import exoapp_additions  # noqa: E402,F401  (what the apps after Tasks.org need, as shared/exoapp_additions.py main)
from exoapp import compiled, compiling, examples, layer, randomwrites, runtime, testing  # noqa: E402
from exoapp.schema import load, stem  # noqa: E402

JOBTIMES: Path | None = None  # where DedupPool keeps how long each job took, for the order of the next test


def _timed(fn: Any, job: Any) -> tuple[Any, float]:
    t0 = time.time()
    result = fn(job)
    return result, time.time() - t0


class DedupPool:
    """Stands in for ProcessPoolExecutor in testing.test (its `map` of the variant jobs), with the two changes that
    leave every result as it was (notes/track_f.md): a job whose artifact is another job's runs once, and the longest
    jobs start first. A job is a variant: the baseline with one item's SQL swapped for one of its tries. It is a pure
    function of the artifact, the examples, the writes and the seed, which are the same in every job of one test, so
    two jobs with the same SQL in every entry give the same result (the first valid try of an item whose baseline is
    that try is the baseline itself, so those jobs of all such items are one); its work folder is its own, and the
    outcome does not depend on the order or the process it ran in."""

    def __init__(self, max_workers: int):
        self.pool = cf.ProcessPoolExecutor(max_workers=max_workers)

    def __enter__(self) -> "DedupPool":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.pool.shutdown()

    @staticmethod
    def _names(jobs: list[Any]) -> list[str]:
        """Each job's name: the item whose SQL it swaps and a hash of that SQL, or "baseline" when it swaps none."""
        sqls = [[json.dumps(e.get("sql"), sort_keys=True) for e in j[1]["entries"]] for j in jobs]
        base = [Counter(col).most_common(1)[0][0] for col in zip(*sqls, strict=True)] if sqls else []
        names = []
        for j, row in zip(jobs, sqls, strict=True):
            diff = [i for i, (a, b) in enumerate(zip(row, base, strict=True)) if a != b]
            if not diff:
                names.append("baseline")
                continue
            e = j[1]["entries"][diff[0]]
            names.append(f"{_key(e)}|{hashlib.sha256(row[diff[0]].encode()).hexdigest()[:8]}|{len(row[diff[0]])}")
        return names

    def map(self, fn: Any, jobs: Any) -> list[Any]:
        jobs = list(jobs)
        sigs = [hashlib.sha256(json.dumps([[e["kind"], e["id"], e.get("sql")] for e in j[1]["entries"]],
                                          sort_keys=True).encode()).hexdigest() for j in jobs]
        first: dict[str, int] = {}
        for i, sig in enumerate(sigs):
            first.setdefault(sig, i)
        names = self._names(jobs) if len(jobs) > 2 else ["?"] * len(jobs)
        old = json.loads(JOBTIMES.read_text()) if JOBTIMES is not None and JOBTIMES.exists() else {}

        def expected(i: int) -> float:  # the time it took last time; else the size of the SQL it swaps
            if names[i] in old:
                return 1e9 + old[names[i]]
            return float(names[i].rsplit("|", 1)[-1]) if "|" in names[i] else 0.0

        order = sorted(first.values(), key=lambda i: (names[i] != "baseline", -expected(i)))
        futures = {i: self.pool.submit(_timed, fn, jobs[i]) for i in order}
        done = {i: f.result() for i, f in futures.items()}
        if JOBTIMES is not None:
            JOBTIMES.write_text(json.dumps({names[i]: round(done[i][1], 1) for i in order}, indent=1, sort_keys=True)
                                + "\n")
        return [done[first[sig]][0] for sig in sigs]


# ── the faster test (notes/track_g.md): per-layer facts read once instead of through a new connection each time ──────
# Profile (track_g): about 65% of a job is SQLite time, of which most is every new connection parsing the layer's whole
# schema (its triggers and views) before its first statement; the Python SQL functions are under 1%. Two of the
# connections per example only ask something that cannot change inside one built layer: examples.run reads the layer's
# meta table twice (runtime.read_meta) and asks twice whether the layer is traced (layer.trace_overlaps, which answers
# [] when it has no trace table). Every file of one built layer (empty.db, its copies, the example copies) sits in the
# work folder testing._build made, was copied from empty.db, and an agent's statement can neither write the meta table
# nor create a table, so the folder's answer is the answer. Nothing is shared between folders or processes, and a
# folder built again is registered again.
_LAYERS: dict[str, tuple[bytes, bool]] = {}


def install_fast() -> None:
    build, read_meta, trace_overlaps = testing._build, runtime.read_meta, layer.trace_overlaps

    def folder(path: Any) -> str | None:
        d = os.path.dirname(os.path.realpath(path))
        return d if d in _LAYERS else None

    def fast_build(schema: Any, art: Any, work: Any, **kw: Any) -> Any:
        _LAYERS.pop(os.path.realpath(work), None)
        built = build(schema, art, work, **kw)
        con = sqlite3.connect(built.empty)
        try:
            traced = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (layer.TRACE,)).fetchone() is not None
        finally:
            con.close()
        _LAYERS[os.path.realpath(work)] = (pickle.dumps(built.meta), traced)
        return built

    def fast_read_meta(path: Any) -> Any:
        d = folder(path)
        return pickle.loads(_LAYERS[d][0]) if d is not None else read_meta(path)

    def fast_trace_overlaps(path: Any, clear: bool = True) -> Any:
        d = folder(path)
        return [] if d is not None and not _LAYERS[d][1] else trace_overlaps(path, clear)

    testing._build, runtime.read_meta, layer.trace_overlaps = fast_build, fast_read_meta, fast_trace_overlaps


KEPT = {"try": 0, "note": "retest.py: the entry is kept from the previous report"}  # read by testing.test only
BEHAVIOUR = "agreed (the same behaviour)"


def _key(e: dict[str, Any]) -> str:
    return f"{e['kind']} {e['id']}"


def _sql_of(e: dict[str, Any]) -> Any:
    """The SQL the baseline uses for the entry now: its own, else its first valid try's, else none (a placeholder)."""
    if e.get("sql") is not None:
        return e["sql"]
    tries = compiling.valid_tries(e)
    return tries[0]["sql"] if tries else None


def _before(e: dict[str, Any], status: str | None) -> Any:
    """The SQL the baseline of the previous test used for the entry. That test left no choice: an entry it found
    diverged had no SQL (its first valid try), an agreed or already chosen one had the SQL it has now."""
    if status is not None and (status.startswith("agreed") or status.startswith("chosen")):
        return _sql_of(e)
    tries = compiling.valid_tries(e)
    return tries[0]["sql"] if tries else None


def mentioned(text: str, names: list[str]) -> set[str]:
    return {n for n in names if re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", text, re.IGNORECASE)}


def changes(art: dict[str, Any], prev: dict[str, Any]) -> list[dict[str, Any]]:
    """The entries whose baseline SQL is not what the previous test's baseline used."""
    out = []
    for e in art["entries"]:
        p = prev["items"].get(_key(e))
        old, new = _before(e, p.get("status") if p else None), _sql_of(e)
        if p is None or not compiling.same(old, new):
            out.append({"entry": e, "old": old, "new": new})
    return out


def comparable(art: dict[str, Any], prev: dict[str, Any], schema: Any, args: argparse.Namespace) -> str | None:
    """Why the previous report cannot stand for the entries it keeps, or None."""
    if prev.get("schema_sha256") != schema.sha256:
        return "the previous report is of another schema"
    r = prev.get("random") or {}
    if (r.get("seed"), r.get("writes")) != (args.seed, args.random):
        return "the previous report used other random writes"
    if prev.get("missing") or prev.get("baseline") is not None:
        return "the previous report ran nothing"
    if list(prev["items"]) != [_key(e) for e in art["entries"]]:
        return "the previous report has other items"
    for e in art["entries"]:
        p = prev["items"][_key(e)]
        distinct: list[dict[str, Any]] = []
        for t in compiling.valid_tries(e):
            if not any(compiling.same(t["sql"], d["sql"]) for d in distinct):
                distinct.append(t)
        if (p["tries"], p["valid"], p["distinct"]) != ([t["n"] for t in e.get("tries") or []],
                                                       [t["n"] for t in compiling.valid_tries(e)],
                                                       [t["n"] for t in distinct]):
            return f"the tries of {_key(e)} are not those of the previous report"
    return None


def reached_items(schema: Any, art: dict[str, Any], moved: list[dict[str, Any]], links: set[tuple[str, str]]
                  ) -> tuple[set[str], set[str]]:
    """The tables a change reaches and the items whose variant runs it can change (the closure in the module text)."""
    names = [t.name for t in schema.tables] + [n for n in (art.get("other_tables") or {})]
    names = sorted(set(names) | {e["table"] for e in art["entries"]})

    def tables_of(e: dict[str, Any]) -> set[str]:
        sqls = [e.get("sql")] + [t.get("sql") for t in compiling.valid_tries(e)]
        return {e["table"]} | mentioned(json.dumps(sqls), names)

    reach: set[str] = set()
    for m in moved:
        e = m["entry"]
        reach |= {e["table"]} | mentioned(json.dumps([m["old"], m["new"]]), names)
    if not reach:
        return set(), set()
    mine = {_key(e): tables_of(e) for e in art["entries"]}
    items: set[str] = set()
    grew = True
    while grew:
        grew = False
        for a, b in links:
            if (a in reach) != (b in reach):
                reach |= {a, b}
                grew = True
        for k, ts in mine.items():
            if k not in items and ts & reach:
                items.add(k)
                if not ts <= reach:
                    reach |= ts
                    grew = True
    return reach, items


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("schema")
    ap.add_argument("--zone", required=True)
    ap.add_argument("--random", type=int, default=150)
    ap.add_argument("--seed", type=int, default=testing.SEED)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--placeholder", action="store_true")
    ap.add_argument("--mode", choices=("off", "tables", "all"), default="tables")
    ap.add_argument("--prev", help="the previous full report (default: the report's own place)")
    ap.add_argument("--report", help="where to write the report (default: beside the schema)")
    ap.add_argument("--no-dedupe", action="store_true", help="the jobs as testing.test runs them (to compare)")
    ap.add_argument("--no-fast", action="store_true", help="without install_fast (to compare); STORY_RETEST_FAST=0 too")
    ap.add_argument("--select-only", action="store_true", help="print which entries would be kept and run nothing")
    args = ap.parse_args(argv)

    schema = load(args.schema)
    base = schema.path.parent
    path = base / f"{stem(schema)}.compiled.json"
    out = Path(args.report) if args.report else base / f"{stem(schema)}.test.json"
    prev_path = Path(args.prev) if args.prev else out
    art = compiled.load(path)
    rows = examples.load(base / f"{stem(schema)}.examples.jsonl")
    note: dict[str, Any] = {"mode": args.mode}

    kept: dict[str, dict[str, Any]] = {}
    prev = json.loads(prev_path.read_text(encoding="utf-8")) if args.mode != "off" and prev_path.exists() else None
    if args.mode == "off":
        note["why"] = "off"
    elif prev is None:
        note["why"] = "no previous report"
    elif (why := comparable(art, prev, schema, args)) is not None:
        note["why"] = why
    else:
        moved = changes(art, prev)
        note["changed"] = [_key(m["entry"]) for m in moved]
        if args.mode == "tables":
            import shutil  # noqa: PLC0415
            ref_art, _ = testing.baseline(art, args.placeholder)
            try:
                built = testing._build(schema, ref_art, Path(base / ".retest_ref"), source_db=None, zone=args.zone)
            except layer.BuildError as e:  # the full test reports this; nothing is kept
                note["why"] = f"the baseline does not build ({len(e.problems)} problems)"
                kept_all_off = True
            else:
                kept_all_off = False
                links = {(a, b) for (a, _c), (b, _k) in randomwrites.Writer(schema, built.meta).links.items()}
            shutil.rmtree(base / ".retest_ref", ignore_errors=True)
            if kept_all_off:
                items = {_key(e) for e in art["entries"]}
            else:
                reach, items = reached_items(schema, art, moved, links)
                note["reached_tables"] = sorted(reach)
        else:
            items = set()
        for e in art["entries"]:
            k = _key(e)
            if prev["items"][k].get("status") == BEHAVIOUR and k not in items and not e.get("choice"):
                kept[k] = prev["items"][k]
        note["kept"] = len(kept)

    if args.select_only:
        print(json.dumps(note, indent=1))
        return 0
    if not args.no_fast and os.environ.get("STORY_RETEST_FAST", "1") != "0":
        install_fast()
    global JOBTIMES
    JOBTIMES = base / f"{stem(schema)}.jobtimes.json"
    if not args.no_dedupe:
        testing.ProcessPoolExecutor = DedupPool
    for e in art["entries"]:
        if _key(e) in kept:
            e["choice"] = copy.deepcopy(KEPT)  # testing.test leaves an entry with a choice alone
    report = testing.test(schema, art, rows, zone=args.zone, source_db=None, n_random=args.random, seed=args.seed,
                          workers=args.workers, pick=True, only=None, placeholder=args.placeholder)
    for e in art["entries"]:
        if e.get("choice") == KEPT:
            e.pop("choice")
    for k, entry in kept.items():
        report["items"][k] = entry
    compiled.save(art, path)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    (base / f"{stem(schema)}.retest.json").write_text(json.dumps(note, indent=1) + "\n", encoding="utf-8")
    statuses: dict[str, int] = {}
    for item in report["items"].values():
        s = item.get("status", "?").split(" (")[0].split(":")[0]
        statuses[s] = statuses.get(s, 0) + 1
    print(json.dumps({"report": str(out), "items": statuses,
                      "diverged": [k for k, v in report["items"].items() if v.get("status") == "diverged"],
                      "checked_failures": len(report["checked_failures"]),
                      "counterexamples": len(report["counterexamples"]),
                      "developer_items": report.get("developer_items", []), "missing": report["missing"],
                      "baseline": report["baseline"], "retest": note}, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
