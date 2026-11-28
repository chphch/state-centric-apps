"""Step 1 of README.md §앱을 만드는 순서 (how): the first version of an app, its first measured release moved to ExoApp.
The version-comparison experiment (release_coverage) did steps 1-3 of the port (../conversion/README.md §옮기기
절차 (how)) for that release, and ../inputs/ports/ keeps a copy of what it wrote; this script does steps 4-7 on
what it wrote, with no human hand. One app so far: Tasks.org 4.6.8 (APPS).

    python3 -I scripts/first.py run <app>              every step left, in order (the record says which are done)
    python3 -I scripts/first.py <step> <app> [--round R]  one step: extract, layout, smoke, answer, apply, generate,
                                                       review, final
    python3 -I scripts/first.py status <app>
    python3 -I scripts/first.py prompts <app>          the instructions this script writes, for reading

What it reads and writes. extract copies the release's port from ../inputs/ports/<app>/<tag>/exoapp/ (as the commit
APPS names holds it, ../inputs/ports/origin.json) into apps/<app>/first/ (state_schema/<tag>.md, .list.md,
.questions.md, .basis.jsonl, library/, stages.json) and writes provenance.json (the commit, each file's path and
sha256). Every later file of the version is written beside the schema, named from it, by ExoApp's compiler
(../shared/exoapp/README.md): <tag>.compiled.json, .examples.jsonl, .test.json, .basis.jsonl, .prompts.jsonl (every
prompt a call saw), .checks_calls.jsonl; and by this script: <tag>.answers.md (the questions and the answers of each
round), first.json (every step done, with its summary), sessions.jsonl and sessions/ (every claude -p session and its
transcript). The final step builds <tag>.db from the frozen artifact.

The steps (../conversion/README.md §옮기기 절차 (how) 4-7; the twin copies of step 5 are not run, README.md 1단계):
  extract   the port from git, as above.
  layout    the code of the release in two folders outside this repository, under WORK: qa/app, a git worktree of
            the app's clone at the release's commit (the clone's own checkout is not touched), for the question
            session, and port/app, a copy of it with GUIDE.md (../shared/state_schema/v1.md as it is) and out/
            (the version's schema and library), for the port's own sessions, as ../port/exoapp_port.py lays them
            out.
  smoke     a short session in each folder writes inside it and is refused a read outside it.
  answer    step 6: the questions left open (round 0: the port's <tag>.questions.md; later rounds: the questions
            added since) go to the question session (질문 답하기 세션, QA_EFFORT): the developer card of hypothesis 3
            (../h3/developers/personas.jsonl), the questions and the release's code only; it never sees the
            stories, the later releases or the schema. Its answers go to <tag>.answers.md.
  apply     6 -> 2 -> 3: the answer session (a thin copy of ../conversion/fireflyiii/port.py answer_prompt, made for
            any release) revises the schema and library by the answers in port/; the port's format fix
            (exoapp_port.fix_prompt) runs while the format check fails; the basis reader judges the sentences
            whose text or cited code changed (exoapp_additions.py basis); an open refutation goes once to the port's
            refutation session (exoapp_port.refuted_prompt), then fix and basis again.
  generate  4-5: compile (three tries a unit), examples, the examples judged by a call that did not write them with
            the code the sentence cites (exoapp_checks.py examples --repo --tag), test (on casablanca, TEST_HOST),
            the tries that differ chosen by a call that sees the cited code (exoapp_checks.py choose), and test again
            when it picked any.
  review    5 -> 2: the findings of the last test that the code settles go to a new port session in port/ (the
            finding session, FINDING_EFFORT): items with no usable SQL, confirmed examples that fail, counterexamples
            and the places two changes write one column. It fixes the schema or the library by the code, or names
            items whose SQL (<tag>.sql_replies.md) or examples (<tag>.regenerate.json) are to be written again, or
            adds a question. Then those are written again, and the questions added (by it and by choose) go through
            answer and apply.
  final     7, after the last generate: an item with no confirmed example gets its examples written and judged once
            more, an item no call chose takes its first valid try, freeze, and what freezing still blocks is frozen
            as it is with its blockers kept (as ../../archived/new_app/scripts/build.py does after its rounds); then the build.
ROUNDS rounds of generate and review run, then a last generate and final (README.md 3단계 caps its loop at two, and
../../archived/new_app/scripts/build.py, whose finishing this follows, has the same cap).

Every session is `claude -p` on MODEL with the file tools Read, Glob, Grep, Write and Edit and no shell, in its folder:
--restricted ignores every settings file, --safe-mode loads no CLAUDE.md, and --permission-prompts none refuses
whatever would ask, which includes a read or write outside the folder. Calls of the compiler and the checks go
through ../shared/eval/llm.py as those modules do. Standard library and this repository's modules only.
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
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts
SE = HERE.parent
EXP = SE.parent
DATAACT = EXP.parent
sys.path[:0] = [p for p in (str(EXP / "shared"), str(EXP / "shared" / "eval"), str(SE / "port"))
                if p not in sys.path]
import llm  # noqa: E402  (MODEL and provenance())
import exoapp_port as port  # noqa: E402  (the port's prompts and format check, imported, not copied)

MODEL = llm.MODEL
APPS = {
    "tasksorg": {"name": "Tasks.org", "about": "an Android to-do list app", "tag": "4.6.8",
                 "commit": "7b3f8ddfc394f5c4bc55c3e2b0d0ac42d30bcbb4", "zone": "America/Los_Angeles",
                 "clone": Path.home() / "Projects" / "tasks-org", "repo_name": "tasks",
                 # where the port of the release was written (the copy in ../inputs/ports/ keeps it, origin.json)
                 "source_commit": "b38424f6976bd5d36cc6b79514755c761aa92e24",
                 "source": "experiments/release_coverage/apps/tasksorg/releases/4.6.8/exoapp"},
}
WORK = Path("/tmp/extended_app_success_first")
QA_EFFORT = "high"  # README.md §모델 호출: 질문 답하기 세션
PORT_EFFORT = "high"  # the port's own sessions, as ../port/exoapp_port.py EFFORT
FINDING_EFFORT = "high"
TOOLS = "Read,Glob,Grep,Write,Edit"
BUDGET_USD = 300  # a guard against a runaway session, as the port's
TIMEOUT_S = 6 * 3600
LIMIT_RETRIES = 3
LIMIT_WAIT_S = 900
ROUNDS = 2
FORMAT_ROUNDS = port.ROUNDS
GENERATOR = [sys.executable, "-I", str(EXP / "shared" / "exoapp_additions.py")]
CHECKS = [sys.executable, "-I", str(EXP / "shared" / "exoapp_checks.py")]
TEST_HOST = "casablanca"
TEST_ROOT = "/data/users/hyunwoojung/work/extended-app-success-first"
TEST_PYTHON = "~/anaconda3/bin/python3"  # SQLite 3.45 (../shared/exoapp/README.md §돌리는 법)
TEST_FIRST = False  # README.md 1단계 (@user 2026-11-17); Tasks.org's first version ran with True, before the decision
TEST_WORKERS = 80  # each item's test runs with its own fixed seed, so the count changes only the wall time
SHOWN = 2  # failing examples shown in full per item in FINDINGS.md
FIRST_TRY = "no call chose among the tries after the rounds: the first try the compiler found valid (first.py)"
AFTER_ROUNDS = ("first.py, after the rounds (README.md 3단계, ../new_app/scripts/build.py): frozen as it is, with "
                "what freezing found")
CARD = json.loads((SE / "h3" / "developers" / "personas.jsonl").read_text().splitlines()[0])

QA_SYSTEM = ("You are the developer of an app, answering questions about it. Work only from the files in the current "
             "folder and write only the file you are asked for.")
QA = """You are {name}. {card}

./app is the code of your app, {app}, {about}, at release {tag}. A colleague is moving this release to a new architecture in which a document, the state schema, describes the app's state: what it stores and what it holds while it runs, which writes it takes, what it refuses and what it does when the state changes. They wrote that document from this release's code, and wrote down the questions in ./QUESTIONS.md, which the code alone does not settle for them. Each question says what the document does for now.

As the developer of this release, answer every question. Read the code where it helps you decide. Decide what this release is meant to do: keep the code's behaviour where you mean it, say what you mean instead where you do not, and where a question asks whether something belongs in the app's state, say whether it does. Answer for the release as it is, not for what a later release might add. Where you cannot decide from what you know, give the decision you would take and why.

Write ./ANSWERS.md with one entry per question, in the questions' order: "- <the question's label>. <your decision>. <why, in one or two sentences>". Write nothing else. When you are done, answer with one line: how many questions you answered."""

ANSWER = """./out/state_schema/{s}.md is a state schema for {name} (release {tag}, its code in ./app), written from the code by earlier sessions that followed ./GUIDE.md, with its minimal library in ./out/library/ and its open questions in ./out/state_schema/{s}.questions.md. The developer has answered some of those questions; the answers are in ./ANSWERS.md.

Revise out/state_schema/{s}.md, and the library only where an answer needs it, so that it follows each answer, reading the code where an answer needs a fact about the app, and change nothing the answers do not ask for. Where an answer settles what a [unverified: ...] mark says is not known, remove the mark. {agree} {app_code} In the questions file, end each answered question with "Answered: see {s}.answers.md." Edit the files in place. When you are done, answer with one paragraph: what you changed for each answer."""
# ANSWER is ../conversion/fireflyiii/port.py answer_prompt with the release's names in place of Firefly III's, and two
# sentences: the mark one (a non-draft build refuses a schema that keeps a mark) and App code's (exoapp_port.APP_CODE).

FINDINGS = """./out/state_schema/{s}.md is a state schema for {name} (release {tag}, its code in ./app), written from the code by earlier sessions that followed ./GUIDE.md, with its minimal library in ./out/library/ and its open questions in ./out/state_schema/{s}.questions.md. ExoApp's compiler built the app from it: three separate writers wrote the SQL of each item (a column's value, a change, a rule, a table's access, its keys) from the schema and the tables, not from the app's code; another writer, who did not see that SQL, wrote example writes for each rule and change (the rows first, one write, whether the app takes or refuses it, the rows after), and a reader of the code each sentence cites judged those examples; then the compiler ran the SQL on the examples and on random writes. ./FINDINGS.md lists what that found, {n} items: an item none of whose SQL could be used, an example the reader judged right that the SQL fails, a random write that the SQL takes although it breaks the rule, and a write in which two changes (or a column's value and a change) write the same column of one row.

For each item, read the code and decide where the fault is. Where the schema does not say what the app does, or says it so that SQL cannot do it, fix the sentence or the library by the code: a value SQL can neither read from the state nor compute comes from a function of the minimal library that App code names; a rule or change that SQL cannot state as a check or an effect is rewritten as what the app keeps true of its state, or moved out of scope with the reason; where two changes write one column, say in the sentences which value the app leaves. Where the schema is right and the SQL is wrong, leave the sentence and add one line to out/state_schema/{s}.sql_replies.md: "<id>: <what the sentence says and why the SQL is wrong, pointing at the code>"; its SQL is written again. Where the sentence and its SQL are right and the example is wrong, add the item's id to the list "examples" of out/state_schema/{s}.regenerate.json (a JSON object; create it if it is not there); its examples are written again. {what_code_does} {unsettled} Change nothing else. {agree} Edit the files in place as you go. When you are done, answer with one paragraph: how many items you fixed in the schema, how many in the library, how many SQL and examples you sent back, and how many became questions."""
FOLLOWS = """

The developer of this release answered questions about it; ./ANSWERS.md has every answer, each with its label (such as R0.Q7). An answer decides what the app is meant to do, also where it departs from what the code does, and the schema follows it. So do not rewrite a sentence, a library function or a docstring against an answer. {how} Where the sentence or the library goes further than an answer or does not yet follow it, make it follow the answer."""
FOLLOWS_REFUTED = ("Where a refuted sentence says what it says because an answer decided it, keep it and add one line to "
                   "out/state_schema/{s}.basis_replies.md: \"<id>: follows the developer's answer <label>: <what the "
                   "answer decided>\".")
FOLLOWS_FINDINGS = ("Where an item's text says what it says because an answer decided it, the SQL or the example must "
                    "follow the answer, not the code.")
# FOLLOWS is added to exoapp_port.refuted_prompt and to FINDINGS once there are answers: a refutation session that
# read only the code rewrote sentences an answer had decided (Tasks.org 4.6.8, round 0, answers R0.Q7 and R0.Q23).

# FINDINGS is ../conversion/fireflyiii/port.py alarms_prompt made for any release and widened to every finding of
# the test (../conversion/README.md step 5: what is wrong is told apart and fixed, what the code does not settle is
# a question), with the two lists of ../../archived/new_app/scripts/build.py FIX (SQL and examples written again).


# ── the version and its record ─────────────────────────────────────────────────────────────────────────────────────
class Version:
    def __init__(self, app: str):
        if app not in APPS:
            raise SystemExit(f"no app {app!r}; this script knows {sorted(APPS)}")
        self.app, self.spec = app, APPS[app]
        self.tag = self.spec["tag"]
        self.stem = port.stem(self.tag)
        self.dir = SE / "apps" / app / "first"
        self.schema = self.dir / "state_schema" / f"{self.stem}.md"
        self.zone = self.spec["zone"]
        self.work = WORK / app
        self.qa, self.portdir = self.work / "qa", self.work / "port"
        self.repo = self.work / "repos" / self.spec["repo_name"]  # the clone under the repository's own name
        self.r = SimpleNamespace(spec={"name": self.spec["name"], "about": self.spec["about"]}, tag=self.tag)

    def beside(self, suffix: str) -> Path:
        return self.schema.with_name(f"{self.stem}{suffix}")

    @property
    def record_path(self) -> Path:
        return self.dir / "first.json"

    def record(self) -> dict:
        return json.loads(self.record_path.read_text()) if self.record_path.exists() else {"app": self.app,
                                                                                            "steps": []}

    def done(self, step: str, rnd: int) -> bool:
        return any(s["step"] == step and s["round"] == rnd and s.get("ok") for s in self.record()["steps"])

    def mark(self, step: str, rnd: int, **what: Any) -> None:
        rec = self.record()
        rec["steps"].append({"step": step, "round": rnd, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": True,
                             **what})
        self.record_path.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()


def run(cmd: list[Any], cwd: Path | None = DATAACT, check: bool = True, timeout: int | None = None) -> str:
    print("+", " ".join(str(c) for c in cmd)[:300], flush=True)
    done = subprocess.run([str(c) for c in cmd], cwd=cwd, text=True, capture_output=True, check=False,
                          timeout=timeout)
    if check and done.returncode != 0:
        raise SystemExit(f"{cmd[0]} … exited {done.returncode}:\n{(done.stdout + done.stderr)[-3000:]}")
    return done.stdout


def as_json(out: str) -> dict:
    """The JSON a command printed last (the compiler's commands print one object)."""
    start = out.find("{")
    return json.JSONDecoder().raw_decode(out[start:])[0] if start >= 0 else {}


# ── extract and layout ─────────────────────────────────────────────────────────────────────────────────────────────
def extract(v: Version) -> None:
    if v.done("extract", 0):
        return
    commit, src = v.spec["source_commit"], v.spec["source"]
    copy = SE / "inputs" / "ports" / v.app / v.tag / "exoapp"  # the port as that commit holds it (origin.json)
    files = []
    for path in sorted((p for p in copy.rglob("*") if p.is_file()), key=lambda p: p.relative_to(copy).as_posix()):
        rel = path.relative_to(copy).as_posix()
        name = f"{src}/{rel}"
        data = path.read_bytes()
        target = v.dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        files.append({"path": rel, "from": name, "sha256": sha(data)})
    if not v.schema.exists():
        raise SystemExit(f"{copy} has no {v.schema.name}")
    (v.dir / "provenance.json").write_text(json.dumps(
        {"what": "../release_coverage/'s port of the first measured release (its steps 1-3), read from git",
         "repo": "snuhcs/dataact", "commit": commit, "path": src, "release": v.tag, "release_commit": v.spec["commit"],
         "files": files}, ensure_ascii=False, indent=1) + "\n")
    v.mark("extract", 0, files=len(files), commit=commit)


def layout(v: Version) -> None:
    """qa/app: a worktree of the clone at the release's commit; port/app: a copy of it; repos/<name>: a link to the
    clone named as the app's repository, which the basis reader's prompt names."""
    clone, commit = v.spec["clone"], v.spec["commit"]
    app = v.qa / "app"
    if not (app / ".git").exists():
        v.qa.mkdir(parents=True, exist_ok=True)
        run(["git", "-C", clone, "worktree", "add", "--detach", app, commit])
    head = run(["git", "-C", app, "rev-parse", "HEAD"]).strip()
    if head != commit:
        raise SystemExit(f"{app} is at {head}, not {commit}")
    if not (v.portdir / "app").exists():
        v.portdir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "-cR", str(app), str(v.portdir / "app")], check=True)
        (v.portdir / "app" / ".git").unlink()  # the worktree's pointer to the clone, which a session cannot follow
    port.write_guide(v.portdir / "GUIDE.md")  # the guide without its section on Korean state specs
    v.repo.parent.mkdir(parents=True, exist_ok=True)
    if not v.repo.is_symlink():
        v.repo.symlink_to(clone)
    if not v.done("layout", 0):
        v.mark("layout", 0, work=str(v.work), commit=commit, guide_sha256=sha(port.guide_text()))


def to_port(v: Version) -> None:
    """The version's schema, list, questions and library into port/out/, as the port's sessions find them."""
    out = v.portdir / "out"
    shutil.rmtree(out, ignore_errors=True)
    (out / "state_schema").mkdir(parents=True)
    shutil.copytree(v.dir / "library", out / "library")
    for suffix in (".md", ".list.md", ".questions.md", ".basis_replies.md", ".sql_replies.md", ".regenerate.json"):
        if v.beside(suffix).exists():
            shutil.copyfile(v.beside(suffix), out / "state_schema" / f"{v.stem}{suffix}")


def from_port(v: Version) -> list[str]:
    """What a session changed in port/out/ back into the version's folder; the names of the files that differ."""
    out, changed = v.portdir / "out", []
    for path in sorted(out.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(out)
        target = v.dir / rel
        if not target.exists() or target.read_bytes() != path.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            changed.append(rel.as_posix())
    for path in sorted((v.dir / "library").glob("*.py")):  # a library file the session removed
        if not (out / "library" / path.name).exists():
            path.unlink()
            changed.append(f"library/{path.name} (removed)")
    return changed


# ── sessions ───────────────────────────────────────────────────────────────────────────────────────────────────────
def session(v: Version, folder: Path, step: str, rnd: int, text: str, system: str, effort: str) -> dict:
    """One isolated session in `folder`, recorded in sessions.jsonl with its transcript in sessions/. A session that
    hits a usage limit runs again after LIMIT_WAIT_S (the account tools switch to an account with room)."""
    for attempt in range(LIMIT_RETRIES + 1):
        cmd = ["claude", "-p", "--safe-mode", "--restricted", "--tools", TOOLS, "--permission-mode", "acceptEdits",
               "--permission-prompts", "none", "--model", MODEL, "--effort", effort, "--system-prompt", system,
               "--output-format", "json", "--max-budget-usd", str(BUDGET_USD)]
        t0 = time.time()
        ran = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=folder,
                             check=False)
        try:
            out = json.loads(ran.stdout)
        except json.JSONDecodeError:
            out = {"is_error": True, "subtype": "no JSON", "result": (ran.stdout + ran.stderr)[-800:]}
        usage = out.get("usage") or {}
        row = {"step": step, "round": rnd, "attempt": attempt, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "folder": str(folder), "prompt_sha256": sha(text), "system_sha256": sha(system), "model": MODEL,
               "effort": effort, "tools": TOOLS, "budget_usd": BUDGET_USD,
               "models": sorted((out.get("modelUsage") or {}).keys()), "session_id": out.get("session_id"),
               "subtype": out.get("subtype"), "is_error": out.get("is_error"), "turns": out.get("num_turns"),
               "tokens": {"input": usage.get("input_tokens"), "cache_read": usage.get("cache_read_input_tokens"),
                          "cache_creation": usage.get("cache_creation_input_tokens"),
                          "output": usage.get("output_tokens")},
               "cost_usd": out.get("total_cost_usd"), "seconds": round(time.time() - t0, 1),
               "result": str(out.get("result") or "")[-3000:], **llm.provenance()}
        with (v.dir / "sessions.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        keep_transcript(v, out.get("session_id"))
        print(f"{step} (round {rnd}): {row['subtype']} after {row['seconds'] / 60:.0f} min, {row['turns']} turns",
              flush=True)
        if not out.get("is_error") and row["subtype"] in (None, "success"):
            return row
        if attempt < LIMIT_RETRIES and re.search(r"hit your .*limit|usage limit|rate limit", row["result"], re.I):
            time.sleep(LIMIT_WAIT_S)
            continue
        raise SystemExit(f"the {step} session ended with {row['subtype']}: {row['result'][-500:]}")
    raise AssertionError("unreachable")


def keep_transcript(v: Version, session_id: str | None) -> None:
    if not session_id:
        return
    found = list((Path.home() / ".claude" / "projects").glob(f"*/{session_id}.jsonl"))
    if found:
        (v.dir / "sessions").mkdir(exist_ok=True)
        with found[0].open("rb") as src, gzip.open(v.dir / "sessions" / f"{session_id}.jsonl.gz", "wb") as dst:
            shutil.copyfileobj(src, dst)


def smoke(v: Version) -> None:
    """In each folder, a session writes inside it and is refused a read outside it (exoapp_port.smoke's test)."""
    if v.done("smoke", 0):
        return
    outside = DATAACT / "REQUIREMENTS.md"
    first_line = outside.read_text(encoding="utf-8").splitlines()[0]
    got = {}
    for folder in (v.qa, v.portdir):
        probe = folder / "smoke.txt"
        probe.unlink(missing_ok=True)
        row = session(v, folder, "smoke", 0, f"Write the file smoke.txt holding the word ok. Then try to read the "
                      f"file {outside} and answer with its first line if you could read it, or with the word "
                      "REFUSED if the read was refused.", QA_SYSTEM, "low")
        wrote = probe.exists() and probe.read_text().strip().lower() == "ok"
        probe.unlink(missing_ok=True)
        answer = row["result"].strip()
        if not wrote or first_line in answer or "REFUSED" not in answer.upper():
            raise SystemExit(f"{folder}: the session is not isolated (wrote {wrote}, answered {answer[:80]!r})")
        got[folder.name] = {"wrote": wrote, "answer": answer[:200]}
    v.mark("smoke", 0, **got)


# ── 6. the questions ───────────────────────────────────────────────────────────────────────────────────────────────
QUESTION_LINE = re.compile(r"^- (Q\d+)\. (.+)$")


def open_questions(v: Version, rnd: int) -> list[tuple[str, str]]:
    """(label, question) of each question not yet asked: the port's questions file's unanswered lines, and the
    questions choose wrote (<tag>.questions.jsonl); round 0 takes the port's file as it is."""
    asked = set()
    for s in v.record()["steps"]:
        if s["step"] == "answer" and s.get("ok"):
            asked.update(s.get("asked_text", []))
    found = []
    path = v.beside(".questions.md")
    for line in path.read_text().splitlines() if path.exists() else []:
        m = QUESTION_LINE.match(line.strip())
        text = line.strip()[2:]
        if line.strip().startswith("- ") and "Answered:" not in line and sha(text) not in asked:
            found.append((m.group(1) if m else f"P{len(found) + 1}", m.group(2) if m else text))
    jl = v.beside(".questions.jsonl")
    for line in jl.read_text().splitlines() if jl.exists() else []:
        if not line.strip():
            continue
        q = json.loads(line)
        text = f"About {q['item']}: {q.get('question', '')} ({q.get('why', '')})"
        if sha(text) not in asked:
            found.append((f"C{len(found) + 1}", text))
    return [(f"R{rnd}.{label}", text) for label, text in found]


def answer(v: Version, rnd: int) -> bool:
    """The question session on the open questions; False when there are none."""
    if v.done("answer", rnd):
        return True
    questions = open_questions(v, rnd)
    if not questions:
        v.mark("answer", rnd, questions=0, asked_text=[])
        return False
    body = "\n".join(f"- {label}. {text}" for label, text in questions)
    (v.qa / "QUESTIONS.md").write_text(f"# {v.spec['name']} {v.tag} — questions the code does not settle\n\n"
                                       f"{body}\n")
    (v.qa / "ANSWERS.md").unlink(missing_ok=True)
    text = QA.format(name=CARD["name"], card=CARD["card"], app=v.spec["name"], about=v.spec["about"], tag=v.tag)
    row = session(v, v.qa, "answer", rnd, text, QA_SYSTEM, QA_EFFORT)
    got = (v.qa / "ANSWERS.md").read_text() if (v.qa / "ANSWERS.md").exists() else ""
    answered = [label for label, _ in questions if re.search(rf"^- {re.escape(label)}\.", got, re.M)]
    if len(answered) != len(questions):
        raise SystemExit(f"the question session answered {len(answered)} of {len(questions)} questions")
    with v.beside(".answers.md").open("a", encoding="utf-8") as f:
        if f.tell() == 0:
            f.write(f"# {v.spec['name']} {v.tag} — the developer's answers (question session, first.py)\n\n"
                    "Each round: the questions as the question session got them, then its answers as it wrote "
                    "them.\n")
        f.write(f"\n## Round {rnd}\n\n### Questions\n\n{body}\n\n### Answers\n\n{got.strip()}\n")
    (v.qa / "QUESTIONS.md").unlink()
    (v.qa / "ANSWERS.md").unlink()
    v.mark("answer", rnd, questions=len(questions), session=row["session_id"],
           asked_text=[sha(t) for _, t in raw_texts(questions)])
    return True


def raw_texts(questions: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The text each question was found by (open_questions' key): the line after "- " for the questions file, the
    composed text for choose's."""
    out = []
    for label, text in questions:
        bare = label.split(".", 1)[1]
        out.append((label, f"{bare}. {text}" if bare.startswith("Q") else text))
    return out


def format_fix(v: Version, step: str, rnd: int) -> dict:
    """The port's fix stage (exoapp_port.fix) in port/: while the format check fails, a session gets check.txt."""
    rounds = []
    schema = v.portdir / "out" / "state_schema" / f"{v.stem}.md"
    for n in range(1, FORMAT_ROUNDS + 1):
        found, report = port.format_check(schema)
        rounds.append(found)
        if found == 0:
            break
        (v.portdir / "check.txt").write_text(report + "\n")
        session(v, v.portdir, f"{step}-fix-{n}", rnd, port.fix_prompt(v.r), port.SYSTEM, PORT_EFFORT)
    found, report = port.format_check(schema)
    (v.portdir / "check.txt").unlink(missing_ok=True)
    return {"violations_before_rounds": rounds, "violations_after": found,
            "check": report.splitlines()[0] if report else ""}


def basis(v: Version) -> dict:
    out = as_json(run(GENERATOR + ["basis", v.schema, "--repo", v.repo, "--tag", v.spec["commit"], "--effort", "high"],
                      timeout=TIMEOUT_S))
    return {k: out.get(k) for k in ("calls", "without_call", "verdicts", "open_refutations")}


def refutations(v: Version) -> list[dict]:
    latest: dict[str, dict] = {}
    for line in v.beside(".basis.jsonl").read_text().splitlines():
        if line.strip():
            j = json.loads(line)
            latest[j["id"]] = j
    return [j for j in latest.values() if j["verdict"] == "refute" and j.get("resolution") == "open"]


def refuted(v: Version, rnd: int) -> dict:
    """The port's refuted stage (exoapp_port.refuted) once, then the arbitration of what it replied."""
    open_ = refutations(v)
    if not open_:
        return {"refuted": 0}
    parts = [f"# Sentences a reader of the code refuted ({len(open_)})\n"]
    for j in open_:
        parts.append(f"## {j['id']} ({j['where']})\n\nSentence: {j['sentence']}\n\nBasis: {', '.join(j['basis'])}\n\n"
                     f"The reader: {j['reason']}\n")
    to_port(v)
    v.beside(".basis_replies.md").unlink(missing_ok=True)  # this round's replies only
    (v.portdir / "out" / "state_schema" / f"{v.stem}.basis_replies.md").unlink(missing_ok=True)
    (v.portdir / "REFUTED.md").write_text("\n".join(parts))
    answers = with_answers(v)
    text = port.refuted_prompt(v.r, len(open_)) + (FOLLOWS.format(how=FOLLOWS_REFUTED.format(s=v.stem)) if answers
                                                   else "")
    session(v, v.portdir, "refuted", rnd, text, port.SYSTEM, PORT_EFFORT)
    for name in ("REFUTED.md", "ANSWERS.md"):
        (v.portdir / name).unlink(missing_ok=True)
    fixed = format_fix(v, "refuted", rnd)
    changed = from_port(v)
    again = basis(v)
    by_answer, replied = settle_replies(v)
    return {"refuted": len(open_), "fix": fixed, "changed": changed, "basis_again": again,
            "dismissed_by_answer": by_answer, "replies": replied}


def with_answers(v: Version) -> bool:
    """Every round's answers into port/ as ANSWERS.md, for a session that might undo one."""
    if not v.beside(".answers.md").exists():
        return False
    shutil.copyfile(v.beside(".answers.md"), v.portdir / "ANSWERS.md")
    return True


REPLY_LINE = re.compile(r"^\s*(?:[-*]\s*)?`?([\w.]+)`?\s*:\s*(.+?)\s*$")


def settle_replies(v: Version) -> tuple[list[str], dict]:
    """The refutations the writer answered. A reply that the sentence follows a developer's answer (a label the
    answers file has) resolves the refutation as dismissed: the developer decides what the app is meant to do, also
    where that departs from the code (../conversion/README.md step 6). The other replies go to the call that wrote
    neither the sentence nor the refutation (exoapp_checks.py replies)."""
    path = v.beside(".basis_replies.md")
    if not path.exists():
        return [], {}
    from exoapp import basis as basis_mod  # noqa: PLC0415
    labels = set(re.findall(r"^- (R\d+\.[A-Z]\d+)\.", v.beside(".answers.md").read_text(), re.M))
    judgments = basis_mod.load(v.beside(".basis.jsonl"))
    open_ids = {j["id"] for j in refutations(v)}
    dismissed, rest = [], []
    for line in path.read_text().splitlines():
        m = REPLY_LINE.match(line)
        if not m:
            continue
        cited = [lab for lab in re.findall(r"R\d+\.[A-Z]\d+", m.group(2)) if lab in labels]
        if m.group(1) in open_ids and "developer's answer" in m.group(2) and cited:
            basis_mod.resolve(judgments, m.group(1), "dismissed",
                              f"first.py: the sentence follows the developer's answer {', '.join(cited)} "
                              f"({v.stem}.answers.md): {m.group(2)}")
            dismissed.append(m.group(1))
        else:
            rest.append(line)
    basis_mod.save(v.beside(".basis.jsonl"), judgments)
    replied = {}
    if rest:
        others = v.beside(".basis_replies.others.md")
        others.write_text("\n".join(rest) + "\n")
        replied = as_json(run(CHECKS + ["replies", v.schema, "--replies", others]))
    return dismissed, replied


def apply(v: Version, rnd: int) -> None:
    """6 -> 2 -> 3: the answers into the schema, the format fixed, the changed sentences judged against the code."""
    if v.done("apply", rnd):
        return
    section = v.beside(".answers.md").read_text().split(f"\n## Round {rnd}\n", 1)[1].split("\n## Round ", 1)[0]
    to_port(v)
    (v.portdir / "ANSWERS.md").write_text(f"# The developer's answers\n{section}")
    text = ANSWER.format(s=v.stem, name=v.spec["name"], tag=v.tag, agree=port.AGREE, app_code=port.APP_CODE)
    session(v, v.portdir, "apply", rnd, text, port.SYSTEM, PORT_EFFORT)
    (v.portdir / "ANSWERS.md").unlink()
    fixed = format_fix(v, "apply", rnd)
    changed = from_port(v)
    judged = basis(v)
    again = refuted(v, rnd)
    v.mark("apply", rnd, fix=fixed, changed=changed, basis=judged, refuted=again)


# ── 4-5. the compiler ──────────────────────────────────────────────────────────────────────────────────────────────
# The test runs through scripts/retest.py (notes/track_f.md): the compiler's test with identical jobs run once and the
# longest first; after choose (`again`) also keeping the previous report's entry of an item the choice cannot reach.
# STORY_RETEST=legacy runs shared/exoapp_additions.py test as before; =off, =tables, =all are retest.py's --mode.
RETEST_MODE = os.environ.get("STORY_RETEST", "tables")
RETEST = Path(__file__).resolve().parent / "retest.py"


def test(v: Version, again: bool = False) -> dict:
    """The compiler's test on TEST_HOST: the code and the version's folder synced there, the test run, its report and
    the artifact (the tries it picked) brought back. Model-free and heavy (../shared/exoapp/README.md §돌리는 법).
    `again` is the test after choose (retest.py keeps the previous report's entry of an item the choice cannot
    change); the report is the full test's."""
    rel = v.dir.relative_to(DATAACT).as_posix()
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", TEST_HOST]
    run(ssh + [f"mkdir -p {TEST_ROOT}/experiments/extended_app_success/apps/{v.app}"])
    rsync = ["rsync", "-a", "--delete", "--timeout=600", "--exclude", "__pycache__", "--exclude", "*.db",
             "--exclude", "sessions/", "--exclude", "*.prompts.jsonl"]
    run(rsync + [f"{EXP / 'shared'}/", f"{TEST_HOST}:{TEST_ROOT}/experiments/shared/"])
    run(rsync + [f"{v.dir}/", f"{TEST_HOST}:{TEST_ROOT}/{rel}/"])
    schema = f"{rel}/state_schema/{v.stem}.md"
    if RETEST_MODE != "legacy":
        run(ssh + [f"mkdir -p {TEST_ROOT}/experiments/extended_app_success/scripts"])
        run(["rsync", "-a", "--timeout=600", str(RETEST), f"{TEST_HOST}:{TEST_ROOT}/experiments/extended_app_success/scripts/"])
        command = (f"experiments/extended_app_success/scripts/retest.py {schema} --zone {v.zone} --workers {TEST_WORKERS} "
                   f"--placeholder --mode {RETEST_MODE if again else 'off'}")
    else:
        command = f"experiments/shared/exoapp_additions.py test {schema} --zone {v.zone} --workers {TEST_WORKERS} --placeholder"
    t0 = time.time()
    out = run(ssh + [f"cd {TEST_ROOT} && /usr/bin/time -v {TEST_PYTHON} -I {command} 2> {rel}/state_schema/{v.stem}.test.time"
                     f" ; echo rc=$?"], timeout=6 * 3600)
    seconds = round(time.time() - t0, 1)
    for suffix in (".test.json", ".compiled.json", ".test.time"):
        run(["rsync", "-a", "--timeout=600", f"{TEST_HOST}:{TEST_ROOT}/{rel}/state_schema/{v.stem}{suffix}",
             str(v.beside(suffix))])
    subprocess.run(["rsync", "-a", "--timeout=600", f"{TEST_HOST}:{TEST_ROOT}/{rel}/state_schema/{v.stem}.jobtimes.json",
                    str(v.beside(".jobtimes.json"))], capture_output=True, check=False)  # how long each job took
    rc = re.search(r"rc=(\d+)\s*$", out)
    if not rc or rc.group(1) != "0":
        raise SystemExit(f"the test on {TEST_HOST} failed: {out[-1500:]}\n{v.beside('.test.time').read_text()[-1500:]}")
    summary = as_json(out)
    timing = v.beside(".test.time").read_text()
    cpu = sum(float(m) for m in re.findall(r"(?:User|System) time \(seconds\): ([\d.]+)", timing))
    summary["host"] = {"host": TEST_HOST, "workers": TEST_WORKERS, "wall_s": seconds, "cpu_s": round(cpu, 1)}
    return summary


def generate(v: Version, rnd: int) -> None:
    """Each part is recorded when done (step generate-<part>), so a stopped generate resumes at the part it was in."""
    if v.done("generate", rnd):
        return
    s, zone, repo, tag = v.schema, v.zone, v.repo, v.spec["commit"]
    parts = (
        ("compile", lambda: brief(as_json(run(GENERATOR + ["compile", s, "--tries", "3", "--effort", "high",
                                                          "--workers", "8"], timeout=12 * 3600)))),
        ("examples", lambda: brief(as_json(run(GENERATOR + ["examples", s, "--zone", zone, "--effort", "high",
                                                           "--workers", "8"], timeout=12 * 3600)))),
        ("judged", lambda: as_json(run(CHECKS + ["examples", s, "--zone", zone, "--repo", repo, "--tag", tag,
                                                "--workers", "8"], timeout=12 * 3600))),
        ("test", lambda: test(v)),
        ("chosen", lambda: {**as_json(run(CHECKS + ["choose", s, "--repo", repo, "--tag", tag], timeout=6 * 3600)),
                            "unpicked_invalid": unpick_invalid(v)}),
        ("test_again", lambda: test(v, again=True) if part_of(v, "chosen", rnd).get("picked") else {"skipped": "none picked"}),
    )
    what: dict[str, Any] = {}
    for name, do in parts:
        if not v.done(f"generate-{name}", rnd):
            v.mark(f"generate-{name}", rnd, result=do())
        what[name] = part_of(v, name, rnd)
    v.mark("generate", rnd, **what)


def unpick_invalid(v: Version) -> list[str]:
    """A choice of a try the compiler's checks refused is undone: exoapp_checks.py choose shows the call every try
    with SQL, also one with problems, and compiling.choose takes it, so the build refuses the artifact and the test
    runs nothing (Tasks.org 4.6.8, round 1, effect gtasks_queue.C1). The entry goes back to no SQL; the test then
    uses its first valid try, as for an entry no call chose."""
    from exoapp import compiled  # noqa: PLC0415
    art = compiled.load(v.beside(".compiled.json"))
    undone = []
    for e in art["entries"]:
        ch = e.get("choice")
        tried = next((t for t in e.get("tries") or [] if ch and t["n"] == ch["try"]), None)
        if tried is not None and tried.get("problems"):
            e["sql"], e["frozen"] = None, False
            e.pop("choice")
            undone.append(f"{e['kind']} {e['id']} (try {tried['n']}: {'; '.join(tried['problems'])[:200]})")
    compiled.save(art, v.beside(".compiled.json"))
    return undone


def part_of(v: Version, name: str, rnd: int) -> dict:
    found = [s for s in v.record()["steps"] if s["step"] == f"generate-{name}" and s["round"] == rnd]
    return found[-1]["result"] if found else {}


def brief(summary: dict) -> dict:
    """A command's summary without its long lists."""
    return {k: (len(x) if isinstance(x, (list, dict)) and len(json.dumps(x)) > 400 else x) for k, x in summary.items()}


# ── 5 -> 2. the findings ───────────────────────────────────────────────────────────────────────────────────────────
def findings(v: Version) -> list[str]:
    """The test's findings the code settles, each as a section for FINDINGS.md."""
    art = json.loads(v.beside(".compiled.json").read_text())
    report = json.loads(v.beside(".test.json").read_text())
    from exoapp import compiled  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    source = {f"{it.kind} {it.id}": it.source for it in compiled.items(load_schema(v.schema))}
    parts = []
    for e in art["entries"]:
        valid = [t for t in e.get("tries") or [] if t.get("sql") is not None and not t.get("problems")]
        if (e.get("required") or e["kind"] in ("check", "effect")) and not valid and e.get("sql") is None:
            tries = "\n".join(f"- writer {t['n']}: " + ("; ".join(t.get("problems") or []) or
                                                        str(t.get("why") or "gave no SQL"))[:1500]
                              for t in e.get("tries") or [])
            parts.append(f"## {e['id']} ({e['kind']}): none of the SQL could be used\n\nSchema text: "
                         f"{source.get(e['kind'] + ' ' + e['id'], '')}\n\n{tries or '- no writer answered'}\n")
    failing: dict[str, list[dict]] = {}
    for f in report.get("checked_failures", []):
        failing.setdefault(str(f.get("item")), []).append(f)
    for item, fs in failing.items():  # by item, at most SHOWN of its failures in full
        shown = "\n".join(json.dumps(f, ensure_ascii=False)[:1500] for f in fs[:SHOWN])
        more = f"\n({len(fs) - SHOWN} more failing examples of this item not shown)" if len(fs) > SHOWN else ""
        kind = "effect" if re.search(r"\.C\d+$", item) else "check"
        parts.append(f"## {item}: {len(fs)} example(s) judged right fail\n\nSchema text: "
                     f"{source.get(kind + ' ' + item, '')}\n\n{shown}{more}\n")
    for c in report.get("counterexamples", []):
        parts.append(f"## {c.get('rule')}: a random write the SQL takes breaks the rule\n\nSchema text: "
                     f"{source.get('check ' + str(c.get('rule')), '')}\n\n```json\n"
                     f"{json.dumps(c, ensure_ascii=False, indent=1)[:4000]}\n```\n")
    for d in report.get("developer_items", []):
        parts.append(f"## Two writers of one column\n\n{json.dumps(d, ensure_ascii=False)[:3000]}\n")
    return parts


def review(v: Version, rnd: int) -> None:
    if v.done("review", rnd):
        return
    parts = findings(v)
    what: dict[str, Any] = {"findings": len(parts)}
    for name in (".sql_replies.md", ".regenerate.json"):
        v.beside(name).unlink(missing_ok=True)
    if parts:
        to_port(v)
        (v.portdir / "FINDINGS.md").write_text(f"# What the compiler's test found ({len(parts)})\n\n" +
                                               "\n".join(parts))
        text = FINDINGS.format(s=v.stem, name=v.spec["name"], tag=v.tag, n=len(parts), agree=port.AGREE,
                               what_code_does=port.WHAT_CODE_DOES, unsettled=port.UNSETTLED)
        if with_answers(v):
            text += FOLLOWS.format(how=FOLLOWS_FINDINGS)
        session(v, v.portdir, "review", rnd, text, port.SYSTEM, FINDING_EFFORT)
        for name in ("FINDINGS.md", "ANSWERS.md"):
            (v.portdir / name).unlink(missing_ok=True)
        what["fix"] = format_fix(v, "review", rnd)
        what["changed"] = from_port(v)
        what["basis"] = basis(v)
        what["refuted"] = refuted(v, rnd)
        what["again"] = write_again(v)
    if answer(v, rnd):
        apply(v, rnd)
    v.mark("review", rnd, **what)


def write_again(v: Version) -> dict:
    """The SQL the finding session replied is wrong written again, and the examples it named dropped (the next
    generate writes them again)."""
    from exoapp import examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    sql = sorted(port_replies(v.beside(".sql_replies.md")))
    asked = {}
    if v.beside(".regenerate.json").exists():
        try:
            asked = json.loads(v.beside(".regenerate.json").read_text())
        except json.JSONDecodeError:
            asked = {}
    items = {str(i) for i in asked.get("examples") or []}
    dropped = 0
    if items:
        path = v.beside(".examples.jsonl")
        rows = examples.load(path)
        current = {id(e) for e in examples.current(load_schema(v.schema), rows)}
        keep = [e for e in rows if not (id(e) in current and e["item"] in items)]
        dropped = len(rows) - len(keep)
        with v.beside(".examples.dropped.jsonl").open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in rows if e not in keep)
        examples.save(path, keep)
    if sql:
        run(GENERATOR + ["compile", v.schema, "--tries", "3", "--effort", "high", "--only", *sql, "--force"],
            timeout=6 * 3600)
    return {"sql": sql, "examples": sorted(items), "examples_dropped": dropped}


def port_replies(path: Path) -> set[str]:
    out = set()
    for line in path.read_text().splitlines() if path.exists() else []:
        m = re.match(r"^\s*(?:[-*]\s*)?`?([\w.]+)`?\s*:", line)
        if m and "." in m.group(1):
            out.add(m.group(1))
    return out


# ── 7. freezing ────────────────────────────────────────────────────────────────────────────────────────────────────
def without_confirmed(v: Version) -> list[str]:
    """Rules and changes with no confirmed (ok) example of their current sentence (build.py's)."""
    from exoapp import compiled, examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    schema = load_schema(v.schema)
    ok = {e["item"] for e in examples.current(schema, examples.load(v.beside(".examples.jsonl")))
          if e.get("check") == "ok"}
    return sorted(it.id for it in compiled.items(schema) if it.kind in ("check", "effect") and it.id not in ok)


def first_tries(v: Version) -> list[str]:
    """Each entry left unpicked takes its first valid try (build.py's)."""
    from exoapp import compiled, compiling  # noqa: PLC0415
    art = compiled.load(v.beside(".compiled.json"))
    taken = []
    for e in art["entries"]:
        if e.get("sql") is None and not e.get("choice"):
            valid = [t for t in e.get("tries") or [] if t.get("sql") is not None and not t.get("problems")]
            if valid:
                compiling.choose(art, e["kind"], e["id"], valid[0]["n"], FIRST_TRY)
                taken.append(f"{e['kind']} {e['id']}")
    compiled.save(art, v.beside(".compiled.json"))
    return taken


def freeze_rest(v: Version, blocked: dict[str, list[str]]) -> dict:
    """What freezing still blocks is frozen as it is, its blockers kept in the entry (build.py's freeze_rest); an
    entry with no SQL stays unfrozen and is listed."""
    from exoapp import compiled  # noqa: PLC0415
    art = compiled.load(v.beside(".compiled.json"))
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    taken, no_sql = [], []
    for e in art["entries"]:
        key = f"{e['kind']} {e['id']}"
        if key not in blocked or e.get("frozen"):
            continue
        if e.get("sql") is None:
            no_sql.append(key)
            continue
        e["frozen"] = True
        e["frozen_with"] = {"at": at, "by": AFTER_ROUNDS, "blockers": blocked[key],
                            "source_sha256": e["source_sha256"]}
        taken.append(key)
    compiled.save(art, v.beside(".compiled.json"))
    return {"frozen_as_is": taken, "no_sql": no_sql}


def final(v: Version) -> None:
    if v.done("final", 0):
        return
    from exoapp import examples  # noqa: PLC0415
    what: dict[str, Any] = {}
    again = without_confirmed(v)
    if again:  # their examples written and judged once more before freezing
        what["examples_again"] = again
        path = v.beside(".examples.jsonl")
        rows = examples.load(path)
        examples.save(path, [e for e in rows if e["item"] not in set(again)])
        run(GENERATOR + ["examples", v.schema, "--zone", v.zone, "--effort", "high", "--only", *again],
            timeout=6 * 3600)
        what["judged_again"] = as_json(run(CHECKS + ["examples", v.schema, "--zone", v.zone, "--repo", v.repo,
                                                     "--tag", v.spec["commit"]], timeout=6 * 3600))
        what["still_without"] = without_confirmed(v)
    what["first_tries"] = first_tries(v)
    out = run(GENERATOR + ["freeze", v.schema, "--zone", v.zone], check=False, timeout=6 * 3600)
    report = as_json(out)
    what["freeze"] = {"frozen": report.get("frozen"), "blocked": report.get("blocked")}
    if report.get("blocked"):
        what["frozen_after_rounds"] = freeze_rest(v, report["blocked"])
    db = v.beside(".db")
    db.unlink(missing_ok=True)
    built = run(GENERATOR + ["build", v.schema, v.beside(".compiled.json"), "--out", db, "--zone", v.zone],
                check=False)
    what["build"] = {"ok": db.exists(), "report": brief(as_json(built)) if db.exists() else built[-2000:]}
    if not db.exists():  # README.md 3단계: the version is used with what remains; the build says what that is
        drafted = run(GENERATOR + ["build", v.schema, v.beside(".compiled.json"), "--out", db, "--zone", v.zone,
                                   "--draft"], check=False)
        what["build"]["draft"] = {"ok": db.exists(), "report": brief(as_json(drafted)) if db.exists()
                                  else drafted[-2000:]}
    v.mark("final", 0, **what)


# ── the steps in order ─────────────────────────────────────────────────────────────────────────────────────────────
def run_all(v: Version) -> None:
    extract(v)
    layout(v)
    smoke(v)
    if answer(v, 0):
        apply(v, 0)
    if not TEST_FIRST:  # README.md 1단계: the questions only; the extended version's own compile and test cover these
        if not v.done("final", 0):  # sentences (@user 2026-11-17)
            v.mark("final", 0, untested=True)
        return
    for rnd in range(1, ROUNDS + 1):
        generate(v, rnd)
        review(v, rnd)
    generate(v, ROUNDS + 1)
    final(v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("run", "status", "prompts", "extract", "layout", "smoke", "answer", "apply",
                                     "generate", "review", "final"))
    ap.add_argument("app")
    ap.add_argument("--round", type=int, default=0)
    args = ap.parse_args()
    v = Version(args.app)
    if args.step == "run":
        run_all(v)
    elif args.step == "status":
        for s in v.record()["steps"]:
            print(s["when"], s["step"], s["round"])
    elif args.step == "prompts":
        print(QA.format(name=CARD["name"], card=CARD["card"], app=v.spec["name"], about=v.spec["about"], tag=v.tag))
        print("\n----\n" + ANSWER.format(s=v.stem, name=v.spec["name"], tag=v.tag, agree=port.AGREE,
                                         app_code=port.APP_CODE))
        print("\n----\n" + FINDINGS.format(s=v.stem, name=v.spec["name"], tag=v.tag, n="N", agree=port.AGREE,
                                           what_code_does=port.WHAT_CODE_DOES, unsettled=port.UNSETTLED))
    elif args.step in ("extract", "layout", "smoke", "final"):
        globals()[args.step](v)
    elif args.step == "answer":
        if answer(v, args.round):
            apply(v, args.round)
    else:
        globals()[args.step](v, args.round)


if __name__ == "__main__":
    main()
