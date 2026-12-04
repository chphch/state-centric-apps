"""Attach Figure 2 tick counts to Figure 7 data without changing any bars.

    python3 scripts/figure2_ticks.py FIGURE_JSON --out OUTPUT_JSON

Current shared snapshots supply the evaluated story IDs in each app. The older
measured snapshot uses the kept IDs recorded in its trajectory-audit population.
Neither that audit's verdicts nor the realized Built support set supply any tick.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

INPUTS = Path(__file__).resolve().parents[1] / "inputs"


def attach(data, figure2, shared, evaluated=None):
    result = deepcopy(data)
    for app in result["apps"]:
        key = app["key"]
        row = figure2["apps"][key]
        mapping = shared["apps"][key]["stories"]
        ids = set(mapping)
        if row["half_way_release"] != app["release"]:
            raise ValueError(f"{key}: Figure 2 and the evaluation use different releases")
        if row["stories"] != len(ids) or ids != set(row["story_ids"]):
            raise ValueError(f"{key}: Figure 2 and the shared population name different stories")
        if "shared_stories" in app:
            stories = app["shared_stories"]
            if any(mapping.get(sid) != cid for sid, cid in stories.items()):
                raise ValueError(f"{key}: evaluated story-to-request mapping differs from the shared mapping")
            kept = set(stories)
        elif evaluated is not None:
            kept = set(evaluated["apps"][key]["kept"])
        else:
            raise ValueError(f"{key}: missing evaluated story identities")
        if len(kept) != app["n"] or not (common := kept & ids):
            raise ValueError(f"{key}: invalid evaluated population")

        ticks = {}
        for condition in ("api", "same"):
            support = set(row["sets"][condition])
            if not support <= ids or len(support) != row["count"][condition]:
                raise ValueError(f"{key}/{condition}: Figure 2 count and support set disagree")
            if condition == "same" and app.get("c2_kind") == "redline":
                # the red-line app's tick: the stories it was built from (the red line's at the release) and the
                # others judged supported on its State catalog (feasible.py redline; ../../../REQUIREMENTS.md §평가 1a)
                if "redline" not in row["sets"]:
                    raise ValueError(f"{key}: figure2_bound.json has no red-line set; run feasible.py redline and bound")
                support = set(row["sets"]["redline"])
                if not support <= ids:
                    raise ValueError(f"{key}: the red-line stories are not all in Figure 2's population")
            ticks[condition] = {"count": len(support & common), "stories": len(common)}
        median = row["count"]["random"]
        if not 0 <= median <= row["stories"]:
            raise ValueError(f"{key}: invalid Figure 2 median")
        ticks["random"] = {"count": median, "stories": row["stories"]}
        app["figure2_ticks"] = ticks
    return result


def with_sources(data, figure2_path=INPUTS / "figure2_bound.json", shared_path=INPUTS / "shared_stories.json"):
    sources = {}

    def read(path):
        content = path.read_bytes()
        sources[path.name] = hashlib.sha256(content).hexdigest()
        return json.loads(content)

    figure2, shared = read(figure2_path), read(shared_path)
    evaluated = None
    if any("shared_stories" not in app for app in data["apps"]):
        path = INPUTS / "feasibility_population.json"
        evaluated = read(path)
        recorded = (data.get("population_source", {}).get("sha256")
                    or data.get("bound_source", {}).get("population_sha256"))
        if recorded != sources[path.name]:
            raise ValueError("the archived population is not the one recorded for this snapshot")
    result = attach(data, figure2, shared, evaluated)
    result["figure2_tick_source"] = {
        "inputs_sha256": sources,
        "rule": "Original/Ported: Figure 2 support within the evaluated shared stories; a red-line condition 2: "
                "the stories it was built from and the others judged supported on its State catalog. "
                "Built: the plotted Figure 2 random-order median, count.random / stories, unchanged.",
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("figure", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = with_sources(json.loads(args.figure.read_text()))
    args.out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()