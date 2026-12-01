"""A dry run of the request materials of one app (README.md §사실의 표·요청·기대 결과) with a stand-in for the model
(tests/fake_claude.py): every stage's own code builds its real prompts from the app's stories and category words and
parses and writes its answers, in an output folder of its own, and the run counts the model calls each stage would
make. No model, no cost, nothing written to the experiment's outputs.

    python3 -I tests/dry_run_step3.py <app> [--pilot] [--out DIR]    (from experiments/story_success)

Each stage is run.py's own (`python3 -I run.py run <stage>-<app>`), so the dry run starts the real run's commands. Stages: facts, request drafts (and the story check), expected results, either-or readings,
the outside part's review, assemble, the gradable and two-readings judges, regrade, then the outside part's
classification, check, the lookup's shown values and their check, and the stand-in's expected rows; last, a hand
decision that leaves one request out (scripts/left_out.py add) and takes it back. The hand decisions the real run waits
for (an either-or answer) are written here as "the proposal is taken". The run stops on the first stage that exits
non-zero or leaves a request open, and prints the calls per stage, with the effort each was asked at.
Standard library only.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
PY = [sys.executable, "-I"]


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def sha(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app")
    ap.add_argument("--pilot", action="store_true", help="only the stories of apps/<app>/pilot.json")
    ap.add_argument("--out", type=Path, help="the output folder (default: a new temporary one)")
    a = ap.parse_args()
    out = a.out or Path(tempfile.mkdtemp(prefix=f"ss-dry-{a.app}-"))
    log = out / "fake_calls.jsonl"
    log.unlink(missing_ok=True)
    env = {**os.environ, "STORY_SUCCESS_OUT": str(out / "out"), "FAKE_CLAUDE_LOG": str(log),
           "EXOAPP_CLAUDE": f"{sys.executable} -I {HERE / 'tests' / 'fake_claude.py'}",
           "STORY_SUCCESS_SET": "pilot" if a.pilot else "all", "EXOAPP_HOST": "casablanca"}
    app_out = out / "out" / a.app
    req = app_out / "requests"

    def stage(name: str, may_stop: bool = False) -> bool:
        """run.py's stage of this app, the way the real run starts it; True when it ended without error."""
        res = subprocess.run([*PY, "run.py", "run", f"{name}-{a.app}"], cwd=HERE, env=env, capture_output=True, text=True)
        sys.stdout.write(f"+ run.py run {name}-{a.app}\n" + "".join(f"    {x}\n" for x in res.stdout.splitlines()[-2:]))
        if res.returncode and not may_stop:
            sys.exit(f"stage {name} failed (rc {res.returncode}):\n{res.stdout[-1500:]}\n{res.stderr[-1500:]}")
        return res.returncode == 0

    def run(*cmd: str) -> str:
        res = subprocess.run([*PY, *cmd], cwd=HERE, env=env, capture_output=True, text=True)
        sys.stdout.write(f"+ {' '.join(cmd)}\n" + "".join(f"    {x}\n" for x in res.stdout.splitlines()[-2:]))
        if res.returncode:
            sys.exit(f"failed (rc {res.returncode}):\n{res.stdout[-1500:]}\n{res.stderr[-1500:]}")
        return res.stdout

    for name in ("facts", "requests-draft", "requests-expected"):
        stage(name)
    if not stage("requests-answer-forms", may_stop=True):  # stops at the hand decisions on either-or answers
        rows = {r["cid"]: r for r in jsonl(req / "s6" / "request_set.jsonl")}
        decided = [x for x in jsonl(req / "s6" / "check" / "either_or_read.jsonl") if x["proposal"] and not x["problems"]]
        (req / "s6" / "check" / "answer_forms.jsonl").write_text("".join(json.dumps(
            {"cid": x["cid"], "kind": "either_or", "base": sha(rows[x["cid"]]["answer"]), "reason": "dry run: proposal taken",
             "answer": x["proposal"]}) + "\n" for x in decided))
        stage("requests-answer-forms")
    for name in ("requests-outside", "requests-assemble", "requests-gradable", "requests-readings", "requests-assemble",
                 "requests-regrade", "requests-standin"):
        stage(name)
    status = run("scripts/outside.py", a.app, "status")

    kept = [r for r in jsonl(req / "request_set.jsonl") if not r.get("excluded")]
    if not kept or any(not r.get("request") for r in kept):
        sys.exit("the request set is empty or holds a request without text")
    if "0 open" not in status.splitlines()[0]:
        sys.exit(f"outside classifications still open:\n{status}")
    first = kept[0]["cid"]  # a hand decision that leaves a request out, and its taking back
    run("scripts/left_out.py", "add", "--app", a.app, "--rule", "device_only", "--reason", "dry run", first)
    left = [r for r in jsonl(req / "request_set.jsonl") if r["cid"] == first][0]
    if not left.get("excluded"):
        sys.exit(f"{first} is not left out after left_out.py add")
    run("scripts/left_out.py", "drop", "--app", a.app, "--reason", "dry run", first)

    calls = jsonl(log)
    print(f"\nmodel calls the stages made, by stage ({'pilot' if a.pilot else 'every story'}; {len(rows)} requests with an in-app result):")
    by = collections.defaultdict(lambda: [0, set()])
    for c in calls:
        by[c["stage"]][0] += 1
        by[c["stage"]][1].add(c["effort"])
    for stage, (n, efforts) in by.items():
        print(f"  {stage:<22}{n:>5}  effort {'/'.join(sorted(efforts))}")
    print(f"  {'total':<22}{len(calls):>5}\noutputs in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
