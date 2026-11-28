# /// script
# requires-python = ">=3.11"
# dependencies = ["sqlglot==30.23.0"]
# ///
"""Hypothesis 3's grading materials for one frozen build (../README.md §재기와 채점; research-radar plan SP.8.20 §11):
the requests' statements and check SELECTs on the build, by hypotheses 1 and 2's method, and the checks tried on
other end states (../../shared/eval/README.md §채점, @user 2026-11-02).

    uv run materials.py frame <build> --way exoapp|api      # the build's app.py: its items and unseen columns
    uv run materials.py checks <build> [--workers 6]         # statements and checks, then the end states
    uv run materials.py checks <build> --users train --no-trial   # the acceptance criteria, while build.py makes it
    uv run materials.py confirm <build>                       # skipped rows one call decided: a second call

(uv run: the frozen groups.py reads SQL with sqlglot.)

frame: one call at FRAME_EFFORT reads the build's interface (the layer's table docs, or schema.sql and the functions)
and names where the build keeps the unit the person sees (eval/README.md §채점, 항목), which in this app category is
the meal for every build: the table, the column that names one and the column that names its parent; for a build the
API way also the columns the person neither sets nor sees (a time the app stamps, a key it keeps), which an ExoApp
build's state schema already marks (set by app). An answer naming a table or column the build does not have is asked
again with why (FRAME_TRIES). Writes the build's app.py (appframe.LayerApp in mode "new", or apiapp.ApiApp) and
frame.json.

checks: for every test request the request set keeps (and requests/excluded.jsonl does not leave out), the frozen
../../conversion/tasksorg/groups.py group() runs as it does for hypotheses 1 and 2, with the build in Tasks.org's
place: the build's app module and tables, the person's data from the build's user database (insert.py, test people),
every table the build shows, and the frozen system prompt with only the sentences that are Tasks.org's put in this
app's words (SYSTEM_EDITS; a build the API way also gets its tables' own names and SQL's 'now' in UTC). A request the
build's tables cannot hold (no statements: what is missing) goes to skipped.jsonl and counts 0 on this build: the
app does not keep what it needs (../README.md, 못 한 요청의 갈래). Code cannot check that verdict, as it checks
statements that give the expected values, so group() runs again in a call that does not see the first (CANNOT_HOLD,
principle 5 of ../../../REQUIREMENTS.md): the request is skipped only when both find no place for it, and the
statements of either that does are the request's. confirm gives skipped rows that one call decided alone the second
call. One whose statements do not run or give other values goes to review.jsonl. Then each change request's checks
are tried on end states:
  - a call at OUTCOME_EFFORT that sees the request, the moment, the person's data and the tables, but not the checks,
    writes end states as SQL on the person's data: one per way the app allows to do what the request asks, and ways
    that do not (less than asked, more than asked, data changed with no effect the person would see);
  - another call at OUTCOME_EFFORT, which did not write them, says for each end state's change (in the person's
    terms, appframe change()) whether it does what the request asks; an end state the two calls label differently
    goes to review.jsonl and out of the trial;
  - each end state is graded as a run is (grade_app.py: the frozen grading with rule B on every change request); the
    checks hold when every end state that does what the request asks is correct and every other is not. Checks that
    do not are written once more with the end states they misjudged (MISJUDGED) and tried again; checks that still do
    not hold leave the request out of every build (review.jsonl, "leave out"), as the rule says.
Writes checks.jsonl (the shape appframe.checks_for and grade.py read), skipped.jsonl, review.jsonl, outcomes.jsonl
and calls.jsonl in <build>/materials/, and resumes by request.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/new_app/scripts
EXP = HERE.parents[2]
EVAL = EXP / "shared" / "eval"
sys.path[:0] = [p for p in (str(HERE), str(EVAL)) if p not in sys.path]
import events  # noqa: E402
import insert  # noqa: E402
from common import append_jsonl, read_jsonl, run_parallel  # noqa: E402

llm = events.llm
FRAME_EFFORT = "high"
FRAME_TRIES = 2
CANNOT_HOLD = 2  # calls, none seeing another, that must all find no place for a request before it is skipped
EFFORT = "xhigh"  # ../README.md §`claude -p` 호출: as hypothesis 2's (its statements grade every build's runs)
OUTCOME_EFFORT = "high"
TITLE = "NurtureBites"
CATEGORY = "child_meals"

# The frozen system prompt's sentences that are Tasks.org's, and what this app's prompt says in their place.
SYSTEM_EDITS = [
    ("in their to-do app, {title},", "in their child-feeding app, {title},"),
    ("add no note, date, reminder or completion it does not ask for, and leave a to-do the person only mentions (as "
     "told, asked or planned) as it is.",
     "add nothing it does not ask for, and leave a thing the person only mentions (as told, asked or planned) as it "
     "is."),
    ("questions about the person's to-dos with their answers", "questions about the person's data with their answers"),
    (" The app shows to-dos in its default order — by due date (to-dos with no due date last), then priority (high "
     "first), then title — and a list can also be shown in the person's own order (the order column; lists have it, "
     "tags do not). A check about which to-do comes first (or last) answers its after-change to-do when that to-do is "
     "first (last) in either order, and otherwise the to-do that is first (last) in the default order.", ""),
    ("so it finds the to-dos by what they are (their titles, notes, dates, lists), never by an id, and when the app can "
     "hold what the question asks in more than one way (a to-do in a list, under a tag or under a parent to-do; a date "
     "as the due date or as a reminder) it accepts each of them.",
     "so it finds things by what they are (their names, notes, dates and values), never by an id, and when the app can "
     "hold what the question asks in more than one way it accepts each of them."),
    ("often in a title or a note", "often in a name or a note"),
    ("Pick rows by what they mean in the request (their titles, notes, dates, lists)",
     "Pick rows by what they mean in the request (their names, notes, dates)"),
    (" (the tables already leave out deleted tasks)", ""),
    ("Dates and times in the tables are the person's local time (US Pacific),",
     "Dates and times in the tables are the person's local time (US Pacific time),"),
    ("not even in a title or a note", "not even in a name or a note"),
]
API_EDITS = [  # a build the API way: its own table names, and its stored forms
    ("write every table as {name}.<table>.", "write every table by its own name."),
    ("Dates and times in the tables are the person's local time (US Pacific time), in the forms their docs give, and "
     "'now' in SQL is the moment of the request in that time.",
     "Dates and times are stored in the forms the tables' comments give, and 'now' in SQL is the moment of the "
     "request in UTC ('localtime' turns a time into the person's local time, US Pacific time)."),
]

FRAME_SYSTEM = "You read an app's data model and name the parts a grader needs. Answer with JSON only."
FRAME_PROMPT = """Below is the interface of a child-feeding app: what its assistant reads and calls. A grader compares the app's data before and after the assistant handles a request, and needs to know two things.

1. The app's items: the meals the caregiver records, which are to this app what to-dos are to a to-do app (one meal is one item, with what was served and how it went). A run that adds items the request did not ask for, or fills new items in place of changing the person's own, is wrong, so name the table that holds the meals, the column that names one (such as its type or its title), and the column that holds the key of another meal of the same table that it sits under, the way a subtask sits under a to-do (null when meals do not sit under other meals). Write the table and its columns by their names in the interface, without the app's name in front.
2. {unseen_ask}

The interface:
{interface}

Answer with JSON only: {{"items": {{"table": "<table>", "title": "<column>", "parent": "<column or null>"}}, "unseen": [{unseen_shape}], "why": "<one sentence>"}}"""
UNSEEN_ASK = ("The columns the person neither sets nor sees: values the app keeps for itself, such as a time it stamps "
              "on every change or a key for its own bookkeeping, which a grader should not count as a change the person "
              "would see. A column the person sets or would see is not one of them.")
NO_UNSEEN = "Nothing more: the app's own docs already say which columns the app fills (answer [] for unseen)."

OUTCOME_SYSTEM = "You write end states of a request as SQL over one person's data in an app. Answer with JSON only."
OUTCOME_PROMPT = """A person asked the assistant of their child-feeding app, {title}, to change something. Write ways the change could end up in the app's data, as SQL on the person's data as it is now, to try how a grader judges them.

The request, made on {moment}: {request}

Write between three and six end states, each the INSERT, UPDATE and DELETE statements that leave the data that way:
- one end state for each way the app allows to do what the request asks (another table or column that holds the same thing, another order of the same writes);
- end states that do not do it: one that does less than asked, one that changes more than asked (something the request leaves alone), and, where the app has one, one that changes data in a way that has no effect the person would see in the app.
For each, say whether it does what the request asks.

{rules}

The app's tables:
{docs}

The person's data in the app now:
{state}

Answer with JSON only: {{"ends": [{{"does_it": true or false, "how": "<one sentence>", "statements": ["<statement>", ...]}}, ...]}}"""
LABEL_SYSTEM = "You judge whether a change to a person's app data does what they asked. Answer with JSON only."
LABEL_PROMPT = """A person asked the assistant of their child-feeding app, on {moment}: "{request}"

Below are changes to the person's data, each as what changed in the app's tables (added rows, removed rows, and changed values with the old and the new). For each, say whether it does what the request asks: all of it, nothing the request leaves alone, and in a way the person would see in the app.

{changes}

Answer with JSON only: {{"labels": [{{"n": <number>, "does_it": true or false, "why": "<one sentence>"}}, ...]}}"""
OUTCOME_RULES = {
    "exoapp": "Write every table as {name}.<table>. A write the app does not take is refused with its reason. Dates and "
              "times are the person's local time (US Pacific time), in the forms the tables' docs give, and 'now' in "
              "SQL is the moment of the request. The app fills each new row's key, so a statement names a row an "
              "earlier statement added by looking it up by its values in a subquery: last_insert_rowid() does not "
              "give that key.",
    "api": "Write every table by its own name. Dates and times are stored in the forms the tables' comments give, and "
           "'now' in SQL is the moment of the request in UTC ('localtime' turns a time into the person's local time).",
}
MISJUDGED = """

These SELECTs for the checks were written for it:
{checks}
and tried on other end states of the request, each graded as a run is. They judge these wrongly:
{wrong}
Write the statements and checks again so the checks accept every end state that does what the request asks and reject the others."""


# ── the build's app.py ─────────────────────────────────────────────────────────────────────────────────────────────
APP_PY = '''"""This build as the shared run-and-grade code sees it, written by ../../../scripts/materials.py frame."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the experiments folder the build sits in (the repository, or its staged copy on the machine that runs the agent); a
# build outside one, such as a test's, uses the folder that wrote it
EXP = next((p for p in HERE.parents if (p / "new_app" / "scripts" / "apiapp.py").is_file()), Path({exp!r}))
sys.path[:0] = [str(EXP / "new_app" / "scripts"), str(EXP / "shared" / "eval")]
from appframe import Items  # noqa: E402
{body}
globals().update(FRAME.names())
'''
EXOAPP_BODY = '''from appframe import LayerApp  # noqa: E402

FRAME = LayerApp(here=HERE, title={title!r}, zone="America/Los_Angeles", zone_text="US Pacific time",
                 schema=HERE / "state_schema.md", compiled=HERE / "state_schema.compiled.json", mode="new",
                 items=Items({table!r}, {column!r}, {parent!r}), checks=HERE / "materials" / "checks.jsonl")'''
API_BODY = '''from apiapp import ApiApp  # noqa: E402

FRAME = ApiApp(here=HERE, build=HERE, name={name!r}, title={title!r}, zone="America/Los_Angeles",
               zone_text="US Pacific time", items=Items({table!r}, {column!r}, {parent!r}), unseen={unseen!r},
               checks=HERE / "materials" / "checks.jsonl")'''


def interface_doc(build: Path, way: str) -> str:
    """What the frame call reads: the layer's table docs (from a draft frame of the build), or schema.sql and the
    functions."""
    if way == "api":
        import devcheck  # noqa: PLC0415
        tools, names, _ = devcheck.run_api(build)
        functions = "\n".join(f"{n}: {c.__tool__['description']}" for n, c in tools.items())
        return f"schema.sql:\n{(build / 'schema.sql').read_text()}\n\nThe functions:\n{functions}"
    from appframe import LayerApp  # noqa: PLC0415
    from appframe import Items  # noqa: PLC0415
    probe = LayerApp(here=build, title=TITLE, zone="America/Los_Angeles", zone_text="US Pacific time",
                     schema=build / "state_schema.md", compiled=build / "state_schema.compiled.json", mode="new",
                     items=Items("-", "-"))
    return probe.docs_text()


def frame_problem(frame: Any, items: dict) -> str | None:
    """Why the named items do not fit the build: a table it does not show, or a column that table does not have."""
    tables = frame.visible_tables()
    if items["table"] not in tables:
        return f"the app has no table {items['table']!r}; its tables are {', '.join(tables)}"
    columns = (frame._columns(items["table"]) if hasattr(frame, "_columns")
               else list(frame.built.names["SCHEMA"][items["table"]]["columns"]))
    if items["title"] not in columns:
        return f"{items['table']} has no column {items['title']!r}; its columns are {', '.join(columns)}"
    return None


def write_frame(build: Path, way: str) -> dict:
    ask = UNSEEN_ASK if way == "api" else NO_UNSEEN
    shape = '"<table>.<column>", ...' if way == "api" else ""
    prompt = FRAME_PROMPT.format(unseen_ask=ask, interface=interface_doc(build, way), unseen_shape=shape)
    for _ in range(FRAME_TRIES):  # an answer that does not fit the build's tables is asked again with why
        text, meta = llm.claude(prompt, FRAME_SYSTEM, effort=FRAME_EFFORT)
        got = llm.parse_json(text)
        items = {**got["items"], "table": str(got["items"]["table"]).split(".")[-1]}
        unseen = tuple(got.get("unseen") or ()) if way == "api" else ()
        common = {"title": TITLE, "table": items["table"], "column": items["title"], "parent": items.get("parent")}
        if way == "api":
            body = API_BODY.format(name="nurturebites", unseen=unseen, **common)
        else:
            body = EXOAPP_BODY.format(**common)
        (build / "app.py").write_text(APP_PY.format(exp=str(EXP), body=body))
        frame = insert.frame_of(build)  # the written app.py loads
        problem = frame_problem(frame, items)
        if problem is None:
            break
        prompt += f"\n\nYour answer was: {text[:2000]}\nIt does not fit the app: {problem}. Answer again."
    else:
        raise SystemExit(f"no usable items after {FRAME_TRIES} answers: {problem}")
    record = {"way": way, "items": items, "unseen": list(unseen), "why": got.get("why", ""), "meta": meta}
    parent = items.get("parent")
    if parent and frame._target(items["table"], parent) != (items["table"], frame._pk(items["table"])):
        # a parent must be another item of the same table (rule B's parents of the person's own items)
        record["parent_dropped"] = f"{items['table']}.{parent} does not name another item of {items['table']}"
        body = body.replace(f"Items({items['table']!r}, {items['title']!r}, {parent!r})",
                            f"Items({items['table']!r}, {items['title']!r}, None)")
        (build / "app.py").write_text(APP_PY.format(exp=str(EXP), body=body))
        insert.frame_of(build)
    (build / "frame.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    return record


# ── statements and checks, by groups.py's group() ──────────────────────────────────────────────────────────────────
_GROUPS: Any = None
_LOCK = threading.Lock()


def groups_for(module: Any) -> Any:
    """The frozen groups.py, its Tasks.org names pointed at the build (as hypothesis 2's checks.py points them at a
    release): the app module, its tables and its rows."""
    global _GROUPS
    with _LOCK:
        if _GROUPS is None:
            saved = list(sys.path)
            sys.path.insert(0, str(EXP / "conversion" / "tasksorg"))
            try:
                import groups  # noqa: PLC0415
            finally:
                sys.path[:] = saved
            _GROUPS = groups
    g = _GROUPS
    frame = module.FRAME
    g.tasksorg = module
    g.exoapp = SimpleNamespace(visible_tables=frame.visible_tables, STORED=frame._stored(""))
    g.user_tables = lambda pid, work: frame.user_db(pid)
    g.state = lambda pid, now_utc, work: insert.state_text(frame, frame.user_db(pid))
    g.grade = lambda statements: ("ok", [])  # the statements are the grader's, not the build's interface
    if not frame._stored(""):  # a build the API way: its tables by their own names, as its SQL writes them
        def empty_tables(pid: str, work: Path) -> list[str]:
            rows = frame.rows(frame.user_db(pid))
            return [t for t in frame.visible_tables() if not rows[t]]
        g.empty_tables = empty_tables
    return g


def system_text(g: Any, module: Any, way: str) -> str:
    text = g.SYSTEM
    for old, new in SYSTEM_EDITS + (API_EDITS if way == "api" else []):
        if text.count(old) != 1:
            raise SystemExit(f"groups.SYSTEM no longer holds once: {old[:80]!r}")
        text = text.replace(old, new)
    docs = interface_doc(module.FRAME.here, way)
    return text.format(title=TITLE, name=module.FRAME.name, docs=docs)


# ── the checks on end states ───────────────────────────────────────────────────────────────────────────────────────
def apply_statements(frame: Any, pid: str, statements: list[str], now_utc: str, path: Path) -> str | None:
    shutil.copy(frame.user_db(pid), path)
    app = frame.reopen(path, now_utc)
    for s in statements:
        try:
            app.query(s)
        except Exception as e:  # noqa: BLE001 - an end state whose statements do not run is left out
            return f"{s!r}: {e}"
    return None


class _WithChecks:
    """The build's app module with one request's checks in place of its checks file: the candidate being tried."""

    def __init__(self, module: Any, row: dict, work: Path):
        self._module = module
        self.CHECKS = work / "candidate.checks.jsonl"
        self.CHECKS.write_text(json.dumps({"cid": row["cid"], "statements": row["statements"], "checks": row["checks"],
                                           "touched": row["touched"]}) + "\n")
        self._row = row

    def checks_for(self, cid: str) -> dict:
        return {"sql": [c["sql"] for c in self._row["checks"]], "touched": self._row["touched"]}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._module, name)


def graded(module: Any, request: dict, way: str, end_tables: Path, work: Path) -> dict:
    """An end state graded as a run is: a run folder with the person's start and this end, through grade_app's
    grading (rule B on every change request)."""
    import grade  # noqa: PLC0415
    import grade_rule_b  # noqa: PLC0415
    grade_rule_b.install()
    run_dir = work / "run"
    shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir(parents=True)
    shutil.copy(module.FRAME.user_db(request["pid"]), run_dir / "start.db")
    arm = "exoapp" if way == "exoapp" else "api"
    target = run_dir / "tables.db" if arm == "exoapp" else module.FRAME.api_end(run_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(end_tables, target)
    (work / "g").mkdir(exist_ok=True)
    return grade.judge_change(module, request, run_dir, arm, work / "g")


def try_outcomes(module: Any, g: Any, request: dict, row: dict, way: str, work: Path, rules: str) -> dict:
    """End states written without the checks, labelled by two calls, each graded with the checks: which agree."""
    frame = module.FRAME
    work.mkdir(parents=True, exist_ok=True)
    moment = g.request_time(request)
    now_utc = frame.utc_text(moment)
    state = insert.state_text(frame, frame.user_db(request["pid"]))
    docs = interface_doc(frame.here, way)
    text, meta = llm.claude(OUTCOME_PROMPT.format(title=TITLE, moment=g.moment_text(module, moment),
                                                  request=request["request"], rules=rules, docs=docs, state=state),
                            OUTCOME_SYSTEM, effort=OUTCOME_EFFORT)
    ends = [e for e in (llm.parse_json(text).get("ends") or []) if isinstance(e, dict)]
    kept, changes = [], []
    for i, e in enumerate(ends, 1):
        path = work / f"end{i}.db"
        error = apply_statements(frame, request["pid"], [str(s) for s in e.get("statements") or []], now_utc, path)
        if error:
            kept.append({**e, "n": i, "error": error})
            continue
        diff = frame._diff(frame.user_db(request["pid"]), path)
        kept.append({**e, "n": i, "path": str(path), "change": diff})
        changes.append(f"Change {i}:\n{json.dumps(diff, ensure_ascii=False, default=str)}")
    labels: dict[int, dict] = {}
    label_meta = None
    if changes:
        text2, label_meta = llm.claude(LABEL_PROMPT.format(moment=g.moment_text(module, moment),
                                                           request=request["request"], changes="\n\n".join(changes)),
                                       LABEL_SYSTEM, effort=OUTCOME_EFFORT)
        labels = {x.get("n"): x for x in llm.parse_json(text2).get("labels") or [] if isinstance(x, dict)}
    results = []
    for e in kept:
        if "error" in e:
            results.append({"n": e["n"], "how": e.get("how"), "error": e["error"]})
            continue
        other = labels.get(e["n"], {})
        (work / f"g{e['n']}").mkdir(parents=True, exist_ok=True)
        verdict = graded(_WithChecks(module, row, work / f"g{e['n']}"), request, way, Path(e["path"]),
                         work / f"g{e['n']}")
        results.append({"n": e["n"], "how": e.get("how"), "does_it": bool(e.get("does_it")),
                        "labelled": other.get("does_it"), "label_why": other.get("why", ""),
                        "verdict": verdict["verdict"], "reason": verdict["reason"]})
    agreed = [r for r in results if "error" not in r and r["labelled"] == r["does_it"]]
    wrong = [r for r in agreed if (r["verdict"] == "correct") != r["does_it"]]
    return {"ends": results, "agreed": len(agreed), "misjudged": wrong,
            "split": [r["n"] for r in results if "error" not in r and r["labelled"] != r["does_it"]],
            "metas": [meta, label_meta]}


def rewrite(module: Any, g: Any, request: dict, row: dict, system: str, work: Path, misjudged: list[dict],
            ends: list[dict]) -> dict:
    """The statements and checks written again with the end states the checks misjudged, then validated as group()
    validates them."""
    frame = module.FRAME
    moment = g.request_time(request)
    now_utc = frame.utc_text(moment)
    empty = g.empty_tables(request["pid"], work)
    prompt = g.PROMPT.format(moment=g.moment_text(module, moment), request=request["request"],
                             expected=g.expected_text(request), state=g.state(request["pid"], now_utc, work),
                             empty=", ".join(empty) or "none")
    changed = {e["n"]: e for e in ends}
    wrong = "\n".join(f"- end state {r['n']} ({r['how']}) does {'' if r['does_it'] else 'not '}do what the request "
                      f"asks, but the checks judge it {r['verdict']}: {r['reason']}" for r in misjudged)
    prompt += MISJUDGED.format(checks=g.listed([c["sql"] for c in row["checks"]]), wrong=wrong)
    text, meta = llm.claude(prompt, system, effort=EFFORT)
    answer = llm.parse_json(text)
    statements = [str(s).strip() for s in answer.get("statements") or [] if str(s).strip()]
    sqls = [str(s).strip() for s in answer.get("checks") or [] if str(s).strip()]
    results, error, end = g.run(request["pid"], now_utc, statements, work)
    try:
        if error:
            return {**row, "rewrite_error": error, "calls": row["calls"] + [meta]}
        before, wb = g.check_values(request, g.user_tables(request["pid"], work), sqls, now_utc, work, "before")
        after, wa = g.check_values(request, end, sqls, now_utc, work, "after")
        touched = frame.touched(g.user_tables(request["pid"], work), end)
        return {**row, "statements": statements, "checks": [{"sql": s, "before": b, "after": a}
                                                             for s, b, a in zip(sqls, before, after)],
                "touched": sorted(touched), "touched_names": touched, "calls": row["calls"] + [meta],
                **({"mismatch": wb + wa} if wb + wa else {}), "rewritten": True, "_ends": changed}
    finally:
        end.unlink(missing_ok=True)


def split_review(folder: Path, request: dict, trial: dict) -> None:
    """End states the two calls label differently go to a person (../../shared/eval/README.md §채점): a review row
    with the checks' verdict on each, decided by "decision" ("keep" when the checks judge them as the request means,
    else "leave out"); aggregate.py waits for it."""
    split = [e for e in trial["ends"] if e["n"] in trial["split"]]
    if split:
        append_jsonl(folder / "review.jsonl", {"cid": request["cid"], "kind": "end states labelled differently",
                                               "ends": split})


def one(module: Any, g: Any, request: dict, system: str, way: str, folder: Path,
        trial: bool = True, first: dict | None = None) -> tuple[str, dict]:
    """first: a group() row that found no place for the request, written before CANNOT_HOLD (confirm)."""
    with tempfile.TemporaryDirectory(prefix="materials_") as tmp:
        work = Path(tmp)
        no_place = [first] if first else []  # the rows that found no place for the request, in order
        while True:
            attempt = work / f"group{len(no_place) + 1}"
            attempt.mkdir()
            row = g.group(request, system, attempt, EFFORT)
            row["calls"] = row.get("calls", [])
            if row.get("group") != "다":
                break
            no_place.append(row)
            if len(no_place) >= CANNOT_HOLD:
                return "skipped", {"cid": request["cid"], "missing": row.get("missing"), "row": row,
                                   "no_place": [r.get("missing") for r in no_place]}
        if no_place:
            row["no_place_before"] = [r.get("missing") for r in no_place]
        if row.get("group") == "!" or row.get("mismatch"):
            return "review", {"cid": request["cid"], "why": row.get("error") or row.get("mismatch"), "row": row}
        if request["cell"]["action"] == "ask" or not trial:
            return "checks", row
        rules = OUTCOME_RULES[way].format(name=module.FRAME.name)
        trial = try_outcomes(module, g, request, row, way, work / "t1", rules)
        append_jsonl(folder / "outcomes.jsonl", {"cid": request["cid"], "try": 1, **trial})
        if not trial["misjudged"]:
            split_review(folder, request, trial)
            return "checks", {**row, "outcomes": {"agreed": trial["agreed"], "split": trial["split"]}}
        again = rewrite(module, g, request, row, system, work, trial["misjudged"], trial["ends"])
        again.pop("_ends", None)
        if again.get("rewrite_error") or again.get("mismatch"):
            return "review", {"cid": request["cid"], "leave_out": True, "why": "the checks misjudge end states and "
                              "the rewritten ones do not run or give the expected values", "row": again}
        retry = try_outcomes(module, g, request, again, way, work / "t2", rules)
        append_jsonl(folder / "outcomes.jsonl", {"cid": request["cid"], "try": 2, **retry})
        if retry["misjudged"]:
            return "review", {"cid": request["cid"], "leave_out": True, "why": "the checks still misjudge end states "
                              "after they were written again", "row": again}
        split_review(folder, request, retry)
        return "checks", {**again, "outcomes": {"agreed": retry["agreed"], "split": retry["split"]}}


def checks(build: Path, way: str, workers: int, only: list[str] | None = None, users: str = "test",
           trial: bool = True) -> None:
    """users: "test" (the test requests, the measurement's) or "train" (the acceptance criteria, which a build is
    checked on while it is made, build.py); trial: whether change requests' checks are tried on end states."""
    import runner  # noqa: PLC0415
    module = runner.load_app(build)
    g = groups_for(module)
    system = system_text(g, module, way)
    folder = build / "materials"
    folder.mkdir(exist_ok=True)
    done = {r["cid"] for kind in ("checks", "skipped", "review") for r in read_jsonl(folder / f"{kind}.jsonl")}
    splits = json.loads((events.app_dir() / "splits.json").read_text())
    left_out = {r["cid"] for r in read_jsonl(events.app_dir() / "requests" / "excluded.jsonl")}
    todo = [r for r in read_jsonl(events.app_dir() / "requests" / "request_set.jsonl")
            if r["pid"] in set(splits["users"][users]) and not r.get("excluded") and r["cid"] not in left_out
            and r["cid"] not in done and (not only or r["cid"] in only)]
    print(f"{len(todo)} {users} requests to write ({len(done)} done)", flush=True)
    for request, res in run_parallel(lambda r: one(module, g, r, system, way, folder, trial), todo, workers):
        if isinstance(res, Exception):
            print(request["cid"], "FAILED", str(res)[:300], flush=True)
            continue
        kind, row = res
        append_jsonl(folder / f"{kind}.jsonl", row)
        print(request["cid"], kind, flush=True)


def confirm(build: Path, way: str, workers: int) -> None:
    """Each skipped row one call decided alone: the request written once more (one(), with that row first), and the
    row put where one() puts it. skipped.jsonl is written again after each, so a stopped run resumes."""
    import runner  # noqa: PLC0415
    module = runner.load_app(build)
    g = groups_for(module)
    system = system_text(g, module, way)
    folder = build / "materials"
    requests = {r["cid"]: r for r in read_jsonl(events.app_dir() / "requests" / "request_set.jsonl")}
    test = set(json.loads((events.app_dir() / "splits.json").read_text())["users"]["test"])
    todo = [r for r in read_jsonl(folder / "skipped.jsonl") if len(r.get("no_place") or [r]) < CANNOT_HOLD]
    print(f"{len(todo)} skipped requests one call decided", flush=True)

    def again(r: dict) -> tuple[str, dict]:
        request = requests[r["cid"]]
        return one(module, g, request, system, way, folder, request["pid"] in test, first=r["row"])

    for r, res in run_parallel(again, todo, workers):
        if isinstance(res, Exception):
            print(r["cid"], "FAILED", str(res)[:300], flush=True)
            continue
        kind, row = res
        rest = [x for x in read_jsonl(folder / "skipped.jsonl") if x["cid"] != r["cid"]]
        if kind == "skipped":
            rest.append(row)
        else:
            append_jsonl(folder / f"{kind}.jsonl", row)
        tmp = folder / "skipped.jsonl.tmp"
        tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rest))
        tmp.replace(folder / "skipped.jsonl")
        print(r["cid"], kind, "(was skipped by one call)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    f = sub.add_parser("frame")
    f.add_argument("build", type=Path)
    f.add_argument("--way", choices=("exoapp", "api"), required=True)
    c = sub.add_parser("checks")
    c.add_argument("build", type=Path)
    c.add_argument("--workers", type=int, default=6)
    c.add_argument("--only", nargs="+", help="only these requests (a trial)")
    c.add_argument("--users", choices=("test", "train"), default="test",
                   help="whose requests: the test people's, or the train people's acceptance criteria (build.py)")
    c.add_argument("--no-trial", action="store_true", help="do not try change requests' checks on end states")
    s = sub.add_parser("confirm", help="skipped rows one call decided: a second call (CANNOT_HOLD)")
    s.add_argument("build", type=Path)
    s.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    build = a.build.resolve()
    if a.step == "frame":
        print(json.dumps(write_frame(build, a.way), ensure_ascii=False, indent=1, default=str))
        return
    way = json.loads((build / "frame.json").read_text())["way"]
    if a.step == "confirm":
        confirm(build, way, a.workers)
        return
    checks(build, way, a.workers, a.only, a.users, not a.no_trial)


if __name__ == "__main__":
    main()
