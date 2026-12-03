"""The developer study's session tool (README.md §세션, §측정): the commands the facilitator types for one participant,
on macmini. Each runs the app builder's steps on casablanca through casablanca.py, pinned to the deployed commit that
start fixed for the participant, and turns what the steps kept into reports the participant reads. The participant
writes no code: they edit two files on the desk (their answers, or the state spec itself), and read the reports.

    python3 session.py seed [--code COMMIT]        once before the sessions: step 2 on the fixed draft, as its own app
                                                   (version SEED), whose translated rules and examples every
                                                   participant's step 2 starts from; it fixes the code commit too
    python3 session.py start PID [--code COMMIT]   the participant's folder on casablanca, their app.json (a copy of
                                                   NurtureBites' with its own name, version and free ports), the
                                                   fixed draft as step 1's latest run, the seed as step 2's (so the
                                                   first build translates only what the participant changed), and
                                                   their desk here; the code is the seed's
    python3 session.py apply PID                   what changed on the desk since step 1 last applied it: the answers
                                                   (runs.py add step1, story_writer.py answer) or a state spec edited
                                                   by hand (runs.py add step1, story_writer.py fix); the report shows
                                                   what changed in the state spec
    python3 session.py build PID                   step 2 (rule_checker.py all, first handing it step 4's latest
                                                   translation finds) and step 3 (deploy.py up); the report shows each
                                                   state rule's examples and the rules that did not pass
    python3 session.py test PID [--only IDS]       step 4 with the fixed acceptance criteria (story_tester.py tests,
                                                   run, triage; never criteria or review); the report shows each
                                                   story's criteria, the cause of each failure and where it goes back
    python3 session.py ask PID "REQUEST" [--user U]  the agent step 4 uses solves one request on the participant's
                                                   deployed app (on_casablanca.py ask)
    python3 session.py mark PID "TEXT"             a line in the log only (the start of a phase, what the facilitator saw)
    python3 session.py stop PID                    the participant's jobs still running on casablanca end (tmux kill-session),
                                                   after the command that started them was interrupted; the app stays up
    python3 session.py status PID                  the runs, the deployment, running jobs and the log
    python3 session.py desk PID [--force]          the desk again on this machine, from casablanca
    python3 session.py down PID [--force]          deploy.py down, and check that nothing of the participant runs

Where things are. On casablanca, STUDY/<pid> (under the run-record root, runs.ROOT) holds app.json, stories.md (what
the app builder reads) and stories_shown.md (what the participant reads, session.shown_stories),
session.json (what start fixed), inputs/ (the fixed inputs as copied), draft.md (the draft under the participant's
version), applied/<n>/ (what the n-th apply registered), builds/<n>/, asks/<n>.*, reports/ and log.jsonl; the app
builder's runs are under runs.ROOT/<app>/<version> as for any app. On this machine, DESK/<pid> is the participant's
working copy (spec.md and answers.md, which they edit; questions.md, stories.md and reports/, which they read), and
MIRROR/<pid> is what the research webapp shows (below), rebuilt from casablanca after every command. MIRROR
(DEVSTUDY_MIRROR, default ~/.local/share/research-study) and each participant's folder in it have mode 700; the
webapp's public static root is not a place for them.

The log. Every command but status and desk appends one JSON line to STUDY/<pid>/log.jsonl: participant, command, n
(the how-many-th of that command), argv, started, ended (ISO 8601, KST), seconds, status ("ok", "nothing to apply",
"failed: …", "exit: …", "interrupted"), exit (the command's exit status: 0 for ok and nothing to apply), code (the app
builder's commit), tool (sha256 prefix of this folder's code),
runs ({"produced": {step: [{run, command, status, started, ended}]}, "latest": {step: run}}: the app builder's runs
the command made, with their own times) and details (per command: start the ports and inputs' sha256; apply the
answered questions, review notes, new answer lines, whether the spec was edited by hand and the changes by kind,
this time and since the draft; build the rules passed and failed and the translation finds handed to step 2; test
the stories and criteria passed and the cause of each failure; ask the request and the agent's answer; stop the jobs
it ended; mark the text; apply also the sha256 of the state spec before and after) and report (the report's path in the participant's
folder). The time between commands is the participant's.

The mirror (MIRROR/<pid>, files written whole under a temporary name, index.json last):
    index.json        {"participant", "app", "version", "title", "updated", "files": {"stories", "draft", "spec",
                      "questions", "answers", "log": path or null}, "commands": [one per log line: {"n", "command",
                      "started", "ended", "seconds", "status", "report": path or null, "ask": path or null,
                      "details"}]}
    stories.md        the nine stories as the participant reads them (in Korean), `- <id>: <story>` lines
    draft.md          the state spec the participant started from
    spec.md, questions.md   the state spec and the question list as step 1 last left them
    answers.md        the participant's answers file as the last apply took it (answers/<n>.md: as apply n took it)
    reports/<command>-<n>.md   the Markdown reports: apply-<n>, build-<n> (steps 2 and 3), test-<n> (step 4), ask-<n>
    asks/<n>.json     {"title", "request", "user", "session", "started", "finished", "seconds", "answer", "ended",
                      "turns", "statements": [{"sql", "outcome": "taken" | "refused", "result" | "error"}],
                      "committed": [sql, ...], "calls", "cost_usd", "step3_run", "code"}
    log.jsonl         the log above
It holds no secret: tokens stay on casablanca (deploy.py's SECRETS) and nothing here reads them.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import remote as R  # noqa: E402, I001  (first: it puts the app builder's folder on sys.path)
import casablanca  # noqa: E402
import reports  # noqa: E402
import runs  # noqa: E402
import spec as SP  # noqa: E402
from deploy import deployment_name  # noqa: E402

# ── settings ─────────────────────────────────────────────────────────────────────────────────────────────────────
# The fixed inputs every participant starts from (README.md §입력): the draft and its questions, and the acceptance
# criteria. The draft's list and changes files come from the step-1 run provenance.json names for draft.md.
INPUTS = HERE / "inputs"
NURTUREBITES = R.APP_BUILDER / "apps" / "nurturebites"  # the app each participant's app.json is copied from
STUDY = f"{runs.ROOT}/developer-study"  # on casablanca: one folder per participant
# The draft's own app, whose step-2 run every participant's step 2 starts from (session.py seed): its version, which
# is also its folder under STUDY (a hyphen keeps it apart from every participant id). Another seed takes another one.
SEED = "study-draft-1201-step2"  # the draft as edited by hand through 2026-12-01 (inputs/provenance.json)
# The participants read Korean (../../REQUIREMENTS.md §평가, the developer study's line): every app.json this tool makes
# from NurtureBites' has the app builder write its state spec and step 4's criteria in Korean (port.Config.language).
# NurtureBites' own app.json stays English.
LANGUAGE = "ko"
WORK = f"{casablanca.WORK}/work"  # on casablanca: story_writer's WORK, <name>/<version> under it, as NurtureBites'
DESK = Path(os.environ.get("DEVSTUDY_DESK") or Path.home() / "developer-study").expanduser()
# What the research webapp shows behind its login: outside its public static root (~/.local/share/research-webapp,
# which anyone can fetch), in a folder only this user reads (mode 700).
MIRROR = Path(os.environ.get("DEVSTUDY_MIRROR") or Path.home() / ".local/share/research-study").expanduser()
# rule_checker's throwaway servers take 42000-48999. Not 18600-18799: experiment 1's API pools add servers there while
# they run (../story_success/harness/pools.py MORE_PORT), after start has chosen a port (2026-11-28: wger's took 18604).
SERVER_PORTS, DB_PORTS = range(19600, 19700), range(55600, 55700)
USER = "alice"  # the app user the participant is when they try requests
STEP2 = ["--casablanca", "--workers", "4", "--rounds", "3"]  # as RUNNING.md runs step 2
# Step 4 runs each criterion on its own copy of the app's database, so the 26 criteria run 13 at once and end in two
# rounds (@user 2026-12-01: the test should come back fast); story_tester's default is 4.
STEP4 = ["--workers", "13"]
TOOL_FILES = ("session.py", "remote.py", "spec.py", "reports.py", "on_casablanca.py")
KST = dt.timezone(dt.timedelta(hours=9))


def now() -> str:
    return dt.datetime.now(KST).isoformat(timespec="seconds")


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def tool_sha() -> str:
    return sha(b"".join((HERE / f).read_bytes() for f in TOOL_FILES))[:12]


TOOL = tool_sha()  # the code this process loaded, whatever the files hold by the time a log line is written


def say(text: str = "") -> None:
    print(text, flush=True)


def private_folder(path: Path) -> Path:
    """A folder only this user can open: made with mode 700, and narrowed to it when it exists with more."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def write_local(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_jsonl(text: str | None) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (text or "").splitlines() if x.strip()]


# ── the fixed inputs ─────────────────────────────────────────────────────────────────────────────────────────────
def fixed_inputs(cas: R.Casablanca) -> dict[str, str]:
    """{file name: text} of the inputs a participant starts from: draft.md, questions.md, criteria.jsonl and
    provenance.json from INPUTS, and list.md and changes.md from the step-1 run that wrote the draft (checked to be
    the same draft). Refuses what step 4 or step 1 would read wrongly."""
    need = ("draft.md", "questions.md", "criteria.jsonl", "provenance.json")
    missing = [n for n in need if not (INPUTS / n).is_file()]
    if missing:
        raise SystemExit(f"{INPUTS}: {', '.join(missing)} missing (the fixed inputs, README.md §입력)")
    out = {n: (INPUTS / n).read_text(encoding="utf-8") for n in need}
    rows = read_jsonl(out["criteria.jsonl"])
    stories = {s for s, _ in stories_of((NURTUREBITES / "stories.md").read_text(encoding="utf-8"))}
    bad = [r.get("id") for r in rows if (r.get("review") or {}).get("verdict") not in ("keep", "change")
           or r.get("story") not in stories or r.get("story") in LEFT_OUT]
    if not rows or bad:
        raise SystemExit(f"{INPUTS / 'criteria.jsonl'}: every criterion needs a story of the app and a review "
                         f"verdict keep or change (story_tester tests only those): {bad or 'no rows'}")
    made = json.loads(out["provenance.json"])["draft.md"]
    source = made["from"].split(":", 1)[-1]
    folder, stem = source.rsplit("/", 1)[0], source.rsplit("/", 1)[1].removesuffix(".md")
    got = cas.read(files=[source, f"{folder}/{stem}.list.md", f"{folder}/{stem}.changes.md"])["files"]
    # a draft edited by hand after the run (provenance.json says how) names the run's own text by run_sha256
    if got[source] is None or sha(got[source]) != made.get("run_sha256", sha(out["draft.md"])):
        raise SystemExit(f"{source} is not the draft {INPUTS / 'draft.md'} came from: its list and changes files "
                         "would not be the draft's")
    if sha(out["draft.md"]) != made.get("sha256", sha(out["draft.md"])):
        raise SystemExit(f"{INPUTS / 'draft.md'} is not the text provenance.json records (sha256): say how it changed")
    for part in ("list", "changes"):
        text = got[f"{folder}/{stem}.{part}.md"]
        if text is None:
            say(f"warning: the draft's run has no {stem}.{part}.md" + (
                ": step 1's check needs every story in the list file, so the first apply runs a fix session that "
                "writes one" if part == "list" else ""))
        else:
            out[f"{part}.md"] = text
    return out


# Stories of the app the study leaves out (@user 2026-12-01): s7 (a clear save result and recovery path). The
# participant does not see it, step 4 has no criterion for it, and the draft has nothing for it (inputs/provenance.json).
LEFT_OUT = ("s7",)


def shown_stories() -> str:
    """The stories as a participant reads them: the Korean version (INPUTS/stories_ko.md) as `- <id>: <story>` lines,
    without its title (the app's name is not shown); the app builder's calls get the English ones (stories.md). Its
    ids must be the app's but those LEFT_OUT."""
    ko = stories_of((INPUTS / "stories_ko.md").read_text(encoding="utf-8"))
    ids = [i for i, _ in stories_of((NURTUREBITES / "stories.md").read_text(encoding="utf-8")) if i not in LEFT_OUT]
    if [i for i, _ in ko] != ids:
        raise SystemExit(f"{INPUTS / 'stories_ko.md'}: its story ids are not {ids}")
    return "".join(f"- {i}: {t}\n" for i, t in ko)


def participant_stories(files: dict[str, str | None], folder: str) -> str | None:
    """The stories a participant's reports, desk and mirror show: stories_shown.md in their folder, else (a
    participant started before it) the stories.md the app builder reads."""
    return files.get(f"{folder}/stories_shown.md") or files.get(f"{folder}/stories.md")


def stories_of(text: str) -> list[tuple[str, str]]:
    return [(m[1], m[2].strip()) for m in re.finditer(r"^\s*-\s+([^:\s]+):\s*(.+?)\s*$", text, re.MULTILINE)]


# ── a participant ────────────────────────────────────────────────────────────────────────────────────────────────
class Participant:
    def __init__(self, pid: str):
        if not re.fullmatch(r"[a-z][a-z0-9]{0,15}", pid):
            raise SystemExit(f"a participant id is a lower-case letter, then letters and digits (p1, pilot): {pid!r}")
        self.pid, self.folder = pid, f"{STUDY}/{pid}"
        self.desk, self.mirror = DESK / pid, MIRROR / pid
        self.state: dict[str, Any] = {}
        self.log: list[dict[str, Any]] = []

    @property
    def app_json(self) -> str:
        return f"{self.folder}/app.json"

    @property
    def name(self) -> str:
        return self.state["app"]

    @property
    def version(self) -> str:
        return self.state["version"]

    @property
    def base(self) -> str:
        return f"{runs.ROOT}/{self.name}/{self.version}"

    def latest(self, step: str, suffix: str) -> str:
        return f"{self.base}/{step}/latest/{self.version}{suffix}"

    def load(self, cas: R.Casablanca) -> None:
        got = cas.read(files=[f"{self.folder}/session.json", f"{self.folder}/log.jsonl"])["files"]
        if got[f"{self.folder}/session.json"] is None:
            raise SystemExit(f"casablanca:{self.folder}: no participant {self.pid} (session.py start {self.pid})")
        self.state = json.loads(got[f"{self.folder}/session.json"])
        self.log = read_jsonl(got[f"{self.folder}/log.jsonl"])
        cas.code = self.state["code"]

    def runs(self, cas: R.Casablanca, files: list[str] | None = None) -> dict[str, Any]:
        got = cas.read(files=files, runs={self.base: list(runs.STEPS)})
        got["steps"] = {k.split("|", 1)[1]: v for k, v in got["steps"].items()}
        return got

    def job_name(self, command: str, n: int, phase: str) -> str:
        return f"ds-{self.pid}-{command}{n}-{phase}-{dt.datetime.now(KST).strftime('%H%M%S')}"


def app_builder(script: str, *args: str) -> list[str]:
    return ["python3", "-I", script, *args]


class Record:
    """One command in the log: what it ran, when, how it ended, the runs it made (each with its own times), and its
    details; then the mirror."""

    def __init__(self, p: Participant, cas: R.Casablanca, command: str, logged: bool = True):
        self.p, self.cas, self.command, self.logged = p, cas, command, logged
        self.n = 1 + sum(1 for e in p.log if e.get("command") == command)
        self.details: dict[str, Any] = {}
        self.report: str | None = None
        self.status: str | None = None
        self.before: dict[str, Any] = {}

    def __enter__(self) -> Record:
        self.started, self.t0 = now(), time.time()
        if self.logged and self.p.state:
            self.before = self.p.runs(self.cas)["steps"]
        return self

    def produced(self) -> dict[str, list[dict[str, Any]]]:
        after = self.p.runs(self.cas)["steps"]
        out = {}
        for step, info in after.items():
            had = {r["run"] for r in (self.before.get(step) or {}).get("runs", [])}
            new = [{k: r.get(k) for k in ("run", "command", "status", "started", "ended")} for r in info["runs"]
                   if r["run"] not in had]
            if new:
                out[step] = new
        self._latest = {step: info.get("latest") for step, info in after.items()}
        return out

    def __exit__(self, kind: Any, value: Any, tb: Any) -> bool:
        code = 0 if self.status in (None, "nothing to apply") else 1
        if kind is None:
            status = self.status or "ok"
        elif issubclass(kind, SystemExit):
            status = self.status or ("ok" if value.code in (None, 0) else f"exit: {value.code}")
            code = value.code if isinstance(value.code, int) else (0 if value.code is None else 1)
        elif issubclass(kind, KeyboardInterrupt):
            status, code = "interrupted", 130
            left = self.cas.jobs(f"ds-{self.p.pid}-")
            if left:
                say(f"the job goes on on casablanca: {', '.join(left)} (python3 -I casablanca.py log "
                    f"{left[0].removeprefix('ab-')}); the next command waits for it to end")
        else:
            status, code = f"failed: {kind.__name__}: {value}", 1
        if self.logged and self.p.state:
            try:
                produced = self.produced()
            except Exception as e:  # noqa: BLE001 - the line is still written, without the runs
                produced, self._latest = {"error": str(e)}, {}
            entry = {"participant": self.p.pid, "command": self.command, "n": self.n, "argv": sys.argv[1:],
                     "started": self.started, "ended": now(), "seconds": round(time.time() - self.t0, 1),
                     "status": status, "exit": code, "code": self.p.state.get("commit"), "tool": TOOL,
                     "runs": {"produced": produced, "latest": self._latest}, "details": self.details,
                     "report": self.report}
            self.cas.append(f"{self.p.folder}/log.jsonl", json.dumps(entry, ensure_ascii=False, default=str) + "\n")
            self.p.log.append(entry)
        if self.p.state:
            try:
                mirror(self.p, self.cas)
            except Exception as e:  # noqa: BLE001 - the mirror is for display; the record is on casablanca
                say(f"the mirror was not updated: {type(e).__name__}: {e}")
        return False


def refuse_if_running(p: Participant, cas: R.Casablanca) -> None:
    left = cas.jobs(f"ds-{p.pid}-")
    if left:
        raise SystemExit(f"a job of {p.pid} is still running on casablanca: {', '.join(left)} "
                         f"(python3 -I {R.APP_BUILDER}/casablanca.py log {left[0].removeprefix('ab-')})")


def with_effort(p: Participant, cmd: list[str]) -> list[str]:
    """cmd with the participant's model effort, when start set one (a trial at a lower effort; sessions keep the
    app builder's own)."""
    effort = (getattr(p, "state", None) or {}).get("effort")
    return ["env", f"EXOAPP_EFFORT_OVERRIDE={effort}", *cmd] if effort else cmd


def run_job(p: Participant, cas: R.Casablanca, rec: Record, phase: str, cmd: list[str]) -> tuple[int | None, str]:
    cmd = with_effort(p, cmd)
    say(f"── {phase}: {' '.join(cmd[2:])}")
    rc, out = cas.job(p.job_name(rec.command, rec.n, phase), cmd, show=lambda t: print(t, end="", flush=True))
    say(f"── {phase}: exit {rc}")
    return rc, out


def capture(cas: R.Casablanca, cmd: list[str]) -> str:
    done = cas.capture(cmd)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(cmd[2:])} failed with exit {done.returncode}:\n{(done.stdout + done.stderr)[-3000:]}")
    return done.stdout


def save_report(p: Participant, cas: R.Casablanca, rec: Record, kind: str, text: str) -> Path:
    rel = f"reports/{kind}-{rec.n}.md"
    cas.put(f"{p.folder}/{rel}", text)
    write_local(p.desk / rel, text)
    rec.report = rel
    return p.desk / rel


# ── start ────────────────────────────────────────────────────────────────────────────────────────────────────────
def app_ports() -> set[int]:
    """The ports every app of the app builder names (deploy.port and the cluster's), whether up now or not."""
    out: set[int] = set()
    for path in R.APP_BUILDER.glob("apps/**/app.json"):
        d = json.loads(path.read_text(encoding="utf-8")).get("deploy") or {}
        c = d.get("cluster") or {}
        out |= {int(x) for x in (d.get("port"), c.get("own"), c.get("port")) if x}
    return out


def choose_port(candidates: range, taken: set[int]) -> int:
    for port in candidates:
        if port not in taken:
            return port
    raise SystemExit(f"no free port in {candidates.start}-{candidates.stop - 1}")


def start(pid: str, code: str | None, effort: str | None = None) -> int:
    p, cas = Participant(pid), R.Casablanca()
    if cas.exists(p.folder):
        raise SystemExit(f"casablanca:{p.folder} exists: a participant id is used once (another id starts again)")
    if p.desk.exists() and any(p.desk.iterdir()):
        raise SystemExit(f"{p.desk} is not empty")
    inputs = fixed_inputs(cas)
    seeded = the_seed(cas, inputs)
    if seeded is None:
        say(f"warning: no step-2 seed ({STUDY}/{SEED}/seed.json; session.py seed): the first build translates "
            "every state rule")
        cas.code = cas.deploy_commit(code) if code else cas.current_code()
    else:
        cas.code = seeded["code"]  # the participant runs the code the seed was made with
        if code and effort:  # a trial participant may run newer code from the same seed
            cas.code = cas.deploy_commit(code)
        elif code and cas.deploy_commit(code) != seeded["code"]:
            raise SystemExit(f"--code {code} is not the seed's code {seeded['code']}: make a seed with that code "
                             f"(session.py seed --code {code}, under another SEED) or leave --code out")
    others = cas.read(globs=[f"{STUDY}/*/app.json"])["globs"][f"{STUDY}/*/app.json"]
    taken = cas.ports_in_use() | app_ports()
    for text in others.values():
        d = json.loads(text or "{}").get("deploy") or {}
        taken |= {int(d.get("port") or 0), int((d.get("cluster") or {}).get("own") or 0)}
    ports = {"server": choose_port(SERVER_PORTS, taken), "db": choose_port(DB_PORTS, taken)}
    base = json.loads((NURTUREBITES / "app.json").read_text(encoding="utf-8"))
    name, version = f"nurturebites_{pid}", f"study-{pid}"
    app = {**base, "name": name, "version": version, "work": f"{WORK}/{name}/{version}", "stories": "stories.md",
           "language": LANGUAGE, "deploy": {**base["deploy"], "port": ports["server"], "cluster": {"own": ports["db"]}}}
    commit = cas.code_commit()
    p.state = {"participant": pid, "app": name, "version": version, "title": "식사 기록 앱" if LANGUAGE == "ko" else base["title"], "folder": p.folder,
               "app_json": p.app_json, "code": cas.code, "commit": commit, "ports": ports,
               "deployment": deployment_name(name, version), "user": USER, "created": now(),
               "inputs": {n: sha(t) for n, t in sorted(inputs.items())},
               "seed": {k: seeded[k] for k in ("version", "step2")} if seeded else None, "effort": effort}
    stories, shown = (NURTUREBITES / "stories.md").read_text(encoding="utf-8"), shown_stories()
    draft = SP.retitled(inputs["draft.md"], base["title"], version)
    template = SP.answers_template(base["title"], SP.questions(inputs["questions.md"]))
    with Record(p, cas, "start") as rec:
        cas.put(p.app_json, json.dumps(app, ensure_ascii=False, indent=1) + "\n")
        cas.put(f"{p.folder}/stories.md", stories)
        cas.put(f"{p.folder}/stories_shown.md", shown)
        for n, text in inputs.items():
            cas.put(f"{p.folder}/inputs/{n}", text)
        cas.put(f"{p.folder}/draft.md", draft)
        cas.put(f"{p.folder}/answers.template.md", template)
        cas.put(f"{p.folder}/session.json", json.dumps(p.state, ensure_ascii=False, indent=1) + "\n")
        say(f"casablanca:{p.folder}: {name} {version}, code {cas.code}, server port {ports['server']}, "
            f"PostgreSQL port {ports['db']}")
        out = capture(cas, ["python3", "-I", worker(cas), "seed", p.app_json, f"{p.folder}/inputs"])
        say(out.rstrip())
        checks = json.loads(out.strip().splitlines()[-1])
        rec.details = {"ports": ports, "inputs": p.state["inputs"], "app": app, "checks": checks,
                       "seed": p.state["seed"]}
        if checks["format_violations"] or checks["other_findings"]:
            say("warning: step 1's checks find something in the draft, so the first apply also runs fix sessions")
        if seeded:
            say(capture(cas, ["python3", "-I", worker(cas), "seed2", p.app_json, seeded["step2"]]).rstrip())
        for rel, text in (("stories.md", shown), ("spec.md", draft), ("questions.md", inputs["questions.md"]),
                          ("answers.md", template)):
            write_local(p.desk / rel, text)
        (p.desk / "reports").mkdir(parents=True, exist_ok=True)
    say(f"desk: {p.desk} (the participant edits spec.md and answers.md there)\nwebapp files: {p.mirror}")
    return 0


def the_seed(cas: R.Casablanca, inputs: dict[str, str]) -> dict[str, Any] | None:
    """The seed every participant's step 2 starts from (seed.json under STUDY/SEED), or None when none was made.
    Refuses a seed made from another draft: its rules would be another state spec's."""
    path = f"{STUDY}/{SEED}/seed.json"
    text = cas.read(files=[path])["files"][path]
    if text is None:
        return None
    seeded = json.loads(text)
    if seeded["draft_sha256"] != sha(inputs["draft.md"]):
        raise SystemExit(f"{path} was made from another draft than {INPUTS / 'draft.md'}: make a new seed (another "
                         "SEED)")
    return seeded


def seed(code: str | None) -> int:
    """Step 2 once on the fixed draft, as its own app (NurtureBites' app.json under version SEED, its step 1 the
    draft as on_casablanca.py seed puts it in), so that each participant's step 2 starts from its translated rules
    and examples (start, on_casablanca.py seed2). seed.json, written last, says which run and which code."""
    cas = R.Casablanca()
    folder = f"{STUDY}/{SEED}"
    if cas.exists(f"{folder}/seed.json"):
        raise SystemExit(f"casablanca:{folder}/seed.json exists: a seed is made once (another takes another SEED)")
    inputs = fixed_inputs(cas)
    cas.code = cas.deploy_commit(code) if code else cas.current_code()
    base = json.loads((NURTUREBITES / "app.json").read_text(encoding="utf-8"))
    name = base["name"]
    app = {**{k: v for k, v in base.items() if k != "deploy"}, "version": SEED, "work": f"{WORK}/{name}/{SEED}",
           "stories": "stories.md", "language": LANGUAGE}  # no deploy settings: the seed's app is never deployed
    app_json = f"{folder}/app.json"
    cas.put(app_json, json.dumps(app, ensure_ascii=False, indent=1) + "\n")
    cas.put(f"{folder}/stories.md", (NURTUREBITES / "stories.md").read_text(encoding="utf-8"))
    for n, text in inputs.items():
        cas.put(f"{folder}/inputs/{n}", text)
    say(f"casablanca:{folder}: {name} {SEED}, code {cas.code}")
    one = f"{runs.ROOT}/{name}/{SEED}/step1/latest"
    if cas.exists(one):  # an earlier seed command put the draft in and stopped before its step 2 ended
        say(f"step 1 holds the draft already ({cas.shell(f'readlink -f {R.q(one)}').stdout.strip()})")
    else:
        say(capture(cas, ["python3", "-I", worker(cas), "seed", app_json, f"{folder}/inputs"]).rstrip())
    t0 = time.time()
    rc, _ = cas.job(f"dsseed-{dt.datetime.now(KST).strftime('%H%M%S')}",
                    app_builder("rule_checker.py", app_json, "all", *STEP2), show=lambda t: print(t, end="", flush=True))
    base_dir = f"{runs.ROOT}/{name}/{SEED}/step2/latest"
    got = cas.read(files=[f"{base_dir}/run.json", f"{base_dir}/{SEED}.runs.json", f"{base_dir}/calls.jsonl"])["files"]
    run = json.loads(got[f"{base_dir}/run.json"] or "{}")
    statuses = list((json.loads(got[f"{base_dir}/{SEED}.runs.json"] or "{}").get("rules") or {}).values())
    calls = read_jsonl(got[f"{base_dir}/calls.jsonl"])
    if rc != 0 or not statuses or run.get("status") != "ok":
        raise SystemExit(f"step 2 on the draft did not end well (exit {rc}, {run.get('status')}): no seed.json")
    record = {"app": name, "version": SEED, "step2": cas.shell(f"readlink -f {R.q(base_dir)}").stdout.strip(),
              "code": cas.code, "commit": run.get("commit"), "draft_sha256": sha(inputs["draft.md"]), "made": now(),
              "seconds": round(time.time() - t0, 1), "rules": {"all": len(statuses), "passed": statuses.count("passed")},
              "calls": len(calls), "cost_usd": round(sum((c.get("cost_usd") or 0) for c in calls), 2)}
    cas.put(f"{folder}/seed.json", json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    say(json.dumps(record, ensure_ascii=False, indent=1))
    return 0


def worker(cas: R.Casablanca) -> str:
    """on_casablanca.py on casablanca, under its own sha256, so each run names the exact code it ran."""
    text = (HERE / "on_casablanca.py").read_text(encoding="utf-8")
    path = f"{STUDY}/.tools/{sha(text)[:12]}/on_casablanca.py"
    cas.put_once(path, text)
    return path


# ── apply ────────────────────────────────────────────────────────────────────────────────────────────────────────
def apply(p: Participant, cas: R.Casablanca) -> int:
    refuse_if_running(p, cas)
    answers_file, spec_file = p.desk / "answers.md", p.desk / "spec.md"
    if not spec_file.is_file():
        raise SystemExit(f"{spec_file} is missing (session.py desk {p.pid})")
    v = p.version
    with Record(p, cas, "apply") as rec:
        files = [p.latest("step1", s) for s in (".md", ".answers.md", ".answers.applied.md", ".questions.md")]
        got = cas.read(files=files + [f"{p.folder}/draft.md"])["files"]
        before, registered, applied, questions_before = (got[f] for f in files)
        if before is None:
            raise SystemExit(f"{p.name} {v}: step 1 has no state spec")
        edited = spec_file.read_text(encoding="utf-8")
        spec_edited = SP.normalized(edited) != SP.normalized(before)
        raw = answers_file.read_text(encoding="utf-8") if answers_file.is_file() else ""
        cleaned = SP.cleaned_answers(raw)
        has_answers = bool(SP.answered(cleaned) or SP.review_notes(cleaned))
        new_answers = has_answers and SP.normalized(cleaned) != SP.normalized(applied or "")
        info = {"answered": SP.answered(cleaned), "review_notes": SP.review_notes(cleaned),
                "new_lines": SP.new_lines(cleaned, applied)}
        rec.details = {"spec_edited": spec_edited, "new_answers": new_answers, **info}
        if not spec_edited and not new_answers:
            rec.status = "nothing to apply"
            say("nothing to apply: the desk's spec.md is step 1's latest, and answers.md holds nothing new")
            return 0
        folder = f"{p.folder}/applied/{rec.n}"
        if spec_edited:
            cas.put(f"{folder}/spec.md", SP.normalized(edited))
            say(capture(cas, app_builder("runs.py", p.app_json, "add", "step1", f"{folder}/spec.md", "--as",
                                         f"{v}.md")).rstrip())
        if new_answers:
            cas.put(f"{folder}/answers.md", raw)
            cas.put(f"{folder}/answers.registered.md", cleaned)
            if SP.normalized(cleaned) != SP.normalized(registered or ""):
                say(capture(cas, app_builder("runs.py", p.app_json, "add", "step1", f"{folder}/answers.registered.md",
                                             "--as", f"{v}.answers.md")).rstrip())
        command = "answer" if new_answers else "fix"
        rc, out = run_job(p, cas, rec, f"step1-{command}", app_builder("story_writer.py", p.app_json, command))
        after_got = cas.read(files=[p.latest("step1", ".md"), p.latest("step1", ".questions.md")])["files"]
        after = after_got[p.latest("step1", ".md")] or before
        questions_after = after_got[p.latest("step1", ".questions.md")] or questions_before or ""
        made = [f"step1/{r['run']}" for r in rec.produced().get("step1", [])]
        status = "ok" if rc == 0 else f"step 1 failed (exit {rc})"
        text, summary = reports.apply_report(
            title=p.state["title"], n=rec.n, before=before, after=after, draft=got[f"{p.folder}/draft.md"] or before,
            edited=edited if spec_edited else None, asked_before=SP.questions(questions_before or ""),
            asked_after=SP.questions(questions_after), answers=info if new_answers else None, runs=made,
            status=status, tail=out)
        rec.details.update(summary)
        rec.details["spec_sha256"] = {"before": sha(SP.normalized(before)), "after": sha(SP.normalized(after))}
        path = save_report(p, cas, rec, "apply", text)
        write_local(p.desk / "spec.md", after)
        write_local(p.desk / "questions.md", questions_after)
        say(f"state spec: {summary['changes_total']} changes; new questions: {summary['new_questions'] or 'none'}")
        say(f"report: {path}")
        if rc != 0:
            rec.status = status
            return 1
    return 0


# ── build ────────────────────────────────────────────────────────────────────────────────────────────────────────
def port_conflicts(p: Participant, cas: R.Casablanca) -> list[str]:
    """The participant's ports, when something else holds them: the server's while the participant's server is not
    up, the PostgreSQL port while their container does not exist."""
    ports, dep = p.state["ports"], p.state["deployment"]
    out = cas.shell(f"ss -Htln | awk '{{print $4}}'; echo ---; docker container inspect ab-{dep}-db >/dev/null 2>&1 "
                    f"&& echo db-ours; tmux has-session -t ab-{dep}-server 2>/dev/null && echo server-ours; true",
                    check=False).stdout
    listening, _, ours = out.partition("---")
    held = {int(m) for m in re.findall(r":(\d+)\s", listening + "\n")}
    found = []
    if ports["server"] in held and "server-ours" not in ours:
        found.append(f"port {ports['server']} (the app server's) is taken by something else")
    if ports["db"] in held and "db-ours" not in ours:
        found.append(f"port {ports['db']} (the app's PostgreSQL) is taken by something else")
    return found


def failing(results: list[dict[str, Any]], criteria: list[dict[str, Any]]) -> set[str]:
    kept = {c["id"] for c in reports.kept(criteria)}
    return {r["id"] for r in results if r["id"] in kept and not r.get("passed")}


def build(p: Participant, cas: R.Casablanca) -> int:
    refuse_if_running(p, cas)
    v = p.version
    with Record(p, cas, "build") as rec:
        four = [p.latest("step4", s) for s in (".story_triage.jsonl", ".story_results.jsonl", ".criteria.jsonl")]
        got = p.runs(cas, files=four)
        if not got["steps"]["step1"]["latest"]:
            raise SystemExit(f"{p.name} {v}: step 1 has no run")
        conflicts = port_conflicts(p, cas)
        if conflicts:
            raise SystemExit("; ".join(conflicts) + ": start the participant again with another id")
        triage, results, criteria = (read_jsonl(got["files"][f]) for f in four)
        now_failing = failing(results, criteria)
        finds = [t for t in triage if t.get("cause") == "translation" and t["id"] in now_failing]
        rec.details = {"translation_finds": [t["id"] for t in finds]}
        if finds:
            path = f"{p.folder}/builds/{rec.n}/translation_finds.jsonl"
            cas.put(path, "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in finds))
            rc, _ = run_job(p, cas, rec, "step2-story-examples",
                            app_builder("rule_checker.py", p.app_json, "story-examples", "--triage", path))
            if rc != 0:
                rec.status = f"step 2 story-examples failed (exit {rc})"
                return 1
        rc2, out2 = run_job(p, cas, rec, "step2", app_builder("rule_checker.py", p.app_json, "all", *STEP2))
        rc3, out3 = (None, "")
        if rc2 == 0:
            rc3, out3 = run_job(p, cas, rec, "step3", app_builder("deploy.py", p.app_json, "up", "--replace"))
        two = [p.latest("step2", s) for s in (".compiled.json", ".examples.jsonl", ".runs.json", ".fixes.jsonl",
                                               ".failures.json")]
        got = p.runs(cas, files=two + [f"{p.base}/step2/latest/run.json"])
        compiled, examples, runs_json, fixes, failures = (got["files"].get(f) for f in two)
        run2 = got["steps"]["step2"]["latest"]
        step1 = (json.loads(got["files"][f"{p.base}/step2/latest/run.json"] or "{}").get("inputs") or {}).get("step1")
        spec_text = cas.read(files=[f"{p.base}/step1/{step1}/{v}.md"])["files"][f"{p.base}/step1/{step1}/{v}.md"] \
            if step1 else None
        lines = []
        if compiled and runs_json:
            text, summary = reports.step2_report(
                title=p.state["title"], spec_text=spec_text or "", compiled=json.loads(compiled),
                examples=read_jsonl(examples), runs_json=json.loads(runs_json), fixes=read_jsonl(fixes),
                failures=json.loads(failures) if failures else None,
                run=f"step2/{run2} (읽은 state spec: step1/{step1})")
            rec.details.update({"step2": summary})
            lines.append(text)
        else:
            lines.append(f"# 2단계 결과 — {p.state['title']}\n\n2단계가 결과를 남기지 못했다.\n")
        if rc2 != 0:
            lines += ["## 2단계가 끝까지 돌지 못했다", "", "```", out2.strip()[-3000:], "```", ""]
        # step 3 is said only when it failed (@user 2026-11-30: a participant need not read that the app was deployed);
        # when step 2 did not end, the section above says so and step 3 did not run
        if rc2 == 0 and rc3 != 0:
            lines += ["## 앱을 띄우지 못했습니다", "", "진행자에게 알려 주세요. 마지막 출력:", "", "```",
                      out3.strip()[-3000:], "```"]
        rec.details["deployed"] = rc3 == 0
        path = save_report(p, cas, rec, "build", "\n".join(lines).rstrip("\n") + "\n")
        s2 = rec.details.get("step2") or {}
        say(f"step 2: {s2.get('passed')} of {s2.get('rules')} rules passed; failed: {s2.get('failed') or 'none'}; "
            f"step 3: {'deployed' if rc3 == 0 else 'not deployed'}")
        say(f"report: {path}")
        if rc2 != 0 or rc3 != 0:
            rec.status = f"step {2 if rc2 != 0 else 3} failed"
            return 1
    return 0


# ── test ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def deployed_now(p: Participant, got: dict[str, Any]) -> str | None:
    """Why step 4 or a request cannot use the deployed app now (None: they can): step 3's latest run must be a deploy
    that ended ok (a down run comes after it otherwise), and what it deployed (its deploy.json) must be built from
    step 1's latest state spec. got: Participant.runs with step 3's latest deploy.json among its files."""
    three = got["steps"]["step3"]
    run = next((r for r in three["runs"] if r["run"] == three["latest"]), None)
    if run is None or run.get("command") != "deploy" or run.get("status") != "ok":
        return "no deployed app is up (step 3's latest run is not a deploy that ended ok): build first"
    deployed = json.loads(got["files"].get(f"{p.base}/step3/latest/deploy.json") or "{}")
    step1 = got["steps"]["step1"]["latest"]
    if (deployed.get("inputs") or {}).get("step1") != step1:
        return f"the deployed app is not built from step 1's latest state spec ({step1}): build first"
    return None


def test(p: Participant, cas: R.Casablanca, only: str | None) -> int:
    refuse_if_running(p, cas)
    v = p.version
    picked = set(only.split(",")) if only else None
    with Record(p, cas, "test") as rec:
        four = [p.latest("step4", s) for s in (".criteria.jsonl", ".story_triage.jsonl", ".story_results.jsonl")]
        got = p.runs(cas, files=four + [f"{p.folder}/inputs/criteria.jsonl", f"{p.base}/step3/latest/deploy.json"])
        why = deployed_now(p, got)
        if why:
            raise SystemExit(why)
        fixed = got["files"][f"{p.folder}/inputs/criteria.jsonl"]
        current, triage, results = (got["files"][f] for f in four)
        if current is None or SP.normalized(current) != SP.normalized(fixed):
            say(capture(cas, app_builder("runs.py", p.app_json, "add", "step4", f"{p.folder}/inputs/criteria.jsonl",
                                         "--as", f"{v}.criteria.jsonl")).rstrip())
        criteria = read_jsonl(fixed)
        now_failing = failing(read_jsonl(results), criteria)
        faulted = sorted(t["id"] for t in read_jsonl(triage) if t.get("cause") == "test" and t["id"] in now_failing
                         and (picked is None or t["id"] in picked))
        rec.details = {"only": sorted(picked) if picked else None, "tests_written_again": faulted}
        scope = ["--only", ",".join(sorted(picked))] if picked else []
        steps = []
        if faulted:
            steps.append(("step4-tests-again", ["tests", "--deployed", "--force", "--only", ",".join(faulted), *STEP4]))
        steps += [("step4-tests", ["tests", "--deployed", *scope, *STEP4]),
                  ("step4-run", ["run", "--deployed", *scope, *STEP4])]
        rc = 0
        for phase, args in steps:
            rc, _ = run_job(p, cas, rec, phase, app_builder("story_tester.py", p.app_json, *args))
            if rc != 0:
                break
        if rc == 0:
            results = cas.read(files=[four[2]])["files"][four[2]]
            failed = sorted(i for i in failing(read_jsonl(results), criteria) if picked is None or i in picked)
            if failed:
                rc, _ = run_job(p, cas, rec, "step4-triage",
                                app_builder("story_tester.py", p.app_json, "triage", "--deployed", "--only",
                                            ",".join(failed), *STEP4))
        files = [p.latest("step4", s) for s in (".criteria.jsonl", ".tests.jsonl", ".story_results.jsonl",
                                                ".story_triage.jsonl")]
        got = cas.read(files=files + [f"{p.folder}/stories.md", f"{p.folder}/stories_shown.md"])["files"]
        made = [f"step4/{r['run']}" for r in rec.produced().get("step4", [])]
        text, summary = reports.step4_report(
            title=p.state["title"], stories=stories_of(participant_stories(got, p.folder) or ""),
            criteria=read_jsonl(got[files[0]]), tests=read_jsonl(got[files[1]]), results=read_jsonl(got[files[2]]),
            triage=read_jsonl(got[files[3]]), runs=made)
        rec.details.update(summary)
        path = save_report(p, cas, rec, "test", text)
        say(f"step 4: {summary['stories_passed']} of {summary['stories']} stories, {summary['criteria_passed']} of "
            f"{summary['criteria']} criteria passed; failures: {summary['failed'] or 'none'}")
        say(f"report: {path}")
        if rc != 0:
            rec.status = f"step 4 failed (exit {rc})"
            return 1
    return 0


# ── ask ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def ask(p: Participant, cas: R.Casablanca, request: str, user: str) -> int:
    refuse_if_running(p, cas)
    with Record(p, cas, "ask") as rec:
        why = deployed_now(p, p.runs(cas, files=[f"{p.base}/step3/latest/deploy.json"]))
        if why:
            raise SystemExit(why)
        rec.details = {"request": request, "user": user}
        req, out = f"{p.folder}/asks/{rec.n}.request.txt", f"{p.folder}/asks/{rec.n}.json"
        cas.put(req, request.strip() + "\n")
        rc, _ = run_job(p, cas, rec, "ask", ["python3", "-I", worker(cas), "ask", p.app_json, user, req, out,
                                             "--session", f"ask-{rec.n}"])
        result = json.loads(cas.read(files=[out])["files"][out] or "null")
        if rc != 0 or result is None:
            rec.status = f"ask failed (exit {rc})"
            return 1
        rec.details.update({k: result.get(k) for k in ("answer", "ended", "turns", "cost_usd", "step3_run")})
        rec.details["statements"] = len(result.get("statements") or [])
        text = reports.ask_report(rec.n, result)
        path = save_report(p, cas, rec, "ask", text)
        say(text)
        say(f"report: {path}")
    return 0


# ── mark, status, desk, down ─────────────────────────────────────────────────────────────────────────────────────
def mark(p: Participant, cas: R.Casablanca, text: str) -> int:
    with Record(p, cas, "mark") as rec:
        rec.details = {"text": text}
    say(f"marked: {text}")
    return 0


def stop(p: Participant, cas: R.Casablanca) -> int:
    with Record(p, cas, "stop") as rec:
        left = cas.jobs(f"ds-{p.pid}-")
        for session in left:
            cas.shell(f"tmux kill-session -t {R.q(session)}", check=False)
        rec.details = {"stopped_jobs": left}
        say(f"stopped: {', '.join(left) or 'nothing was running'}")
    return 0


def status(p: Participant, cas: R.Casablanca) -> int:
    with Record(p, cas, "status", logged=False):
        s = p.state
        say(f"{p.pid}: {s['app']} {s['version']}, code {s['commit'][:12]}, ports {s['ports']}, desk {p.desk}, "
            f"webapp files {p.mirror}")
        for step, info in p.runs(cas)["steps"].items():
            for r in info["runs"]:
                mark_ = "*" if r["run"] == info["latest"] else " "
                say(f"  {mark_} {step}/{r['run']}  {r.get('status')}")
        say(capture(cas, app_builder("deploy.py", p.app_json, "status")).rstrip())
        say(f"running jobs: {', '.join(cas.jobs(f'ds-{p.pid}-')) or 'none'}")
        for e in p.log:
            say(f"  {e['started'][11:19]} {e['command']:6} {e.get('n', ''):>3} {e.get('seconds', 0):>7.0f}s  "
                f"{e.get('status')}" + (f"  {e['details'].get('text')}" if e["command"] == "mark" else ""))
    return 0


def desk(p: Participant, cas: R.Casablanca, force: bool) -> int:
    """The desk again from casablanca: the stories, step 1's latest state spec and questions, and the answers as
    the last apply took them (the template before any). A file already on the desk stays unless --force."""
    got = cas.read(files=[f"{p.folder}/stories.md", f"{p.folder}/stories_shown.md", p.latest("step1", ".md"),
                          p.latest("step1", ".questions.md"), f"{p.folder}/answers.template.md"],
                   globs=[f"{p.folder}/applied/*/answers.md"])
    files, applied = got["files"], got["globs"][f"{p.folder}/applied/*/answers.md"]
    last = max(applied, key=lambda k: int(k.split("/")[-2])) if applied else None
    texts = {"stories.md": participant_stories(files, p.folder), "spec.md": files[p.latest("step1", ".md")],
             "questions.md": files[p.latest("step1", ".questions.md")],
             "answers.md": applied[last] if last else files[f"{p.folder}/answers.template.md"]}
    for rel, text in texts.items():
        target = p.desk / rel
        if text is not None and (force or not target.exists()):
            write_local(target, text)
            say(f"wrote {target}")
    for path, text in cas.read(globs=[f"{p.folder}/reports/*.md"])["globs"][f"{p.folder}/reports/*.md"].items():
        if text is not None:
            write_local(p.desk / "reports" / path.rsplit("/", 1)[1], text)
    return 0


def down(p: Participant, cas: R.Casablanca, force: bool) -> int:
    left = cas.jobs(f"ds-{p.pid}-")
    if left and not force:
        raise SystemExit(f"a job of {p.pid} is still running: {', '.join(left)} (down --force stops it)")
    with Record(p, cas, "down") as rec:
        for session in left:
            cas.shell(f"tmux kill-session -t {R.q(session)}", check=False)
            say(f"stopped {session}")
        say(capture(cas, app_builder("deploy.py", p.app_json, "down")).rstrip())
        dep, ports = p.state["deployment"], p.state["ports"]
        out = cas.shell(f"docker ps -a --format '{{{{.Names}}}}' | grep -x 'ab-{dep}-db' || true; "
                        f"tmux ls -F '#{{session_name}}' 2>/dev/null | grep -E '^ab-({dep}-server|ds-{p.pid}-)' || true; "
                        f"ss -Htln | awk '{{print $4}}' | grep -E ':({ports['server']}|{ports['db']})$' || true",
                        check=False).stdout.split()
        rec.details = {"stopped_jobs": left, "left_running": out}
        say(f"left running: {', '.join(out) or 'nothing'}")
        if out:
            rec.status = f"left running: {', '.join(out)}"
            return 1
    return 0


# ── the mirror the research webapp shows ─────────────────────────────────────────────────────────────────────────
def mirror(p: Participant, cas: R.Casablanca) -> Path:
    """MIRROR/<pid> rebuilt from the participant's folder on casablanca and step 1's latest run (layout in the
    module's docstring). Files are written whole, index.json last."""
    f = p.folder
    globs = [f"{f}/reports/*.md", f"{f}/asks/*.json", f"{f}/applied/*/answers.md"]
    got = cas.read(files=[f"{f}/stories.md", f"{f}/stories_shown.md", f"{f}/draft.md", f"{f}/log.jsonl",
                          p.latest("step1", ".md"), p.latest("step1", ".questions.md")], globs=globs)
    files, found = got["files"], got["globs"]
    private_folder(MIRROR)
    out = private_folder(p.mirror)
    plain = {"stories.md": participant_stories(files, f), "draft.md": files[f"{f}/draft.md"],
             "spec.md": files[p.latest("step1", ".md")], "questions.md": files[p.latest("step1", ".questions.md")],
             "log.jsonl": files[f"{f}/log.jsonl"]}
    applied = {int(k.split("/")[-2]): v for k, v in found[globs[2]].items() if v is not None}
    for n, text in applied.items():
        write_local(out / "answers" / f"{n}.md", text)
    if applied:
        plain["answers.md"] = applied[max(applied)]
    for rel, text in plain.items():
        if text is not None:
            write_local(out / rel, text)
    for path, text in found[globs[0]].items():
        if text is not None:
            write_local(out / "reports" / path.rsplit("/", 1)[1], text)
    asks = {}
    for path, text in found[globs[1]].items():
        if text is not None:
            write_local(out / "asks" / path.rsplit("/", 1)[1], text)
            asks[path.rsplit("/", 1)[1].removesuffix(".json")] = f"asks/{path.rsplit('/', 1)[1]}"
    commands = []
    for e in read_jsonl(files[f"{f}/log.jsonl"]):
        commands.append({k: e.get(k) for k in ("n", "command", "started", "ended", "seconds", "status", "report",
                                               "details")}
                        | {"ask": asks.get(str(e.get("n"))) if e.get("command") == "ask" else None})
    index = {"participant": p.pid, "app": p.state.get("app"), "version": p.state.get("version"),
             "title": p.state.get("title"), "updated": now(),
             "files": {k: (rel if (out / rel).is_file() else None) for k, rel in (
                 ("stories", "stories.md"), ("draft", "draft.md"), ("spec", "spec.md"), ("questions", "questions.md"),
                 ("answers", "answers.md"), ("log", "log.jsonl"))},
             "commands": commands}
    write_local(out / "index.json", json.dumps(index, ensure_ascii=False, indent=1, default=str) + "\n")
    return out


# ── the command ──────────────────────────────────────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--code", help="the commit to run on (sent to casablanca when it is not there); default: current")
    s = sub.add_parser("start")
    s.add_argument("pid")
    s.add_argument("--code", help="the commit to pin (7+ hex characters); default: the seed's, else casablanca's "
                                  "current")
    s.add_argument("--effort", choices=("low", "medium", "high"), help="a trial run: every model call at this effort")
    for name in ("apply", "build", "status", "stop"):
        sub.add_parser(name).add_argument("pid")
    s = sub.add_parser("test")
    s.add_argument("pid")
    s.add_argument("--only", help="criterion ids, comma-separated")
    s = sub.add_parser("ask")
    s.add_argument("pid")
    s.add_argument("request")
    s.add_argument("--user", default=USER)
    s = sub.add_parser("mark")
    s.add_argument("pid")
    s.add_argument("text")
    for name in ("desk", "down"):
        s = sub.add_parser(name)
        s.add_argument("pid")
        s.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.command == "seed":
        return seed(a.code)
    if a.command == "start":
        return start(a.pid, a.code, a.effort)
    p, cas = Participant(a.pid), R.Casablanca()
    p.load(cas)
    if a.command == "apply":
        return apply(p, cas)
    if a.command == "build":
        return build(p, cas)
    if a.command == "test":
        return test(p, cas, a.only)
    if a.command == "ask":
        return ask(p, cas, a.request, a.user)
    if a.command == "mark":
        return mark(p, cas, a.text)
    if a.command == "status":
        return status(p, cas)
    if a.command == "stop":
        return stop(p, cas)
    if a.command == "desk":
        return desk(p, cas, a.force)
    return down(p, cas, a.force)


if __name__ == "__main__":
    sys.exit(main())
