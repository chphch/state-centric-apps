"""Figure 7's available rates from grades, independently of failure-cause classification.

    python3 -I scripts/figure_data_available.py --runs-dir RUNS --requests-dir OUT --date D --out JSON

Uses shared_stories.json when present, otherwise the registered request selection and exclusions.
The shared population includes every eligible request, including those beyond the original first 150.
A condition gets a rate only when every kept request
has exactly the plan's one grade, with no pending judgment. Missing rates are null; no expected value is invented.
For the shared population, Figure 2 estimates are attached as ticks. Source hashes make the snapshot reproducible.
This draft writer does not change grades, aggregate files, or the registered final figure writer.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figure_data
import figure2_ticks
import story_aggregate as agg


FIGURE2 = Path(__file__).resolve().parents[1] / "inputs/figure2_bound.json"
SHARED = Path(__file__).resolve().parents[1] / "inputs/shared_stories.json"


def shared_requests(app: str, requests: list[dict], population: dict) -> set[str]:
    """Validate the shared population against the request set before selecting grades."""
    mapping = population["apps"][app]["stories"]
    if not mapping or len(set(mapping.values())) != len(mapping):
        raise ValueError(f"{app}: empty or duplicate shared requests")
    available = {r["cid"]: r for r in requests if not r.get("excluded")}
    for sid, cid in mapping.items():
        if cid not in available or available[cid]["sid"] != sid:
            raise ValueError(f"{app}: shared story {sid}/{cid} differs from the request set")
    return set(mapping.values())


def with_figure2_reference(data: dict, path: Path = FIGURE2) -> dict:
    """Copy Figure 2's rates and check the shared denominator when that population is used."""
    source = json.loads(path.read_text())
    data["figure2_reference_source"] = {
        "path": "experiments/story_success/inputs/figure2_bound.json",
        "sha256": agg.sha256(path),
        "rule": ("count / stories at the measured release, copied from Figure 2 on the shared story population. "
                 if data.get("shared_population") else
                 "count / stories at the measured release, copied from Figure 2 on its full story population. ")
                + "Reference estimates, not request-level upper bounds or the condition-3 support set."
    }
    for app in data["apps"]:
        own = source["apps"].get(app["key"])
        if own is None:
            app["figure2_reference"] = None
            continue
        if own["half_way_release"] != app["release"]:
            raise ValueError(f"{app['key']}: Figure 2 reference release differs from the experiment")
        n, counts = own["stories"], own["count"]
        if data.get("shared_population") and n != app["n"]:
            raise ValueError(f"{app['key']}: Figure 2 and Figure 7 have different shared denominators")
        if data.get("shared_population") and (own.get("story_ids") is None
                or set(own["story_ids"]) != set(app.get("shared_stories", {}))):
            raise ValueError(f"{app['key']}: Figure 2 and Figure 7 have different shared story identities")
        if n <= 0 or any(not 0 <= counts[k] <= n for k in agg.KEY.values()):
            raise ValueError(f"{app['key']}: invalid Figure 2 reference counts")
        app["figure2_reference"] = {"stories": n, "count": dict(counts)}
    return data


def build(runs: Path, requests_root: Path, date: str, plan_path: Path = agg.PLAN,
          shared_path: Path = SHARED) -> dict:
    plan = json.loads(plan_path.read_text())
    if len(plan["seeds"]) != 1:
        raise ValueError("the draft figure expects the registered one run per request")
    seed = plan["seeds"][0]
    apps, hashes = [], {"analysis.json": agg.sha256(plan_path)}
    shared = json.loads(shared_path.read_text()) if shared_path.exists() else None
    if shared:
        hashes["shared_stories.json"] = agg.sha256(shared_path)
    for app, name in figure_data.APPS:
        req_path = requests_root / app / "requests" / "request_set.jsonl"
        requests = agg.read_jsonl(req_path)
        if not requests:
            raise ValueError(f"{app}: no request set at {req_path}")
        hashes[f"{app}/requests/request_set.jsonl"] = agg.sha256(req_path)
        picked = agg.selection(app, requests, plan["story_limit"])
        agg.check_driver(app, picked, plan["story_limit"], runs / plan["story_limit"]["driver_tag"])
        # The same registered combination that figure_data.py checks for the paper.
        exclusions = agg.subsets(plan, app, requests, False)
        removed = exclusions.get("without_load_mismatch", set())
        if any((other & set(picked)) - removed for other in exclusions.values()):
            raise ValueError(f"{app}: another registered exclusion is not covered")
        kept = shared_requests(app, requests, shared) if shared else set(picked) - removed
        if kept & removed:
            raise ValueError(f"{app}: shared population includes a registered exclusion")
        if not kept:
            raise ValueError(f"{app}: no evaluated requests")
        own = json.loads(agg.sets_path(app).read_text())["apps"][app]
        entry = {"key": app, "name": name, "release": own["half_way_release"], "n": len(kept), "x": own["N"],
                 "analysis_left_out": len(set(picked) & removed), "success": {}, "completed": {},
                 "graded": {}, "bound": {k: None for k in agg.KEY.values()}, "measured": False}
        if shared:
            entry["shared_stories"] = dict(shared["apps"][app]["stories"])
            entry["analysis_left_out"] = len([r for r in requests if not r.get("excluded")]) - len(kept)
        for cond, key in agg.KEY.items():
            path = runs / f"{app}-{cond}-{date}" / "grades.jsonl"
            grades = [r for r in agg.read_jsonl(path) if r["cid"] in kept]
            if path.exists():
                hashes[str(path.relative_to(runs))] = agg.sha256(path)
            seen = set()
            for row in grades:
                if row["seed"] != seed or row["cid"] in seen:
                    raise ValueError(f"{app}/{cond}: unexpected seed or duplicate grade for {row['cid']}")
                seen.add(row["cid"])
            settled = [r for r in grades if r["decided_by"] != "pending"]
            entry["graded"][key] = len(settled)
            complete = len(settled) == len(kept)
            correct = sum(r["verdict"] == "correct" for r in settled)
            entry["completed"][key] = correct if complete else None
            entry["success"][key] = correct / len(kept) if complete else None
            entry["measured"] |= complete
        apps.append(entry)
    return {"measured": "partial", "analysis": "without_load_mismatch", "date": date,
            **({"shared_population": {"path": "experiments/story_success/inputs/shared_stories.json",
                                       "sha256": agg.sha256(shared_path)}} if shared else {}),
            "note": "Available complete-condition success rates from the latest grades. Failure-cause labels do not "
                    "affect these rates. Null means TBD. No expected rates.",
            "story_limit": None if shared else plan["story_limit"],
            **({"registered_story_limit": plan["story_limit"]} if shared else {}),
            "source_sha256": hashes, "apps": apps}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs-dir", type=Path, required=True)
    p.add_argument("--requests-dir", type=Path, required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    result = with_figure2_reference(build(a.runs_dir, a.requests_dir, a.date))
    if "shared_population" in result:
        result = figure2_ticks.with_sources(result, FIGURE2, SHARED)
    a.out.write_text(json.dumps(result, indent=1) + "\n")
    for app in result["apps"]:
        print(app["name"], app["n"], app["completed"])


if __name__ == "__main__":
    main()