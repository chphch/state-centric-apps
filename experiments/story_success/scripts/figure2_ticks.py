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
STORY_SUPPORT = Path(__file__).resolve().parents[2] / "story_support" / "apps"


def red_line(key, release):
    """The stories Figure 2's red line counts at the release, which are condition 2's input stories
    (inputs/condition2/<app>/map.json): as many as the red line's value there (trajectory.json steps[].exoapp_grow)."""
    red = set(json.loads((INPUTS / "condition2" / key / "map.json").read_text())["ids"].values())
    steps = json.loads((STORY_SUPPORT / key / "api_set" / "trajectory.json").read_text())["steps"]
    value = next(step["exoapp_grow"] for step in steps if step["tag"] == release)
    if len(red) != value:
        raise ValueError(f"{key}: {len(red)} red-line stories, but Figure 2's red line counts {value} at {release}")
    return red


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

        api = set(row["sets"]["api"])
        if not api <= ids or len(api) != row["count"]["api"]:
            raise ValueError(f"{key}/api: Figure 2 count and support set disagree")
        # The original-stories tick, for every app: Figure 2's red-line value at the release, counted as Figure 2
        # counts it (../../../REQUIREMENTS.md §평가 1a, @user 2026-12-04 16:53).
        red = red_line(key, row["half_way_release"])
        if not red <= ids:
            raise ValueError(f"{key}: the red-line stories are not all in Figure 2's population")
        ticks = {"api": {"count": len(api & common), "stories": len(common)},
                 "same": {"count": len(red & common), "stories": len(common)}}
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
    for app in data["apps"]:
        key = app["key"]
        for name, path in ((f"condition2/{key}/map.json", INPUTS / "condition2" / key / "map.json"),
                           (f"story_support/{key}/trajectory.json", STORY_SUPPORT / key / "api_set" / "trajectory.json")):
            sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    result["figure2_tick_source"] = {
        "inputs_sha256": sources,
        "rule": "Original: Figure 2's API support at the release within the evaluated shared stories. "
                "Ported (condition 2): the stories Figure 2's red line counts at the release "
                "(inputs/condition2/<app>/map.json, as many as trajectory.json steps[].exoapp_grow). "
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