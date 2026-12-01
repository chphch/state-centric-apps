"""Stories of the story set built from the latest API whose feature's release is not the first measured release whose
API supports them (../results.md, 기능이 매겨진 릴리스와 API 로 처음 되는 릴리스).

    python3 dating.py <app> [<app> ...]   # reads ../apps/<app>/api_set/; no model call

A feature is dated to the measured release its operations first appeared at (api_features.py); a story arrives at the
first measured release whose API supports it (trajectory.py). The two differ both ways: an older, broader API can do a
story before its feature's operations appear (early), and an operation that keeps its name can gain what a story needs
at a later release (late; a judgment that turns a story down at its feature's release falls in the same count). For
each app this prints both counts and the releases they go between. Standard library only.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def gaps(app: str) -> str:
    d = HERE / "apps" / app / "api_set"
    t = json.loads((d / "trajectory.json").read_text())
    rows = {r["sid"]: r for r in map(json.loads, (d / "stories.jsonl").read_text().splitlines())}
    # the API judgments the trajectory's order comes from: rechecked as trajectories when the count is feasible.py's
    src = d / "feasible" if t.get("model") == "feasible" else d
    sup: dict[str, dict[str, bool]] = {}
    for name in ("api_support.json", "api_support_x.json", "api_support_n.json"):
        if not (src / name).exists():
            continue
        for tag, per in json.loads((src / name).read_text())["support"].items():
            sup.setdefault(tag, {}).update({s: v["supported"] for s, v in per.items()})
    tags = [v["tag"] for v in json.loads((HERE / "inputs" / app / "versions.json").read_text())["versions"]]
    early, late = Counter(), Counter()
    for s in t["real_order"]:
        feat, first = rows[s]["release"], next(tag for tag in tags if sup[tag].get(s))
        if tags.index(first) < tags.index(feat):
            early[f"{first} <- {feat}"] += 1
        elif tags.index(first) > tags.index(feat):
            late[f"{feat} -> {first}"] += 1
    return (f"{app}: of {t['n']} stories, {sum(early.values())} the API does before their feature's release "
            f"{dict(early)}, {sum(late.values())} only after it {dict(late)}")


if __name__ == "__main__":
    for a in sys.argv[1:]:
        print(gaps(a))
