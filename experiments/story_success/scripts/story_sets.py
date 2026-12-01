"""The stories each condition's LLM-judged bound counts as supported (../README.md §이 문서에서 쓰는 말, 상한), per app.

    python3 -I scripts/story_sets.py write [--commit SHA]    # writes inputs/supported_sets.json
    python3 -I scripts/story_sets.py check [--commit SHA]    # recomputes and compares with the committed file

The sets are read from ../story_support/ as committed at --commit (default HEAD; `git show`, so another session's
uncommitted work does not leak in), the way median_order.py reads it. For each app, at its half-way release:
  api     the stories the release's API judgment supports (api_support.json and api_support_x.json, tag -> sid);
  same    the stories the release's state judgment supports. When the commit has release_support.json (the judgment of
          the state the release holds, all of it: research-radar task-tree SP.103) that file gives it, in the shape of
          api_support.json; before that file exists the set is what trajectory.py's steps[].exoapp counted: the stories
          whose marked state is inside the first measured release's state plus the state of the stories that had
          arrived by the release;
  random  the stories the state of the median order's first N stories supports (the same state rule, with
          inputs/median_order.json's stories as the arrived ones).
Each count is checked against the commit's trajectory.json (api and exoapp at the release's step) and against
median_order.json's median, and the script stops on a difference. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
REPO = HERE.parents[1]
SUPPORT = "experiments/story_support"
OUT = HERE / "inputs" / "supported_sets.json"
MEDIAN = HERE / "inputs" / "median_order.json"
APPS = ("immich", "listenbrainz", "wger")
HALF_WAY = {"immich": "v1.105.1", "listenbrainz": "v-2022-03-16.0", "wger": "2.0",
            "tasksorg": "8.7.1", "zotero": "3.0.8", "joplin": "v1.4.10"}  # ../README.md §앱
# the apps of inputs/supported_sets.json, which is registered; an app added later (--app) has a file of its own,
# inputs/supported_sets.<app>.json, so that the registered file does not change
ORIGINAL_APPS = ("immich", "listenbrainz", "wger")
CONDITIONS = ("api", "same", "random")  # conditions 1, 2, 3 (the figure's keys)


def git_reader(commit: str) -> Callable[[str], bytes | None]:
    """Reads a path of experiments/story_support at a commit; None when the commit has no such file."""
    def read(path: str) -> bytes | None:
        res = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{SUPPORT}/{path}"], capture_output=True)
        return res.stdout if res.returncode == 0 else None
    return read


def head_commit(ref: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), "rev-parse", ref], capture_output=True, text=True,
                          check=True).stdout.strip()


def _judgment(read: Callable[[str], bytes | None], app: str, name: str, files: dict[str, str]) -> dict | None:
    """tag -> sid -> verdict over the S file and its X counterpart (name.json, name_x.json), as trajectory.py's
    support(); None when neither file exists."""
    parts = []
    for f in (f"{name}.json", f"{name}_x.json"):
        data = read(f"apps/{app}/api_set/{f}")
        if data is not None:
            files[f"apps/{app}/api_set/{f}"] = hashlib.sha256(data).hexdigest()
            parts.append(json.loads(data))
    if not parts:
        return None
    return {"releases": parts[0]["releases"],
            "support": {t: {k: v for p in parts for k, v in p["support"].get(t, {}).items()}
                        for t in parts[0]["support"]}}


def compute(read: Callable[[str], bytes | None], median: dict[str, Any], apps: tuple[str, ...] = ORIGINAL_APPS) -> dict[str, Any]:
    """The sets of every app, from a reader of story_support's files and median_order.json's content."""
    result: dict[str, Any] = {"apps": {}}
    for app in apps:
        files: dict[str, str] = {}

        def need_file(name: str) -> bytes:
            data = read(f"apps/{app}/api_set/{name}")
            if data is None:
                raise SystemExit(f"{app}: story_support has no api_set/{name} at this commit")
            files[f"apps/{app}/api_set/{name}"] = hashlib.sha256(data).hexdigest()
            return data

        trajectory = json.loads(need_file("trajectory.json"))
        matrix = json.loads(need_file("matrix.json"))
        tag = HALF_WAY[app]
        step = next(s for s in trajectory["steps"] if s["tag"] == tag)
        # the items each story needs, as trajectory.run builds them
        need = {s: frozenset(matrix["marks"][s]) for s in matrix["stories"] if matrix["marks"].get(s)}
        for s in matrix.get("x", {}).get("stories", []):
            need[s] = frozenset(matrix["x"]["marks"].get(s, [])) | {f"fn:{s}"}
        stories = list(trajectory["real_order"])
        unknown = [s for s in stories if s not in need]
        if unknown:
            raise SystemExit(f"{app}: {len(unknown)} trajectory stories have no marks in matrix.json, e.g. {unknown[:3]}")
        api = _judgment(read, app, "api_support", files)
        if api is None:
            raise SystemExit(f"{app}: no api_support.json")
        start = _judgment(read, app, "start_support", files)
        first = start["support"][start["releases"][0]["tag"]] if start else {}
        base = frozenset(i for s in stories if first.get(s, {}).get("supported") for i in need[s])

        def inside(have: frozenset[str]) -> list[str]:
            return sorted(s for s in stories if need[s] <= have)

        sets: dict[str, list[str]] = {}
        sets["api"] = sorted(s for s in stories if api["support"][tag][s]["supported"])
        release = _judgment(read, app, "release_support", files)
        if release is not None:
            sets["same"] = sorted(s for s in stories if release["support"][tag][s]["supported"])
            same_from = "release_support.json"
        else:
            arrived = trajectory["real_order"][:step["x"]]
            sets["same"] = inside(base.union(*(need[s] for s in arrived)))
            same_from = "trajectory.json steps (the state of the arrived stories)"
        m = median["apps"][app]
        sets["random"] = inside(base.union(*(need[s] for s in m["stories"])))
        want = {"api": step["api"], "same": step["exoapp"], "random": m["median_supported"]}
        got = {k: len(v) for k, v in sets.items()}
        if got != want:
            raise SystemExit(f"{app}: the sets' sizes {got} differ from trajectory.json's and median_order.json's "
                             f"{want}")
        if m["N"] != step["x"]:
            raise SystemExit(f"{app}: median_order.json's N {m['N']} differs from trajectory.json's {step['x']}")
        result["apps"][app] = {"half_way_release": tag, "N": step["x"], "stories": len(stories),
                               "same_from": same_from, "count": got, "sets": sets, "source_files": files}
    return result


def path_for(app: str | None) -> Path:
    return OUT if app is None or app in ORIGINAL_APPS else OUT.with_name(f"supported_sets.{app}.json")


def load_committed(app: str | None = None) -> dict[str, Any]:
    return json.loads(path_for(app).read_text(encoding="utf-8"))


def sets_for(app: str) -> dict[str, set[str]]:
    """The committed sets of one app, by condition key."""
    return {k: set(v) for k, v in load_committed(app)["apps"][app]["sets"].items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("write", "check"))
    ap.add_argument("--commit", default="HEAD", help="the story_support commit to read")
    ap.add_argument("--app", choices=[x for x in HALF_WAY if x not in ORIGINAL_APPS],
                    help="an app added after the registered file: its sets go to supported_sets.<app>.json")
    a = ap.parse_args()
    commit = head_commit(a.commit)
    median = json.loads(MEDIAN.read_text(encoding="utf-8"))
    result = {"story_support_commit": commit, "median_order_sha256": hashlib.sha256(MEDIAN.read_bytes()).hexdigest(),
              **compute(git_reader(commit), median, (a.app,) if a.app else ORIGINAL_APPS)}
    for app, v in result["apps"].items():
        print(f"{app}: {v['count']} of {v['stories']} stories (the same-release set from {v['same_from']})")
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    target = path_for(a.app)
    if a.cmd == "write":
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target.relative_to(REPO)}")
        return 0
    if target.read_text(encoding="utf-8") != text:
        print(f"{target.relative_to(REPO)} differs from what the commit gives", file=sys.stderr)
        return 1
    print(f"ok: {target.relative_to(REPO)} is what the commit gives")
    return 0


if __name__ == "__main__":
    sys.exit(main())
