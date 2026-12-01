"""The pre-registration of experiment 1 (../README.md §측정, 사전 등록; ../../REQUIREMENTS.md principle 3).

    python3 -I scripts/story_prereg.py status [--app A]       # each group: how many files, or PENDING (nothing there yet)
    python3 -I scripts/story_prereg.py write [--app A] [--allow-pending]   # the manifest: every file's sha256 as it is now
    python3 -I scripts/story_prereg.py check [--app A] [--allow-pending]   # every hashed file is unchanged, nothing pending
    python3 -I scripts/story_prereg.py amend --app A --files F ... --reason R --results-line TITLE [--date D]
                                                              # record changed files' new sha256 as an amendment

Without --app the manifest is inputs/prereg.json and covers all three apps at once (a group with no file for one of
them is pending). With --app A it is inputs/prereg.A.json and covers the shared groups plus that app's own files
(patterns with {app}, and the files its conditions' manifests name), whatever the other apps' state: the apps are
registered one at a time, each with the shared code as it is at that commit. A change to anything an app's manifest
hashes after its registration needs a line in results.md (principle 3) and, for the check to pass, an amendment:
inputs/prereg.<app>.amend.json (inputs/prereg.amend.json for the full manifest), committed, never the manifest itself,
{"app": A, "amendments": [{"file": <the manifest's key>, "group": <its group>, "sha256": <the new hash>, "date",
"reason", "results_line": <the bold title of the results.md line that records it>}, ...]}. `check` takes a file that
differs from its registered hash when an amendment names that file with exactly its present hash and its results.md
line is there; any other difference (an unrecorded change, a file gone or added, an amendment missing a field) is
still refused. `amend` writes the entries from the files as they are now. `write` runs wherever the files are (the output
folder is on casablanca: scripts/casa.py sh); a deployed copy has no .git, so the commit comes from its COMMIT file.

The manifest lists GROUPS, each a set of file patterns. A pattern is read from the repo (`repo`: paths from
experiments/, the working tree, which must equal the commit for tracked files) or from the output folder
($STORY_SUCCESS_OUT, where casablanca keeps the experiment's materials: `out`, paths from it, <app> filled for each app).
A group with no file yet is PENDING; `write` refuses while any is pending unless --allow-pending (the manifest then
lists it as pending and is written again when the files exist). `check` refuses when a hashed file is missing or
differs, when a file now matches a pattern that the manifest did not list (a materials file added after the freeze), or
when a group is pending.

The driver (fork D's) calls, before it runs any agent of the measured phase,

    story_prereg.check_before_measured_phase(out_root=None, apps=None)   # raises PreregError (a SystemExit) on any difference

which is `check` without the allowance; with apps (the driver passes the ones it runs) each app is checked against its
own manifest, without apps against the full one. The hashes cover the story list, the median order and its first N, the facts
tables, the requests and expected outcomes, the stand-in values, the three conditions' frozen apps and start templates,
the check SELECTs, the prompts and demos, the grading and aggregation code (with the shared code it imports), and the
answer-reading and cause calls' prompts (their text is in the code files; models and efforts are code constants, also
hashed as `calls`, which records them). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
EXPERIMENTS = HERE.parent
REPO = EXPERIMENTS.parent
MANIFEST = HERE / "inputs" / "prereg.json"


def manifest_path(app: str | None) -> Path:
    return MANIFEST if app is None else MANIFEST.with_name(f"prereg.{app}.json")


def amend_path(app: str | None) -> Path:
    return MANIFEST.with_name("prereg.amend.json" if app is None else f"prereg.{app}.amend.json")


RESULTS = HERE / "results.md"  # where each amendment's line is (principle 3)
AMEND_FIELDS = ("file", "group", "sha256", "date", "reason", "results_line")


def amendments(app: str | None) -> tuple[dict[tuple[str, str], set[str]], list[str]]:
    """(group, file) -> the hashes amendments allow, and what is wrong with the amendment file."""
    path = amend_path(app)
    if not path.exists():
        return {}, []
    entries = json.loads(path.read_text(encoding="utf-8")).get("amendments", [])
    results = RESULTS.read_text(encoding="utf-8") if RESULTS.exists() else ""
    allowed: dict[tuple[str, str], set[str]] = {}
    bad = []
    for k, e in enumerate(entries):
        lacking = [f for f in AMEND_FIELDS if not e.get(f)]
        if lacking:
            bad.append(f"{path.name} entry {k}: no {', '.join(lacking)}")
            continue
        if f"**{e['results_line']}**" not in results:
            bad.append(f"{path.name} entry {k} ({e['file']}): results.md has no line **{e['results_line']}**")
            continue
        allowed.setdefault((e["group"], e["file"]), set()).add(e["sha256"])
    return allowed, bad


APPS = ("immich", "listenbrainz", "tasksorg", "wger", "zotero", "joplin")
CONDS = ("c1", "c2", "c3")

# (group, root, patterns). root "repo": from experiments/; root "out": from $STORY_SUCCESS_OUT, {app} and {cond} filled.
# The names of the materials under out/<app>/ follow what the request writer (scripts/requests.py) and the initial-state
# and check writers leave (casablanca .../story_success/<app>/<condition>/ for conditions' own files); a pattern that
# matches nothing is pending until the files are there. Edit a pattern here only before `write`.
GROUPS: list[tuple[str, str, list[str]]] = [
    ("stories", "repo", ["story_success/apps/{app}/stories.jsonl", "story_success/apps/{app}/stories.json",
                         "story_success/inputs/supported_sets.json", "story_success/inputs/supported_sets.{app}.json"]),
    ("median_order", "repo", ["story_success/inputs/median_order.json", "story_success/inputs/condition3/{app}/map.json",
                              "story_success/inputs/condition3/{app}/stories.md"]),
    ("facts_tables", "out", ["{app}/facts/table.json", "{app}/facts/excluded.jsonl"]),
    ("requests_and_expected", "out", ["{app}/requests/request_set.jsonl", "{app}/requests/left_out.jsonl",
                                      "{app}/requests/excluded.jsonl"]),
    ("standin_values", "out", ["{app}/standin/*"]),
    ("frozen_apps_and_start_templates", "out", ["{app}/{cond}/frozen/*", "{app}/{cond}/start/*"]),
    ("check_selects", "out", ["{app}/{cond}/checks.jsonl", "{app}/{cond}/outside_expected.jsonl"]),
    ("prompts_and_demos", "repo", ["story_success/prompts/api.txt", "story_success/prompts/state.txt",
                                   "story_success/prompts/demo/*", "story_success/prompts/prompt_check.py",
                                   "story_success/harness/common.py", "story_success/harness/worker.py",
                                   "story_success/harness/state_runner.py", "story_success/harness/api_runner.py",
                                   "story_success/harness/api_functions.py", "shared/eval/runner.py",
                                   # the outside-service stand-in and the client the server-side bodies call it with
                                   "story_success/harness/standin.py", "shared/exoapp/outside.py"]),
    ("grading_and_aggregation_code", "repo", [
        "story_success/scripts/story_grade.py", "story_success/scripts/endstate.py", "story_success/scripts/causes.py",
        "story_success/scripts/receipts.py", "story_success/scripts/outside.py",
        "story_success/scripts/story_aggregate.py", "story_success/scripts/story_sets.py",
        "story_success/scripts/figure_data.py", "story_success/scripts/story_prereg.py", "story_success/analysis.json",
        "shared/eval/grade.py", "shared/eval/judges.py", "shared/eval/llm.py", "shared/requests/scripts/values.py",
        "shared/eval/aggregate.py"]),
    ("answer_reading_and_cause_calls", "repo", ["shared/eval/answer_judge.json",
                                                "story_success/prompts/answer_judge.{app}.json"]),
]


class PreregError(SystemExit):
    pass


def out_root(given: Path | None = None) -> Path | None:
    root = given or (Path(os.environ["STORY_SUCCESS_OUT"]) if os.environ.get("STORY_SUCCESS_OUT") else None)
    return root


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(re.escape(pattern).replace(r"\*", "[^/]*") + "$")


def _files(root: Path, pattern: str) -> list[Path]:
    """Files under root that the pattern names (* stays within one folder)."""
    head = pattern.split("*", 1)[0]
    base = root / Path(head).parent if "/" in head else root
    if not base.exists():
        return []
    rx = _rx(pattern)
    return sorted(p for p in base.rglob("*") if p.is_file() and rx.match(p.relative_to(root).as_posix()))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call_constants() -> dict[str, Any]:
    """The model and effort of each call made by the grading code (also in the hashed code files)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(EXPERIMENTS / "shared" / "eval"))
    import causes  # noqa: PLC0415
    import llm  # noqa: PLC0415
    judge = json.loads((EXPERIMENTS / "shared" / "eval" / "answer_judge.json").read_text(encoding="utf-8"))
    return {"answer_reading": {"model": judge["model"], "effort": judge["effort"]},
            "cause": {"model": llm.MODEL, "effort": causes.EFFORT, "causes": sorted(causes.CAUSES)},
            "cause_check": {"model": llm.MODEL, "effort": causes.EFFORT}}


def named_files(app: str, cond: str, out: Path) -> dict[str, str]:
    """The files a condition's frozen manifest names (README §측정): its app.json and that folder, the operations file,
    and the main files of step 3's folder. Keys: repo:<path from the repo root> or abs:<path>."""
    mp = out / app / cond / "frozen" / "manifest.json"
    if not mp.exists():
        return {}
    m = json.loads(mp.read_text(encoding="utf-8"))
    found: dict[str, str] = {}

    def add_repo(rel: str, folder: bool = False) -> None:
        p = REPO / rel
        items = [q for q in sorted(p.parent.rglob("*")) if q.is_file() and "__pycache__" not in q.parts] if folder \
            else [p] if p.is_file() else []
        for q in items:
            found["repo:" + q.relative_to(REPO).as_posix()] = sha(q)

    if m.get("app_json"):
        add_repo(m["app_json"], folder=True)
    if m.get("operations"):
        add_repo(m["operations"])
    if m.get("three"):
        d = Path(m["three"])
        for q in sorted(d.glob("*")) if d.is_dir() else []:
            if q.is_file() and (q.suffix in (".md", ".apk") or q.name in ("rules.compiled.json", "deploy.json",
                                                                          "client.json")):
                found["abs:" + str(q)] = sha(q)
    return found


def collect(out: Path | None, apps: tuple[str, ...] = APPS) -> dict[str, Any]:
    """Every group's files with their sha256 as they are now, for these apps; a group with no file for one of the apps
    (or, for a per-condition pattern, one of the conditions) is {"pending": reason}."""
    groups: dict[str, Any] = {}
    for name, root, patterns in GROUPS:
        found: dict[str, str] = {}
        why = ""
        if root == "out" and out is None:
            why = "STORY_SUCCESS_OUT is not set here"
        else:
            base = EXPERIMENTS if root == "repo" else out
            per: dict[tuple[str, str | None], int] = {}
            for pat in patterns:
                if "{cond}" in pat:
                    variants = [(pat.format(app=a, cond=c), a, c) for a in apps for c in CONDS]
                elif "{app}" in pat:
                    variants = [(pat.format(app=a), a, None) for a in apps]
                else:
                    variants = [(pat, None, None)]
                for v, a, c in dict.fromkeys(variants):
                    for p in _files(base, v):
                        found[p.relative_to(base).as_posix()] = sha(p)
                        if a:
                            per[(a, c)] = per.get((a, c), 0) + 1
            if root == "out" and name == "frozen_apps_and_start_templates":
                for a in apps:
                    for c in CONDS:
                        found.update(named_files(a, c, out))
            # every app (and condition) the patterns name must have found something, or the group is incomplete
            joined = "".join(patterns)
            wants = [(a, c) for a in apps for c in (CONDS if "{cond}" in joined else (None,)) if "{app}" in joined]
            missing = [f"{a}/{c}" if c else a for a, c in wants if not per.get((a, c))]
            why = f"nothing yet for {', '.join(missing)}" if missing else ""
        groups[name] = {"root": root, "patterns": patterns, **({"pending": why} if why else {}),
                        "files": found}
    return groups


def dirty_repo_files(groups: dict[str, Any]) -> list[str]:
    paths = [f"experiments/{f}" for g in groups.values() if g["root"] == "repo" for f in g["files"]]
    if not paths or not (REPO / ".git").exists():  # a deployed copy (an archive of one commit) is that commit, whole
        return []
    res = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", *paths], capture_output=True, text=True,
                         check=True)
    return [line for line in res.stdout.splitlines() if line.strip()]


def head_commit() -> str:
    if (REPO / ".git").exists():
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    return (REPO / "COMMIT").read_text().split()[0]


def write(allow_pending: bool, out: Path | None, app: str | None = None) -> int:
    groups = collect(out, APPS if app is None else (app,))
    pending = [n for n, g in groups.items() if "pending" in g]
    if pending and not allow_pending:
        print("pending groups (use --allow-pending to write the manifest without them):\n  " + "\n  ".join(
            f"{n}: {groups[n]['pending']}" for n in pending), file=sys.stderr)
        return 1
    dirty = dirty_repo_files(groups)
    if dirty:
        print("uncommitted or untracked files in the repo groups; commit them first:\n" + "\n".join(dirty), file=sys.stderr)
        return 1
    manifest = {"code_commit": head_commit(), **({"app": app} if app else {}), "calls": call_constants(),
                "groups": groups}
    path = manifest_path(app)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote inputs/{path.name}: " + ", ".join(
        f"{n} {len(g['files'])}{' PENDING' if 'pending' in g else ''}" for n, g in groups.items()))
    return 0


def problems(out: Path | None, allow_pending: bool, apps: tuple[str, ...] | None = None) -> list[str]:
    """Differences from the registration: the full manifest when apps is None, else each app's own."""
    if apps is not None:
        return [f"{a}: {b}" for a in apps for b in problems_of(out, allow_pending, a)]
    return problems_of(out, allow_pending, None)


def problems_of(out: Path | None, allow_pending: bool, app: str | None) -> list[str]:
    path = manifest_path(app)
    if not path.exists():
        return [f"{path.name} does not exist: nothing is pre-registered"]
    manifest = json.loads(path.read_text(encoding="utf-8"))
    now = collect(out, APPS if app is None else (app,))
    allowed, bad = amendments(app)
    for name, g in manifest["groups"].items():
        if "pending" in g:
            if not allow_pending:
                bad.append(f"{name}: pending in the manifest ({g['pending']})")
            continue
        if name not in now:
            continue
        cur = now[name]["files"]
        for f, h in g["files"].items():
            if f not in cur:
                bad.append(f"{name}: {f} is gone")
            elif cur[f] != h and cur[f] not in allowed.get((name, f), set()):
                bad.append(f"{name}: {f} differs from its registered hash"
                           + (" and from its amendments" if (name, f) in allowed else ""))
        bad += [f"{name}: {f} was added after the registration" for f in cur if f not in g["files"]]
    if call_constants() != manifest["calls"]:
        bad.append("calls: a model, effort or cause list differs from the registered one")
    if set(manifest["groups"]) != {n for n, _, _ in GROUPS}:
        bad.append("the manifest's groups are not this code's groups")
    return bad


def amend(out: Path | None, app: str | None, files: list[str], reason: str, results_line: str, date: str) -> int:
    """Append an amendment for each named file (the manifest's key) that differs from its registered hash."""
    manifest = json.loads(manifest_path(app).read_text(encoding="utf-8"))
    now = collect(out, APPS if app is None else (app,))
    path = amend_path(app)
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"app": app, "amendments": []}
    added = []
    for f in files:
        group = next((n for n, g in manifest["groups"].items() if f in g.get("files", {})), None)
        if group is None:
            print(f"{f}: the manifest does not hash it", file=sys.stderr)
            return 1
        cur = now.get(group, {}).get("files", {}).get(f)
        if cur is None:
            print(f"{f}: not there now", file=sys.stderr)
            return 1
        if cur == manifest["groups"][group]["files"][f]:
            print(f"{f}: unchanged since the registration", file=sys.stderr)
            return 1
        doc["amendments"].append({"file": f, "group": group, "sha256": cur, "date": date, "reason": reason,
                                  "results_line": results_line})
        added.append(f)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote inputs/{path.name}: {len(added)} amendment(s): {', '.join(added)}")
    return 0


def check_before_measured_phase(out_root_path: Path | None = None,
                                apps: tuple[str, ...] | list[str] | None = None) -> None:
    """The driver's check before any agent of the measured phase runs: raises PreregError on any difference. With apps,
    each is checked against its own manifest (the other apps may be pending); without, against the full one."""
    bad = problems(out_root(out_root_path), allow_pending=False, apps=tuple(apps) if apps else None)
    if bad:
        raise PreregError("pre-registration check failed; no agent run starts:\n" + "\n".join(bad[:60]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("status", "write", "check", "amend"))
    ap.add_argument("--allow-pending", action="store_true")
    ap.add_argument("--app", choices=APPS, help="only this app's manifest (prereg.<app>.json): shared groups + its own")
    ap.add_argument("--out", type=Path, help="the output folder (default $STORY_SUCCESS_OUT)")
    ap.add_argument("--files", nargs="+", help="amend: the changed files, as the manifest names them")
    ap.add_argument("--reason", help="amend: why they changed")
    ap.add_argument("--results-line", help="amend: the bold title of the results.md line that records the change")
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"), help="amend: the change's date")
    a = ap.parse_args()
    out = out_root(a.out)
    if a.cmd == "amend":
        if not (a.files and a.reason and a.results_line):
            ap.error("amend needs --files, --reason and --results-line")
        return amend(out, a.app, a.files, a.reason, a.results_line, a.date)
    if a.cmd == "status":
        for n, g in collect(out, APPS if not a.app else (a.app,)).items():
            print(f"{n}: {'PENDING (' + g['pending'] + ')' if 'pending' in g else str(len(g['files'])) + ' files'}")
        return 0
    if a.cmd == "write":
        return write(a.allow_pending, out, a.app)
    bad = problems(out, a.allow_pending, (a.app,) if a.app else None)
    print("\n".join(bad) if bad else "ok: every registered file is unchanged")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
