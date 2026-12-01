"""Project trajectory judgments onto Figure 7's registered population, preserving its measured bars.

Unresolved judgments stay unresolved: bound is the number not ruled out, and bound_confirmed
is the number with a successful trajectory. Their difference is drawn as an uncertainty range.
Figure 2's story-level reference is retained as provenance, but is no longer drawn.
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
from pathlib import Path
import tempfile

KEY = {"c1": "api", "c2": "same", "c3": "random"}


def build(previous: dict, judgments: dict, population: dict) -> dict:
    if previous["analysis"] != population["analysis"]:
        raise ValueError("figure and population use different exclusions")
    if previous["date"] != judgments["date"]:
        raise ValueError("figure and trajectory judgments use different grading dates")
    if previous["source_sha256"]["analysis.json"] != population["plan_sha256"]:
        raise ValueError("population uses a different registered plan")
    result = copy.deepcopy(previous)
    for app in result["apps"]:
        name = app["key"]
        pop = population["apps"][name]
        if previous["source_sha256"][f"{name}/requests/request_set.jsonl"] != pop["requests_sha256"]:
            raise ValueError(f"{name}: request sets differ")
        selected, kept = set(pop["selected"].values()), set(pop["kept"])
        if len(selected) != len(pop["selected"]) or not kept <= selected or len(kept) != app["n"]:
            raise ValueError(f"{name}: invalid story population")
        app["bound"], app["bound_confirmed"], app["bound_undecided"] = {}, {}, {}
        for cond, key in KEY.items():
            own = judgments["apps"][name][cond]
            groups = [set(own[k]) for k in ("feasible", "infeasible", "undecided", "pending")]
            if set.union(*groups) != selected or sum(map(len, groups)) != len(selected):
                raise ValueError(f"{name}/{cond}: judgments do not partition the selected stories")
            if groups[3]:
                raise ValueError(f"{name}/{cond}: unfinished trajectory judgments")
            original = sum(reason == "run" for sid, reason in own["feasible"].items() if sid in kept)
            if original != app["completed"][key]:
                raise ValueError(f"{name}/{cond}: experimental successes differ from the measured bars")
            confirmed, unresolved = len(groups[0] & kept), len(groups[2] & kept)
            app["bound"][key] = confirmed + unresolved
            app["bound_confirmed"][key] = confirmed
            app["bound_undecided"][key] = unresolved
    return result


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--figure", type=Path, required=True)
    p.add_argument("--judgments", type=Path, required=True)
    p.add_argument("--population", type=Path, required=True)
    a = p.parse_args()
    judgments_raw, population_raw = a.judgments.read_bytes(), a.population.read_bytes()
    with a.figure.with_suffix(".json.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original = a.figure.read_text()
        result = build(json.loads(original), json.loads(judgments_raw), json.loads(population_raw))
        result["bound_source"] = provenance(a.judgments, judgments_raw, a.population, population_raw)
        with tempfile.NamedTemporaryFile(mode="w", dir=a.figure.parent, delete=False) as temporary:
            temporary.write(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
            pending = Path(temporary.name)
        try:
            if a.figure.read_text() != original:
                raise RuntimeError("figure data changed during the refresh")
            pending.replace(a.figure)
        finally:
            pending.unlink(missing_ok=True)
    for app in result["apps"]:
        print(app["key"], app["n"], app["bound_confirmed"], app["bound"], app["bound_undecided"])


def provenance(judgments_path: Path, judgments_raw: bytes, population_path: Path, population_raw: bytes) -> dict:
    return {
        "kind": "request_trajectory",
        "judgments": str(judgments_path),
        "judgments_sha256": hashlib.sha256(judgments_raw).hexdigest(),
        "population": str(population_path),
        "population_sha256": hashlib.sha256(population_raw).hexdigest(),
        "rule": "Same registered requests and exclusions as the bars. Lower endpoint: successful trajectories; "
                "upper endpoint: those plus unresolved judgments. Excluded: agreed no_place causes or an "
                "agreed no-trajectory judgment. These are empirical support estimates, not proven upper bounds. "
                "Figure 2 keeps its full-story estimates under the same feasibility criterion."
    }


if __name__ == "__main__":
    main()