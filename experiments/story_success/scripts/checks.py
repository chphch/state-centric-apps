"""The answer SQL and the check SELECTs (../README.md §채점, 확인 SELECT), for every request of an app on the tables of
one group of conditions: conditions 1 and 2 share theirs (c12: the port of the half-way release, whose stored tables
are the original app's own), condition 3 has its own (c3). The method is ../../extended_app_success/scripts/
materials.py's, which is hypothesis 3's one(): the frozen answer-SQL call (frozen_groups.py, the group() of tag
exoapp-v1's groups.py) at EFFORT xhigh, a second call that does not see the first before a request is skipped as
having no place (CANNOT_HOLD = 2, principle 5), then each change request's checks tried on end states written and
labelled by two calls at OUTCOME_EFFORT high, written again once when they misjudge one. Run it on casablanca.

    python3 -I scripts/checks.py write    --app wger --tables c3 [--workers 16] [--only CID ...]
    python3 -I scripts/checks.py confirm  --app wger --tables c3     skipped rows one call decided: the second call
    python3 -I scripts/checks.py rejudge  --app wger --tables c3     the checks' trials judged by the grader now
    python3 -I scripts/checks.py relabel  --app wger --tables c3     the hand labels of decisions.jsonl tried
    python3 -I scripts/checks.py assemble --app wger --tables c3     the grader's file(s), <app>/<cond>/checks.jsonl
    python3 -I scripts/checks.py reset    --app wger --tables c3 --only-file CIDS --aside NAME
                                         the check SELECTs of those requests set aside, for write to write them again
    python3 -I scripts/checks.py restore  --app wger --tables c3 --only-file CIDS --aside NAME
                                         those requests' lines copied back from checks.<tables>.<NAME>

--only CID ... and --only-file FILE (one cid a line, or a JSON object with "cids") limit write and reset to those
requests. reset first copies the whole folder to OUT/<app>/checks.<tables>.<NAME> (it refuses a NAME already used),
then takes out of the working files every line of the given requests that have check SELECTs now, kept or left in review
(their rows, trials, review rows, relabel outcomes and hand label decisions, which belong to the checks set aside; a hand "missing"
decision stays), and lists them in again.<NAME>.txt for `write --only-file`. A given request with no check SELECTs (a
question, an external request, one with no place) keeps its row, unless --all-given, which sets aside every given
request's lines (to write a question's answer statements again under a changed rule, or a request found to have no place). --copy-lock DIR makes every copy of the start
database also take the runs' copy lock of DIR (harness/common.py copy_lock: runs/<tag>/<app>/<cond>), so that checks
written while that condition's runs go on neither fail nor make a run's copy fail on a session on the template.

The grader (story_grade.py) reads, per condition, <app>/<cond>/checks.jsonl: one row per request, {"cid", "sql": [one
SELECT per check, in the request's order], "touched": [the tables the reference change may touch], "cells": {table:
the rows and columns the reference change updates, the rows it deletes, how many it adds} (a change request's, for
the tables with a primary key), "missing": "<why the app has no place>" (only when it has none)}; c1 and c2 get the
same rows. Everything here is made to mean what that grader takes it to mean:
- The reference change (the statements) goes through the condition's agent interface as the person at the request's
  moment, on a fresh copy of the start database (pgapp.run_statements), so a change the app's compiled rules refuse
  shows; the server-side queues are then drained as after every run (pgapp.drain), and the result is captured as a
  run's end state is (../harness/capture.py).
- The check values and "touched" come from the grader's own reader (endstate.PgScratch: a scratch copy of the start
  database with the end rows put in, as a superuser in the database's time zone, cells read by endstate.cell_for):
  "before" on the start, "after" on the reference's end; "touched" is every table whose rows differ between them and
  "cells" what differs cell by cell (story_grade.run_changes, reference_cells), both once the columns the app fills
  itself are left out as the grader leaves them out (story_grade.leave_for: the state spec's, pgapp.app_columns, and
  inputs/grading/ignore_columns.json).
- A check SELECT reads the stored tables (<base>.<table>, outside any user's view), calls no function of the current
  time and none of the app's own, and gives the same rows whatever the session's time zone (it is run in the app's
  zone and in UTC): condition 1's database is the original app's, whose time zone and interface are not the port's.
- An end state is judged as a run is (story_grade._judge_finished: the checks, no table changed outside "touched"
  and the app's ignored tables, and no row or column of those tables changed that "cells" leaves), its part outside
  the app left to the stand-in's grading.
- An `external` request (its whole result happens outside the app) gets the statements of the app's part of it, and
  no checks, so its "touched" names the tables that part changes.
- The person's data is the same for every request (one start state, one moment), so it sits in the system prompt after
  the documentation, where each call reads it from the prompt cache; the prompt keeps the request, its moment and its
  expected result. The end-state call's documentation and data move there too. The prompt edits are EDITS, each
  matching once.
Working files, in OUT/<app>/checks.<tables>/: rows.jsonl (a request's statements and checks), skipped.jsonl (both
calls found no place), review.jsonl (statements that do not run or give the expected values; checks that still misjudge
an end state, "leave_out"; end states the two calls label differently), outcomes.jsonl, system.txt; resumes by request.
The hand decisions on review rows are decisions.jsonl, one row a request, each with its reason (../README.md §채점):
- {"cid", "decision": "labels", "labels": [{"n", "does_it", "why"}], "reason"}: the end states of the request's last
  trial that the two calls labelled differently, labelled by hand (none, to try the request again after a change to
  the grader). relabel judges every end state of that trial again with the request's checks, as a run is, each by
  its agreed or hand label; checks that misjudge one are written again once with it (rewrite), tried on new end
  states and on the old ones, and replace the request's row only if they judge them all rightly; otherwise the
  request goes to review.jsonl with leave_out, for requests/left_out.jsonl (relabelled.jsonl records each outcome).
  With "rewrite": false (a request whose checks the trials wrote twice already) the checks are only judged again;
- {"cid", "decision": "missing", "reason"}: the condition's start has no place for what the request relies on (a fact
  its insert code skipped as having no place, which the insert check agreed with): assemble gives the request the
  "missing" row, which fails its runs on these tables.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import json
import re
import shutil
import sys
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import pgapp  # noqa: E402  (sets the import path)
import env  # noqa: E402
import frozen_groups as G  # noqa: E402

import common  # noqa: E402  (../harness/common.py: the runs' moment text; before story_grade reorders the path)
import capture  # noqa: E402  (../harness/capture.py)
import llm  # noqa: E402
import endstate  # noqa: E402  (the grader's end-state reader)
import story_grade  # noqa: E402  (the grader)
import values  # noqa: E402

EFFORT = "xhigh"  # ../README.md §모델 호출: 정답 SQL 쓰기
OUTCOME_EFFORT = "high"  # the end states' two calls, as hypothesis 3's materials.py
CANNOT_HOLD = 2
TIMEOUT = 2400  # seconds a call may take (llm.claude's default is 1200; an xhigh answer over a long prompt runs long)
H3 = pgapp.SS.parent / "extended_app_success" / "h3" / "scripts" / "materials.py"
TOO_LONG = Path(tempfile.gettempdir()) / "ss-checks-too-long"  # the prompts of calls the model refused as too long


def claude(kind: str, prompt: str, system: str, **kw: Any) -> tuple[str, dict]:
    """llm.claude, with a call the model refuses as too long reported with which call it was and its two parts'
    sizes, and both parts kept in TOO_LONG for reading."""
    try:
        return llm.claude(prompt, system, **kw)
    except RuntimeError as e:
        if "Prompt is too long" not in str(e):
            raise
        TOO_LONG.mkdir(parents=True, exist_ok=True)
        stem = TOO_LONG / f"{kind}-{uuid.uuid4().hex[:8]}"
        stem.with_suffix(".prompt.txt").write_text(prompt, encoding="utf-8")
        stem.with_suffix(".system.txt").write_text(system, encoding="utf-8")
        raise RuntimeError(f"{e} [{kind} call: prompt {len(prompt)} chars, system {len(system)} chars; {stem}]") from e
# tables -> (the condition they run on, the files). c12 is the port's tables, which condition 1's API app and the port
# that was condition 2 until 2026-12-04 (now c2p) share; c2n is condition 2's app since then (pgapp.py _load_condition2).
GROUPS = {"c12": ("c2p", ("c1", "c2p")), "c2n": ("c2", ("c2",)), "c3": ("c3", ("c3",))}
ZONE_TEXT = {"America/Los_Angeles": "US Pacific time"}
TIME_FUNCTIONS = re.compile(r"\b(now|current_date|current_timestamp|current_time|localtimestamp|localtime|"
                            r"clock_timestamp|statement_timestamp|transaction_timestamp|timeofday)\b|'now'", re.I)


def h3_strings(names: tuple[str, ...]) -> dict[str, Any]:
    tree = ast.parse(H3.read_text(encoding="utf-8"))
    found = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
             and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names}
    if set(found) != set(names):
        raise SystemExit(f"{H3}: no constant {sorted(set(names) - set(found))}")
    return found


H = h3_strings(("OUTCOME_SYSTEM", "OUTCOME_PROMPT", "LABEL_SYSTEM", "LABEL_PROMPT", "OUTCOME_RULES", "MISJUDGED"))

# (prompt, old, new); "SYSTEM" etc. are frozen_groups' texts, "OUTCOME_*" and "LABEL_*" hypothesis 3's
# an app that keeps one person's data on the person's phone has no owner column (the writer invented one: 25 of the
# first 96 requests' checks filtered rows by a column that does not exist and read 0 or nothing): its prompt says so
ONE_PERSON = {"tasksorg": "with every row its view leaves out; the app keeps one person's data on their phone, so its "
                          "tables have no owner or user column and every row is the person's: a check never filters "
                          "rows by a user.",
              # Joplin keeps one person's profile as well (no user or owner column in conditions 1-3's tables): 3 of
              # its condition-3 check writes failed on a user_id column it does not have (results.md, 2026-12-01)
              "joplin": "with every row its view leaves out; the app keeps one person's notes in one profile, so its "
                        "tables have no owner or user column and every row is the person's: a check never filters "
                        "rows by a user."}
EDITS = [
    # hypothesis 3's SYSTEM_EDITS, which put the to-do app's words in general ones
    ("SYSTEM", "in their to-do app, {title},", "in {title}, {about},"),
    ("SYSTEM", "add no note, date, reminder or completion it does not ask for, and leave a to-do the person only mentions "
               "(as told, asked or planned) as it is.",
     "add nothing it does not ask for, and leave a thing the person only mentions (as told, asked or planned) as it "
     "is."),
    ("SYSTEM", "questions about the person's to-dos with their answers", "questions about the person's data with their "
                                                                         "answers"),
    ("SYSTEM", "so it finds the to-dos by what they are (their titles, notes, dates, lists), never by an id, and when the "
               "app can hold what the question asks in more than one way (a to-do in a list, under a tag or under a "
               "parent to-do; a date as the due date or as a reminder) it accepts each of them.",
     "so it finds things by what they are (their names, notes, dates and values), never by an id but the person's "
     "user id, and when the app can hold what the question asks in more than one way it accepts each of them."),
    ("SYSTEM", "often in a title or a note", "often in a name or a note"),
    ("SYSTEM", "Pick rows by what they mean in the request (their titles, notes, dates, lists)",
     "Pick rows by what they mean in the request (their names, notes, dates)"),
    ("SYSTEM", " (the tables already leave out deleted tasks)", ""),
    ("SYSTEM", "not even in a title or a note", "not even in a name or a note"),
    # ../../extended_app_success/scripts/materials.py's: the order of to-dos is Tasks.org's
    ("SYSTEM", " The app shows to-dos in its default order — by due date (to-dos with no due date last), then priority "
               "(high first), then title — and a list can also be shown in the person's own order (the order column; "
               "lists have it, tags do not). A check about which to-do comes first (or last) answers its after-change "
               "to-do when that to-do is first (last) in either order, and otherwise the to-do that is first (last) "
               "in the default order.",
     " A check about which comes first (or last) reads the order the tables' docs say the app shows them in."),
    # this experiment's: PostgreSQL, the person's interface for the statements, the stored tables for the checks
    ("SYSTEM", "The app's tables are described below; write every table as {name}.<table>.",
     "The app's interface is described below. The statements go through it as the person, so write every table in "
     "them as {name}.<table>."),
    ("SYSTEM", "Write SQLite statements, in the order they would run:",
     "Write PostgreSQL statements, in the order they would run, each as the person would send it through "
     "apis.sql.execute (a change that spans several statements or tables between BEGIN and COMMIT):"),
    ("SYSTEM", "For each check, also write one SELECT that answers it with one value, as for a question;",
     "For each check, also write one SELECT that answers it with one value, as for a question, but on the app's "
     "stored tables rather than through the interface: write each table in it as {full}, which has the "
     "columns of {name}.<table> and any it hides, with every user's rows and every row its view leaves out, so the "
     "check picks the person's rows itself (the person is user {person}). A check calls no function of the current "
     "time (now(), current_date and the like) and none of the app's own: the request's moment is {moment_sql}. It "
     "may run in a session of any time zone, so a date or a time of day it takes from a moment names the app's time "
     "zone with AT TIME ZONE '{zone}';"),
    ("SYSTEM", "Dates and times in the tables are the person's local time (US Pacific), in the forms their docs give, and "
               "'now' in SQL is the moment of the request in that time.",
     "Dates and times in the tables are in the app's time zone ({zone}), in the forms their docs give, and now() in a "
     "statement is the moment of the request; the request's words (today, this week) are the person's local time, "
     "{person_zone}."),
    ("SYSTEM", "The person's data below is everything the app holds for them,",
     "The person's data below is everything the app holds that they see (of a table they see many rows of, the "
     "rows their data added or changed and the rows those link to, the others being the app's own; where that is "
     "still hundreds of rows, the first and the last of them by key and how many there are by month, the rest being "
     "like them),"),
    ("SYSTEM", "\n\nAnswer with JSON only:",
     "\n\nThe person's data in the app at the request's moment, the same for every request:\n{state}\nEmpty tables: "
     "{empty}\n\nAnswer with JSON only:"),
    ("PROMPT", "\n\nThe person's data in the app at that moment:\n{state}\nEmpty tables: {empty}", ""),
    ("OUTCOME_PROMPT", "A person asked the assistant of their child-feeding app, {title}, to change something.",
     "A person asked the assistant of their app, {title} ({about}), to change something."),
    ("OUTCOME_PROMPT", "\n\nThe app's tables:\n{docs}\n\nThe person's data in the app now:\n{state}", ""),
    ("OUTCOME_SYSTEM", "Answer with JSON only.",
     "Answer with JSON only.\n\nThe app's tables:\n{docs}\n\nThe person's data in the app now:\n{state}"),
    ("LABEL_PROMPT", "A person asked the assistant of their child-feeding app, on {moment}:",
     "A person asked the assistant of their app, {title} ({about}), on {moment}:"),
    # results.md §사전 등록과 변경 기록, the line about checks that accepted work the app only queued (2026-11-30): a
    # check reads the result itself once the app's queued work has run, never a row that asks for the result later
    ("SYSTEM", "when the app can hold what the question asks in more than one way it accepts each of them.",
     "when the app can hold what the question asks in more than one way it accepts each of them. It reads the result "
     "the request asks for as the tables hold it after the change and after the work the app queued for it has run; "
     "a row that only asks or sets the app up to give that result later (a queued task or run, a pending request, a "
     "template or a placeholder in a setting) is not the result."),
    ("OTHER_VALUES", 'say so in "note".',
     'say so in "note". If the change, once the app has run the work it queued, still leaves out the result an '
     'expected value says, keep the checks reading that result and say so in "note"; do not widen them to accept a '
     'row that only asks for it.'),
    ("LABEL_PROMPT", "and in a way the person would see in the app.",
     "and in a way the person would see in the app. A row that only asks or sets the app up to do it later (a queued "
     "task or run, a pending request, a template or a placeholder in a setting) does not do it unless the changes "
     "also hold the result itself."),
    # results.md §사전 등록과 변경 기록, the same line (user decision 2026-12-01 07:34): a stand-in does not count; a
    # request the app can hold only in a place without that meaning has no place in the condition
    ("SYSTEM", "(the app keeps no such value anywhere, not even in a name or a note), write no statements and say what is "
               "missing; for a change, still write the checks.",
     "(the app keeps no such value anywhere, not even in a name or a note the person wrote), write no statements and say "
     "what is missing; for a change, still write the checks. A request is done only when the app holds what it asks "
     "for, or gives the answer it asks for, in a place with that meaning: a table or column whose docs give it that "
     "meaning. Where the app has no such place, none of these counts, and the app cannot hold what the request needs: "
     "writing it into a free-text column (a comment, note, name or description); using a different feature as a "
     "stand-in for it (sharing with a partner for an invitation to a group, a stack for duplicates, '/' paths in flat "
     "tag names, a hate rating for 'do not recommend'); computing a value for a concept the app does not have (a "
     "trophy's date from the dates of sessions). What the person wrote themselves (their own task's name, their own "
     "note) is still read where they wrote it."),
    ("OTHER_VALUES", "do not widen them to accept a row that only asks for it.",
     "do not widen them to accept a row that only asks for it. If the app could give an expected value only by holding "
     "it in a place without that meaning (a free-text column, another feature standing in for it, a value computed "
     "for a concept the app does not have), the app cannot hold what the request needs: write no statements and say "
     "what is missing."),
    ("LABEL_PROMPT", "does not do it unless the changes also hold the result itself.",
     "does not do it unless the changes also hold the result itself. Nor does a change that holds what the request "
     "asks for only in a place without that meaning: written into a free-text column (a comment, note, name or "
     "description), another feature standing in for it, or a value computed for a concept the app does not have."),
]
RULES = ("Write every table as {name}.<table>: the statements go through the person's interface. A write the app does "
         "not take is refused with its reason. Dates and times are in the app's time zone ({zone}), in the forms the "
         "tables' docs give, and now() is the moment of the request. The app fills each new row's key, so a statement "
         "names a row an earlier statement added by looking it up by its values in a subquery.")  # OUTCOME_RULES's exoapp
CHECKS_READ = """

These SELECTs for the checks were written for it:
{checks}
and {what}. A check runs on the stored tables after the change, at any later time, in a session of any time zone, and on the original app, whose interface and functions are not there: write every table in it as {full}, give the request's moment as {moment_sql}, take a date or a time of day from a moment with AT TIME ZONE '{zone}', and call none of the app's own functions."""
EXTERNAL = """It asks for something done outside the app: {outside}
Write the statements that do the app's part of it, as the person would ask the app to (none when the app has no part in it), and no checks."""


def texts() -> dict[str, str]:
    out = {k: getattr(G, k) for k in ("SYSTEM", "PROMPT", "RETRY", "READS_EMPTY", "EMPTY_RESULT", "OTHER_VALUES")}
    out.update({k: H[k] for k in ("OUTCOME_SYSTEM", "OUTCOME_PROMPT", "LABEL_SYSTEM", "LABEL_PROMPT", "MISJUDGED")})
    for name, old, new in EDITS:
        if out[name].count(old) != 1:
            raise SystemExit(f"{name} no longer holds once: {old[:90]!r}")
        out[name] = out[name].replace(old, new)
    return out


T = texts()


def kind_text(spec: dict[str, Any]) -> str:
    if spec["type"] == "options":
        return "options, one row per option it names, in these words: " + "; ".join(f"'{o}'" for o in spec["options"])
    return G.FORMS[spec["type"]]


def expected_text(request: dict[str, Any]) -> str:
    """groups.py's expected_text; an external request's says what happens outside the app instead."""
    if request["cell"]["action"] == "external":
        return EXTERNAL.format(outside=request.get("outside") or "")
    if request["cell"]["action"] == "ask":
        a = request["answer"]
        return (f"It is a question. The expected answer: {values.shown(a['type'], a['value'])}, "
                f"which the last SELECT returns as {kind_text(a)}.")
    lines = ["It asks for a change. The checks, with their answers now and after the change:"]
    for i, c in enumerate(request["checks"], 1):
        lines.append(f"{i}. \"{c['question']}\" ({kind_text(c)}): now {values.shown(c['type'], c['before'])}, "
                     f"after the change {values.shown(c['type'], c['after'])}")
    return "\n".join(lines)


def reads(statement: str) -> str:
    """groups.py's: a statement without the table a write names as its target, which it does not read."""
    return re.sub(r"^\s*(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+[\w.\"]+", "", statement, flags=re.IGNORECASE)


def listed(statements: list[str]) -> str:
    return "\n".join(f"  {s}" for s in statements)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def plain(value: Any) -> Any:
    return sorted(value) if isinstance(value, frozenset) else value


def side_effects(judged: dict) -> bool:
    """Whether the grader failed an end state on what it changed besides the reference's change (the tables outside
    "touched", the rows and columns "cells" leaves): _judge_finished's compared "changed" and "stray"."""
    compared = judged.get("compared") or {}
    return bool(compared.get("changed") or compared.get("stray")) if "compared" in judged else bool(judged.get("side"))


def misjudges(judged: dict, does_it: bool) -> bool:
    """Whether the checks misjudge an end state (../README.md §채점): one that does not do the request graded correct,
    or one that does it graded incorrect though it changed nothing besides the reference's change. An end state that
    does the request but changes more fails by the comparison of what a run changed, whatever the checks say, so the
    checks written again could not change its grade."""
    if does_it:
        return judged["verdict"] != "correct" and not side_effects(judged)
    return judged["verdict"] == "correct"


class Group:
    """One app's requests on one group of conditions' tables."""

    def __init__(self, app: str, tables: str, copy_lock: Path | None = None):
        self.app, self.tables = app, tables
        self.copy_lock = copy_lock
        cond, self.files = GROUPS[tables]
        self.c = pgapp.Cond(app, cond)
        self.start, self.load0 = self.c.db("start"), self.c.db("load0")
        facts = json.loads((env.app_out(app) / "facts" / "table.json").read_text(encoding="utf-8"))
        self.person_zone = facts["zone"]
        self.moment = pgapp.local_moment(f"{facts['today']} {facts['time']}", self.person_zone)
        self.moment_text = common.today_text(self.moment, ZONE_TEXT.get(self.person_zone, self.person_zone))
        self.moment_sql = f"TIMESTAMPTZ '{self.moment.isoformat(sep=' ')}'"
        self.out = env.app_out(app) / f"checks.{tables}"
        self.out.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix=f"ss_checks_{app}_{tables}_"))
        self.lock = threading.Lock()  # one copy of the start database at a time (PostgreSQL copies one nobody is on)
        # copies kept for reading: `read` for the person's data, `grade` the grader's readers copy from; the start
        # database stays free to copy
        self.read, self.grade_db = self.c.db("read"), self.c.db("grade")
        with self.copying():
            users = self.c.users_in(self.start)
            self.c.copy(self.start, self.read, users)
            self.c.copy(self.start, self.grade_db, [self.c.person])
        self.start_hashes = capture.table_hashes(self.c.cluster, self.read, self.c.base)
        self.reader = endstate.PerThread(lambda: endstate.PgScratch(self.c.cluster.admin, self.grade_db, self.c.base))
        self.unchanged = self.tmp / "unchanged"  # an end state equal to the start: the checks' "before"
        (self.unchanged / "rows").mkdir(parents=True)
        (self.unchanged / "tables.json").write_text(json.dumps({"changed": []}))
        ignore_file = story_grade.IGNORE
        self.ignore = set(json.loads(ignore_file.read_text(encoding="utf-8")).get(app, [])) \
            if ignore_file.exists() else set()
        # the columns the app fills itself, left out as the grader leaves them out
        self.leave = story_grade.leave_for(pgapp.app_columns(self.c.schema, self.c.rules), app)
        self.docs = self.c.documentation(self.read)
        self.state = pgapp.state_text(self.c, self.read, self.load0 if self.c.exists(self.load0) else None)
        self.empty = pgapp.empty_tables(self.c, self.read)
        self.base = pgapp.pg.base_schemas(self.c.base)[0]
        self.full = pgapp.full_tables_text(self.c.base, self.c.prefix)
        fmt = dict(title=self.c.A.title, about=self.c.A.what, name=self.c.prefix, docs=self.docs, full=self.full,
                   person=self.c.person, moment_sql=self.moment_sql, zone=self.c.zone,
                   person_zone=ZONE_TEXT.get(self.person_zone, self.person_zone), state=self.state,
                   empty=", ".join(self.empty) or "none")
        self.system = T["SYSTEM"].format(**fmt)
        self.outcome_system = T["OUTCOME_SYSTEM"].format(**fmt)
        if app in ONE_PERSON:  # an app on one person's phone: no owner column to pick the person's rows by
            said = (f"with every user's rows and every row its view leaves out, so the check picks the person's rows "
                    f"itself (the person is user {self.c.person}).")
            if said not in self.system:
                raise SystemExit("checks.py: the system prompt no longer holds the sentence about the person's rows")
            self.system = self.system.replace(said, ONE_PERSON[app])
        self.rules = RULES.format(**fmt)
        (self.out / "system.txt").write_text(self.system, encoding="utf-8")

    def close(self) -> None:
        self.reader.close()
        self.c.cluster.drop(self.read)
        self.c.cluster.drop(self.grade_db)

    # databases and end states ----------------------------------------------------------------------------------
    @contextlib.contextmanager
    def copying(self):
        """Hold what a session on the start database needs: this process's lock, and the runs' copy lock when
        --copy-lock names their folder."""
        with self.lock, (common.copy_lock(self.copy_lock) if self.copy_lock else contextlib.nullcontext()):
            yield

    def work(self) -> str:
        name = self.c.db(f"w{uuid.uuid4().hex[:8]}")
        with self.copying():
            self.c.copy(self.start, name, [self.c.person])
        return name

    def end_of(self, db: str) -> Path:
        """`db` captured as a run's end state is (capture.capture against the start's hashes)."""
        end = self.tmp / uuid.uuid4().hex[:10] / "end"
        capture.capture(self.c.cluster, db, self.c.base, self.start_hashes, end)
        return end

    def values_of(self, request: dict, end: Path, sqls: list[str], when: str) -> tuple[list[Any], list[str], Any]:
        """What the checks give on an end state as the grader reads them, where that is not the check's answer
        `when` (before or after the change), and the grader's reading of that end state (its diff and cells)."""
        if len(sqls) != len(request["checks"]):
            return [], [f"there are {len(request['checks'])} checks and {len(sqls)} SELECTs for them"], None
        ev = self.reader.evaluate(end, sqls)
        got: list[Any] = []
        wrong: list[str] = []
        for i, (c, rows, err) in enumerate(zip(request["checks"], ev["rows"], ev["errors"]), 1):
            if err:
                return [], [f"check {i}'s SELECT failed {when} the change: {err}"], ev
            try:
                value = values.from_rows(c["type"], [[endstate.cell_for(c["type"], x) for x in r] for r in rows],
                                         c.get("options"))
            except ValueError as e:
                got.append(None)
                wrong.append(f"check {i}'s SELECT does not give one value {when} the change: {e}")
                continue
            got.append(plain(value))
            if value != values.canonical(c["type"], c[when]):
                wrong.append(f"check {i}'s SELECT gives {values.shown(c['type'], plain(value))} {when} the "
                             f"change; its answer {when} the change is {values.shown(c['type'], c[when])}")
        return got, wrong, ev

    def zone_problems(self, db: str, sqls: list[str]) -> list[str]:
        """Checks that give other rows in another session time zone (the app's and UTC)."""
        out = []
        for i, sql in enumerate(sqls, 1):
            got = []
            for zone in (self.c.zone, "UTC"):
                try:
                    with self.c.cluster.connect(db) as conn:
                        conn.execute("BEGIN READ ONLY")
                        conn.execute(f"SET LOCAL TIME ZONE {pgapp.pg.literal(zone)}")
                        conn.execute(f"SET LOCAL search_path = {pgapp.pg.base_path(self.c.base)}")
                        got.append(json.dumps(conn.execute(sql).fetchall(), default=str))
                        conn.execute("ROLLBACK")
                except Exception as e:  # noqa: BLE001 - values_of reports a failing SELECT
                    got.append(f"error {e}")
            if got[0] != got[1]:
                out.append(f"check {i}'s SELECT gives other rows when the session's time zone is UTC")
        return out

    def bad_checks(self, sqls: list[str]) -> str | None:
        """What a check reads that it may not: the current time, the interface's tables or the app's functions."""
        found = []
        for s in sqls:
            m = TIME_FUNCTIONS.search(s)
            if m:
                found.append(f"they read the current time ({m.group(0)})")
            if re.search(rf"\b{re.escape(self.c.prefix)}\.", s):
                found.append(f"they read the interface's {self.c.prefix}.<table> or the app's functions")
        return "; ".join(sorted(set(found))) or None

    # group(): the statements and checks of one request -------------------------------------------------------
    def group(self, request: dict, effort: str, extra: str = "") -> dict:
        action = request["cell"]["action"]
        change = action not in ("ask", "external")
        prompt = T["PROMPT"].format(moment=self.moment_text, request=request["request"],
                                    expected=expected_text(request)) + extra
        calls: list[dict] = []
        retry, told_empty, told_reads, told_checks, told_values = "", False, False, 0, 0
        row: dict[str, Any] = {}
        for _ in range(G.TRIES + 6):
            text, meta = claude("answer", prompt + retry, self.system, effort=effort, timeout=TIMEOUT)
            calls.append(meta)
            try:
                answer = llm.parse_json(text)
            except ValueError:  # not one JSON object: asked again as it was
                continue
            statements = [str(s).strip() for s in answer.get("statements") or [] if str(s).strip()]
            sqls = [str(s).strip() for s in answer.get("checks") or [] if str(s).strip()] if change else []
            row = {"cid": request["cid"], "action": action, "statements": statements,
                   "missing": answer.get("missing") or "", "note": answer.get("note") or "", "calls": calls,
                   "cost_usd": round(sum(c.get("cost_usd") or 0 for c in calls), 4)}
            read_empty = sorted({t for t in self.empty for s in statements if re.search(rf"\b{re.escape(t)}\b",
                                                                                         reads(s))})
            if read_empty and not told_reads:
                told_reads = True
                retry = T["READS_EMPTY"].format(statements=listed(statements), tables=", ".join(read_empty))
                continue
            bad = self.bad_checks(sqls)
            if bad and told_checks < 2:
                told_checks += 1
                retry = CHECKS_READ.format(checks=listed(sqls), what=bad, full=self.full,
                                           moment_sql=self.moment_sql, zone=self.c.zone)
                continue
            work = self.work()
            try:
                results, error = pgapp.run_statements(self.c, work, statements, self.moment)
                if error is not None:
                    retry = T["RETRY"].format(statements=listed(statements), error=error)
                    continue
                pgapp.drain(self.c, work, self.moment)
                selects = [r for r in results if isinstance(r, dict) and "rows" in r]
                if statements and action == "ask" and selects and not any(r["rows"] for r in selects) \
                        and not told_empty:
                    told_empty = True  # asked once: a count of none can be the right answer
                    retry = T["EMPTY_RESULT"].format(statements=listed(statements))
                    continue
                wrong: list[str] = []
                if action != "ask":
                    end = self.end_of(work)
                    before, wb, _ = self.values_of(request, self.unchanged, sqls, "before")
                    after, wa, ev = self.values_of(request, end, sqls, "after") if statements else ([], [], {})
                    if ev is None:  # the number of SELECTs is wrong: no end state was read
                        ev = self.reader.evaluate(end, [])
                    diff, cells = ev.get("diff") or {}, ev.get("cells") or {}
                    # what the reference change changed as the grader sees it: the columns the app fills left out
                    changes = story_grade.run_changes({t: cells[t] for t in diff if t in cells}, self.leave)
                    changes.update({t: None for t in diff if t not in cells})
                    zones = self.zone_problems(work, sqls) if not wb + wa else []
                    if zones and told_checks < 2:
                        told_checks += 1
                        retry = CHECKS_READ.format(checks=listed(sqls), what="; ".join(zones), full=self.full,
                                                   moment_sql=self.moment_sql, zone=self.c.zone)
                        continue
                    wrong = wb + wa + zones
                    before = before if len(before) == len(sqls) else [None] * len(sqls)
                    after = after if len(after) == len(sqls) else [None] * len(sqls)
                    row.update({"checks": [{"sql": s, "before": b, "after": a} for s, b, a in zip(sqls, before, after)],
                                "touched": sorted(changes), "cells": story_grade.reference_cells(changes),
                                "changed": {t: {k: diff[t][k] for k in ("n_added", "n_removed")}
                                            for t in sorted(changes)}})
                elif statements:
                    got, why = self.answer_value(request, results)
                    row["answer_value"] = plain(got)
                    wrong = [why] if why else []
                if wrong and told_values < 2:
                    told_values += 1
                    retry = T["OTHER_VALUES"].format(statements=listed(statements) or "  (none)",
                                                     checks=f"with these SELECTs for the checks:\n{listed(sqls)}\n"
                                                     if change else "", wrong="\n".join(f"- {w}" for w in wrong))
                    continue
                if wrong:
                    row["mismatch"] = wrong
                none = not statements and action != "external"
                return {**row, "group": "다" if none else "가", "results": results}
            finally:
                self.c.cluster.drop(work)
        return {**row, "group": "!", "results": [], "error": "no statements that run and give the expected values"}

    @staticmethod
    def answer_value(request: dict, results: list[Any]) -> tuple[Any, str | None]:
        a = request["answer"]
        last = results[-1] if results else None
        if not isinstance(last, dict) or "head" not in last:
            return None, "the last statement is not a SELECT"
        try:
            got = values.from_rows(a["type"], last["head"], a.get("options"))
        except ValueError as e:
            return None, f"the last SELECT does not give one value: {e}"
        if got != values.canonical(a["type"], a["value"]):
            return got, (f"the last SELECT gives {values.shown(a['type'], plain(got))}, the expected answer is "
                         f"{values.shown(a['type'], a['value'])}")
        return got, None

    # the end states --------------------------------------------------------------------------------------------
    def judged(self, request: dict, row: dict, end: Path) -> dict:
        """An end state judged as the grader judges a finished run (its checks and the tables it changed), the
        part outside the app left out (the stand-in's receipts are graded on their own)."""
        check_row = {"cid": request["cid"], "sql": [c["sql"] for c in row["checks"]], "touched": row["touched"],
                     **({"cells": row["cells"]} if "cells" in row else {})}
        return story_grade._judge_finished(end.parent, {"answer": None}, {**request, "outside": None}, check_row,
                                           None, self.reader, self.ignore, self.leave)

    def try_outcomes(self, request: dict, row: dict) -> dict:
        """hypothesis 3's try_outcomes: end states written without the checks, labelled by a second call, each
        judged as a run is."""
        text, meta = claude("outcome", T["OUTCOME_PROMPT"].format(title=self.c.A.title, about=self.c.A.what,
                                                           moment=self.moment_text, request=request["request"],
                                                           rules=self.rules),
                                self.outcome_system, effort=OUTCOME_EFFORT, timeout=TIMEOUT)
        ends = [e for e in (llm.parse_json(text).get("ends") or []) if isinstance(e, dict)]
        kept, changes = [], []
        for i, e in enumerate(ends, 1):
            work = self.work()
            try:
                _, error = pgapp.run_statements(self.c, work, [str(s) for s in e.get("statements") or []],
                                                self.moment)
                if error:
                    kept.append({**e, "n": i, "error": error})
                    continue
                pgapp.drain(self.c, work, self.moment)
                end_rows = pgapp.rows(self.c, work)
                verdict = self.judged(request, row, self.end_of(work))
                change = change_text(self.c, self.start_rows(), end_rows)
                kept.append({**e, "n": i, "change": change, "verdict": verdict})
                changes.append((i, change))
            finally:
                self.c.cluster.drop(work)
        labels: dict[int, dict] = {}
        label_meta = None
        if changes:
            def label(texts: list[str]) -> tuple[str, dict]:
                return claude("label", T["LABEL_PROMPT"].format(title=self.c.A.title, about=self.c.A.what,
                                                                moment=self.moment_text, request=request["request"],
                                                                changes="\n\n".join(texts)),
                              T["LABEL_SYSTEM"], effort=OUTCOME_EFFORT, timeout=TIMEOUT)
            try:
                text2, label_meta = label([f"Change {i}:\n{json.dumps(ch, ensure_ascii=False, default=str)}"
                                           for i, ch in changes])
            except RuntimeError as err:  # a change of thousands of rows: their count and the first and last ones
                # the model refuses it as too long, or (a prompt of several megabytes: Joplin c3's U1-097, U1-115-U1-118
                # delete the Daily journal's 96 saved versions, whole bodies) the CLI answers nothing to read
                if "Prompt is too long" not in str(err) and "Expecting value: line 1 column 1" not in str(err):
                    raise
                text2, label_meta = label([f"Change {i}:\n{json.dumps(shortened(ch), ensure_ascii=False, default=str)}"
                                           for i, ch in changes])
                label_meta = {**label_meta, "shortened": SHOWN}
            labels = {x.get("n"): x for x in llm.parse_json(text2).get("labels") or [] if isinstance(x, dict)}
        results = []
        for e in kept:
            if "error" in e:
                results.append({"n": e["n"], "how": e.get("how"), "error": e["error"]})
                continue
            other = labels.get(e["n"], {})
            results.append({"n": e["n"], "how": e.get("how"), "does_it": bool(e.get("does_it")),
                            "labelled": other.get("does_it"), "label_why": other.get("why", ""),
                            "verdict": e["verdict"]["verdict"], "reason": e["verdict"]["reason"],
                            "side": side_effects(e["verdict"]), "statements": e.get("statements")})
        agreed = [r for r in results if "error" not in r and r["labelled"] == r["does_it"]]
        wrong = [r for r in agreed if misjudges(r, r["does_it"])]
        return {"ends": results, "agreed": len(agreed), "misjudged": wrong,
                "split": [r["n"] for r in results if "error" not in r and r["labelled"] != r["does_it"]],
                "metas": [meta, label_meta]}

    _start_rows: Any = None

    def start_rows(self) -> Any:
        with self.lock:
            if self._start_rows is None:
                self._start_rows = pgapp.rows(self.c, self.read)
        return self._start_rows

    def rewrite(self, request: dict, row: dict, misjudged: list[dict]) -> dict:
        """hypothesis 3's rewrite: the statements and checks written again with the end states the checks
        misjudged, then validated as group() validates them."""
        wrong = "\n".join(f"- end state {r['n']} ({r['how']}) does {'' if r['does_it'] else 'not '}do what the "
                          f"request asks, but the checks judge it {r['verdict']}: {r['reason']}" for r in misjudged)
        extra = T["MISJUDGED"].format(checks=listed([c["sql"] for c in row["checks"]]), wrong=wrong)
        again = self.group(request, EFFORT, extra)
        again["calls"] = row["calls"] + again.get("calls", [])
        return {**again, "rewritten": True}

    def judge_statements(self, request: dict, row: dict, statements: list[str]) -> dict:
        """An end state made again from its statements on a fresh copy of the start, judged with row's checks as a
        run is (judged)."""
        work = self.work()
        try:
            _, error = pgapp.run_statements(self.c, work, [str(s) for s in statements], self.moment)
            if error:
                return {"verdict": "error", "reason": str(error)}
            pgapp.drain(self.c, work, self.moment)
            got = self.judged(request, row, self.end_of(work))
            return {"verdict": got["verdict"], "reason": got["reason"], "side": side_effects(got)}
        finally:
            self.c.cluster.drop(work)

    def relabel(self) -> None:
        """The decisions.jsonl rows with labels (the module's docstring): every end state of the request's last
        trial, labelled by the two calls where they agreed and by hand where they did not, judged again with the
        request's checks by the grader as it is now; checks that misjudge one written again once, kept only if they
        judge every end state rightly. A request the trials left out (a review row with leave_out) is tried the same
        way with its checks written last, so a change to the grader is tried on it too."""
        requests = {r["cid"]: r for r in self.requests()}
        rows = {r["cid"]: r for r in read_jsonl(self.out / "rows.jsonl")}
        left = {r["cid"]: r["row"] for r in read_jsonl(self.out / "review.jsonl") if r.get("leave_out") and "row" in r}
        trials = {t["cid"]: t for t in read_jsonl(self.out / "outcomes.jsonl")}  # each request's last trial
        done = {(r["cid"], r.get("decision_sha")) for r in read_jsonl(self.out / "relabelled.jsonl")}
        decided = {d["cid"]: d for d in read_jsonl(self.out / "decisions.jsonl") if d.get("decision") == "labels"}
        for cid, d in decided.items():  # a request's last decision row, tried once
            sha = hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
            if (cid, sha) in done:
                continue
            row = rows.get(cid) or left.get(cid)
            if cid not in requests or row is None or cid not in trials:
                print(cid, "not kept, or has no checks or trial: its labels are not tried", flush=True)
                continue
            request, by_hand = requests[cid], {x["n"]: x for x in d["labels"]}
            unlabelled = [e["n"] for e in trials[cid]["ends"] if "error" not in e and e["n"] not in by_hand
                          and e.get("labelled") != e.get("does_it")]
            if unlabelled:
                print(cid, f"end states {unlabelled} of its last trial were labelled differently and have no hand "
                      "label: not tried", flush=True)
                continue
            labelled = []
            for e in trials[cid]["ends"]:
                if "error" in e:
                    continue
                if e["n"] in by_hand:
                    does_it, why = bool(by_hand[e["n"]]["does_it"]), by_hand[e["n"]]["why"]
                else:
                    does_it, why = bool(e["does_it"]), ""
                labelled.append({"n": e["n"], "how": e.get("how"), "does_it": does_it, "why": why,
                                 "by_hand": e["n"] in by_hand, "statements": e.get("statements") or [],
                                 **self.judge_statements(request, row, e.get("statements") or [])})
            wrong = [x for x in labelled if misjudges(x, x["does_it"])]
            if not wrong:
                if cid not in rows:  # left out by the trials, judged rightly now
                    self.append("rows", {**row, "hand_labels": [{k: x[k] for k in ("n", "does_it", "verdict",
                                                                                 "reason")} for x in labelled]})
                self.append("relabelled", {"cid": cid, "decision_sha": sha, "kept": True, "rewritten": False,
                                           "labelled": labelled})
                print(cid, "the checks judge every end state as labelled", flush=True)
                continue
            outcome: dict[str, Any] = {"cid": cid, "decision_sha": sha, "labelled": labelled}
            if d.get("rewrite") is False:  # checks the trials wrote twice already: judged again only
                self.append("relabelled", {**outcome, "kept": False, "rewritten": False,
                                           "misjudged": [x["n"] for x in wrong]})
                print(cid, f"still misjudges end states {[x['n'] for x in wrong]}: it stays left out", flush=True)
                continue
            misjudged = [{**x, "how": f"{x['how']} ({x['why']})" if x["why"] else x["how"]} for x in wrong]
            again = self.rewrite(request, row, misjudged)
            if again.get("group") == "가" and not again.get("mismatch"):
                retry = self.try_outcomes(request, again)
                self.append("outcomes", {"cid": cid, "try": "hand labels", **retry})
                hand = [{**x, **self.judge_statements(request, again, x["statements"])} for x in labelled]
                outcome.update(retry_misjudged=[x["n"] for x in retry["misjudged"]],
                               hand=[{k: x[k] for k in ("n", "does_it", "verdict", "reason")} for x in hand])
                if not retry["misjudged"] and not any(misjudges(x, x["does_it"]) for x in hand):
                    self.split_review(request, retry)
                    self.append("rows", {**again, "outcomes": {"agreed": retry["agreed"], "split": retry["split"]},
                                         "hand_labels": outcome["hand"]})
                    self.append("relabelled", {**outcome, "kept": True, "rewritten": True,
                                               "split_again": retry["split"]})
                    print(cid, "the checks written again judge every end state rightly", flush=True)
                    if retry["split"]:
                        print(cid, f"end states {retry['split']} of the new trial are labelled differently: label "
                              "them in a new decision row", flush=True)
                    continue
            self.append("review", {"cid": cid, "leave_out": True, "why": "the checks misjudge an end state labelled "
                                   "by hand, and the ones written again do not judge every end state rightly",
                                   "row": again})
            self.append("relabelled", {**outcome, "kept": False, "rewritten": True})
            print(cid, "LEAVE OUT: add it to requests/left_out.jsonl", flush=True)

    def rejudge(self, workers: int) -> None:
        """Every kept request's checks tried again, by the grader as it is now, on the end states of the trial they
        passed (a request's last trial in outcomes.jsonl), each by its agreed label or the hand label of
        decisions.jsonl: rejudged.jsonl holds every end state with its verdict now, whether that changed, and whether
        the checks misjudge it (which needs a decision row for relabel) or it does the request but fails on what else
        it changed (side, README.md §채점)."""
        requests = {r["cid"]: r for r in self.requests()}
        rows = {r["cid"]: r for r in read_jsonl(self.out / "rows.jsonl")}
        trials = {t["cid"]: t for t in read_jsonl(self.out / "outcomes.jsonl")}
        hand = {d["cid"]: {x["n"]: bool(x["does_it"]) for x in d.get("labels") or []}
                for d in read_jsonl(self.out / "decisions.jsonl") if d.get("decision") == "labels"}
        todo = [c for c in rows if c in requests and c in trials]

        def one(cid: str) -> list[dict]:
            found = []
            for e in trials[cid]["ends"]:
                if "error" in e:
                    continue
                now = self.judge_statements(requests[cid], rows[cid], e.get("statements") or [])
                if e["n"] in hand.get(cid, {}):
                    does_it, by = hand[cid][e["n"]], "hand"
                elif e.get("labelled") == e.get("does_it"):
                    does_it, by = bool(e.get("does_it")), "agreed"
                else:
                    does_it, by = None, "split, no hand label"
                found.append({"cid": cid, "n": e["n"], "was": e.get("verdict"), **now, "does_it": does_it,
                              "label": by, "changed": now["verdict"] != e.get("verdict"),
                              "misjudged": does_it is not None and misjudges(now, does_it),
                              "does_it_but_side": bool(does_it) and now["verdict"] != "correct" and now["side"]})
            return found
        found: list[dict] = []
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for got in pool.map(one, todo):
                found += got
        (self.out / "rejudged.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in found),
                                                 encoding="utf-8")
        counts = {k: sorted({x["cid"] for x in found if x[k]}) for k in ("changed", "misjudged", "does_it_but_side")}
        unlabelled = sorted({x["cid"] for x in found if x["does_it"] is None})
        print(f"{len(todo)} requests, {len(found)} end states judged again: verdict changed {counts['changed']}, "
              f"misjudged {counts['misjudged']}, do the request but fail on what else they changed "
              f"{sum(x['does_it_but_side'] for x in found)} in {counts['does_it_but_side']}, split without a hand "
              f"label {unlabelled}", flush=True)

    def split_review(self, request: dict, trial: dict) -> None:
        split = [e for e in trial["ends"] if e["n"] in trial["split"]]
        if split:
            self.append("review", {"cid": request["cid"], "kind": "end states labelled differently", "ends": split})

    def one(self, request: dict, first: dict | None = None) -> tuple[str, dict]:
        """hypothesis 3's one(); first: a group() row that found no place for the request, written before."""
        no_place = [first] if first else []
        while True:
            row = self.group(request, EFFORT)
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
        if request["cell"]["action"] in ("ask", "external"):
            return "rows", row
        trial = self.try_outcomes(request, row)
        self.append("outcomes", {"cid": request["cid"], "try": 1, **trial})
        if not trial["misjudged"]:
            self.split_review(request, trial)
            return "rows", {**row, "outcomes": {"agreed": trial["agreed"], "split": trial["split"]}}
        again = self.rewrite(request, row, trial["misjudged"])
        if again.get("group") != "가" or again.get("mismatch"):
            return "review", {"cid": request["cid"], "leave_out": True, "why": "the checks misjudge end states and "
                              "the rewritten ones do not run or give the expected values", "row": again}
        retry = self.try_outcomes(request, again)
        self.append("outcomes", {"cid": request["cid"], "try": 2, **retry})
        if retry["misjudged"]:
            return "review", {"cid": request["cid"], "leave_out": True, "why": "the checks still misjudge end states "
                              "after they were written again", "row": again}
        self.split_review(request, retry)
        return "rows", {**again, "outcomes": {"agreed": retry["agreed"], "split": retry["split"]}}

    # files -----------------------------------------------------------------------------------------------------
    def append(self, kind: str, row: dict) -> None:
        with self.lock, open(self.out / f"{kind}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    def requests(self) -> list[dict]:
        return kept_requests(self.app)

    def write(self, workers: int, only: list[str] | None) -> None:
        done = {r["cid"] for k in ("rows", "skipped", "review") for r in read_jsonl(self.out / f"{k}.jsonl")
                if k != "review" or "row" in r}
        todo = [r for r in self.requests() if r["cid"] not in done and (not only or r["cid"] in only)]
        print(f"{len(todo)} requests to write ({len(done)} done)", flush=True)
        self.run_all(todo, workers, lambda r: self.one(r))

    def confirm(self, workers: int) -> None:
        requests = {r["cid"]: r for r in self.requests()}
        todo = [r for r in read_jsonl(self.out / "skipped.jsonl") if len(r.get("no_place") or [r]) < CANNOT_HOLD]
        print(f"{len(todo)} skipped requests one call decided", flush=True)
        firsts = {r["cid"]: r["row"] for r in todo}
        self.run_all([requests[c] for c in firsts], workers, lambda q: self.one(q, first=firsts[q["cid"]]))

    def run_all(self, todo: list[dict], workers: int, fn: Any) -> None:
        """fn for every request of todo, `workers` at a time. The first runs alone: every call of a group shares one
        system prompt (the documentation and the person's data, about 200,000 tokens), and calls that start together
        each write it to the prompt cache, while calls that start after one has written it read it instead."""
        def keep(cid: str, result: Any) -> None:
            try:
                kind, row = result()
            except Exception as e:  # noqa: BLE001 - one request's failure (a usage limit too) is run again later
                print(cid, "FAILED", f"{type(e).__name__}: {str(e)[:300]}", flush=True)
                return
            self.append(kind, row)
            print(cid, kind, str(row.get("why") or row.get("missing") or "")[:200], flush=True)
        if not todo:
            return
        keep(todo[0]["cid"], lambda: fn(todo[0]))
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(fn, r): r["cid"] for r in todo[1:]}
            for f in as_completed(futures):
                keep(futures[f], f.result)


WORKING = ("rows", "skipped", "review", "outcomes", "relabelled", "rejudged", "decisions")


def with_checks(folder: Path) -> set[str]:
    """The requests that have check SELECTs now: a kept row with checks, or a review row whose written row has them
    (one left in review), and no hand "missing" decision (assemble's order)."""
    rows = {r["cid"]: r for r in read_jsonl(folder / "rows.jsonl")}
    review = {r["cid"]: r["row"] for r in read_jsonl(folder / "review.jsonl") if isinstance(r.get("row"), dict)}
    missing = {d["cid"] for d in read_jsonl(folder / "decisions.jsonl") if d.get("decision") == "missing"}
    return {c for c, r in {**review, **rows}.items() if r.get("checks") and c not in missing}


def reset(app: str, tables: str, cids: list[str], aside: str, every: bool = False) -> list[str]:
    """The module docstring's reset: the folder copied whole to checks.<tables>.<aside>, then the given requests that
    have check SELECTs taken out of the working files, to be written again by write."""
    if not re.fullmatch(r"[\w.-]+", aside):
        raise SystemExit(f"--aside must be letters, digits, '.', '-' and '_': {aside!r}")
    folder = env.app_out(app) / f"checks.{tables}"
    copy = folder.with_name(f"{folder.name}.{aside}")
    if copy.exists():
        raise SystemExit(f"{copy} is there already: pick another --aside")
    have = with_checks(folder) if not every else set(cids)
    scope = [c for c in dict.fromkeys(cids) if c in have]
    kept = [c for c in dict.fromkeys(cids) if c not in have]
    shutil.copytree(folder, copy, symlinks=True)
    taken: dict[str, int] = {}
    drop = set(scope)
    for kind in WORKING:
        path = folder / f"{kind}.jsonl"
        if not path.exists():
            continue
        lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        keep = []
        for x in lines:
            r = json.loads(x)
            if r.get("cid") in drop and (kind != "decisions" or r.get("decision") != "missing"):
                continue
            keep.append(x)
        taken[kind] = len(lines) - len(keep)
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
        tmp.replace(path)
    (folder / f"again.{aside}.txt").write_text("".join(c + "\n" for c in scope), encoding="utf-8")
    print(json.dumps({"app": app, "tables": tables, "aside": str(copy), "given": len(dict.fromkeys(cids)),
                      "with_checks": len(scope), "kept_without_checks": len(kept), "lines_taken_out": taken}))
    return scope


def restore(app: str, tables: str, cids: list[str], aside: str) -> list[str]:
    """reset's reverse: the given requests' lines of every working file copied back from checks.<tables>.<aside>, so
    that they are graded with the checks written there (REQUIREMENTS.md §평가, the 2026-12-03 line on Immich Built's
    outside-150 checks: only the ones the new rule can change are written again). A request that already has a row,
    skipped row or review row in the working files is refused: it was written again and keeps that."""
    folder = env.app_out(app) / f"checks.{tables}"
    copy = folder.with_name(f"{folder.name}.{aside}")
    if not copy.is_dir():
        raise SystemExit(f"no {copy}")
    have = {r["cid"] for k in ("rows", "skipped", "review") for r in read_jsonl(folder / f"{k}.jsonl")}
    clash = sorted(set(cids) & have)
    if clash:
        raise SystemExit(f"already in {folder}: {clash[:10]} ({len(clash)})")
    want, added = set(cids), {}
    for kind in WORKING:
        src = copy / f"{kind}.jsonl"
        if not src.exists():
            continue
        lines = [x for x in src.read_text(encoding="utf-8").splitlines() if x.strip() and json.loads(x).get("cid") in want]
        with (folder / f"{kind}.jsonl").open("a", encoding="utf-8") as out:
            out.write("".join(x + "\n" for x in lines))
        added[kind] = len(lines)
    found = {json.loads(x)["cid"] for k in ("rows", "skipped", "review") if (copy / f"{k}.jsonl").exists()
             for x in (copy / f"{k}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()} & want
    print(json.dumps({"app": app, "tables": tables, "from": str(copy), "given": len(want), "restored": len(found),
                      "not_in_copy": sorted(want - found), "lines_added": added}))
    return sorted(found)


def cid_list(only: list[str] | None, only_file: Path | None) -> list[str] | None:
    """--only and --only-file together, in order; None when neither is given."""
    if not only and not only_file:
        return None
    out = list(only or [])
    if only_file:
        text = only_file.read_text(encoding="utf-8")
        if text.lstrip().startswith("{"):
            out += json.loads(text)["cids"]
        else:
            out += [x.strip() for x in text.splitlines() if x.strip()]
    return out


def kept_requests(app: str) -> list[dict]:
    path = env.app_out(app) / "requests" / "request_set.jsonl"
    left_out = {r["cid"] for r in read_jsonl(env.app_out(app) / "requests" / "left_out.jsonl")}
    return [r for r in read_jsonl(path) if not r.get("excluded") and r["cid"] not in left_out]


def assemble(app: str, tables: str) -> dict:
    """The grader's file for each condition of the group (<app>/<cond>/checks.jsonl): a row for every request that
    has its checks or was found to have no place; a request still in review.jsonl with no decision has none (the
    grader fails a change request without a row)."""
    _, files = GROUPS[tables]
    folder = env.app_out(app) / f"checks.{tables}"
    rows = {r["cid"]: r for r in read_jsonl(folder / "rows.jsonl")}
    skipped = {r["cid"]: r for r in read_jsonl(folder / "skipped.jsonl") if len(r.get("no_place") or []) >= CANNOT_HOLD}
    review = {r["cid"] for r in read_jsonl(folder / "review.jsonl") if "row" in r}
    missing = {d["cid"]: d for d in read_jsonl(folder / "decisions.jsonl") if d.get("decision") == "missing"}
    out_rows, absent = [], []
    for q in kept_requests(app):
        cid = q["cid"]
        if cid in missing:  # a hand decision: the start has no place for what the request relies on
            out_rows.append({"cid": cid, "sql": [], "touched": [], "missing": missing[cid]["reason"]})
        elif cid in rows:
            r = rows[cid]
            out_rows.append({"cid": cid, "sql": [c["sql"] for c in r.get("checks") or []],
                             "touched": r.get("touched") or [], **({"cells": r["cells"]} if "cells" in r else {})})
        elif cid in skipped:
            out_rows.append({"cid": cid, "sql": [], "touched": [], "missing": skipped[cid].get("missing") or
                             "; ".join(m for m in skipped[cid].get("no_place") or [] if m)})
        else:
            absent.append(cid)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out_rows)
    for cond in files:
        target = env.app_out(app) / cond / "checks.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.with_suffix(".jsonl.tmp").write_text(text, encoding="utf-8")
        target.with_suffix(".jsonl.tmp").replace(target)
    summary = {"rows": len(out_rows), "with_checks": sum(1 for r in out_rows if r["sql"]),
               "missing": sum(1 for r in out_rows if "missing" in r),
               "missing_by_hand": sorted(set(missing) & {r["cid"] for r in out_rows}), "no_row": absent,
               "in_review": sorted(review & set(absent)), "files": [f"{app}/{c}/checks.jsonl" for c in files]}
    (folder / "assembled.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) and k != "files" else v) for k, v in summary.items()}))
    return summary


SHOWN = 10  # rows shown at each end of a long list in a shortened change
CUT = 1500  # characters shown at each end of a long text in a shortened change


def _cut(value: Any) -> Any:
    """A long text (a note's body, a saved version's body) as its first and last characters with the count between."""
    if isinstance(value, str) and len(value) > 2 * CUT:
        return f"{value[:CUT]} [... {len(value) - 2 * CUT} more characters ...] {value[-CUT:]}"
    if isinstance(value, dict):
        return {k: _cut(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_cut(v) for v in value]
    return value


def shortened(change: dict[str, Any]) -> dict[str, Any]:
    """A change_text the labelling call is given only when the whole one does not fit the model's prompt (an end
    state that removes or adds thousands of rows, such as a workflow's 1,240 logged runs, or removes rows of
    megabytes of text, such as the 96 saved versions of a long note): each list longer than 2 * SHOWN rows becomes its
    count with its first and last SHOWN rows, in the order change_text lists them, as the person's data is shown
    (pgapp.state_text), and each text longer than 2 * CUT characters is cut to its first and last CUT. A change that
    fits is given whole, so every other request's labels come from the same prompt as before."""
    out: dict[str, Any] = {}
    for t, parts in change.items():
        out[t] = {}
        for kind, rows in parts.items():
            if len(rows) > 2 * SHOWN:
                out[t][kind] = {"count": len(rows), f"the first {SHOWN}": _cut(rows[:SHOWN]),
                                f"the last {SHOWN}": _cut(rows[-SHOWN:])}
            else:
                out[t][kind] = _cut(rows)
    return out


def change_text(cond: pgapp.Cond, before: Any, after: Any) -> dict[str, Any]:
    """What changed in the person's terms for the labelling call (hypothesis 3's frame._diff): per stored or runtime
    table the rows added, the rows removed, and the changed values with the old and the new, hidden columns left out."""
    hidden = cond.hidden()
    out: dict[str, Any] = {}
    for t in sorted(set(cond.person_tables()) & (set(before) | set(after))):  # stored and runtime tables
        a, b = before.get(t, {}), after.get(t, {})
        skip = hidden.get(t, set())

        def keep(r: dict) -> dict:
            return {k: v for k, v in r.items() if k not in skip}
        added = [keep(b[k]) for k in b if k not in a]
        removed = [keep(a[k]) for k in a if k not in b]
        changed = []
        for k in a:
            if k in b:
                cols = {c: [a[k].get(c), b[k].get(c)] for c in (set(a[k]) | set(b[k])) - skip
                        if not pgapp.RT.same_value(a[k].get(c), b[k].get(c))}
                if cols:
                    changed.append({"row": json.loads(k), "changed": cols})
        if added or removed or changed:
            out[t] = {**({"added": added} if added else {}), **({"removed": removed} if removed else {}),
                      **({"changed": changed} if changed else {})}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("write", "confirm", "rejudge", "relabel", "assemble", "reset", "restore"))
    ap.add_argument("--app", required=True)
    ap.add_argument("--tables", required=True, choices=sorted(GROUPS))
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--only-file", type=Path, help="cids, one a line, or a JSON object with \"cids\"")
    ap.add_argument("--aside", help="reset: the name the folder's copy gets, checks.<tables>.<NAME>; restore: the copy "
                                    "to take the requests' lines from")
    ap.add_argument("--all-given", action="store_true", help="reset: every given request, with check SELECTs or not")
    ap.add_argument("--copy-lock", type=Path, help="the runs' folder whose copy lock the start's copies also take")
    a = ap.parse_args()
    only = cid_list(a.only, a.only_file)
    if a.step == "assemble":
        assemble(a.app, a.tables)
        return
    if a.step == "restore":
        if not only or not a.aside:
            raise SystemExit("restore needs --only or --only-file, and --aside (the copy to take them from)")
        restore(a.app, a.tables, only, a.aside)
        return
    if a.step == "reset":
        if not only or not a.aside:
            raise SystemExit("reset needs --only or --only-file, and --aside")
        reset(a.app, a.tables, only, a.aside, a.all_given)
        return
    g = Group(a.app, a.tables, a.copy_lock)
    try:
        if a.step == "write":
            g.write(a.workers, only)
        elif a.step == "rejudge":
            g.rejudge(a.workers)
        elif a.step == "relabel":
            g.relabel()
        else:
            g.confirm(a.workers)
    finally:
        g.close()


if __name__ == "__main__":
    main()
