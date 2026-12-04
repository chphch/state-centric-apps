"""user story 와 app state 의 관계 (README.md): every stage, in README.md's order, for every app in inputs/apps.json.

README.md says what must hold; this file says how it runs, stage by stage, with the commands, the host, what each
reads and writes and whether it calls a model (../shared/stages.py). The stages run in this order, each on the outputs
of the ones before it:

  api-set          scripts/run_api_set.py, app by app through the account's usage limits: features, stories, the
                   matrix, the API judgments, the release added to the measured ones (add_release.py, read from each
                   app's git history by code_ops.py) with its API description (describe_added.py), the per-release
                   ported state schemas and their judgments, then the count by feasible trajectories (feasible.py
                   mark, map, recheck, never, release), the trajectory and the per-app figures.
  dating           dating.py: feature release against the API's first support (no model).
  code-check       code_ops.py: how far the code check agrees with the API descriptions (no model).
  installed        feasible.py installed: the API verdicts that rely on code left in the app, sorted and written again,
                   in the three passes of 2026-12-02 (INSTALL_WORDS).
  fig7-rules       aligned.py rules: for the two apps with no request set, the first experiment's rules from the story.
  aligned-build    aligned.py fetch, build: inputs/aligned_stories.json, from the first experiment's request sets on
                   casablanca, each checked against inputs/aligned_sources.json.
  complete         feasible.py complete: the API verdicts a check turned unsupported, written again under the
                   completeness rule, first for Tasks.org with the narrower selection, then for every app.
  need-audit       need_audit.py: what each story needs, corrected; inputs/need_corrections.json.
  release-again    feasible.py release: the per-release state judgments the corrected count needs.
  installed-again  feasible.py installed --extend-installed: the verdicts complete made supported, sorted (2026-12-03).
  inapp            feasible.py inapp, release, ported: Joplin's API verdicts that run code inside the app written
                   again without it, and the state judgments the stories that lost API support need (2026-12-03).
  count            trajectory.py, feasible.py place and the per-app figures again, with the corrections and the shared
                   story set.
  shared           aligned.py shared: ../story_success/inputs/shared_stories.json, the stories Figures 2 and 7 share.
  bound            feasible.py bound: ../story_success/inputs/figure2_bound.json, Figure 7's ticks from Figure 2.
  figure-2         ../../scripts/figures/fig_story_support.py: the paper's Figure 2 (paper/figures/fig_story_support.tex).

Every step skips what its output already holds, and every model answer is kept in apps/<app>/api_set/cache/ by its
prompt (scripts/stories.py ask), so a stage run again calls the model only for answers it does not have. A step that
rewrites a file in place (installed, complete) keeps the file before its first run as <name>.before_installed.json or
<name>.before_complete.json and records each run in the file (installed_rule.passes, complete_rule).

    python3 run.py                  # the stages in order, with their host and whether they call a model
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py run STAGE        # run it here when this machine is its host; otherwise print what to run where
    python3 run.py repro-check      # rebuild every output from the frozen files with every model call failing,
                                    # and compare the files git tracks byte for byte (repro())

Paths are relative to this folder. Standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
REPO = EXP.parent
sys.path.insert(0, str(EXP / "shared"))
from stages import Stage, main  # noqa: E402

APPS = list(json.loads((HERE / "inputs" / "apps.json").read_text()))
ALL = " ".join(APPS)
OUT = "apps/<app>/api_set"
FEAS = f"{OUT}/feasible"
HALF_WAY_APPS = ("immich", "listenbrainz", "wger")  # feasible.HALF_WAY: the apps feasible.py place writes for
NO_REQUESTS = ("firefly", "grocy")  # the apps of Figure 2 that the first experiment does not measure
SRC = "logs/aligned_src"  # where aligned-build copies the request sets (logs/ keeps itself out of git)
FIG2 = "paper/figures/fig_story_support.tex"
S = "cd scripts && python3"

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
                "--way exoapp-release), then feasible.py mark, map, recheck, never (with the sorting prompts every sort "
                "was made with, --never-prompt 2026-11-30), release, the trajectory and the figures. Every model answer "
                "of the story set is kept in apps/<app>/api_set/cache/; the runner waits through usage limits and "
                "carries on from the first step not done. code_ops.py clones each app's history to "
                "~/work/<app>-history when it is missing."),
    Stage("dating", "macmini", (f"cd scripts && python3 dating.py {ALL}",),
          reads=(f"{OUT}/stories.jsonl", f"{OUT}/api_support*.json", f"{OUT}/trajectory.json"),
          notes="Prints results.md §기능이 매겨진 릴리스와 API 로 처음 되는 릴리스 (no model)."),
    Stage("code-check", "macmini", tuple(f"cd scripts && python3 code_ops.py {a}" for a in APPS),
          reads=("inputs/<app>/releases/<tag>/api/operations.jsonl", "~/work/<app>-history"),
          notes="Its dating lines give results.md §측정 릴리스 더하기 의 column on how far the code agrees with the API "
                "descriptions (no model)."),
    Stage("installed", "macmini", (f"{S} feasible.py installed all", f"{S} feasible.py installed all",
                                   f"{S} feasible.py installed all --extend-installed"),
          reads=(f"{FEAS}/api_support*.json", "inputs/<app>/releases/<tag>/api/"),
          writes=(f"{FEAS}/api_support*.json", f"{FEAS}/api_support*.before_installed.json"), llm=True,
          notes="One pass per command: pass 1 (the words up to 'install', a 10% sample of the other supported "
                "verdicts), pass 2 (wider words, the verdicts pass 1 did not sort, a new sample), the supplement "
                "(command-module words, keyword matches only). Each verdict is sorted by one call and by one that did "
                "not write it, a third deciding where they differ; the ones that rely on code left in the app are "
                "written again under INSTALL_RULE and checked (feasible.installed)."),
    Stage("fig7-rules", "macmini", tuple(f"{S} aligned.py rules {a}" for a in NO_REQUESTS),
          reads=(f"{OUT}/stories.jsonl", f"{OUT}/features.jsonl"), writes=(f"{FEAS}/fig7_rules.json",), llm=True,
          notes="For the apps the first experiment does not measure, the rules a story's text alone can decide: "
                "one call sorts, one that did not sort checks, a third decides where they differ (aligned.rules)."),
    Stage("aligned-build", "macmini", (f"{S} aligned.py fetch --src ../{SRC}", f"{S} aligned.py build --src ../{SRC}"),
          reads=("casablanca: the first experiment's request sets (inputs/aligned_sources.json names them)",
                 "../story_success/analysis.json", "../story_success/apps/<app>/stories.jsonl",
                 f"{FEAS}/fig7_rules.json"),
          writes=(f"{SRC}/", "inputs/aligned_stories.json"),
          notes="fetch copies the four request-set files of each app of the first experiment from casablanca (ssh) "
                "and build refuses unless every file it reads has the sha256 inputs/aligned_sources.json records; a "
                "repository file it names can be read at the commit recorded there. No model."),
    Stage("complete", "macmini", (f"{S} feasible.py complete tasksorg --first", f"{S} feasible.py complete all"),
          reads=(f"{FEAS}/api_support*.json",),
          writes=(f"{FEAS}/api_support*.json", f"{FEAS}/api_support*.before_complete.json"), llm=True,
          notes="The verdicts a check turned unsupported, written again as trajectories with the prompts' second "
                "version (api_support.complete_rule) and checked: first Tasks.org's that the trajectory recheck had "
                "turned, then every app's that a check had turned, skipping those written again already "
                "(feasible.complete)."),
    Stage("need-audit", "macmini", tuple(f"{S} need_audit.py audit {a}" for a in APPS)
          + (f"{S} need_audit.py merge",),
          reads=(f"{FEAS}/marks.json", f"{FEAS}/never.json", f"{OUT}/columns.json", "inputs/<app>/ (state spec)"),
          writes=(f"{FEAS}/need_audit.json", "inputs/need_corrections.json"), llm=True,
          notes="Per app, an audit call per five stories proposes items to drop and whether a story's own function "
                "is needed; a check call that did not propose judges each change, and only agreed changes are "
                "merged (need_audit.py)."),
    Stage("release-again", "macmini", (f"{S} feasible.py release all",),
          reads=(f"{FEAS}/", "inputs/need_corrections.json", "inputs/aligned_stories.json"),
          writes=(f"{FEAS}/release_support.json", f"{FEAS}/release_judged/"), llm=True,
          notes="The per-release state judgments the corrected count needs that no earlier run made (feasible.release; "
                "a rebuild keeps these files, so it calls no model here)."),
    Stage("installed-again", "macmini", (f"{S} feasible.py installed all --extend-installed",),
          reads=(f"{FEAS}/api_support*.json",), writes=(f"{FEAS}/api_support*.json",), llm=True,
          notes="The supplement again, for the verdicts complete made supported (2026-12-03)."),
    Stage("inapp", "casablanca", (f"{S} feasible.py inapp joplin", f"{S} feasible.py release joplin",
                                  f"{S} feasible.py ported joplin"),
          reads=(f"{FEAS}/api_support*.json", "inputs/joplin/releases/<tag>/api/",
                 "../story_success/inputs/ported_catalog/joplin.md"),
          writes=(f"{FEAS}/api_support*.json", f"{FEAS}/api_support*.before_inapp.json",
                  f"{FEAS}/release_support.json", f"{FEAS}/ported_support.json"), llm=True,
          notes="Joplin's API verdicts whose trajectory runs code inside the app (the remote debugging port, Node.js "
                "in a plugin window), found by the operations their steps name and written again without those "
                "operations (feasible.inapp, @user 2026-12-03); then the release and condition-2 catalog judgments "
                "the stories that lost API support need. Run on casablanca with "
                "EXOAPP_CLAUDE='claude-accounts exec abc7210 -- claude' (the account the user chose)."),
    Stage("redline", "macmini", tuple(f"{S} feasible.py redline {a}" for a in ("wger", "tasksorg", "zotero")),
          reads=(f"{FEAS}/", "../story_success/inputs/condition2/<app>/map.json",
                 "../story_success/inputs/redline_catalog/<app>.md"),
          writes=(f"{FEAS}/redline_support.json",), llm=True,
          notes="Figure 7's original-stories tick where condition 2 is the red-line app (@user 2026-12-04 14:53, "
                "dataact REQUIREMENTS.md §평가 1a): the stories the app was not built from, judged on the State "
                "catalog its agent was given (feasible.redline); ../story_success/scripts/redline_catalog.py writes "
                "the catalog on casablanca from the runs' spec.json."),
    Stage("count", "macmini", tuple(f"{S} trajectory.py {a}" for a in APPS)
          + tuple(f"{S} feasible.py place {a}" for a in HALF_WAY_APPS)
          + tuple(f"cd scripts && uv run plot_api_set.py {a}{flag}" for a in APPS for flag in ("", " --slide", " --grid")),
          reads=(f"{FEAS}/", "inputs/need_corrections.json", "inputs/aligned_stories.json",
                 "../story_success/inputs/median_order.json"),
          writes=(f"{OUT}/trajectory.json", f"{FEAS}/place.json", f"{OUT}/trajectory*.png"),
          notes="No model."),
    Stage("shared", "macmini", (f"{S} aligned.py shared",),
          reads=("inputs/aligned_stories.json", f"{OUT}/trajectory.json", f"{FEAS}/api_support*.json"),
          writes=("../story_success/inputs/shared_stories.json",),
          notes="Refuses while an installed-code candidate is unsorted or a trajectory is older than the set. No model."),
    Stage("bound", "macmini", (f"{S} feasible.py bound", f"{S} feasible.py bound check"),
          reads=(f"{OUT}/trajectory.json", f"{FEAS}/", "../story_success/inputs/median_order.json",
                 "../story_success/inputs/condition3/<app>/map.json"),
          writes=("../story_success/inputs/figure2_bound.json",),
          notes="Refuses unless its source files are as HEAD commits them, and names HEAD; check compares the file "
                "with a fresh computation. Commit the count first. No model."),
    Stage("figure-2", "macmini", ("python3 ../../scripts/figures/fig_story_support.py",),
          reads=(f"{OUT}/trajectory.json", "inputs/apps.json"), writes=(f"../../{FIG2}",),
          notes="No model. The paper's figure is committed in the paper repository (../../CLAUDE.md of research-radar, "
                "§Paper repo 구조)."),
]


def _load(module: str, folder: Path):
    spec = importlib.util.spec_from_file_location(f"repro_{module}", folder / f"{module}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(folder))
    spec.loader.exec_module(mod)
    return mod


# Outputs a rebuild keeps as they are, like the answers, instead of making them again.
# - The per-release judgments of the five apps that api_support.py --way exoapp-release judged (2026-11-24): the count
#   that judges by feasible trajectories reuses them (feasible.py release), and the step that made them now runs only
#   for those apps.
# - That count's own per-release judgments (feasible.py release), for every app: the step judges only the stories it
#   has no verdict for, and it ran again each time the story set or what a story needs changed (the API recheck
#   without the operator's tools, the stories without a mark, the never step's sorting, the need corrections), so a
#   run from scratch would batch the stories otherwise and miss the kept answers.
# - The need audit's trials on a few stories (need_audit.py --only: need_audit.<n>.json), made with earlier prompts;
#   nothing reads them, but feasible.py bound records the hash of every file in feasible/.
KEPT_APPS = ("firefly", "grocy", "joplin", "wger", "zotero")
KEPT_FILES = ("release_support.json", "release_support_x.json")
KEPT = {f"apps/{a}/api_set/feasible/{f}" for a in APPS
        for f in ("release_support.json", "release_judged/release_support.json",
                  "release_judged/release_support_new.json")}
TRIAL = re.compile(r"/feasible/need_audit\.\d+\.json$")
# Outputs outside apps/ that the later stages make: rebuilt in the copy and compared with this folder's.
MADE_INPUTS = ("inputs/aligned_stories.json", "inputs/need_corrections.json")
E1_OUTPUTS = ("figure2_bound.json", "shared_stories.json")  # in ../story_success/inputs/


def kept(rel: str) -> bool:
    return ("/cache/" in rel or rel.endswith("calls.jsonl") or rel in KEPT or bool(TRIAL.search(rel))
            or any(rel == f"apps/{a}/api_set/{f}" for a in KEPT_APPS for f in KEPT_FILES))


def first_experiment(exp: Path) -> None:
    """The first experiment's files the stages read, in the copy: its inputs folder with each entry linked to this
    one's but the two outputs the stages make, and the files aligned.py build read, from git at the commit
    inputs/aligned_sources.json records (later commits may change them)."""
    e1 = exp / "story_success"
    (e1 / "inputs").mkdir(parents=True)
    for p in (EXP / "story_success" / "inputs").iterdir():
        if p.name not in E1_OUTPUTS:
            (e1 / "inputs" / p.name).symlink_to(p)
    rec = json.loads((HERE / "inputs" / "aligned_sources.json").read_text())
    files = [rec["analysis.json"]] + [v["stories.jsonl"] for v in rec["apps"].values()]
    for f in files:
        dst = exp.parent / f["repo"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(subprocess.run(["git", "-C", str(REPO), "show", f"{f['commit']}:{f['repo']}"],
                                       capture_output=True, check=True).stdout)


def later(stage: str) -> list[str]:
    """A later stage's commands as run.py run runs them (bound names the commit the committed file names instead of
    HEAD, since the copy is not a git repository; its check is left out)."""
    cmds = list(next(s for s in STAGES if s.name == stage).cmds)
    if stage == "bound":
        commit = json.loads((EXP / "story_success" / "inputs" / "figure2_bound.json").read_text())["story_support_commit"]
        cmds = [f"{S} feasible.py bound --as-commit {commit}"]
    return cmds


LATER = ("installed", "fig7-rules", "aligned-build", "complete", "need-audit", "release-again", "installed-again", "inapp",
         "count", "shared", "bound")


def repro() -> bool:
    """Rebuild in a copy of this folder every output of the stages from the frozen files only: each app's cache/ and
    calls.jsonl, inputs/ but the two files later stages make (MADE_INPUTS), each app's git history, the outputs kept
    as they are (kept()), the first experiment's inputs and the files aligned.py build reads (first_experiment(), and
    the request sets on casablanca, fetched over ssh and checked against inputs/aligned_sources.json). A `claude` that
    always fails comes first on PATH, so a step that needs an answer not kept fails. The stages run in order: api-set
    app by app (run_api_set.steps), then LATER, then the paper's Figure 2 into the copy. Then every output is compared
    byte for byte with this folder's (and ../story_success/inputs/'s, and the paper's), one line per group of
    outputs."""
    tracked = subprocess.run(["git", "ls-files", "apps"], cwd=HERE, capture_output=True, text=True,
                             check=True).stdout.split()
    tmp = Path(tempfile.mkdtemp(prefix="story_support_repro_"))
    exp = tmp / "experiments"
    exp.mkdir()
    (exp / "shared").symlink_to(EXP / "shared")
    first_experiment(exp)
    dst = exp / HERE.name
    shutil.copytree(HERE, dst, ignore=shutil.ignore_patterns("logs", "__pycache__"))
    removed = [rel for rel in tracked if not kept(rel)]
    for rel in removed + list(MADE_INPUTS):
        (dst / rel).unlink(missing_ok=True)
    fig_dir = tmp / "scripts" / "figures"
    fig_dir.mkdir(parents=True)
    shutil.copy2(REPO / "scripts" / "figures" / "fig_story_support.py", fig_dir)
    fake = tmp / "bin"
    fake.mkdir()
    (fake / "claude").write_text("#!/bin/sh\necho 'model call blocked by run.py repro-check' >&2\nexit 1\n")
    (fake / "claude").chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake}:{env.get('PATH', '')}"
    runner = _load("run_api_set", dst / "scripts")
    cmds = [(cmd, dst / "scripts", False) for app in APPS for _, cmd in runner.steps(app)]
    cmds += [(c, dst, True) for stage in LATER for c in later(stage)]
    cmds += [([sys.executable, str(fig_dir / "fig_story_support.py"), "--out", str(tmp / "fig")], tmp, False)]
    print(f"repro-check: {len(removed) + len(MADE_INPUTS)} outputs removed from a copy in {dst}; rebuilding with "
          f"{len(cmds)} commands", flush=True)
    for cmd, cwd, shell in cmds:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, shell=shell)
        if r.returncode:
            shown = cmd if shell else " ".join(map(str, cmd))
            print(f"FAILED: {shown} (in {cwd.relative_to(tmp)})\n{(r.stdout + r.stderr)[-3000:]}")
            print(f"the copy is kept: {tmp}")
            return False
    # (group, path in this repository, path in the copy)
    pairs = [("apps/ outputs", HERE / rel, dst / rel) for rel in removed]
    pairs += [(rel, HERE / rel, dst / rel) for rel in MADE_INPUTS]
    pairs += [(f"../story_success/inputs/{n}", EXP / "story_success" / "inputs" / n, exp / "story_success" / "inputs" / n)
              for n in E1_OUTPUTS]
    pairs += [(FIG2, REPO / FIG2, tmp / "fig" / "fig_story_support.tex")]
    groups: dict[str, list[tuple[Path, Path]]] = {}
    for g, a, b in pairs:
        groups.setdefault(g, []).append((a, b))
    ok = True
    for g, ps in groups.items():
        missing = [a for a, b in ps if not b.exists()]
        differ = [a for a, b in ps if b.exists() and a.read_bytes() != b.read_bytes()]
        same = len(ps) - len(missing) - len(differ)
        print(f"  {'pass' if not missing and not differ else 'FAIL'}: {g} — {same} of {len(ps)} byte for byte the same"
              + (f", {len(differ)} differ" if differ else "") + (f", {len(missing)} not rebuilt" if missing else ""))
        for a in (differ + missing)[:20]:
            print(f"      {'differs' if a in differ else 'missing'}: {a.relative_to(REPO)}")
        ok = ok and not missing and not differ
    if ok:
        shutil.rmtree(tmp)
    else:
        print(f"the copy is kept: {tmp}")
    return ok


if __name__ == "__main__":
    main(STAGES, HERE, repro)
