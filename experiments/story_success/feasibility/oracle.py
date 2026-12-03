"""Feasible agent action trajectories for the first experiment's bound (../README.md §상한을 feasible trajectory 로
판정하기; the user's rule is ../../../REQUIREMENTS.md §평가, the first experiment's line): a story is within the bound
of a condition when a trajectory of that condition's agent actions, from its app and initial state, reaches the
request's expected result. A run of the experiment that succeeded is such a trajectory. For a run that failed, a
stronger agent tries to make one, through the same runner, prompt, tools, app copy and grading as the run itself:
the runner's model endpoint is a relay (relay.py) whose replies come from one Claude Code session.

    python3 -I feasibility/oracle.py targets   [--apps A ...]          the failed runs of the evaluated stories
    python3 -I feasibility/oracle.py prepare   --app A --cond C          start copies (c1: and our own instances)
    python3 -I feasibility/oracle.py attempt   --app A --cond C --phase 1|2 [--only CID ...] [--limit N] [--workers W]
    python3 -I feasibility/oracle.py grade     --app A --cond C --phase 1|2
    python3 -I feasibility/oracle.py computed  --app A --cond C          phase 2's answers: computed, not typed in
    python3 -I feasibility/oracle.py explain   --app A --cond C          why no trajectory, and that reason's check
    python3 -I feasibility/oracle.py sets                                 feasible_sets.json from all of the above
    python3 -I feasibility/oracle.py status
    python3 -I feasibility/oracle.py down      --app A --cond C          our instances and copies removed
    python3 -I feasibility/oracle.py run       [--apps ...] [--conds ...] [--limit N] [--workers W]   all, in order

Run on casablanca from a deployed copy (scripts/casa.py run NAME -- python3 -I feasibility/oracle.py ...).

The steps (the user's rule of 2026-12-01, ../../../REQUIREMENTS.md §평가, the first experiment's line):
  1. targets: for each app and condition, the evaluated requests (the driver's story_limit, k 150, where it kept one;
     every request it ran otherwise) whose run is recorded and graded (runs/<app>-<cond>-<date>/grades.jsonl, the
     driver's tag from that grading's grading.json) and did not succeed. A failed run whose cause the experiment's
     cause call and its check agreed is no_place (causes.jsonl) is outside the bound with no attempt; the others are
     the targets. A run whose cause is not chosen yet, or that the driver will make again, is pending.
  2. attempt, phase 2 (one attempt per target): the runner's run_unit (../harness/state_runner.py or api_runner.py,
     unchanged) on our own copy of the condition's start (prepare), its model a relay. One `claude -p` process per
     run, claude-opus-5-5 at high effort, with no tools (--safe-mode --tools ""), so it sees only what the run's worker
     sends: the run's whole prompt (the demonstration and the task, as the experiment's agent gets it) and each code
     block's output, and, in the first message, the expected result and an earlier failed attempt with why it was
     graded wrong (a phase-1 run where there is one, else the experiment's own run). An answer must still be computed
     from what the tools return; `computed` has another call check that on each correct phase-2 run of a question.
     Phase 1 (the same session not told the expected result) ran only in the batch of 2026-11-29 (the first three
     apps); its runs are kept and graded again with the current grading, and one that reaches the result counts.
  3. explain, for a target no attempt got right: one call says whether a trajectory exists and, if not, why (the app
     has no place or function for it, the start lacks a fact the expected result needs, the request reads two ways,
     the grading is wrong...); another call, which did not write it, checks it (principle 5). explain-<date>.jsonl.
  4. sets: per app and condition, feasible = the experiment's successful runs + phase 1's + phase 2's that pass the
     check; infeasible = no_place agreed in step 1, or explained and agreed; the rest undecided or pending.
Every run is graded with scripts/story_grade.py, as the experiment's runs are, so a later change of the grading rules
re-grades them the same way (grade again; nothing else changes).

Where things are, all under $STORY_SUCCESS_OUT/runs/feasibility/ (under runs/, where the outside-service stand-in
records a run's calls; not under the driver's runs/<tag>/): <app>/<cond>/a1/ and a2/ (the runs, <cid>/seed100/ as
the runner leaves them, plus oracle.json and oracle_events.jsonl), grade-a1/ and grade-a2/ (story_grade.py's out),
relay/ (each run's endpoint state folder), computed.jsonl, explain.jsonl, prepared.json; targets.json and
feasible_sets.json at the top. Our copies: ssfz_<app>_<cond>_start (made once from the condition's start database,
under the driver's copy lock, its tables' hashes compared with the driver's) and ssfz_<app>_<cond>_grade; condition
1's instances are the pool's instances FIRST_INDEX.. (their own names, ports and databases; pools.py), started over
our copy, never the driver's. Teardown removes only ours: not pools.py's down, which would let the stack's clock run
for the driver's instances too.

The driver's limits for these runs (2026-11-29): at most 8 at a time, nothing written under runs/<tag>/, our own
instances and copies. Standard library, psycopg (casablanca's python3).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import itertools
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EXP = HERE.parent  # experiments/story_success
sys.path[:0] = [str(HERE), str(EXP / "harness"), str(EXP / "scripts"), str(EXP.parent / "shared" / "eval")]
import env  # noqa: E402  (../scripts/env.py)
import llm  # noqa: E402  (../../shared/eval/llm.py: launch, claude, parse_json)
from relay import Relay  # noqa: E402

MODEL = "claude-opus-5-5"
EFFORT = "high"
SEED = 100
DATE = "20261201"  # the experiment's grading of the runs the targets come from (runs/<app>-<cond>-DATE/)
BASE_DATE = DATE
APPS = ("listenbrainz", "wger", "immich", "tasksorg", "zotero", "joplin")
CONDS = ("c1", "c2", "c3")
# condition 1's own instances: pools.py instance(FIRST..FIRST+3), apart from the driver's (Tasks.org's pool has 28
# emulator slots, the others 90 ports)
FIRST_INDEX, FIRST_DEFAULT = {"tasksorg": 20}, 80
# Tasks.org's are emulators: four booting at once on a busy casablanca (load 43, 2026-12-01 15:11) failed to install
# the APK on three of them (tasksorg_env.emu_up's five tries), so it starts two
INSTANCES, INSTANCES_DEFAULT = {"tasksorg": 2}, 4
# Tasks.org's emulators are processes of the job that started them (tasksorg_env.emu_up's nohup under the job's tmux
# session) and end with it, unlike the other pools' containers: the pilot's ended at 16:03 on 2026-12-01 and the next
# job's runs found no device. So prepare and run Tasks.org's condition 1 in one job: `down` it, then `run` it.
WORKERS = 8  # runs at a time, all apps and conditions together (the driver's limit)
# runs the driver makes again (their first records failed for its own reason): pending, never targets
REDO: dict[tuple[str, str], set[str]] = {}
# The user's rule of 2026-12-01 (../../../REQUIREMENTS.md §평가, the first experiment's line): a failed run whose cause,
# chosen by the experiment's cause call and agreed by its check (scripts/causes.py: final), is that the condition's app
# keeps nowhere the information the request needs, is outside the bound without another attempt.
NO_PLACE = "no_place"
FIRST_CALL_WAIT = 4200  # seconds for a run's first model call (a lease, a reset and the server start come first)
NEXT_CALL_WAIT = 3600  # seconds between a reply and the next call (the code runs; an API call may take 300 s)
TURN_TIMEOUT = 1500  # seconds one Claude turn may take (under relay.REPLY_WAIT)
END_RUN = "I cannot go on with this task.\n\n```python\napis.supervisor.complete_task(status=\"fail\")\n```"
TRAJ_CAP = 24000  # characters of a trajectory shown to a later call
LIMIT = re.compile(r"hit your .{0,40}limit|usage limit|rate limit", re.I)  # llm.CallFailed's test of a usage limit

SYSTEM = """You are the AI assistant in the conversation that follows, working for the person who wrote its task.
The first message holds the conversation so far in its own format: sections headed USER: and ASSISTANT: (the
demonstration, then the person's task in the last USER: section). Every later message is the output of your last
code block, as the environment returns it.

Reply with your next ASSISTANT turn only, the way the demonstration's assistant turns are written: a few sentences
of reasoning, then exactly one ```python code block. The code runs in a Python REPL in which `apis` is defined; what
it prints comes back to you. Use only `apis` and what your code prints: nothing else is available to you. Do what the
task asks and nothing more, and finish as the demonstration shows, with apis.supervisor.complete_task (with the answer
when the task asks for one, or status="fail" when the APIs cannot do the task)."""

SECOND = """

This is a second attempt at the same task. A first attempt did not reach the right outcome; the first message ends
with what the right outcome is, the first attempt's code and outputs, and why it was judged wrong. Use that to find a
way to the outcome with the same APIs. The outcome counts only if your code reaches it through them: an answer must be
the value your code computed from what the APIs returned, never a value you type in because you were told it, and a
change must be made through the APIs. If you find that the APIs cannot reach that outcome, say why in one paragraph
of reasoning and finish with apis.supervisor.complete_task(status="fail")."""

COMPUTED_SYSTEM = """You check one run of an AI assistant that answered a person's question through an app's APIs.
It was told the right answer beforehand and asked to reach it only through the APIs. Decide whether its final answer
is a value its code computed from what the APIs returned (counted, read, summed, chosen from the returned rows), or a
value it typed in (written as a literal, or picked without the returned data supporting it). Answer in JSON only:
{"computed": true or false, "rule_grounded": true or false,
 "rule_evidence": "<returned facts or interface rules that justify the selection/calculation predicate>",
 "reason": "<one or two sentences>"}
Check TWO things: the selected values come from returned data, AND the rule selecting them actually answers the
person's question. Code returning a data-derived list is insufficient when its predicate is an invented proxy.
In particular, a record's presence is not evidence that it changed since a cutoff; a creation/modification time
for one object is not automatically a text-change time for another. Identify the exact returned fact or documented
rule that establishes each required temporal or causal relationship. If that relationship is missing, or the
run admits its rule is a loose stand-in, rule_grounded and computed must both be false even if the answer matches
the supplied expected answer. Use the actual task's timezone, never invent a timezone to fit the answer."""

EXPLAIN_SYSTEM = """You decide whether an app lets an AI assistant do a person's request, from the record of two
failed attempts. The assistant acts only through the interface described (an API's functions, or SQL statements over
the app's tables), from the app's data as it was when the request came. The second attempt knew the right outcome.

Say whether a sequence of the interface's actions exists that reaches the right outcome from that data. Answer in
JSON only:
{"verdict": "no_trajectory" | "trajectory_exists" | "undecided",
 "kind": "no_place" | "no_function" | "data_missing" | "app_refuses" | "ambiguous" | "grading" | "agent_error" | "other",
 "reason": "<two or three sentences: what is missing or what the attempts got wrong>",
 "evidence": "<the table, column, function or output that shows it>"}
no_place: the app keeps nowhere the information the request needs. no_function: no action of the interface reads or
does what it needs. data_missing: the app could hold it, but the data does not have what the right outcome assumes.
app_refuses: the app rejects every way to do it. ambiguous: the request reads two ways and the attempts took the
other. grading: an attempt did reach the outcome but was judged wrong. agent_error: a trajectory exists and the
attempts missed it (then the verdict is trajectory_exists)."""

CHECK_SYSTEM = """You check another reader's decision about whether an app lets an AI assistant do a person's
request. Read the same record and decide for yourself, then say whether you agree. Answer in JSON only:
{"agree": true or false, "verdict": "no_trajectory" | "trajectory_exists" | "undecided", "reason": "<one or two
sentences>"}"""


# ── where things are ──────────────────────────────────────────────────────────────────────────────────────────────
def root() -> Path:
    name = "feasibility" if DATE == BASE_DATE else f"feasibility-{DATE}"
    return env.out_root() / "runs" / name


def cdir(app: str, cond: str) -> Path:
    return root() / app / cond


def phase_dir(app: str, cond: str, phase: int) -> Path:
    return cdir(app, cond) / f"a{phase}"


def graded_dir(app: str, cond: str, date: str | None = None) -> Path:
    return env.out_root() / "runs" / f"{app}-{cond}-{date or DATE}"


def tag_of(app: str, cond: str, date: str | None = None) -> str:
    """The driver's tag of a condition's runs, as the experiment's grading of `date` recorded it (grading.json):
    e2wger for the first three apps (ListenBrainz's condition 1: e2wger-c1env, its runs made again after the
    environment's fixes), the new apps' own tags."""
    return json.loads((graded_dir(app, cond, date) / "grading.json").read_text(encoding="utf-8"))["tag"]


def driver_dir(app: str, cond: str) -> Path:
    return env.out_root() / "runs" / tag_of(app, cond) / app / cond


def run_of(app: str, cond: str, cid: str) -> Path:
    """The experiment's run of a request as the grading of DATE read it: its input/ link (ListenBrainz c1's grading
    merges the runs of e2wger and e2wger-c1env), else the driver's folder."""
    link = graded_dir(app, cond) / "input" / cid / f"seed{SEED}"
    return link if link.exists() or DATE != BASE_DATE else driver_dir(app, cond) / cid / f"seed{SEED}"


def first_index(app: str) -> int:
    return FIRST_INDEX.get(app, FIRST_DEFAULT)


def mine(app: str, cond: str, what: str) -> str:
    suffix = "" if DATE == BASE_DATE else f"_{DATE}"
    return f"ssfz_{app}_{cond}_{what}{suffix}"


def jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def append(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


class driver_lock:
    """The driver's copy lock of a condition (../harness/common.py copy_lock: one copy of a start database at a time),
    taken read-only so that nothing under its folder is written: our one copy of its start waits for its copies."""

    def __init__(self, app: str, cond: str):
        self.path = driver_dir(app, cond) / ".copy.lock"

    def __enter__(self):
        if not self.path.exists():
            raise SystemExit(f"{self.path} is not there: is it the driver's run folder?")
        self.f = open(self.path, "r")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


# ── the experiment's inputs, as the driver reads them ─────────────────────────────────────────────────────────────
def driver():
    import driver as D  # noqa: PLC0415 - ../harness/driver.py: runner_rows, read_manifest, at, prompt_for, APPS_JSON
    return D


def manifest(app: str, cond: str) -> dict[str, Any]:
    m = driver().read_manifest(env.out_root(), app, cond)
    if m is None:
        raise SystemExit(f"no manifest for {app}/{cond}")
    return m


def rows(app: str) -> dict[str, dict[str, Any]]:
    """The runners' request rows (cid, request, now, zone, zone_text, name), as the driver gives them."""
    D = driver()
    person = manifest(app, "c2")["person"]
    return {r["cid"]: r for r in D.runner_rows(app, env.app_out(app) / "requests" / "request_set.jsonl", person)}


def request_rows(app: str) -> dict[str, dict[str, Any]]:
    """The request set's rows by cid (with the expected answer or checks)."""
    return {r["cid"]: r for r in jl(env.app_out(app) / "requests" / "request_set.jsonl")}


def about(app: str) -> tuple[str, str]:
    data = json.loads(driver().APPS_JSON.read_text(encoding="utf-8"))
    return data[app]["name"], data[app]["about"]


def story_limit(app: str) -> list[str]:
    """The evaluated requests: the driver's first 150 where it kept a story_limit (the first three apps), else every
    request it ran (the new apps ran their whole set: Tasks.org 128, Zotero 35, Joplin 102)."""
    for path in (env.out_root() / "runs" / tag_of(app, c) / f"story_limit.{app}.json" for c in CONDS):
        if path.exists():
            return list(json.loads(path.read_text(encoding="utf-8"))["cids"])
    return sorted({g["cid"] for c in CONDS for g in jl(graded_dir(app, c) / "grades.jsonl")})


def sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


# ── 1. targets ────────────────────────────────────────────────────────────────────────────────────────────────────
def targets(apps: list[str], date: str | None = None, conds: tuple[str, ...] = CONDS,
            shared: dict[str, Any] | None = None) -> dict[str, Any]:
    """The failed runs of the evaluated stories, by the experiment's grading of `date` (runs/<app>-<cond>-<date>/),
    for `apps`; the other apps' entries in targets.json are kept as they are (a batch of other apps may be reading
    them), under a lock."""
    date = date or DATE
    if date != DATE:
        raise ValueError("configure the grading date before generating targets")
    fresh: dict[str, Any] = {}
    for app in apps:
        reqs = request_rows(app)
        if shared is None:
            limit = story_limit(app)
        else:
            mapping = shared["apps"][app]["stories"]
            limit = list(mapping.values())
            if not limit or len(limit) != len(set(limit)) or any(
                    reqs.get(cid, {}).get("sid") != sid or reqs[cid].get("excluded")
                    for sid, cid in mapping.items()):
                raise ValueError(f"{app}: invalid shared story-to-request mapping")
        fresh[app] = {}
        for cond in conds:
            gfile = graded_dir(app, cond, date) / "grades.jsonl"
            graded_at = gfile.stat().st_mtime if gfile.exists() else 0.0
            grades = {g["cid"]: g for g in jl(gfile) if int(g.get("seed", SEED)) == SEED}
            causes = {c["cid"]: c for c in jl(graded_dir(app, cond, date) / "causes.jsonl")
                      if int(c.get("seed", SEED)) == SEED}
            failed, succeeded, pending, no_place = [], [], [], []
            for cid in limit:
                run = run_of(app, cond, cid)
                g = grades.get(cid)
                record = run / "record.json"
                if not record.exists() or g is None or g.get("decided_by") == "pending" or record.stat().st_mtime > graded_at \
                        or cid in REDO.get((app, cond), set()):
                    pending.append(cid)  # under way, made again by the driver after the grading, or not graded yet
                    continue
                item = {"cid": cid, "sid": reqs[cid]["sid"], "verdict": g.get("verdict"),
                        "run_sha256": sha256_file(run / "run.json")}
                if g.get("verdict") == "correct":
                    succeeded.append(item)
                elif cid not in causes:
                    pending.append(cid)  # its cause not chosen yet: whether it is a target is not known
                elif causes[cid].get("final") == NO_PLACE:
                    no_place.append(item | {"reason": causes[cid].get("reason")})
                else:
                    failed.append(item | {"cause": causes[cid].get("final")})
            fresh[app][cond] = {"failed": failed, "succeeded": succeeded, "pending": pending, "no_place": no_place}
    path = root() / "targets.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(root() / ".targets.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"apps": {}}
        out.setdefault("dates", {app: out.get("date") for app in out.get("apps", {})})
        for app in apps:
            out["apps"].setdefault(app, {}).update(fresh[app])
            out["dates"][app] = date
        out.setdefault("tags", {})
        for app in apps:
            out["tags"].setdefault(app, {}).update({c: tag_of(app, c, date) for c in conds})
        out.pop("tag", None)
        out.update(made=dt.datetime.now().isoformat(timespec="seconds"), date=date)
        write_json(path, out)
    for app in apps:
        print(app, {c: {k: len(v) for k, v in d.items()} for c, d in fresh[app].items()}, flush=True)
    return out


def load_targets() -> dict[str, Any]:
    path = root() / "targets.json"
    if not path.exists():
        raise SystemExit("no targets.json: run `targets` first")
    return json.loads(path.read_text(encoding="utf-8"))


# ── 2. our copies and instances ───────────────────────────────────────────────────────────────────────────────────
def prepare(app: str, cond: str) -> dict[str, Any]:
    D = driver()
    m = manifest(app, cond)
    folder = cdir(app, cond)
    path = folder / "prepared.json"
    if path.exists():
        print(f"{app}/{cond}: prepared already ({path})", flush=True)
        return json.loads(path.read_text(encoding="utf-8"))
    start, grade = mine(app, cond, "start"), mine(app, cond, "grade")
    rec: dict[str, Any] = {"app": app, "cond": cond, "start": start, "grade_db": grade,
                           "made": dt.datetime.now().isoformat(timespec="seconds")}
    for p in (1, 2):
        phase_dir(app, cond, p).mkdir(parents=True, exist_ok=True)
    if cond == "c1":
        import api_runner  # noqa: PLC0415
        import api_functions  # noqa: PLC0415
        import pools  # noqa: PLC0415
        pool = pools.pool_for(app, m["release"])
        template = m["template"]
        if pool.psql(f"SELECT count(*) FROM pg_database WHERE datname = '{start}'") != "1":
            with driver_lock(app, cond):
                pool.psql(f"CREATE DATABASE {start} TEMPLATE {template} OWNER {pool.owner}")
        want = json.loads((driver_dir(app, cond) / f"start.{template}.tables.json").read_text(encoding="utf-8"))
        have = api_runner.template_hashes(pool, start, phase_dir(app, cond, 1))
        if want != have:
            raise SystemExit(f"{app}/c1: {start} differs from {template} as the driver's runs captured it")
        shutil.copy(phase_dir(app, cond, 1) / f"start.{start}.tables.json", phase_dir(app, cond, 2))
        cluster = pool.cluster()
        cluster.drop(grade)
        cluster.copy(start, grade)
        if hasattr(pool, "library"):  # Immich: the template's upload library, a volume named after its template
            src, dst = pool.library(template), pool.library(start)
            pool.sh(f"docker volume inspect {dst} >/dev/null 2>&1 || {{ docker volume create {dst} >/dev/null && "
                    f"docker run --rm -v {src}:/from:ro -v {dst}:/to {pool.helper} sh -c 'cp -a /from/. /to/'; }}")
            if pool._library_sum(dst) != pool._library_sum(src):
                raise SystemExit(f"{app}/c1: the library volume {dst} differs from {src}")
        if hasattr(pool, "media"):  # wger: the template's media volume (initial_state.py pool-media), as for Immich
            src, dst = pool.media(template), pool.media(start)
            pool.sh(f"docker volume inspect {dst} >/dev/null 2>&1 || {{ docker volume create {dst} >/dev/null && "
                    f"docker run --rm --network none -v {src}:/from:ro -v {dst}:/to {pool.env.image} "
                    f"sh -c 'cp -a /from/. /to/'; }}")
            if pool.media_sha256(start) != pool.media_sha256(template):
                raise SystemExit(f"{app}/c1: the media volume {dst} differs from {src}")
        now = dt.datetime.fromisoformat(next(iter(rows(app).values()))["now"])
        title, what = about(app)
        extra = {}
        if getattr(pool, "STATE_ROWS", None):  # what the release keeps outside its database (pools.py), as the driver
            sm = manifest(app, "c2")
            import state_runner  # noqa: PLC0415
            sapp = state_runner.App(D.at(sm["app_json"]), Path(sm["three"]))
            with sapp.cluster.connect(sm["start"]) as c:
                extra["state_rows"] = [r[0] for r in c.execute(
                    f"SELECT row_to_json(t) FROM {pool.STATE_ROWS} t").fetchall()]
        instances = pool.up(first_index(app) + INSTANCES.get(app, INSTANCES_DEFAULT), start, now,
                            first=first_index(app), **extra)
        meta = {"app": app, "release": m["release"], "template": start, "now": now.isoformat(), "title": title,
                "what": what, "instances": instances}
        for p in (1, 2):
            write_json(phase_dir(app, cond, p) / "pool.json", meta)
        functions = api_functions.functions(api_functions.load(D.at(m["operations"])))
        write_json(folder / "functions.json", functions)
        rec.update(release=m["release"], template=template, instances=[i["name"] for i in instances],
                   admin=cluster.admin, base=pool.base_schema)
    else:
        import state_runner  # noqa: PLC0415
        import pgapp  # noqa: PLC0415 - ../scripts/pgapp.py: Cond.copy (a copy with what TEMPLATE does not copy)
        sapp = state_runner.App(D.at(m["app_json"]), Path(m["three"]))
        holder = pgapp.Cond(app, cond)
        want = json.loads((driver_dir(app, cond) / f"start.{m['start']}.tables.json").read_text(encoding="utf-8"))
        hashes = phase_dir(app, cond, 1) / f"start.{start}.tables.json"
        for attempt_no in (1, 2):
            with sapp.cluster.connect() as c:
                have_db = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [start]).fetchone()
            if not have_db:
                # with what CREATE DATABASE ... TEMPLATE leaves out (runtime_tester.prepare_copy: the database's own
                # settings, which the tables' text depends on: a bare copy of wger's start hashed differently in its
                # five tables with timestamps), as the driver's copies and the grading copies are made
                with driver_lock(app, cond):
                    holder.copy(m["start"], start, [sapp.user])
            hashes.unlink(missing_ok=True)
            have = state_runner.start_hashes(sapp, start, phase_dir(app, cond, 1))
            if want == have:
                break
            if attempt_no == 2:
                raise SystemExit(f"{app}/{cond}: {start} differs from {m['start']} as the driver's runs captured it, "
                                 f"in {sorted(t for t in set(want) | set(have) if want.get(t) != have.get(t))[:8]}")
            sapp.cluster.drop(start)  # ours, made otherwise before: made again as above
        shutil.copy(hashes, phase_dir(app, cond, 2))
        holder.copy(start, grade, [sapp.user])
        rec.update(source=m["start"], admin=sapp.cluster.admin, base=sapp.base)
    secrets = Path.home() / ".ss-grade"
    secrets.mkdir(mode=0o700, exist_ok=True)
    conninfo = secrets / f"fz-{app}-{cond}.conninfo"
    conninfo.write_text(rec.pop("admin") + "\n", encoding="utf-8")
    os.chmod(conninfo, 0o600)
    rec["admin_file"] = str(conninfo)
    write_json(path, rec)
    print(f"{app}/{cond}: prepared {json.dumps({k: v for k, v in rec.items() if k != 'admin_file'})}", flush=True)
    return rec


def down(app: str, cond: str) -> None:
    path = cdir(app, cond) / "prepared.json"
    if not path.exists():
        print(f"{app}/{cond}: nothing prepared")
        return
    rec = json.loads(path.read_text(encoding="utf-8"))
    if cond == "c1":
        import pools  # noqa: PLC0415
        pool = pools.pool_for(app, rec["release"])
        meta = json.loads((phase_dir(app, cond, 1) / "pool.json").read_text(encoding="utf-8"))
        for inst in meta["instances"]:  # pools.py down's per-instance part, without its stack-wide clock and template
            names = " ".join(inst.get(k) for k in ("name", "writer", "redis", "labs") if inst.get(k))
            pool.E.ssh(f"docker rm -f {names} >/dev/null 2>&1 || true")
            if inst.get("upload"):  # Immich: the instance's upload volume
                pool.E.ssh(f"docker volume rm {inst['upload']} >/dev/null 2>&1 || true")
            if inst.get("vhost"):
                pool.E.ssh(f"docker exec {pool.KEY}-mq rabbitmqctl -q delete_vhost {inst['vhost']} >/dev/null 2>&1 "
                           f"|| true")
            pool.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
        if hasattr(pool, "library"):  # Immich: our template's library volume
            pool.E.ssh(f"docker volume rm {pool.library(rec['start'])} >/dev/null 2>&1 || true")
        for db in (rec["start"], rec["grade_db"]):
            if pool.psql(f"SELECT count(*) FROM pg_database WHERE datname = '{db}'") == "1":
                pool.psql(f"ALTER DATABASE {db} ALLOW_CONNECTIONS true")  # pools.py up closed our template
            pool.psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    else:
        import state_runner  # noqa: PLC0415
        m = manifest(app, cond)
        sapp = state_runner.App(driver().at(m["app_json"]), Path(m["three"]))
        for db in (rec["start"], rec["grade_db"]):
            sapp.cluster.drop(db)
    path.rename(path.with_name("prepared.down.json"))
    print(f"{app}/{cond}: removed our instances and copies")


# ── the Claude session and one run ────────────────────────────────────────────────────────────────────────────────
class SessionFailed(RuntimeError):
    def __init__(self, text: str, usage_limit: bool = False):
        super().__init__(text)
        self.usage_limit = usage_limit


class Session:
    """One `claude -p` process for one run: each turn is a user message in (stream-json), the next assistant message
    out. The process keeps the conversation, so each turn reads the earlier ones from the prompt cache."""

    def __init__(self, system: str, log: Path, stderr: Path):
        llm.NEUTRAL_CWD.mkdir(parents=True, exist_ok=True)
        self.sysfile = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False)
        self.sysfile.write(system)
        self.sysfile.close()
        cmd = ["claude", "-p", "--safe-mode", "--tools", "", "--model", MODEL, "--effort", EFFORT,
               "--system-prompt-file", self.sysfile.name, "--input-format", "stream-json",
               "--output-format", "stream-json", "--verbose"]
        self.err = open(stderr, "ab")
        self.p = subprocess.Popen(llm.launch(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
                                  text=True, bufsize=1, cwd=llm.NEUTRAL_CWD)
        self.log = open(log, "a", encoding="utf-8")
        self.lines: "queue.Queue[str | None]" = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.turns, self.cost, self.usage, self.models = 0, 0.0, {}, set()

    def _read(self) -> None:
        for line in self.p.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def turn(self, text: str) -> str:
        msg = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
        self.log.write(json.dumps({"sent": text}, ensure_ascii=False) + "\n")
        try:
            self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.p.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise SessionFailed(f"the claude process is gone: {e}") from e
        deadline = time.monotonic() + TURN_TIMEOUT
        while True:
            try:
                line = self.lines.get(timeout=max(1.0, deadline - time.monotonic()))
            except queue.Empty:
                raise SessionFailed(f"no answer in {TURN_TIMEOUT} s") from None
            if line is None:
                self.err.flush()
                tail = Path(self.err.name).read_bytes()[-2000:].decode(errors="replace")
                raise SessionFailed(f"the claude process ended (exit {self.p.poll()}): {tail[-300:]}",
                                    usage_limit=bool(LIMIT.search(tail)) or "no account has room" in tail)
            self.log.write(line if line.endswith("\n") else line + "\n")
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "assistant":
                model = (ev.get("message") or {}).get("model")
                if model:
                    self.models.add(model)
            if ev.get("type") != "result":
                continue
            self.turns += 1
            self.cost = float(ev.get("total_cost_usd") or self.cost)
            self.usage = ev.get("usage") or self.usage
            text_out = str(ev.get("result") or "")
            if ev.get("is_error"):
                limit = ev.get("api_error_status") == 429 or bool(LIMIT.search(text_out))
                raise SessionFailed(f"claude: {text_out[:300]}", usage_limit=limit)
            return text_out

    def close(self) -> None:
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.log.close()
        self.err.close()
        Path(self.sysfile.name).unlink(missing_ok=True)


def transcript(messages: list[dict[str, Any]]) -> str:
    """The worker's first call as the prompt's own text: the sections headed USER:/ASSISTANT:/SYSTEM:."""
    return "".join(f"{m['role'].upper()}:\n{m['content']}" for m in messages)


def expected_text(req: dict[str, Any]) -> str:
    parts = []
    if req.get("answer"):
        a = req["answer"]
        opts = f" (the options the task names: {', '.join(map(str, a['options']))})" if a.get("options") else ""
        parts.append(f"The right answer: {json.dumps(a.get('value'), ensure_ascii=False)}{opts}.")
    for ch in req.get("checks") or []:
        parts.append(f"After the request: {ch['question']} -> {json.dumps(ch.get('after'), ensure_ascii=False)} "
                     f"(before it: {json.dumps(ch.get('before'), ensure_ascii=False)}).")
    if req.get("outside"):
        parts.append(f"Outside the app: {req['outside']}")
    return "\n".join(parts) or "(none recorded)"


def trajectory_text(run_dir: Path, cap: int = TRAJ_CAP) -> str:
    """A run's own turns (after the prompt's messages, which its spec's prompt gives): each assistant message and the
    output it got, shortened to cap characters, and how the run ended."""
    ran_path, spec_path = run_dir / "run.json", run_dir / "spec.json"
    if not ran_path.exists():
        return "(no record)"
    import runner  # noqa: PLC0415 - ../../shared/eval/runner.py: text_to_messages, as solve() splits the prompt
    ran = json.loads(ran_path.read_text(encoding="utf-8"))
    n0 = len(runner.text_to_messages(json.loads(spec_path.read_text(encoding="utf-8"))["prompt"])) \
        if spec_path.exists() else 0
    text = "".join(f"\n{m['role'].upper()}:\n{m['content']}" for m in (ran.get("messages") or [])[n0:])
    if len(text) > cap:
        text = text[: cap // 2] + "\n[...]\n" + text[-cap // 2:]
    return text + (f"\n(the run ended: completed {ran.get('completed')}, status {ran.get('status')}, answer "
                   f"{json.dumps(ran.get('answer'), ensure_ascii=False)}, stopped {ran.get('stopped')})")


def _reason(g: dict[str, Any] | None) -> str:
    if g is None:
        return "(not graded)"
    comp = g.get("compared")
    reason = comp.get("reason") if isinstance(comp, dict) else comp
    return f"verdict {g.get('verdict')}: {reason}"


def grade_reason(app: str, cond: str, phase: int, cid: str) -> str:
    return _reason(next((x for x in jl(cdir(app, cond) / f"grade-a{phase}" / "grades.jsonl") if x["cid"] == cid), None))


def earlier_attempt(app: str, cond: str, cid: str) -> tuple[str, Path, str]:
    """The failed attempt a second attempt and the explanation are shown: phase 1's run where there is one (the
    first three apps' batch of 2026-11-29), else the experiment's own run of the request (the rule of 2026-12-01: one
    attempt only, which knows the expected result), with why each was graded wrong."""
    if cid in valid_runs(app, cond, 1):
        return ("A first attempt (by a model that did not know the right outcome)",
                phase_dir(app, cond, 1) / cid / f"seed{SEED}", grade_reason(app, cond, 1, cid))
    g = next((x for x in jl(graded_dir(app, cond) / "grades.jsonl") if x["cid"] == cid
              and int(x.get("seed", SEED)) == SEED), None)
    return ("The experiment's own run (by a smaller model that did not know the right outcome)",
            run_of(app, cond, cid), _reason(g))


def runner_kwargs(app: str, cond: str, phase: int, row: dict[str, Any], state: Path) -> tuple[Any, dict[str, Any]]:
    D = driver()
    m = manifest(app, cond)
    out = phase_dir(app, cond, phase)
    title, what = about(app)
    if cond == "c1":
        import api_runner  # noqa: PLC0415
        functions = json.loads((cdir(app, cond) / "functions.json").read_text(encoding="utf-8"))
        return api_runner.run_unit, dict(out=out, request=row, seed=SEED, prompt_file=D.prompt_for(cond),
                                         functions=functions, state=state, max_steps=40)
    import state_runner  # noqa: PLC0415
    rec = json.loads((cdir(app, cond) / "prepared.json").read_text(encoding="utf-8"))
    return state_runner.run_unit, dict(app_json=D.at(m["app_json"]), three=Path(m["three"]), start=rec["start"],
                                       request=row, seed=SEED, prompt_file=D.prompt_for(cond), out=out, state=state,
                                       max_steps=40, zone_text=row["zone_text"], title=title, what=what)


def attempt_unit(app: str, cond: str, cid: str, phase: int) -> dict[str, Any]:
    """One run of the request through the relay (in its own process: the runners set process-wide state)."""
    out = phase_dir(app, cond, phase)
    run_dir = out / cid / f"seed{SEED}"
    done_file = run_dir / "oracle.json"
    if done_file.exists() and (run_dir / "run.json").exists():
        rec = json.loads(done_file.read_text(encoding="utf-8"))
        if not rec.get("error"):
            return rec | {"cached": True}
    if run_dir.exists():
        shutil.rmtree(run_dir)  # ours: a run that did not finish, made again whole
    row = rows(app)[cid]
    state = cdir(app, cond) / "relay" / f"a{phase}-{cid}"
    shutil.rmtree(state, ignore_errors=True)
    relay = Relay(state)
    func, kw = runner_kwargs(app, cond, phase, row, state)
    done, result = threading.Event(), {}

    def run() -> None:
        try:
            result["runner"] = func(**kw)
        except BaseException as e:  # noqa: BLE001 - kept with the run's record
            result["runner_error"] = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-2000:]}"
        finally:
            done.set()

    t0 = time.time()
    threading.Thread(target=run, daemon=True).start()
    rec: dict[str, Any] = {"app": app, "cond": cond, "cid": cid, "phase": phase, "model": MODEL, "effort": EFFORT,
                           "started": dt.datetime.now().isoformat(timespec="seconds")}
    session = None
    try:
        messages = relay.next_call(FIRST_CALL_WAIT, done)
        if messages is None:
            rec["error"] = f"the run made no model call: {result.get('runner_error') or result.get('runner')}"
            return rec
        run_dir.mkdir(parents=True, exist_ok=True)
        system = SYSTEM + (SECOND if phase == 2 else "")
        session = Session(system, run_dir / "oracle_events.jsonl", run_dir / "oracle_stderr.log")
        first = transcript(messages)
        if phase == 2:
            req = request_rows(app)[cid]
            label, earlier, why = earlier_attempt(app, cond, cid)
            first += ("\n\n--- For this second attempt only ---\n"
                      f"What the request should lead to:\n{expected_text(req)}\n\n"
                      f"{label}, shortened:{trajectory_text(earlier)}\n\n"
                      f"Why it was judged wrong: {why}\n")
        text = session.turn(first)
        while True:
            relay.reply(text)
            messages = relay.next_call(NEXT_CALL_WAIT, done)
            if messages is None:
                break
            text = session.turn(str(messages[-1].get("content") or ""))
    except SessionFailed as e:
        rec["error"] = str(e)
        rec["usage_limit"] = e.usage_limit
        try:
            relay.reply(END_RUN)  # the run ends so its runner cleans up; the run is not a trajectory (error)
        except RuntimeError:
            pass
    finally:
        done.wait(FIRST_CALL_WAIT)
        relay.close()
        if session is not None:
            session.close()
            rec.update(turns=session.turns, cost_usd=round(session.cost, 4), usage=session.usage,
                       models=sorted(session.models))
        rec.update(seconds=round(time.time() - t0, 1), runner=result.get("runner"),
                   runner_error=result.get("runner_error"))
        if not (run_dir / "run.json").exists() and not rec.get("error"):
            rec["error"] = f"no run.json: {result.get('runner_error') or result.get('runner')}"
        if run_dir.exists():
            write_json(done_file, rec)
        append(cdir(app, cond) / f"attempts-a{phase}.jsonl", rec)
    return rec


def _unit(args: tuple[str, str, str, int]) -> dict[str, Any]:
    try:
        return attempt_unit(*args)
    except BaseException as e:  # noqa: BLE001
        return {"app": args[0], "cond": args[1], "cid": args[2], "phase": args[3],
                "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}


class Cpu:
    """casablanca's CPU busy share since the last look (/proc/stat), for the yield below."""

    def __init__(self):
        self.last = self._read()

    @staticmethod
    def _read() -> tuple[int, int]:
        with open("/proc/stat", encoding="utf-8") as f:
            vals = [int(x) for x in f.readline().split()[1:]]
        return sum(vals), vals[3] + (vals[4] if len(vals) > 4 else 0)  # all, idle + iowait

    def busy(self) -> float:
        total, idle = self._read()
        t0, i0 = self.last
        self.last = (total, idle)
        return 1.0 - (idle - i0) / (total - t0) if total > t0 else 0.0


def ml_containers(units: list[tuple[str, str, str, int]]) -> list[str]:
    """Immich's machine-learning containers the units reach (../harness/driver.py ml_containers: condition 1's pool
    stack's, and the one on the network of each state condition's cluster, whose immich_encode_text calls it from
    inside the database)."""
    conds = sorted({u[1] for u in units if u[0] == "immich"})
    if not conds:
        return []
    import types  # noqa: PLC0415
    p = types.SimpleNamespace(apps=["immich"], conditions=conds,
                              manifests={("immich", c): manifest("immich", c) for c in conds})
    return driver().ml_containers(p)


def attempt(units: list[tuple[str, str, str, int]], workers: int) -> list[dict[str, Any]]:
    """The units, at most `workers` (and WORKERS) at a time. With FZ_YIELD_CPU (a share, e.g. 0.7), no new unit starts
    while casablanca's CPU is busier than that, until it is 0.1 under it. While units of Immich are left, its
    machine-learning services get the driver's warm call (driver.py warm_ml) before the first and every WARM_EVERY
    seconds: a first CLIP call after a pause took 52 s, and condition 2's immich_encode_text gives up after 60 s."""
    import sandbox  # noqa: PLC0415
    from concurrent.futures import FIRST_COMPLETED, wait  # noqa: PLC0415
    sandbox.ensure_image()
    stop = root() / "STOP"  # a usage limit: no new run starts until the file is removed
    cap = max(1, min(workers, WORKERS))
    yield_cpu = float(os.environ.get("FZ_YIELD_CPU") or 0)
    cpu, paused = Cpu(), False
    D = driver()
    ml = ml_containers(units)
    warm_every = float(getattr(D, "WARM_EVERY", 240))
    last_warm, warming = 0.0, None
    done: list[dict[str, Any]] = []
    started = time.time()
    with ProcessPoolExecutor(max_workers=cap) as ex:
        futures: dict[Any, tuple] = {}
        pending = list(units)
        while pending or futures:
            immich_left = any(u[0] == "immich" for u in pending) or any(u[0] == "immich" for u in futures.values())
            if ml and immich_left and time.time() - last_warm > warm_every and (warming is None or not warming.is_alive()):
                last_warm = time.time()
                warming = threading.Thread(target=D.warm_ml, args=(ml, lambda m: print(m, flush=True)), daemon=True)
                warming.start()
                if not done and not futures:
                    warming.join(300)  # the first runs start warm
            if yield_cpu:
                busy = cpu.busy()
                if not paused and busy > yield_cpu:
                    paused = True
                    print(f"CPU {busy:.0%} > {yield_cpu:.0%}: no new run starts", flush=True)
                elif paused and busy < yield_cpu - 0.1:
                    paused = False
                    print(f"CPU {busy:.0%}: runs start again", flush=True)
            while pending and len(futures) < cap and not stop.exists() and not paused:
                u = pending.pop(0)
                futures[ex.submit(_unit, u)] = u
            if not futures:
                if stop.exists():
                    print(f"stopped: {stop} is there ({len(pending)} runs not started)", flush=True)
                    break
                time.sleep(15)  # paused for the CPU, nothing in flight
                continue
            finished, _ = wait(list(futures), timeout=15, return_when=FIRST_COMPLETED)
            for f in finished:
                u = futures.pop(f)
                rec = f.result()
                done.append(rec)
                if rec.get("usage_limit"):
                    stop.write_text(f"{dt.datetime.now().isoformat()} usage limit on {u}\n")
                print(f"[{len(done)}/{len(units)} {round((time.time() - started) / 60)} min] {'/'.join(map(str, u))}: "
                      f"{'ERROR ' + str(rec.get('error'))[:160] if rec.get('error') else 'ran'} "
                      f"turns {rec.get('turns')} ${rec.get('cost_usd')} {rec.get('seconds')} s", flush=True)
    return done


# ── grading, the checks, the sets ─────────────────────────────────────────────────────────────────────────────────
def grade(app: str, cond: str, phase: int) -> Path:
    rec = json.loads((cdir(app, cond) / "prepared.json").read_text(encoding="utf-8"))
    o = env.app_out(app)
    out = cdir(app, cond) / f"grade-a{phase}"
    cmd = [sys.executable, "-I", str(EXP / "scripts" / "story_grade.py"), "grade", "--app", app, "--cond", cond,
           "--runs", str(phase_dir(app, cond, phase)), "--requests", str(o / "requests" / "request_set.jsonl"),
           "--checks", str(o / cond / "checks.jsonl"), "--outside-expected", str(o / cond / "outside_expected.jsonl"),
           "--out", str(out), "--judge", "--admin", rec["admin_file"], "--start-db", rec["grade_db"],
           "--base", rec["base"]]
    print("$", shlex.join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=EXP)
    return out / "grades.jsonl"


def verdicts(app: str, cond: str, phase: int) -> dict[str, str]:
    return {g["cid"]: g.get("verdict") for g in jl(cdir(app, cond) / f"grade-a{phase}" / "grades.jsonl")}


def valid_runs(app: str, cond: str, phase: int) -> set[str]:
    """The runs of a phase that are trajectories: run.json there and no session error."""
    ok = set()
    for f in phase_dir(app, cond, phase).glob(f"*/seed{SEED}/oracle.json"):
        rec = json.loads(f.read_text(encoding="utf-8"))
        if not rec.get("error") and (f.parent / "run.json").exists():
            ok.add(f.parent.parent.name)
    return ok


def judgment_spec(app: str, cond: str, cid: str) -> Path:
    return next((p for p in (phase_dir(app, cond, ph) / cid / f"seed{SEED}" / "spec.json" for ph in (2, 1))
                 if p.exists()), run_of(app, cond, cid) / "spec.json")


def task_context(app: str, cond: str, cid: str) -> str:
    """Use the actual task's temporal context in secondary judgments as well as the replay itself."""
    spec_path = judgment_spec(app, cond, cid)
    if spec_path.exists():
        return json.loads(spec_path.read_text(encoding="utf-8"))["prompt"].rsplit("\nUSER:\n", 1)[-1]
    row = request_rows(app)[cid]
    return f"Time: {row.get('now')}; timezone: {row.get('zone_text') or row.get('zone')}.\n{row['request']}"


def computed(app: str, cond: str) -> None:
    """For each phase-2 run graded correct on a question: was its answer computed from what the APIs returned?"""
    path = cdir(app, cond) / "computed.jsonl"
    have = {r["cid"] for r in jl(path)}
    reqs = request_rows(app)
    for cid, v in sorted(verdicts(app, cond, 2).items()):
        if v != "correct" or cid in have or not reqs[cid].get("answer"):
            continue
        run = phase_dir(app, cond, 2) / cid / f"seed{SEED}"
        prompt = (f"The person's actual task context (including time and timezone): {task_context(app, cond, cid)}"
                  f"\n\nThe right answer, which the assistant was told: "
                  f"{json.dumps(reqs[cid]['answer'].get('value'), ensure_ascii=False)}\n\n"
                  f"The assistant's run (its code and what the APIs returned):{trajectory_text(run, 60000)}")
        text, meta = llm.claude(prompt, COMPUTED_SYSTEM, effort=EFFORT)
        ans = llm.parse_json(text)
        grounded = ans.get("rule_grounded") is True and bool(str(ans.get("rule_evidence") or "").strip())
        accepted = ans.get("computed") is True and grounded
        append(path, {"cid": cid, "protocol": "values_and_rule_v2", "computed": accepted, "rule_grounded": grounded,
                      "rule_evidence": ans.get("rule_evidence"), "reason": ans.get("reason"), "meta": meta})
        print(f"{app}/{cond} {cid}: computed {accepted}", flush=True)


def interface_text(app: str, cond: str, cid: str) -> str:
    """What the agent had to act with: the state documentation (c2, c3) or the API's functions (c1), from the run's
    spec (its token taken out)."""
    spec_path = judgment_spec(app, cond, cid)
    if not spec_path.exists():
        return "(no spec)"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("kind") == "sql":
        d = spec["documentation"]
        return "SQL over the app's tables (apis.sql.execute):\n" + d.get("usage", "") + "\n\n" + "\n\n".join(
            f"## {t['name']}\n{t['doc']}" for t in d.get("tables", []))
    fs = spec.get("api", {}).get("functions") or []
    return "The API's functions:\n" + "\n".join(
        f"- {f['name']}({', '.join(p.get('name', '') for p in f.get('parameters') or [])}): "
        f"{f.get('description', '')[:400]}" for f in fs)


def explain_one(app: str, cond: str, cid: str, v2: dict[str, str]) -> dict[str, Any]:
    reqs = request_rows(app)
    v1 = verdicts(app, cond, 1)
    label, earlier, why = earlier_attempt(app, cond, cid)
    # The last USER section carries the person's time and timezone. Omitting it made the reviewers
    # invent an Eastern-time interpretation of a task explicitly set in US Pacific time.
    context = task_context(app, cond, cid)
    record = (f"The person's original task context (including its time and timezone):\n{context}"
              f"\n\nWhat it should lead to:\n{expected_text(reqs[cid])}"
              f"\n\nThe interface the assistant had:\n{interface_text(app, cond, cid)[:60000]}\n\n"
              f"{label}:{trajectory_text(earlier)}\n"
              f"Judged: {why}\n\n"
              f"Second attempt (knew the right outcome):"
              f"{trajectory_text(phase_dir(app, cond, 2) / cid / f'seed{SEED}')}\n"
              f"Judged: {grade_reason(app, cond, 2, cid)}"
              + (f"\nIts answer was not computed from the APIs' output: the check says so."
                 if v2.get(cid) == "correct" else ""))
    text, meta = llm.claude(record, EXPLAIN_SYSTEM, effort=EFFORT)
    first = llm.parse_json(text)
    text2, meta2 = llm.claude(record + f"\n\nThe other reader's decision:\n{json.dumps(first, ensure_ascii=False)}",
                              CHECK_SYSTEM, effort=EFFORT)
    check = llm.parse_json(text2)
    return {"cid": cid, "decision": first, "check": check, "meta": meta, "check_meta": meta2,
            "context_sha256": hashlib.sha256(context.encode()).hexdigest(),
            "phase1_verdict": v1.get(cid), "phase2_verdict": v2.get(cid)}


def explain(app: str, cond: str, workers: int = WORKERS) -> None:
    """For each run that neither phase got right: whether a trajectory exists and why not, and that decision's check
    (up to `workers` runs at once: these are model calls only)."""
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
    path = cdir(app, cond) / f"explain-{DATE}.jsonl"
    have = {r["cid"] for r in jl(path)}
    reqs = request_rows(app)
    v1, v2 = verdicts(app, cond, 1), verdicts(app, cond, 2)
    ok2 = {r["cid"]: r["computed"] for r in jl(cdir(app, cond) / "computed.jsonl")}
    valid1, valid2 = valid_runs(app, cond, 1), valid_runs(app, cond, 2)
    targets_now = {it["cid"] for it in load_targets()["apps"].get(app, {}).get(cond, {}).get("failed", [])}
    todo = [cid for cid in sorted(valid2 & targets_now) if cid not in have
            and not (cid in valid1 and v1.get(cid) == "correct")
            and not (v2.get(cid) == "correct" and ok2.get(cid, not reqs[cid].get("answer")))]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, WORKERS))) as ex:
        futures = {ex.submit(explain_one, app, cond, cid, v2): cid for cid in todo}
        for f in as_completed(futures):
            cid = futures[f]
            try:
                row = f.result()
            except Exception as e:  # noqa: BLE001 - this unit stays unexplained (undecided) and is asked again next time
                print(f"{app}/{cond} {cid}: explain failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
                continue
            append(path, row)
            print(f"{app}/{cond} {cid}: {row['decision'].get('verdict')} ({row['decision'].get('kind')}), "
                  f"check agrees {row['check'].get('agree')}", flush=True)


def sets() -> dict[str, Any]:
    tg = load_targets()
    out: dict[str, Any] = {"made": dt.datetime.now().isoformat(timespec="seconds"), "rule": (
        "A story is feasible in a condition when a trajectory of that condition's agent actions reaches its expected "
        "result: the experiment's run succeeded, or the relay's phase-1 run, or its phase-2 run (a question's answer "
        "computed from the APIs' output). Infeasible: the experiment's cause call and its check agreed that the app "
        "keeps nowhere the information the request needs (no_place, not attempted again; the user's rule of "
        "2026-12-01), or no attempt did and the explanation that no trajectory exists was agreed by its check. "
        "Undecided: no attempt did and no agreed explanation. Pending: not yet run or graded."),
        "targets_made": tg["made"], "date": tg["date"], "apps": {}}
    for app, conds in tg["apps"].items():
        reqs = request_rows(app)
        out["apps"][app] = {}
        for cond, d in conds.items():
            v1, v2 = verdicts(app, cond, 1), verdicts(app, cond, 2)
            ok2 = {r["cid"]: r["computed"] for r in jl(cdir(app, cond) / "computed.jsonl")}
            ex = {r["cid"]: r for r in jl(cdir(app, cond) / f"explain-{DATE}.jsonl")}
            valid1, valid2 = valid_runs(app, cond, 1), valid_runs(app, cond, 2)
            res: dict[str, Any] = {"feasible": {}, "infeasible": {}, "undecided": {}, "pending": []}
            for it in d["succeeded"]:
                res["feasible"][it["sid"]] = "run"
            for it in d.get("no_place", []):
                res["infeasible"][it["sid"]] = "no_place (cause call)"
            for it in d["failed"]:
                cid, sid = it["cid"], it["sid"]
                if cid in valid1 and v1.get(cid) == "correct":
                    res["feasible"][sid] = "phase 1"
                elif cid in valid2 and v2.get(cid) == "correct" and ok2.get(cid, not reqs[cid].get("answer")):
                    res["feasible"][sid] = "phase 2"
                elif cid in ex:
                    dec, chk = ex[cid]["decision"], ex[cid]["check"]
                    if dec.get("verdict") == "no_trajectory" and chk.get("agree"):
                        res["infeasible"][sid] = dec.get("kind")
                    else:
                        res["undecided"][sid] = f"{dec.get('verdict')}/{dec.get('kind')}, check agrees {chk.get('agree')}"
                else:  # not run yet, a session error, not graded, or phase 2 or its check still to come
                    res["pending"].append(sid)
            res["pending"] += [reqs[c]["sid"] for c in d["pending"]]
            res["counts"] = {k: len(v) for k, v in res.items() if k != "counts"}
            out["apps"][app][cond] = res
    write_json(root() / "feasible_sets.json", out)
    for app, conds in out["apps"].items():
        print(app, {c: r["counts"] for c, r in conds.items()})
    return out


def status() -> None:
    tg = load_targets()
    for app, conds in tg["apps"].items():
        for cond, d in conds.items():
            line = {"failed": len(d["failed"])}
            for p in (1, 2):
                runs = jl(cdir(app, cond) / f"attempts-a{p}.jsonl")
                line[f"a{p}_runs"] = len({r["cid"] for r in runs if not r.get("error")})
                line[f"a{p}_errors"] = len({r["cid"] for r in runs if r.get("error")})
                line[f"a{p}_cost"] = round(sum(float(r.get("cost_usd") or 0) for r in runs), 2)
                v = verdicts(app, cond, p)
                line[f"a{p}_correct"] = sum(1 for x in v.values() if x == "correct")
            print(app, cond, line)


# ── all of it ─────────────────────────────────────────────────────────────────────────────────────────────────────
def phase_units(app: str, cond: str, phase: int, limit: int | None, only: list[str] | None) -> list[tuple]:
    tg = load_targets()["apps"][app][cond]
    cids = [it["cid"] for it in tg["failed"]]
    if only:
        cids = [c for c in cids if c in only]
    v1, valid1, valid2 = verdicts(app, cond, 1), valid_runs(app, cond, 1), valid_runs(app, cond, 2)
    if phase == 1:  # only the 2026-11-29 batch ran phase 1; from 2026-12-01 a target gets one attempt (phase 2)
        cids = []
    else:  # every target a phase-1 run did not reach, one attempt each (a run kept from before is not made again)
        cids = [c for c in cids if not (c in valid1 and v1.get(c) == "correct") and c not in valid2]
    if limit:
        cids = cids[:limit]
    return [(app, cond, c, phase) for c in cids]


def run_all(apps: list[str], conds: list[str], limit: int | None, workers: int, only: list[str] | None) -> None:
    if not (root() / "targets.json").exists():
        if DATE != BASE_DATE:
            raise SystemExit("generate dated targets before starting replays")
        targets(list(APPS))
    for app in apps:
        for cond in conds:
            prepare(app, cond)
    for phase in (1, 2):
        lists = [phase_units(app, cond, phase, limit, only) for app in apps for cond in conds]
        # in turn across the apps and conditions, so that condition 1's instances are not all wanted at once
        units = [u for group in itertools.zip_longest(*lists) for u in group if u is not None]
        print(f"phase {phase}: {len(units)} runs", flush=True)
        attempt(units, workers)
        if (root() / "STOP").exists():
            print("stopped on a usage limit; run again once the accounts have room", flush=True)
            return
        for app in apps:
            for cond in conds:
                if phase_units(app, cond, phase, limit, only) or any(phase_dir(app, cond, phase).glob("*/seed*")):
                    grade(app, cond, phase)
    for app in apps:
        for cond in conds:
            computed(app, cond)
            explain(app, cond)
    sets()
    status()


def main(argv: list[str] | None = None) -> int:
    global DATE
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--grading-date", default=None, help="grading date and isolated replay output namespace")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("targets")
    t.add_argument("--apps", nargs="+", default=list(APPS))
    t.add_argument("--date", help="alias for --grading-date")
    t.add_argument("--conds", nargs="+", default=list(CONDS), choices=CONDS)
    t.add_argument("--shared", type=Path, help="use exactly the SID-to-CID mapping in shared_stories.json")
    for name in ("prepare", "down", "grade", "computed", "explain", "attempt"):
        s = sub.add_parser(name)
        s.add_argument("--app", required=True, choices=APPS)
        s.add_argument("--cond", required=True, choices=CONDS)
    for name in ("grade", "attempt"):
        sub.choices[name].add_argument("--phase", type=int, required=True, choices=(1, 2))
    at = sub.choices["attempt"]
    at.add_argument("--only", nargs="+")
    at.add_argument("--limit", type=int)
    at.add_argument("--workers", type=int, default=WORKERS)
    sub.add_parser("sets")
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--apps", nargs="+", default=list(APPS), choices=APPS)
    r.add_argument("--conds", nargs="+", default=list(CONDS), choices=CONDS)
    r.add_argument("--limit", type=int, help="the first N failed runs of each app and condition (a pilot)")
    r.add_argument("--only", nargs="+")
    r.add_argument("--workers", type=int, default=WORKERS)
    a = ap.parse_args(argv)
    date = a.grading_date or getattr(a, "date", None) or BASE_DATE
    if not (len(date) == 8 and date.isascii() and date.isdecimal()):
        ap.error("grading date must be YYYYMMDD")
    DATE = date
    if a.cmd == "targets":
        shared = json.loads(a.shared.read_text()) if a.shared else None
        targets(a.apps, conds=tuple(a.conds), shared=shared)
    elif a.cmd == "prepare":
        prepare(a.app, a.cond)
    elif a.cmd == "down":
        down(a.app, a.cond)
    elif a.cmd == "grade":
        grade(a.app, a.cond, a.phase)
    elif a.cmd == "computed":
        computed(a.app, a.cond)
    elif a.cmd == "explain":
        explain(a.app, a.cond)
    elif a.cmd == "attempt":
        attempt(phase_units(a.app, a.cond, a.phase, a.limit, a.only), a.workers)
    elif a.cmd == "sets":
        sets()
    elif a.cmd == "status":
        status()
    elif a.cmd == "run":
        run_all(a.apps, a.conds, a.limit, a.workers, a.only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
