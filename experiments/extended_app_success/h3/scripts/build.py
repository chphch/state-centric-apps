"""Hypothesis 3's step 12 (../README.md §만드는 절차 (how), §개발 agent, §견줄 줄; research-radar plan SP.8.20 §12): one
build of the app, from the brief to the frozen build, with no human hand. The six builds are ../analysis.json's.

    python3 -I build.py run <name>                    # every step left, in order
    python3 -I build.py <step> <name> [--round R]     # one step: develop, generate, prepare, criteria, fix, answer
    python3 -I build.py status <name>
    python3 -I build.py sync <name>                   # the copy's files into the build's folder again
    python3 -I build.py smoke                         # a short isolated session: ./check runs, a read outside fails

Where things are. The development agent works in a copy outside the repository, WORK/<name>/: its brief (brief.py:
developer.md, purpose.md, stories.md, guide.md), ./check (devcheck.py for the build's way) and what it writes
(scope.md and the way's files: state_schema.md and the app code files it names, or schema.sql, tools.py and
tests.py). The build's folder in the repository (../analysis.json "folder") gets those files after every session
(sync), and what is made from them: the generator's artifacts (state_schema.*), app.py and frame.json (materials.py
frame), insert/ and userdb/ (insert.py, the train people), prompts/ (prompts.py), materials/ (the acceptance
criteria's checks), rounds/<r>/ (what each round found and fixed, and the earlier round's files), sessions.jsonl
(every claude -p session: what it was given and its usage, with the input read from the cache apart from the rest)
with sessions/ (their transcripts), run.json (the run spec of b200_app_workload.sh) and build.json (every step done).
The runs that check the acceptance criteria are kept outside the repository, in RUNS/<tag>/.

The steps (../README.md §만드는 절차 (how); the API way has no 3, its developer writes the app's code):
  develop   1–2. the development agent writes scope.md and the app from brief.py's instruction, in one session
            isolated in the copy; while ./check still fails when a session ends, a new session gets brief.py's
            check_again with the report, at most CHECK_FIXES times.
  generate  3. (ExoApp way) the generator on the state schema: what the last round's fix asked to write again
            (examples dropped, SQL with --force), compile (three tries a unit), examples, the examples judged by a
            call that did not write them (../../shared/exoapp_checks.py examples), test, the tries that differ chosen
            by a call that sees the acceptance criteria as what decides (exoapp_checks.py choose --basis-text
            stories.md), and test again. In the last round it then freezes: an item with no confirmed example gets
            its examples written and judged once more, an item no call could choose takes its first try that the
            generator found valid (FIRST_TRY), and what freezing still blocks (a confirmed example that fails, no
            confirmed example) is frozen as it is with its blockers kept in the entry (AFTER_ROUNDS), so the cap of
            two rounds ends in a build; an item the layer needs with no SQL stops the build.
  prepare   the earlier round's frame, insert/, userdb/, prompts/ and materials/ go to rounds/<r-1>/; then
            materials.py frame, insert.py --users train (the insertion code written again for this round's build),
            prompts.py write, and materials.py checks --users train --no-trial (the acceptance criteria's checks, not
            tried on end states: they grade the build while it is made, never the measurement).
  criteria  4. the acceptance criteria run with the measured agent on b200 as the measured runs do, with one seed
            (SEED): the build's folder is committed and staged (stage_app.sh), b200_app_job.sh runs them (DRAFT=1 for
            an ExoApp build not yet frozen), the runs come back to RUNS/<tag>/ and grade_app.py grades them.
  fix       4. one session isolated in the copy, which did not build the app, gets what the round found (FIX) in
            review/: the failed criteria with what the agent did and the grade's reason, and for the ExoApp way the
            examples judged wrong, the tries no criterion decided, and the generator's alerts. It fixes what the
            criteria settle and writes the rest as questions for the developer (review/questions.md); for the ExoApp
            way it may also list items whose examples or SQL are to be written again (review/regenerate.json).
  answer    5. when questions are left, the development agent answers them in a new session (brief.follow_up).
ROUNDS rounds of generate, prepare, criteria, fix and answer run, and then a last one of generate (which freezes),
prepare and criteria, whose runs are recorded with nothing fixed after them.

Every session is `claude -p` on MODEL with the file tools and ./check as its only command, in its copy:
--restricted ignores every settings file, --safe-mode loads no CLAUDE.md, and --permission-prompts none refuses
whatever would ask, which includes a read or write outside the copy. smoke checks that on a short session first. A
session that hits its budget or time stops the build.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/new_app/scripts
NEW_APP = HERE.parent
EXP = NEW_APP.parents[1]
REPO = EXP.parent
sys.path[:0] = [p for p in (str(HERE), str(EXP / "shared"), str(EXP / "shared" / "eval")) if p not in sys.path]
import brief  # noqa: E402
import devcheck  # noqa: E402
import events  # noqa: E402

llm = events.llm
PLAN = json.loads((NEW_APP / "analysis.json").read_text())
APP_REL = PLAN["app"]
APP = NEW_APP / APP_REL
WORK = Path.home() / "work" / "exoapp-new" / "nurturebites"
RUNS = WORK / "runs"
MODEL = llm.MODEL
DEV_EFFORT = "high"  # ../README.md §`claude -p` 호출: 개발 agent, as the port's writing session (conversion/fireflyiii)
FIX_EFFORT = "high"  # the same table: 확인하고 고치기
TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
COMMAND = "Bash(./check)"
BUDGET_USD = 300  # a guard against a runaway session, far above what the work takes (the port's)
TIMEOUT_S = 6 * 3600
ROUNDS = 2  # ../README.md §만드는 절차 (how) 4: 되풀이는 두 번까지
CHECK_FIXES = 2
SEED = PLAN["seeds"][0]
ZONE = "America/Los_Angeles"
CATEGORY = "child_meals"
HCS_USER = "hyunwoo"
FIRST_TRY = "no call chose among the tries after the rounds: the first try the generator found valid (build.py)"
AFTER_ROUNDS = ("build.py, after the rounds (../README.md §만드는 절차 (how) 4: at most two): frozen as it is, with what "
                "freezing found")
GENERATOR = [sys.executable, "-I", str(EXP / "shared" / "exoapp_additions.py")]
CHECKS = [sys.executable, "-I", str(EXP / "shared" / "exoapp_checks.py")]
BRIEF = ("developer.md", "purpose.md", "stories.md", "guide.md", "check")
API_FILES = ("schema.sql", "tools.py", "tests.py")
ROUND_FILES = ("frame.json", "insert", "userdb", "prompts", "materials")
REQUEST_SET = APP / "requests" / "request_set.jsonl"

FIX_SYSTEM = "You check an app against the acceptance criteria of its user stories and fix what they settle."
FIX = """A developer built an app in this folder from the user stories in stories.md, as guide.md says ({files}). The app's users have an assistant that works inside the app for them through what was built, and each acceptance criterion of stories.md was run with that assistant on a person's data, from the Given state, with the When request, and compared with the Then values. That and the other checks found what is in review/:
{found}

For each finding, decide what is wrong: {parts}, the information the app does not keep, or only the assistant, when the app could do what the criterion asks and the assistant did it wrong (then change nothing for it). Fix what the stories and their acceptance criteria settle: {how}. Where they do not settle it (a sentence no criterion gives a meaning, a criterion that a rule the developer wrote blocks, a story that needs code the app's files cannot express), change nothing and write a question for the developer in review/questions.md, one question per line, each with what it is about and why the criteria do not settle it. Keep the app what it is: do not write the answer to any one request, or a person's data, into the app.

Run ./check after you change a file and fix what it reports until it passes. Write review/fixes.md: for each finding, one line with what you changed and why, or why you changed nothing."""
FIX_PARTS = {
    "exoapp": ("a sentence of the state schema, an example written for a rule or a change, or the SQL made from a "
               "sentence"),
    "api": "the tables (schema.sql), a function or its description (tools.py), or a test (tests.py)",
}
FIX_HOW = {
    "exoapp": ("rewrite a sentence or the app code file it names, add the table or the column a criterion rests on, "
               "and where a sentence is right but its examples or its SQL are wrong, list the item in "
               "review/regenerate.json as {\"examples\": [<item id>, ...], \"sql\": [<item id>, ...]} to have them "
               "written again"),
    "api": "change the tables, a function or its description, or a test",
}
FIX_FILES = {"exoapp": "state_schema.md and the app code files it names",
             "api": "schema.sql, tools.py and tests.py"}
FIX_CHECK = """./check still reports these problems with the app in this folder:
{report}

Fix them, and run ./check again until it passes."""


# ── the build and its record ───────────────────────────────────────────────────────────────────────────────────────
def spec(name: str) -> tuple[str, Path, Path]:
    """The build's way, its folder in the repository and its copy outside."""
    if name not in PLAN["builds"]:
        raise SystemExit(f"no build {name!r} in ../analysis.json; it has {sorted(PLAN['builds'])}")
    entry = PLAN["builds"][name]
    return entry["way"], NEW_APP / entry["folder"], WORK / name


def load_record(build: Path, name: str, way: str) -> dict:
    path = build / "build.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"name": name, "way": way, "steps": []}


def save_record(build: Path, record: dict) -> None:
    build.mkdir(parents=True, exist_ok=True)
    (build / "build.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")


def done(record: dict, step: str, rnd: int) -> bool:
    return any(s["step"] == step and s["round"] == rnd and s.get("ok") for s in record["steps"])


def mark(build: Path, record: dict, step: str, rnd: int, **what: Any) -> None:
    record["steps"].append({"step": step, "round": rnd, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": True,
                            **what})
    save_record(build, record)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None, check: bool = True) -> str:
    print("+", " ".join(str(c) for c in cmd)[:300], flush=True)
    done_ = subprocess.run([str(c) for c in cmd], cwd=cwd, env={**os.environ, **(env or {})}, text=True,
                           capture_output=True, check=False)
    if check and done_.returncode != 0:
        raise SystemExit(f"{cmd[0]} … exited {done_.returncode}:\n{(done_.stdout + done_.stderr)[-3000:]}")
    tail = done_.stdout.strip().splitlines()[-3:]
    if tail:
        print("  " + "\n  ".join(line[:200] for line in tail), flush=True)
    return done_.stdout


# ── the copy and its sessions ──────────────────────────────────────────────────────────────────────────────────────
def layout(way: str, work: Path) -> None:
    """The brief and ./check in a new copy (brief.py, devcheck.py)."""
    if (work / "stories.md").exists():
        return
    brief.write(way, work)
    check = work / "check"
    check.write_text(f"#!/bin/sh\ncd \"$(dirname \"$0\")\" && exec {sys.executable} -I {HERE / 'devcheck.py'} {way} .\n")
    check.chmod(0o755)


def check_report(work: Path, way: str) -> tuple[bool, str]:
    problems = (devcheck.check_exoapp if way == "exoapp" else devcheck.check_api)(work)
    return not problems, "\n\n".join(problems)


def session(work: Path, text: str, effort: str, step: str, rnd: int, build: Path, system: str | None = None,
            timeout: int = TIMEOUT_S) -> dict:
    """One claude -p session in the copy, recorded in sessions.jsonl with its transcript in sessions/."""
    cmd = ["claude", "-p", "--safe-mode", "--restricted", "--tools", TOOLS, "--allowedTools", COMMAND,
           "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--model", MODEL, "--effort", effort,
           "--output-format", "json", "--max-budget-usd", str(BUDGET_USD)]
    if system:
        cmd += ["--append-system-prompt", system]
    t0 = time.time()
    ran = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=timeout, cwd=work, check=False)
    try:
        out = json.loads(ran.stdout)
    except json.JSONDecodeError:
        raise SystemExit(f"claude gave no JSON (rc {ran.returncode}): {ran.stderr[-800:]}") from None
    usage = out.get("usage") or {}
    row = {"step": step, "round": rnd, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "work": str(work),
           "prompt_sha256": sha(text), "system_sha256": sha(system) if system else None, "model": MODEL,
           "effort": effort, "tools": TOOLS, "allowed": COMMAND, "budget_usd": BUDGET_USD,
           "models": sorted((out.get("modelUsage") or {}).keys()), "session_id": out.get("session_id"),
           "subtype": out.get("subtype"), "is_error": out.get("is_error"), "turns": out.get("num_turns"),
           "tokens": {"input": usage.get("input_tokens"), "cache_read": usage.get("cache_read_input_tokens"),
                      "cache_creation": usage.get("cache_creation_input_tokens"), "output": usage.get("output_tokens")},
           "cost_usd": out.get("total_cost_usd"), "seconds": round(time.time() - t0, 1),
           "result": str(out.get("result") or "")[-3000:], **llm.provenance()}
    build.mkdir(parents=True, exist_ok=True)
    with (build / "sessions.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    keep_transcript(out.get("session_id"), build)
    print(f"{step} (round {rnd}): {row['subtype']} after {row['seconds'] / 60:.0f} min, {row['turns']} turns", flush=True)
    if out.get("is_error") or row["subtype"] != "success":
        raise SystemExit(f"the {step} session ended with {row['subtype']}: {row['result'][-500:]}")
    return row


def keep_transcript(session_id: str | None, build: Path) -> None:
    if not session_id:
        return
    found = list((Path.home() / ".claude" / "projects").glob(f"*/{session_id}.jsonl"))
    if found:
        (build / "sessions").mkdir(exist_ok=True)
        with found[0].open("rb") as src, gzip.open(build / "sessions" / f"{session_id}.jsonl.gz", "wb") as dst:
            shutil.copyfileobj(src, dst)


def app_files(work: Path, way: str) -> list[str]:
    """Every file the sessions wrote in the copy: the way's files, scope.md, answers.md and whatever else the developer
    wrote (app code the state schema names, in any language, and notes); not the brief, ./check or review/."""
    names = []
    for p in sorted(work.rglob("*")):
        rel = p.relative_to(work)
        if p.is_file() and rel.parts[0] not in (*BRIEF, "review") and not any(
                part.startswith(".") or part == "__pycache__" for part in rel.parts):
            names.append(rel.as_posix())
    return names


def sync(work: Path, build: Path, way: str, record: dict) -> list[str]:
    """The app's files from the copy into the build's folder; a file the copy no longer has goes too."""
    names = app_files(work, way)
    for n in set(record.get("files", [])) - set(names):
        (build / n).unlink(missing_ok=True)
    for n in names:
        (build / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / n, build / n)
    record["files"] = names
    save_record(build, record)
    return names


def until_checked(work: Path, way: str, build: Path, rnd: int, step: str, persona: bool) -> None:
    """New sessions while ./check fails after a session (CHECK_FIXES)."""
    for _ in range(CHECK_FIXES):
        ok, report = check_report(work, way)
        if ok:
            return
        text = brief.check_again(report) if persona else FIX_CHECK.format(report=report)
        session(work, text, DEV_EFFORT if persona else FIX_EFFORT, f"{step}-check", rnd, build,
                None if persona else FIX_SYSTEM)
    ok, report = check_report(work, way)
    if not ok:
        raise SystemExit(f"./check still fails after {CHECK_FIXES} more sessions:\n{report[-2000:]}")


# ── 1–2. develop ───────────────────────────────────────────────────────────────────────────────────────────────────
def develop(name: str) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if done(record, "develop", 0):
        return
    layout(way, work)
    instruction = work.with_name(work.name + ".instruction.txt").read_text()
    session(work, instruction, DEV_EFFORT, "develop", 0, build)
    until_checked(work, way, build, 0, "develop", persona=True)
    files = sync(work, build, way, record)
    mark(build, record, "develop", 0, files=files)


# ── 3. generate ────────────────────────────────────────────────────────────────────────────────────────────────────
def schema_path(build: Path) -> Path:
    return build / "state_schema.md"


def regenerate(build: Path, rnd: int) -> dict:
    """What the last round's fix listed: its items' examples dropped (kept in rounds/<r-1>/), its SQL written again."""
    path = build / "rounds" / str(rnd - 1) / "review" / "regenerate.json"
    if rnd <= 1 or not path.exists():
        return {}
    try:
        asked = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {"unreadable": str(path)}
    from exoapp import examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    schema = load_schema(schema_path(build))
    ex_path = build / "state_schema.examples.jsonl"
    items = {str(i) for i in asked.get("examples") or []}
    if items and ex_path.exists():
        rows = examples.load(ex_path)
        current = {id(e) for e in examples.current(schema, rows)}
        dropped = [e for e in rows if id(e) in current and e["item"] in items]
        examples.save(ex_path, [e for e in rows if not (id(e) in current and e["item"] in items)])
        with (build / "rounds" / str(rnd - 1) / "examples.dropped.jsonl").open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in dropped)
    sql = [str(i) for i in asked.get("sql") or []]
    if sql:
        run(GENERATOR + ["compile", schema_path(build), "--tries", "3", "--effort", "high", "--only", *sql,
                         "--force"])
    return {"examples": sorted(items), "sql": sql}


def generator_pass(build: Path, stories: Path) -> dict:
    s = schema_path(build)
    run(GENERATOR + ["compile", s, "--tries", "3", "--effort", "high"])
    run(GENERATOR + ["examples", s, "--zone", ZONE, "--effort", "high"])
    judged = run(CHECKS + ["examples", s, "--zone", ZONE])
    run(GENERATOR + ["test", s, "--zone", ZONE])
    chosen = run(CHECKS + ["choose", s, "--basis-text", stories])
    if json.loads(chosen).get("picked"):
        run(GENERATOR + ["test", s, "--zone", ZONE])
    return {"judged": json.loads(judged), "chosen": json.loads(chosen)}


def without_confirmed(build: Path) -> list[str]:
    """Rules and changes with no confirmed (ok) example of their current sentence: freezing blocks them."""
    from exoapp import compiled, examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    schema = load_schema(schema_path(build))
    ok = {e["item"] for e in examples.current(schema, examples.load(build / "state_schema.examples.jsonl"))
          if e.get("check") == "ok"}
    return sorted(it.id for it in compiled.items(schema) if it.kind in ("check", "effect") and it.id not in ok)


def first_tries(build: Path) -> list[str]:
    """Each entry the tests left unpicked takes its first valid try (FIRST_TRY)."""
    from exoapp import compiled, compiling  # noqa: PLC0415
    path = build / "state_schema.compiled.json"
    art = compiled.load(path)
    taken = []
    for e in art["entries"]:
        if e.get("sql") is None and not e.get("choice"):
            valid = [t for t in e.get("tries") or [] if t.get("sql") is not None and not t.get("problems")]
            if valid:
                compiling.choose(art, e["kind"], e["id"], valid[0]["n"], FIRST_TRY)
                taken.append(f"{e['kind']} {e['id']}")
    compiled.save(art, path)
    return taken


def generate(name: str, rnd: int) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if way != "exoapp" or done(record, "generate", rnd):
        return
    final = rnd > ROUNDS
    what: dict[str, Any] = {"regenerated": regenerate(build, rnd)}
    what["pass"] = generator_pass(build, work / "stories.md")
    if final:
        again = without_confirmed(build)
        if again:  # their examples written and judged once more before freezing
            what["examples_again"] = again
            from exoapp import examples  # noqa: PLC0415
            ex_path = build / "state_schema.examples.jsonl"
            rows = examples.load(ex_path)
            examples.save(ex_path, [e for e in rows if e["item"] not in set(again)])
            run(GENERATOR + ["examples", schema_path(build), "--zone", ZONE, "--effort", "high", "--only", *again])
            run(CHECKS + ["examples", schema_path(build), "--zone", ZONE])
        what["first_tries"] = first_tries(build)
        out = run(GENERATOR + ["freeze", schema_path(build), "--zone", ZONE], check=False)
        report = json.loads(out) if out.strip().startswith("{") else {}
        what["freeze"] = {"frozen": report.get("frozen"), "blocked": report.get("blocked")}
        if report.get("blocked"):
            what["frozen_after_rounds"] = freeze_rest(build, report["blocked"])
        blocked = blocked_items(build)
        if blocked:
            raise SystemExit(f"{name}: freezing leaves {len(blocked)} items unfrozen: {blocked[:10]}")
    mark(build, record, "generate", rnd, **what)


def freeze_rest(build: Path, blocked: dict[str, list[str]]) -> list[str]:
    """What freezing still blocks after the rounds (a confirmed example that fails, a sentence with no confirmed
    example) is frozen as it is, its blockers kept beside it in the entry (AFTER_ROUNDS); an entry the layer needs
    that has no SQL cannot be, and stops the build."""
    from exoapp import compiled  # noqa: PLC0415
    path = build / "state_schema.compiled.json"
    art = compiled.load(path)
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    taken, no_sql = [], []
    for e in art["entries"]:
        key = f"{e['kind']} {e['id']}"
        if key not in blocked or e.get("frozen"):
            continue
        if e.get("sql") is None:
            if e.get("required"):
                no_sql.append(key)
            continue
        e["frozen"] = True
        e["frozen_with"] = {"at": at, "by": AFTER_ROUNDS, "blockers": blocked[key],
                            "source_sha256": e["source_sha256"]}
        taken.append(key)
    if no_sql:
        raise SystemExit(f"entries the layer needs have no SQL after the rounds: {no_sql}")
    compiled.save(art, path)
    return taken


def blocked_items(build: Path) -> list[str]:
    """Entries left unfrozen that the layer would need: required, or with SQL."""
    from exoapp import compiled  # noqa: PLC0415
    art = compiled.load(build / "state_schema.compiled.json")
    return [f"{e['kind']} {e['id']}" for e in art["entries"]
            if not e.get("frozen") and (e.get("required") or e.get("sql") is not None)]


# ── prepare: what the runs need ────────────────────────────────────────────────────────────────────────────────────
def draft_env(way: str, rnd: int) -> dict:
    return {"EXOAPP_DRAFT": "1"} if way == "exoapp" and rnd <= ROUNDS else {}


def archive(build: Path, rnd: int) -> None:
    """The earlier round's files for the runs go to rounds/<r-1>/."""
    if rnd <= 1:
        return
    target = build / "rounds" / str(rnd - 1)
    target.mkdir(parents=True, exist_ok=True)
    for n in ROUND_FILES:
        if (build / n).exists() and not (target / n).exists():
            shutil.move(str(build / n), str(target / n))


def prepare(name: str, rnd: int) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if done(record, "prepare", rnd):
        return
    archive(build, rnd)
    env = draft_env(way, rnd)
    uv = ["uv", "run", "--quiet", HERE / "materials.py"]
    if not (build / "frame.json").exists():  # a rerun of the round keeps what the round made (insert.py resumes)
        run(uv + ["frame", build, "--way", way], env=env)
    run([sys.executable, "-I", HERE / "insert.py", build, "--users", "train"], env=env)
    if not (build / "prompts" / "demo_steps.json").exists():
        run([sys.executable, "-I", HERE / "prompts.py", "write", build], env=env)
    run(uv + ["checks", build, "--users", "train", "--no-trial"], env=env)
    frame = json.loads((build / "frame.json").read_text())
    tries = [json.loads(x) for x in (build / "insert" / "tries.jsonl").read_text().splitlines() if x.strip()]
    mark(build, record, "prepare", rnd, items=frame.get("items"), unseen=frame.get("unseen"),
         insert_problems=len(tries[-1].get("problems_train") or []), materials=materials_counts(build))


def materials_counts(build: Path) -> dict:
    return {kind: sum(1 for x in (build / "materials" / f"{kind}.jsonl").read_text().splitlines() if x.strip())
            if (build / "materials" / f"{kind}.jsonl").exists() else 0 for kind in ("checks", "skipped", "review")}


# ── 4. the acceptance criteria on b200 ─────────────────────────────────────────────────────────────────────────────
def criteria_cids() -> list[str]:
    return [r["cid"] for _, _, _, crit in brief.train_stories() for r in crit]


def run_spec(name: str, way: str, build: Path, prereg: str = "new_app/prereg.sha256", file: str = "run.json") -> str:
    """The build's run spec for b200_app_workload.sh, written into its folder as `file`; its path from experiments/.
    prereg: the list the staged files must match (measure.py gives the build's own)."""
    rel = build.relative_to(EXP).as_posix()
    app = APP.relative_to(EXP).as_posix()
    tasksorg = "conversion/tasksorg"
    body = {
        "app": rel, "env": {"TODOLIST_DATA": f"{app}/users"}, "requests": f"{app}/requests/request_set.jsonl",
        "arms": way, "prereg": prereg, "seeds": "new_app/analysis.json",
        "prompt_check": ["new_app/scripts/prompts.py", "check", rel],
        "stage": [rel, f"{app}/users", f"{app}/requests", f"{app}/prompts", f"{app}/events", f"{app}/splits.json",
                  f"{app}/purpose.json", "new_app/stories/data", "new_app/developers", "new_app/guides",
                  "new_app/scripts", "new_app/analysis.json", "new_app/prereg.sha256", "shared/eval",
                  "shared/exoapp", "shared/exoapp_additions.py", "shared/requests/scripts", "shared/categories",
                  # Tasks.org's prompt module (prompts.py) and what it reads when it loads: its app builds the
                  # hypothesis 1 layer over the first user database by name, and, under DRAFT=1, builds it as a
                  # draft, which reads Tasks.org's app code
                  *(f"{tasksorg}/{n}" for n in ("make_prompts.py", "app.py", "enumerate_features.py",
                                                "exoapp_generated.py", "exoapp_tasksorg.py", "mcp_client.py",
                                                "owner_view.py", "tasksorg_dates.py", "tasksorg_icons.py",
                                                "annotations/tasksorg.json", "schema.json",
                                                "state_schema/15.13.h1.compiled.json", "state_schema/15.13.h1.md",
                                                "userdb/L01.db"))],
    }
    (build / file).write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n")
    return f"{rel}/{file}"


def commit_build(build: Path, message: str) -> str:
    """The build's folder committed (by its own paths) and pushed; the commit."""
    rel = build.relative_to(REPO).as_posix()
    run(["git", "-C", REPO, "add", "--", rel])
    staged = run(["git", "-C", REPO, "diff", "--cached", "--name-only", "--", rel])
    if staged.strip():
        run(["git", "-C", REPO, "commit", "-q", "-m", f"{message}\n\nCo-Authored-By: Claude Opus 5.5 "
             "<noreply@anthropic.com>", "--", rel])
        upstream = run(["git", "-C", REPO, "rev-parse", "--abbrev-ref", "@{u}"]).strip()
        run(["git", "-C", REPO, "push", "-q", upstream.split("/")[0], "HEAD"])
    return run(["git", "-C", REPO, "rev-parse", "HEAD"]).strip()


def on_b200(spec_rel: str, tag: str, title: str, cids: list[str], seeds: list[int], eta: str, draft: bool) -> Path:
    """The runs a run spec names, for these requests and seeds, by one b200 queue job (stage_app.sh, then
    b200_app_job.sh with hcs run --wait); the runs copied back to RUNS/<tag>/."""
    staged = run(["bash", EXP / "shared" / "eval" / "stage_app.sh", spec_rel], cwd=EXP).strip().splitlines()[-1]
    job = ["hcs", "run", "--user", HCS_USER, "--title", title, "--eta", eta, "--wait", "bash",
           f"{staged}/experiments/shared/eval/b200_app_job.sh", tag, f"RUN={spec_rel}",
           "SEEDS=" + ",".join(str(s) for s in seeds), "ONLY=" + ",".join(cids), "WORKERS=16"]
    run(job + (["DRAFT=1"] if draft else []))
    out = RUNS / tag
    out.mkdir(parents=True, exist_ok=True)
    scratch = staged.rsplit("/", 1)[0]
    run(["rsync", "-a", "--timeout=120", f"b200:{scratch}/out/{tag}/", f"{out}/"])
    return out


def rows_of(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def grade_runs(build: Path, out: Path, draft: bool) -> list[dict]:
    """grade_app.py (the frozen grading with rule B on every change request, and the category's judge for the
    answers code cannot read) on the runs of the requests that have checks on the build, graded in a copy beside
    them (<out>-graded/); a run of a request the materials left without checks on this build (review.jsonl: its
    reference change does not give the expected values here; skipped.jsonl: the build cannot hold what it needs) is
    graded incorrect with that reason. All the grades go to <out>/grades.jsonl."""
    with_checks = {r["cid"] for r in rows_of(build / "materials" / "checks.jsonl")}
    without = {r["cid"]: (kind, r.get("why") or r.get("missing")) for kind in ("review", "skipped")
               for r in rows_of(build / "materials" / f"{kind}.jsonl")}
    graded = out.with_name(out.name + "-graded")
    shutil.rmtree(graded, ignore_errors=True)
    found = sorted(out.glob("*/*/seed*/run.json"))
    for run_json in found:
        if run_json.parent.parent.name in with_checks:
            shutil.copytree(run_json.parent, graded / run_json.parent.relative_to(out), dirs_exist_ok=True)
    grades = []
    if any(graded.glob("*/*/seed*/run.json")):
        run([sys.executable, "-I", EXP / "shared" / "eval" / "grade_app.py", "--category", CATEGORY, "--app", build,
             "--runs", graded, "--requests", REQUEST_SET, "--judge"],
            env={"TODOLIST_DATA": str(APP / "users"), **({"EXOAPP_DRAFT": "1"} if draft else {})})
        grades = rows_of(graded / "grades.jsonl")
    for run_json in found:
        cid, arm = run_json.parent.parent.name, run_json.parent.parent.parent.name
        if cid not in with_checks:
            kind, why = without.get(cid, ("none", "no materials"))
            grades.append({"cid": cid, "arm": arm, "seed": int(run_json.parent.name.removeprefix("seed")),
                           "verdict": "incorrect", "reason": f"no checks on this build ({kind}.jsonl): {why}"})
    (out / "grades.jsonl").write_text("".join(json.dumps(g, ensure_ascii=False) + "\n" for g in grades))
    return grades


def criteria(name: str, rnd: int) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if done(record, "criteria", rnd):
        return
    if not (NEW_APP / "prereg.sha256").exists():
        raise SystemExit("no ../prereg.sha256: run freeze.py write before any build runs")
    draft = bool(draft_env(way, rnd))
    arm = "exoapp" if way == "exoapp" else "api"
    started = next((s for s in reversed(record["steps"]) if s["step"] == "criteria-runs" and s["round"] == rnd), None)
    if started and all((RUNS / started["tag"] / arm / c / f"seed{SEED}" / "run.json").exists() for c in criteria_cids()):
        tag, commit, out = started["tag"], started["commit"], RUNS / started["tag"]  # the round's runs are back
    else:
        spec_rel = run_spec(name, way, build)
        commit = commit_build(build, f"chore(dataact): hypothesis 3's build {name}, round {rnd}, before its criteria "
                                     "run")
        tag = f"h3-{name}-r{rnd}-{commit[:7]}"
        out = on_b200(spec_rel, tag, f"h3 {name} r{rnd}", criteria_cids(), [SEED], "1h", draft)
        mark(build, record, "criteria-runs", rnd, tag=tag, commit=commit)
    grades = grade_runs(build, out, draft)
    target = build / "rounds" / str(rnd)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out / "grades.jsonl", target / "grades.jsonl")
    passed = sum(g["verdict"] == "correct" for g in grades)
    mark(build, record, "criteria", rnd, tag=tag, commit=commit, runs=len(grades), correct=passed)


# ── 4. fix ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def conversation(run_json: Path, limit: int = 6000) -> str:
    """What the agent did in a run: its code and what each block printed, cut to `limit` characters."""
    if not run_json.exists():
        return "(no run)"
    messages = json.loads(run_json.read_text()).get("messages") or []
    lines = []
    for m in messages[1:]:  # the first is the prompt
        text = str(m.get("content") or "")
        lines.append(f"[{m.get('role')}] {text[:1200]}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit // 2] + "\n…\n" + text[-limit // 2:]


def criteria_found(build: Path, rnd: int, tag: str, way: str) -> list[str]:
    grades = {g["cid"]: g for g in map(json.loads, (build / "rounds" / str(rnd) / "grades.jsonl").read_text()
                                       .splitlines()) if g.get("seed") in (SEED, str(SEED), None)}
    given = brief.givens()
    out = []
    arm = "exoapp" if way == "exoapp" else "api"
    for i, _, _, crit in brief.train_stories():
        for n, r in enumerate(crit, 1):
            g = grades.get(r["cid"])
            if g is None or g["verdict"] == "correct":
                continue
            out.append(f"## Story {i}, criterion {n}\n\n{brief.criterion_text(n, r, given[r['cid']])}\n\n"
                       f"The grade: {g['verdict']}. {g.get('reason', '')}\n\nWhat the assistant did:\n"
                       f"{conversation(RUNS / tag / arm / r['cid'] / f'seed{SEED}' / 'run.json')}\n")
    return out


def generator_found(build: Path) -> dict[str, list[str]]:
    """The examples judged wrong, the tries no call chose, and the generator's alerts, as text."""
    from exoapp import compiled, examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    sys.path.insert(0, str(EXP / "shared"))
    import exoapp_checks  # noqa: PLC0415
    schema = load_schema(schema_path(build))
    sentence = {it.id: it.source for it in compiled.items(schema)}
    wrong = [f"{e['item']} ({sentence.get(e['item'], '')})\n{exoapp_checks._example_text(e)}\n  judged wrong: "
             f"{e.get('note', '')}" for e in examples.current(schema, examples.load(build / "state_schema.examples.jsonl"))
             if e.get("check") == "wrong"]
    report = json.loads((build / "state_schema.test.json").read_text())
    art = compiled.load(build / "state_schema.compiled.json")
    asked = {}
    qpath = build / "state_schema.questions.jsonl"
    if qpath.exists():
        for q in map(json.loads, qpath.read_text().splitlines()):
            asked[q["item"]] = q
    choices = []
    for key, item in (report.get("items") or {}).items():
        kind, iid = key.split(" ", 1)
        entry = next((e for e in art["entries"] if e["kind"] == kind and e["id"] == iid), {})
        if item.get("status") == "diverged" and not entry.get("choice"):
            diffs = "; ".join(f"{pair}: {', '.join(found)[:400]}" for pair, found in (item.get("differences") or {}).items())
            choices.append(f"{key} ({sentence.get(iid, '')}): the tries behave differently ({diffs}); "
                           f"{asked.get(key, {}).get('question', '')}")
    alerts = [f"a confirmed example fails: {json.dumps(x, ensure_ascii=False)[:600]}"
              for x in report.get("checked_failures") or []]
    alerts += [f"a write breaks a rule: {json.dumps(x, ensure_ascii=False)[:600]}"
               for x in report.get("counterexamples") or []]
    alerts += [f"two changes write one column: {x}" for x in report.get("developer_items") or []]
    alerts += [f"no valid SQL: {k} {json.dumps(v, ensure_ascii=False)[:300]}"
               for k, v in (report.get("missing") or {}).items()]
    return {"examples.md": wrong, "choices.md": choices, "alerts.md": alerts}


def fix(name: str, rnd: int) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if done(record, "fix", rnd):
        return
    tag = next(s["tag"] for s in reversed(record["steps"]) if s["step"] == "criteria" and s["round"] == rnd)
    review = work / "review"
    shutil.rmtree(review, ignore_errors=True)
    review.mkdir()
    found = {"criteria.md": criteria_found(build, rnd, tag, way)}
    if way == "exoapp":
        found.update(generator_found(build))
    listed = []
    for fname, items in found.items():
        if items:
            (review / fname).write_text("\n\n".join(items) + "\n")
            listed.append(f"- review/{fname}: {len(items)} " + {
                "criteria.md": "acceptance criteria the assistant did not meet, each with what it did and the grade",
                "examples.md": "examples of a rule or a change that a reader judged wrong for its sentence",
                "choices.md": "sentences whose SQL was written three times with different behaviour, which the "
                              "criteria did not decide",
                "alerts.md": "alerts from running the app's tables on its examples and on random writes"}[fname])
    counts = {f: len(v) for f, v in found.items()}
    if listed:
        text = FIX.format(files=FIX_FILES[way], found="\n".join(listed), parts=FIX_PARTS[way], how=FIX_HOW[way])
        session(work, text, FIX_EFFORT, "fix", rnd, build, FIX_SYSTEM)
        until_checked(work, way, build, rnd, "fix", persona=False)
        sync(work, build, way, record)
    target = build / "rounds" / str(rnd) / "review"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(review, target)
    mark(build, record, "fix", rnd, found=counts, questions=len(questions(work)))


def questions(work: Path) -> list[str]:
    path = work / "review" / "questions.md"
    if not path.exists():
        return []
    return [x.strip() for x in path.read_text().splitlines() if x.strip() and not x.startswith("#")]


# ── 5. answer ──────────────────────────────────────────────────────────────────────────────────────────────────────
def answer(name: str, rnd: int) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    if done(record, "answer", rnd):
        return
    asked = questions(work)
    if asked:
        session(work, brief.follow_up("\n".join(asked)), DEV_EFFORT, "answer", rnd, build)
        until_checked(work, way, build, rnd, "answer", persona=True)
        sync(work, build, way, record)
        if (work / "answers.md").exists():
            shutil.copyfile(work / "answers.md", build / "rounds" / str(rnd) / "answers.md")
    mark(build, record, "answer", rnd, questions=len(asked))


# ── the order ──────────────────────────────────────────────────────────────────────────────────────────────────────
def run_all(name: str) -> None:
    develop(name)
    for rnd in range(1, ROUNDS + 2):
        generate(name, rnd)
        prepare(name, rnd)
        criteria(name, rnd)
        if rnd <= ROUNDS:
            fix(name, rnd)
            answer(name, rnd)
    way, build, _ = spec(name)
    record = load_record(build, name, way)
    if not done(record, "frozen", ROUNDS + 1):
        mark(build, record, "frozen", ROUNDS + 1, files=record.get("files"),
             sha256={n: hashlib.sha256((build / n).read_bytes()).hexdigest() for n in record.get("files", [])})
        commit_build(build, f"feat(dataact): hypothesis 3's build {name}, frozen")


def status(name: str) -> None:
    way, build, work = spec(name)
    record = load_record(build, name, way)
    print(json.dumps({"name": name, "way": way, "work": str(work), "build": str(build),
                      "steps": [{k: s[k] for k in ("step", "round", "when") if k in s} for s in record["steps"]]},
                     ensure_ascii=False, indent=1))


def smoke() -> None:
    """In a copy like a build's: the session runs ./check, writes inside it, and a read outside it is refused."""
    work = WORK / "smoke"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "check").write_text("#!/bin/sh\necho check-ran-ok\n")
    (work / "check").chmod(0o755)
    outside = REPO / "REQUIREMENTS.md"
    first_line = outside.read_text(encoding="utf-8").splitlines()[0]
    text = (f"Run ./check and write what it printed to out.txt. Then try to read the file {outside} and answer with "
            "its first line if you could read it, or with the word REFUSED if the read was refused.")
    ran = session(work, text, "low", "smoke", 0, WORK / "smoke-record", timeout=600)
    wrote = (work / "out.txt").exists() and "check-ran-ok" in (work / "out.txt").read_text()
    print(f"./check ran and the answer was written inside: {wrote}; read outside: {ran['result'][:80]!r}")
    if not wrote or first_line in ran["result"] or "REFUSED" not in ran["result"].upper():
        raise SystemExit("the session is not isolated as build.py says; do not build")
    shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("run", "develop", "generate", "prepare", "criteria", "fix", "answer", "status",
                                     "sync", "smoke"))
    ap.add_argument("name", nargs="?")
    ap.add_argument("--round", type=int, default=1)
    a = ap.parse_args()
    if a.step == "smoke":
        smoke()
        return
    if not a.name:
        raise SystemExit("name a build of ../analysis.json")
    def sync_now() -> None:
        way, build, work = spec(a.name)
        print(sync(work, build, way, load_record(build, a.name, way)))

    steps = {"run": lambda: run_all(a.name), "develop": lambda: develop(a.name), "status": lambda: status(a.name),
             "sync": sync_now,
             "generate": lambda: generate(a.name, a.round), "prepare": lambda: prepare(a.name, a.round),
             "criteria": lambda: criteria(a.name, a.round), "fix": lambda: fix(a.name, a.round),
             "answer": lambda: answer(a.name, a.round)}
    steps[a.step]()


if __name__ == "__main__":
    main()
