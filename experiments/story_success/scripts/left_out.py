"""Requests a rule of ../README.md leaves out of every condition, added by hand decision to requests/left_out.jsonl in
the form scripts/requests.py assemble reads ({"cid", "request_sha256": the request's key, "rule", "reason"}), and the
request set assembled again with them. Run it on casablanca, where the request set is.

    python3 -I scripts/left_out.py add  --app wger --rule device_only --reason "..." U1-266 U1-267
    python3 -I scripts/left_out.py drop --app wger --reason "..." U1-006     a row taken back (left_out.dropped.jsonl)

`add` refuses a request not in the request set or already left out, appends one row a request, runs
`scripts/requests.py <app> assemble`, and checks that the new request set differs from the one before only in those
requests' "excluded" and "exclude_reason" (the set before is kept beside it, request_set.before-<time>.jsonl); if it
differs in anything else, the set before is put back and it stops. The rule names are outside.py's RULES and those
below, each one a line of ../README.md: §사실의 표·요청·기대 결과 (catalogue, not_in_facts, sitewide), §채점
(checks_misjudge).
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import env  # noqa: E402
import outside  # noqa: E402

RULES = {**outside.RULES,
         "catalogue": "its expected answer counts or lists rows of a catalogue the app ships, which the facts do not "
                      "hold all of, and the three conditions' starts hold different catalogues",
         "not_in_facts": "its expected result needs data the facts table does not give",
         "sitewide": "its expected result relies on a result worked out over many other users' records, which "
                     "cannot be put into every condition in the same shape",
         "checks_misjudge": "its check SELECTs cannot be made to judge its end states rightly"}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def add(app: str, rule: str, reason: str, cids: list[str]) -> None:
    req = env.app_out(app) / "requests"
    rows = {r["cid"]: r for r in read_jsonl(req / "request_set.jsonl")}
    have = {r["cid"] for r in read_jsonl(req / "left_out.jsonl")}
    unknown = [c for c in cids if c not in rows]
    again = [c for c in cids if c in have or rows.get(c, {}).get("excluded")]
    if unknown or again:
        raise SystemExit(f"not in the request set: {unknown}; already left out: {again}")
    added = [{"cid": c, "request_sha256": outside.request_key(rows[c]), "rule": RULES[rule],
              "reason": f"{reason} (README.md; scripts/left_out.py)"} for c in cids]
    change(app, cids, lambda kept: kept + added, excluded=True)
    print(f"left out {len(cids)} ({rule}): {', '.join(cids)}")


def drop(app: str, reason: str, cids: list[str]) -> None:
    """Rows taken out of left_out.jsonl again, kept with the reason in left_out.dropped.jsonl: a decision that came
    from a step done again (the check SELECTs of starts made again)."""
    req = env.app_out(app) / "requests"
    rows = read_jsonl(req / "left_out.jsonl")
    gone = [r for r in rows if r["cid"] in cids]
    if sorted(r["cid"] for r in gone) != sorted(cids):
        raise SystemExit(f"not in left_out.jsonl: {sorted(set(cids) - {r['cid'] for r in gone})}")
    change(app, cids, lambda kept: [r for r in kept if r["cid"] not in cids], excluded=False)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    with open(req / "left_out.dropped.jsonl", "a", encoding="utf-8") as f:
        for r in gone:
            f.write(json.dumps({**r, "dropped": stamp, "why_dropped": reason}, ensure_ascii=False) + "\n")
    print(f"taken back {len(cids)}: {', '.join(cids)}")


def change(app: str, cids: list[str], edit, excluded: bool) -> None:
    """left_out.jsonl rewritten by `edit`, the request set assembled again, and checked to differ from the one before
    only in those requests' "excluded" (now `excluded`) and "exclude_reason"; otherwise everything is put back."""
    req = env.app_out(app) / "requests"
    current = req / "request_set.jsonl"
    rows = {r["cid"]: r for r in read_jsonl(current)}
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    before = req / f"request_set.before-{stamp}.jsonl"
    shutil.copyfile(current, before)
    outputs = [req / "excluded.jsonl", req / "judge" / "request_set.jsonl"]  # what assemble writes besides the set
    saved = {p: p.read_bytes() for p in outputs if p.exists()}
    left = req / "left_out.jsonl"
    kept = left.read_text(encoding="utf-8") if left.exists() else ""
    rows_now = edit(read_jsonl(left))
    left.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows_now), encoding="utf-8")
    got = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent / "requests.py"), app, "assemble"],
                         capture_output=True, text=True)
    print(got.stdout[-2000:], got.stderr[-2000:], sep="\n")
    after = {r["cid"]: r for r in read_jsonl(current)}
    problems = [] if got.returncode == 0 else [f"requests.py assemble exited {got.returncode}"]
    for cid in sorted(set(rows) | set(after)):
        a, b = rows.get(cid), after.get(cid)
        if a is None or b is None:
            problems.append(f"{cid} is only in the set {'after' if a is None else 'before'}")
            continue
        changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        if cid in cids:
            if changed != ["exclude_reason", "excluded"] or bool(b["excluded"]) != excluded:
                problems.append(f"{cid} changed {changed}, excluded {b.get('excluded')}")
        elif changed:
            problems.append(f"{cid}, not named, changed {changed}")
    if problems:
        left.write_text(kept, encoding="utf-8")
        shutil.copyfile(before, current)
        for p, data in saved.items():
            p.write_bytes(data)
        raise SystemExit("put back the request set and left_out.jsonl before: " + "; ".join(problems[:20]))
    live = sum(1 for r in after.values() if not r.get("excluded"))
    print(f"the request set has {live} live requests (before: {before.name})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    s = sub.add_parser("add")
    s.add_argument("--app", required=True)
    s.add_argument("--rule", required=True, choices=sorted(RULES))
    s.add_argument("--reason", required=True)
    s.add_argument("cids", nargs="+")
    d = sub.add_parser("drop")
    d.add_argument("--app", required=True)
    d.add_argument("--reason", required=True)
    d.add_argument("cids", nargs="+")
    a = ap.parse_args()
    if a.step == "add":
        add(a.app, a.rule, a.reason, a.cids)
    else:
        drop(a.app, a.reason, a.cids)


if __name__ == "__main__":
    main()
