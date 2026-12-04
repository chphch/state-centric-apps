"""The developer study (README.md): its stages in order, and a repro-check that recomputes from the stored session
records every number that results.md reports and that the paper's appendix D states.

    python3 run.py                  # the stages in order
    python3 run.py show STAGE       # its commands, what it reads and writes
    python3 run.py repro-check      # the reported numbers, from records/ and inputs/

records/<pid>/ holds what each session left that the numbers rest on, copied after the sessions (stage records):
log.jsonl (session.py's log, as the mirror kept it), submitted.md (the state spec the participant saved, as step 1
registered it before its format check) and final.md (the state spec after step 1, which the app was built from). The
participants' notes and the interview are not here (results.md §없는 기록).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "shared"))
sys.path.insert(0, str(HERE))
from stages import Stage, main  # noqa: E402
import spec as SP  # noqa: E402

RECORDS = HERE / "records"
PARTICIPANTS = ("p1", "p2", "p3")
PILOT = "t1"  # the pilot whose last test the appendix shows (D.userstudy.tex, fig:userstudy-test)
REPLAY = "x1"  # p1's saved state spec run again with one format fix (results.md §참가자가 아닌 실행)
PAPER = HERE.parent.parent / "paper" / "sections"

STAGES = [
    Stage("seed", "macmini", ("python3 session.py seed",), reads=("inputs/draft.md",),
          notes="step 2 on the fixed draft once, as the app every participant's step 2 starts from (session.SEED)"),
    Stage("start", "macmini", ("python3 session.py start p1", "python3 session.py start p2",
                               "python3 session.py start p3"),
          reads=("inputs/",), writes=("~/developer-study/<pid>/", "~/.local/share/research-study/<pid>/"),
          notes="each participant's folder on casablanca and the desk here, pinned to the seed's code commit"),
    Stage("session", "macmini", ("(the participant's web page, research-radar webapp/serve.py: save, then test)",),
          llm=True, writes=("~/.local/share/research-study/<pid>/log.jsonl",),
          notes="the test button runs session.py apply, build and test (steps 1-4 of the app builder on casablanca)"),
    Stage("records", "macmini", ("cp ~/.local/share/research-study/<pid>/log.jsonl records/<pid>/log.jsonl",
                                 "cp ~/.local/share/research-study/<pid>/spec.md records/<pid>/final.md",
                                 "ssh casablanca cat <runs>/nurturebites_<pid>/study-<pid>/step1/*-add/study-<pid>.md "
                                 "> records/<pid>/submitted.md"),
          writes=("records/",), notes="for p1-p3, the pilot t1 (log and final only) and the replay x1"),
    Stage("screenshots", "macmini", ("uv run screenshots.py OUT_DIR --check",),
          writes=("OUT_DIR/fig_userstudy_spec_editor.png", "OUT_DIR/fig_userstudy_test_result.png"),
          notes="appendix D's two screenshots, translated into English; --check compares them with "
                "paper/figures/ pixel by pixel"),
]


class Checks:
    def __init__(self) -> None:
        self.failed = 0

    def ok(self, cond: bool, what: str, why: str = "") -> None:
        print(f"{'PASS' if cond else 'FAIL'}  {what}" + ("" if cond else f": {why}"))
        self.failed += not cond

    def stated(self, text: str, doc: str, what: str, pattern: str, want: tuple) -> None:
        m = re.search(pattern, text, re.S)
        if not m:
            self.ok(False, what, f"{doc} no longer states it in the form /{pattern[:80]}/")
            return
        got = m.groups()
        self.ok(tuple(str(x) for x in got) == tuple(str(x) for x in want), what, f"{doc} says {got}, records give {want}")


def log(pid: str) -> list[dict]:
    return [json.loads(line) for line in (RECORDS / pid / "log.jsonl").read_text().splitlines() if line.strip()]


def last(entries: list[dict], command: str) -> dict:
    return [e for e in entries if e["command"] == command][-1]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summary(pid: str) -> dict:
    """One participant's row of results.md §참가자마다 from their records."""
    entries = log(pid)
    start, apply_, build, test = (last(entries, c) for c in ("start", "apply", "build", "test"))
    draft = (HERE / "inputs" / "draft.md").read_text()
    submitted, final = ((RECORDS / pid / f).read_text() for f in ("submitted.md", "final.md"))
    return {
        "inputs": start["details"]["inputs"],
        "code": {e["code"] for e in entries if e.get("code")},
        "submitted": len(SP.diff(draft, submitted)),
        "final": len(SP.diff(draft, final)),
        "step1": len(SP.diff(submitted, final)),
        "logged_from_draft": sum(sum(v.values()) for v in apply_["details"]["from_draft"].values()),
        "rules": (build["details"]["step2"]["passed"], build["details"]["step2"]["rules"]),
        "stories": (test["details"]["stories_passed"], test["details"]["stories"]),
        "criteria": (test["details"]["criteria_passed"], test["details"]["criteria"]),
        "tests": sum(e["command"] == "test" and e["status"] == "ok" for e in entries),
        "machine": (apply_["started"], test["ended"]),
    }


def repro() -> bool:
    checks = Checks()
    rows = {pid: summary(pid) for pid in PARTICIPANTS + (REPLAY,)}
    fixed = {name: sha(HERE / "inputs" / name) for name in ("draft.md", "criteria.jsonl", "questions.md")}
    for pid, r in rows.items():
        checks.ok(all(r["inputs"][k] == v for k, v in fixed.items()), f"{pid} started from today's inputs/",
                  f"{ {k: r['inputs'][k][:12] for k in fixed} }")
        checks.ok(r["code"] == {"dccd5d684a01ea37a8f530e063c7353ab55d3ba2"}, f"{pid} ran on one code commit",
                  f"{r['code']}")
        checks.ok(r["final"] == r["logged_from_draft"], f"{pid}: the changes from the draft, as the log counted them",
                  f"{r['final']} against the log's {r['logged_from_draft']}")
    table = {pid: (r["submitted"], r["final"], r["step1"], r["rules"], r["stories"], r["criteria"], r["tests"])
             for pid, r in rows.items()}
    want = {"p1": (4, 3, 2, (45, 45), (8, 8), (23, 23), 1), "p2": (17, 22, 10, (49, 51), (8, 8), (23, 23), 1),
            "p3": (2, 1, 2, (44, 44), (8, 8), (23, 23), 2), "x1": (4, 4, 0, (45, 45), (8, 8), (23, 23), 1)}
    for pid in rows:
        checks.ok(table[pid] == want[pid], f"{pid}'s row of results.md §참가자마다", f"records give {table[pid]}")
    pilot = last(log(PILOT), "test")["details"]
    shown = (pilot["stories_passed"], pilot["stories"], pilot["criteria_passed"], pilot["criteria"],
             sorted(pilot["failed"].items()))
    checks.ok(shown == (7, 8, 22, 23, [("s4.c1", "test")]), "the pilot's last test, which appendix D shows",
              f"records give {shown}")
    with open(HERE / "inputs" / "criteria.jsonl") as f:
        criteria = [json.loads(line) for line in f if line.strip()]
    n_criteria = len(criteria)
    checks.ok(all(r["criteria"][1] == n_criteria for r in rows.values()), "every test ran the fixed criteria",
              f"{n_criteria} in inputs/criteria.jsonl")
    text = (PAPER / "D.userstudy.tex").read_text()
    doc = "paper/sections/D.userstudy.tex"
    checks.stated(text, doc, "appendix D's number of acceptance criteria", r"wrote (\d+) acceptance criteria",
                  (n_criteria,))
    checks.stated(text, doc, "appendix D's pilot test result",
                  r"summary line says that (\w+) of (\w+) user stories and (\d+) of (\d+) acceptance criteria passed",
                  ("seven", "eight", 22, 23))
    section7 = (PAPER / "7.userstudy.tex").read_text()
    words = {3: "three"}
    checks.stated(section7, "paper/sections/7.userstudy.tex", "Section 7's number of participants",
                  r"We recruited (\w+) developers", (words[len(PARTICIPANTS)],))
    checks.stated(section7, "paper/sections/7.userstudy.tex", "Section 7's number of participants who passed",
                  r"All (\w+) participants successfully", (words[len(PARTICIPANTS)],))
    print("SKIP  Section 7's participant details (aged 26-35, 3-8 years), session lengths and "
          "interview findings: no record of them here (results.md §없는 기록)")
    print(f"{checks.failed} checks failed" if checks.failed else "every check passed")
    return checks.failed == 0


if __name__ == "__main__":
    main(STAGES, HERE, repro)
