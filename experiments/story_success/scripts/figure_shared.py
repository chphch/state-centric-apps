"""Write Figure 7's data from figure7_counts.json (scripts/shared_counts.py) and Figure 2's ticks (figure2_ticks.py).

    python3 scripts/figure_shared.py [--check]

Bars are the completed shares of each app's population; ticks follow REQUIREMENTS.md (the Figure 7 line): Original
and Ported from Figure 2's support sets on the evaluated shared stories, Built the plotted random-order median. Then
python3 ../../scripts/figures/fig_eval_stories.py redraws the figure. --check builds the data again from the committed
files and reports whether it equals the committed figure data, without writing (run.py repro-check).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))
import figure2_ticks  # noqa: E402

DATA = HERE.parents[1] / "scripts/figures/data/story_success.json"
COUNTS = HERE / "figure7_counts.json"
SHARED = HERE / "inputs/shared_stories.json"
DROPPED = ("bound", "bound_confirmed", "bound_undecided", "interval", "figure2_reference", "analysis_left_out")
# Provenance of the writers before this one (figure_data.py's aggregates, figure_bound.py's request-level bound,
# figure_success.py's reference ticks); none of it feeds the bars or ticks this file now holds.
DROPPED_TOP = ("bound_source", "figure2_reference_source", "success_aggregate_sha256")


def population_source(data: dict) -> dict:
    """The recorded evaluated-sample population (figure2_ticks.with_sources checks the file against it)."""
    if "population_source" in data:
        return data["population_source"]
    old = data["bound_source"]
    return {"path": old["population"], "sha256": old["population_sha256"]}


def build(data: dict, counts: dict, shared_raw: bytes) -> dict:
    data = copy.deepcopy(data)
    shared = json.loads(shared_raw)["apps"]
    sample = sorted(a for a, v in counts.items() if v["population"] == "sample")
    data["date"] = max(v["date"] for v in counts.values())
    data["analysis"] = "shared_stories" + ("_with_" + "_".join(sample) + "_sample" if sample else "")
    data["note"] = ("Place-checked grades on the shared story populations"
                    + (f", except {', '.join(sample)}, which keeps its earlier evaluated sample until its full "
                       "grading is in." if sample else "."))
    if sample:
        data["population_source"] = population_source(data)
    else:
        data.pop("population_source", None)
    for field in DROPPED_TOP:
        data.pop(field, None)
    # Only what this writer reads; the grade files' hashes are each app's grade_source_sha256.
    data["source_sha256"] = {"shared_stories.json": hashlib.sha256(shared_raw).hexdigest(),
                             "figure7_counts.json": hashlib.sha256(COUNTS.read_bytes()).hexdigest()}
    for app in data["apps"]:
        name, values = app["key"], counts[app["key"]]
        app["grade_source_sha256"] = values["hashes"]
        app["c2_kind"] = values.get("c2", {}).get("kind", "ported")  # redline: the new condition 2 (REQUIREMENTS §평가 1a)
        if values["population"] == "sample":
            if values["n"] != app["n"]:
                raise ValueError(f"{name}: the earlier evaluated sample changed size")
            app.pop("shared_stories", None)
        else:
            app["n"] = values["n"]
            app["shared_stories"] = shared[name]["stories"]
        n = app["n"]
        for field in DROPPED:
            app.pop(field, None)
        for index, key in enumerate(("api", "same", "random")):
            app["completed"][key] = values["completed"][index]
            app["success"][key] = values["completed"][index] / n
            app["graded"][key] = n
    return figure2_ticks.with_sources(data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="compare with the committed figure data; write nothing")
    a = ap.parse_args()
    current = json.loads(DATA.read_text())
    result = build(current, json.loads(COUNTS.read_text()), SHARED.read_bytes())
    if a.check:
        same = result == current
        print(f"{'ok' if same else 'DIFFERS'}: {DATA.relative_to(HERE.parents[1])} from figure7_counts.json")
        return 0 if same else 1
    DATA.write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {DATA.relative_to(HERE.parents[1])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
