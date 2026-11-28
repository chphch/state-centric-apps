# /// script
# requires-python = ">=3.11"
# dependencies = ["sqlglot==30.23.0"]
# ///
"""The answer SQL and check SELECTs on the version the agent runs on (../README.md §초기 상태와 요청, 정답 SQL 과 확인
SELECT): hypothesis 3's materials.py (../h3/scripts/materials.py) run on a version of this experiment, with its
request set (track A's) and its one initial state. Its request-by-request method is imported unchanged (one(): the
frozen ../../conversion/tasksorg/groups.py group() at EFFORT xhigh, a second call that does not see the first before a
request is skipped as having no place, CANNOT_HOLD = 2, then each change request's checks tried on end states written
and labelled by two calls at high, rewritten once when they misjudge one). Only the words are this app's.

    python3 -I materials.py frame <version>                 # version.json: the items the grader counts
    uv run materials.py checks <version> [--workers 6] [--only CID ...]
    python3 -I materials.py assemble <version>               # <version>/request_set.jsonl, once reviews are decided

(uv run: groups.py reads SQL with sqlglot.)

frame: one call at FRAME_EFFORT (high, as hypothesis 3's) reads the version's table docs and names where it keeps
the unit the person sees (the app's items: for a to-do app the to-dos): the table, the column that names one, and
the column that holds the key of another item it sits under. An answer naming a table or column the version does not
have is asked again with why (FRAME_TRIES); a parent that does not name another item of the same table is dropped
(hypothesis 3's write_frame). Writes <version>/version.json (version_dir.manifest) and frame.json.

checks: every request of track A's set that is not excluded, S and X alike (an X request's state part is graded as any
request's; its outside part is calls.py's). The system prompt is groups.SYSTEM, which is Tasks.org's, formatted with
the version's name and table docs, with two edits (SYSTEM_EDITS) where it states facts of the Tasks.org 15.13 port
that the version need not keep: that the tables leave out deleted tasks, and the app's default order of to-dos. The
end-state prompts take the app's kind of app in place of "child-feeding app". Writes, in <version>/materials/,
checks.jsonl (the rows appframe.checks_for and grading read), skipped.jsonl (requests both calls found no place for, and by
hand those whose write the version's compiled SQL refuses: they count as failures, README.md), review.jsonl (statements that do not give the expected values, checks that still
misjudge an end state, end states the two calls label differently), outcomes.jsonl and resumes by request.

assemble: review.jsonl's rows wait for a decision in materials/review_decisions.jsonl ({"cid", "decision": "keep" or
"leave out", "why"}); a kept row whose expected result the version refuses to write has a hand row in skipped.jsonl
and counts as a failure; "leave out" leaves the request out of the measurement on this version (hypothesis 3's rule:
checks that cannot be made to judge right leave the request out). Writes <version>/request_set.jsonl: track A's rows,
with "excluded" and "exclude_reason" set for those and for X requests calls.py's review left out
(calls/review_decisions.jsonl), which the run spec names (launch.py spec --requests). Refuses while a review row has
no decision, a request has no row in checks, skipped or review, or a kept X request has no expected-calls row.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import version_dir  # noqa: E402  (sets the import path: hypothesis 3's scripts before this folder)
from version_dir import app_info, app_of, load, read_jsonl, requests_of, schema_files, write_jsonl  # noqa: E402

import materials as h3  # noqa: E402  (../h3/scripts/materials.py)

llm = h3.llm
FRAME_EFFORT = h3.FRAME_EFFORT  # high
FRAME_TRIES = h3.FRAME_TRIES
WAY = "exoapp"

# groups.SYSTEM's sentences that hold for the Tasks.org 15.13 port it was written for but need not hold for a version
# of this experiment, and what this experiment's prompt says in their place.
SYSTEM_EDITS = [
    (" The app shows to-dos in its default order — by due date (to-dos with no due date last), then priority (high "
     "first), then title — and a list can also be shown in the person's own order (the order column; lists have it, "
     "tags do not). A check about which to-do comes first (or last) answers its after-change to-do when that to-do is "
     "first (last) in either order, and otherwise the to-do that is first (last) in the default order.",
     " A check about which to-do comes first (or last) reads the order the tables' docs say the app shows them in."),
    (" (the tables already leave out deleted tasks)", ""),
]

FRAME_PROMPT = """Below is the interface of {title}, {about}: what its assistant reads and calls. A grader compares the app's data before and after the assistant handles a request, and needs to know the app's items: the {items} the person keeps, the units they see and act on in the app (one {item} is one item). A run that adds items the request did not ask for, or fills new items in place of changing the person's own, is wrong, so name the table that holds the {items}, the column that names one (such as its title), and the column that holds the key of another {item} of the same table that it sits under, the way a subtask sits under a task (null when {items} do not sit under other {items}). Write the table and its columns by their names in the interface, without the app's name in front.

The interface:
{interface}

Answer with JSON only: {{"items": {{"table": "<table>", "title": "<column>", "parent": "<column or null>"}}, "why": "<one sentence>"}}"""


# ── frame ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def probe(folder: Path, app: str) -> Any:
    """The version as a LibApp before it has a manifest (items unnamed), to read its docs and check names."""
    info = app_info(app)
    schema, compiled = schema_files(folder)
    return version_dir.libapp.LibApp(here=folder, title=info["title"], zone=info["zone"], zone_text=info["zone_text"],
                                     schema=schema, compiled=compiled, start_db=folder / version_dir.LAYOUT["start_db"],
                                     items=version_dir.libapp.Items("-", "-"), port_key=info["port_key"])


def write_frame(folder: Path, app: str) -> dict:
    info = app_info(app)
    frame = probe(folder, app)
    prompt = FRAME_PROMPT.format(interface=frame.docs_text(), **info)
    problem = None
    for _ in range(FRAME_TRIES):  # an answer that does not fit the version's tables is asked again with why
        text, meta = llm.claude(prompt, h3.FRAME_SYSTEM, effort=FRAME_EFFORT)
        got = llm.parse_json(text)
        items = {**got["items"], "table": str(got["items"]["table"]).split(".")[-1]}
        problem = h3.frame_problem(frame, items)
        if problem is None:
            break
        prompt += f"\n\nYour answer was: {text[:2000]}\nIt does not fit the app: {problem}. Answer again."
    else:
        raise SystemExit(f"no usable items after {FRAME_TRIES} answers: {problem}")
    record = {"way": WAY, "items": dict(items), "why": got.get("why", ""), "meta": meta}
    parent = items.get("parent")
    if parent and (parent not in frame._columns(items["table"]) or
                   frame._target(items["table"], parent) != (items["table"], frame._pk(items["table"]))):
        # a parent must be another item of the same table (rule B's parents of the person's own items)
        record["parent_dropped"] = f"{items['table']}.{parent} does not name another item of {items['table']}"
        items["parent"] = None
    (folder / version_dir.MANIFEST).write_text(
        json.dumps(version_dir.manifest(folder, app, items), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (folder / "frame.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    load(folder)  # the manifest loads
    return record


# ── checks ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def prepare(folder: Path) -> tuple[Any, Any, str]:
    """The version's module with hypothesis 3's materials and the frozen groups.py pointed at it, and the system
    prompt."""
    frame, module = load(folder)
    info = app_info(app_of(folder))
    os.environ["TZ"] = str(frame.ZONE)  # SQLite's 'localtime' is the person's local time (as groups.main sets it)
    time.tzset()
    h3.TITLE = info["title"]
    h3.interface_doc = lambda build, way: frame.docs_text()  # the version's table docs (new mode), for end states
    for name in ("OUTCOME_PROMPT", "LABEL_PROMPT"):
        text = getattr(h3, name)
        if text.count("child-feeding app") != 1:
            raise SystemExit(f"hypothesis 3's {name} no longer names its kind of app once")
        setattr(h3, name, text.replace("child-feeding app", info["kind"]))
    g = h3.groups_for(module)
    text = g.SYSTEM
    for old, new in SYSTEM_EDITS:
        if text.count(old) != 1:
            raise SystemExit(f"groups.SYSTEM no longer holds once: {old[:80]!r}")
        text = text.replace(old, new)
    return module, g, text.format(title=info["title"], name=frame.name, docs=frame.docs_text())


def kept_requests(app: str) -> list[dict]:
    return [r for r in requests_of(app) if not r.get("excluded")]


def checks(folder: Path, workers: int, only: list[str] | None) -> None:
    module, g, system = prepare(folder)
    out = folder / "materials"
    out.mkdir(exist_ok=True)
    (out / "system.txt").write_text(system, encoding="utf-8")
    done = {r["cid"] for kind in ("checks", "skipped", "review") for r in read_jsonl(out / f"{kind}.jsonl")}
    todo = [r for r in kept_requests(app_of(folder)) if r["cid"] not in done and (not only or r["cid"] in only)]
    print(f"{len(todo)} requests to write ({len(done)} done)", flush=True)
    for request, res in h3.run_parallel(lambda r: h3.one(module, g, r, system, WAY, out), todo, workers):
        if isinstance(res, Exception):
            print(request["cid"], "FAILED", str(res)[:300], flush=True)
            continue
        kind, row = res
        h3.append_jsonl(out / f"{kind}.jsonl", row)
        print(request["cid"], kind, flush=True)


# ── assemble ───────────────────────────────────────────────────────────────────────────────────────────────────────
def assemble(folder: Path) -> None:
    out = folder / "materials"
    rows = {kind: {r["cid"]: r for r in read_jsonl(out / f"{kind}.jsonl")} for kind in ("checks", "skipped", "review")}
    decisions = {d["cid"]: d for d in read_jsonl(out / "review_decisions.jsonl")}
    requests = requests_of(app_of(folder))
    kept = [r for r in requests if not r.get("excluded")]
    absent = [r["cid"] for r in kept if not any(r["cid"] in rows[k] for k in rows)]
    undecided = [c for c in rows["review"] if decisions.get(c, {}).get("decision") not in ("keep", "leave out")]
    if absent or undecided:
        raise SystemExit(f"not ready: {len(absent)} requests with no materials row ({absent[:5]}), "
                         f"{len(undecided)} review rows with no decision ({undecided[:5]})")
    keep_but_no_checks = [c for c in rows["review"] if decisions[c]["decision"] == "keep" and c not in rows["checks"]
                          and c not in rows["skipped"]]
    if keep_but_no_checks:
        raise SystemExit(f"review rows kept with no row in checks.jsonl to grade with: {keep_but_no_checks[:5]} "
                         "(a kept row's statements and checks go into checks.jsonl by hand, with the decision's why)")
    calls_review = {r["cid"] for r in read_jsonl(folder / "calls" / "review.jsonl")}
    calls_decided = {d["cid"]: d for d in read_jsonl(folder / "calls" / "review_decisions.jsonl")}
    calls_expected = {r["cid"] for r in read_jsonl(folder / "calls" / "expected.jsonl")}
    x_absent = [r["cid"] for r in kept if r.get("class") == "X" and r["cid"] not in calls_expected
                and calls_decided.get(r["cid"], {}).get("decision") != "leave out"]
    if x_absent:
        raise SystemExit(f"X requests with no row in calls/expected.jsonl and not left out: {x_absent[:5]} "
                         f"({len(calls_review)} in calls/review.jsonl; a kept one is written to expected.jsonl by hand)")
    left = {c: d for c, d in decisions.items() if d["decision"] == "leave out"}
    left.update({c: {**d, "why": f"calls review: {d.get('why', '')}"} for c, d in calls_decided.items()
                 if d.get("decision") == "leave out" and c not in left})
    result = [{**r, "excluded": True, "exclude_reason": f"left out on this version: {left[r['cid']].get('why', '')}"}
              if r["cid"] in left and not r.get("excluded") else r for r in requests]
    write_jsonl(folder / "request_set.jsonl", result)
    print(f"{folder / 'request_set.jsonl'}: {len(kept) - len(left)} requests run, {len(left)} left out on review, "
          f"{len(rows['skipped'])} counted as failures (no place, or a write the version refuses), "
          f"{sum(1 for r in requests if r.get('excluded'))} excluded before (track A)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("frame", "checks", "assemble"))
    ap.add_argument("version", type=Path)
    ap.add_argument("--app", help="the app, when the folder is not apps/<app>/<version> and has no version.json yet")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--only", nargs="+", help="only these requests (a trial)")
    a = ap.parse_args()
    folder = a.version.resolve()
    if a.step == "frame":
        print(json.dumps(write_frame(folder, a.app or app_of(folder)), ensure_ascii=False, indent=1, default=str))
    elif a.step == "checks":
        checks(folder, a.workers, a.only)
    else:
        assemble(folder)


if __name__ == "__main__":
    main()
