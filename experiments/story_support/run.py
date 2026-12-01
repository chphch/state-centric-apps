"""user story 와 app state 의 관계 (README.md): every stage, in README.md's order, for every app in inputs/apps.json.

README.md says what must hold; this file says how it runs, stage by stage, with the commands, the host, what each
reads and writes and whether it calls a model (../shared/stages.py). The story set of each app is built from its
latest API's features (README.md §행: user story 의 기능 목록), and scripts/run_api_set.py runs every step of it app
by app through the account's usage limits: features, stories, the matrix, the API judgments, the trajectory, the
release added to the measured ones (add_release.py, read from each app's git history by code_ops.py) with its API
description (describe_added.py), its judgment, the trajectory again and the figures. Two counts results.md reports
need no model: dating.py (feature release against the API's first support) and code_ops.py (how far the code check
agrees with the API descriptions).

    python3 run.py                  # the stages in order, with their host and whether they call a model
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py run STAGE        # run it here when this machine is its host; otherwise print what to run where
    python3 run.py repro-check      # rebuild every output from the frozen files with every model call failing,
                                    # and compare the files git tracks byte for byte

Paths are relative to this folder. Standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(EXP / "shared"))
from stages import Stage, main  # noqa: E402

APPS = list(json.loads((HERE / "inputs" / "apps.json").read_text()))
ALL = " ".join(APPS)
OUT = "apps/<app>/api_set"

STAGES = [
    Stage("api-set", "macmini", (f"cd scripts && python3 run_api_set.py {ALL}",),
          reads=("inputs/", "~/work/<app>-history (git clones)",
                 "~/work/dataact-added-docs (a git worktree of commit 149ba466, describe_added.py)"),
          writes=(f"{OUT}/", "inputs/<app>/releases/<added tag>/",
                  "inputs/<app>/releases/<tag>/exoapp/state_schema/ (release_states.py)"), llm=True,
          notes="Per app, run_api_set.steps(): operation 짝짓기와 기능 묶기, story, 셀, API 판정, 궤적, 측정 릴리스 더하기 "
                "(add_release.py, no model), 더한 릴리스의 API 설명과 minimal library (describe_added.py: commit 149ba466's "
                "api_docs.py and exoapp_port.py in a worktree, claude-opus-5-5 · high; skipped when inputs/ has it), "
                "그 판정, 궤적, 측정 릴리스마다 ExoApp 으로 옮긴 state schema (release_states.py: 날짜로 고른 릴리스는 "
                "commit 04b3a811 에서, 더한 릴리스는 commit 149ba466 의 exoapp_port.py 로) 와 그 판정 (api_support.py "
                "--way exoapp-release), 궤적과 그림. Every model answer of the story set is kept in apps/<app>/api_set/cache/; the "
                "runner waits through usage limits and carries on from the first step not done. code_ops.py clones "
                "each app's history to ~/work/<app>-history when it is missing."),
    Stage("dating", "macmini", (f"cd scripts && python3 dating.py {ALL}",),
          reads=(f"{OUT}/stories.jsonl", f"{OUT}/api_support*.json", f"{OUT}/trajectory.json"),
          notes="Prints results.md §기능이 매겨진 릴리스와 API 로 처음 되는 릴리스 (no model)."),
    Stage("code-check", "macmini", tuple(f"cd scripts && python3 code_ops.py {a}" for a in APPS),
          reads=("inputs/<app>/releases/<tag>/api/operations.jsonl", "~/work/<app>-history"),
          notes="Its dating lines give results.md §측정 릴리스 더하기 의 column on how far the code agrees with the API "
                "descriptions (no model)."),
]


def _load(module: str, folder: Path):
    spec = importlib.util.spec_from_file_location(f"repro_{module}", folder / f"{module}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(folder))
    spec.loader.exec_module(mod)
    return mod


# Outputs a rebuild keeps as they are, like the answers, instead of making them again. The per-release judgments of the
# five apps that api_support.py --way exoapp-release judged (2026-11-24) are kept: the count that judges by feasible
# trajectories reuses them (feasible.py release), and the step that made them now runs only for those apps. That
# count's own per-release judgments (feasible.py release) are kept for every app: the step judges only the stories
# it has no verdict for, and it ran again each time the story set or what a story needs changed (the API recheck
# without the operator's tools, the stories without a mark, the never step's sorting), so a run from scratch would
# batch the stories otherwise and miss the kept answers.
KEPT_APPS = ("firefly", "grocy", "joplin", "wger", "zotero")
KEPT_FILES = ("release_support.json", "release_support_x.json")
KEPT = {f"apps/{a}/api_set/feasible/{f}" for a in APPS
        for f in ("release_support.json", "release_judged/release_support.json")}


def repro() -> bool:
    """Rebuild every output under apps/ in a copy of this folder from the frozen files only: each app's cache/ and
    calls.jsonl, inputs/, each app's git history and the first experiment's pre-registered inputs
    (../story_success/inputs/, read by feasible.py place). A `claude` that always fails comes first on PATH, so a step
    that needs an answer not kept fails. Then every file git tracks under apps/ is compared with the copy byte for
    byte."""
    tracked = subprocess.run(["git", "ls-files", "apps"], cwd=HERE, capture_output=True, text=True,
                             check=True).stdout.split()
    keep = lambda rel: "/cache/" in rel or rel.endswith("calls.jsonl") or rel in KEPT or any(
        rel == f"apps/{a}/api_set/{f}" for a in KEPT_APPS for f in KEPT_FILES)
    tmp = Path(tempfile.mkdtemp(prefix="story_support_repro_"))
    exp = tmp / "experiments"
    exp.mkdir()
    (exp / "shared").symlink_to(EXP / "shared")
    (exp / "story_success").mkdir()
    (exp / "story_success" / "inputs").symlink_to(EXP / "story_success" / "inputs")
    dst = exp / HERE.name
    shutil.copytree(HERE, dst, ignore=shutil.ignore_patterns("logs", "__pycache__"))
    removed = [rel for rel in tracked if not keep(rel)]
    for rel in removed:
        (dst / rel).unlink(missing_ok=True)
    fake = tmp / "bin"
    fake.mkdir()
    (fake / "claude").write_text("#!/bin/sh\necho 'model call blocked by run.py repro-check' >&2\nexit 1\n")
    (fake / "claude").chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake}:{env.get('PATH', '')}"
    runner = _load("run_api_set", dst / "scripts")
    cmds = [(cmd, dst / "scripts", env) for app in APPS for _, cmd in runner.steps(app)]
    print(f"repro-check: {len(removed)} outputs removed from a copy in {dst}; rebuilding with {len(cmds)} commands")
    for cmd, cwd, e in cmds:
        r = subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True)
        if r.returncode:
            print(f"FAILED: {' '.join(map(str, cmd))} (in {cwd.relative_to(tmp)})\n{(r.stdout + r.stderr)[-2000:]}")
            print(f"the copy is kept: {tmp}")
            return False
    same = [rel for rel in removed if (dst / rel).exists() and (dst / rel).read_bytes() == (HERE / rel).read_bytes()]
    missing = [rel for rel in removed if not (dst / rel).exists()]
    differ = [rel for rel in removed if rel not in same and rel not in missing]
    print(f"repro-check: {len(same)} of {len(removed)} rebuilt files are byte for byte the same; "
          f"{len(differ)} differ, {len(missing)} not rebuilt")
    for rel in (differ + missing)[:20]:
        print(f"  {'differs' if rel in differ else 'missing'}: {rel}")
    ok = not differ and not missing
    if ok:
        shutil.rmtree(tmp)
    else:
        print(f"the copy is kept: {tmp}")
    return ok


if __name__ == "__main__":
    main(STAGES, HERE, repro)
