"""What the model calls of one app's request materials cost, by step, from the calls' recorded cost (the CLI's
total_cost_usd, which ../../shared/eval/llm.py keeps as cost_usd), and the projection of a pilot to every story.

    python3 -I scripts/cost.py <app> [<app> ...]     # reads OUT/<app>/ (env.py)

Where each step keeps a call's cost: one row per call in facts/calls.jsonl and in each check/*_calls.jsonl
(gradable, readings, either-or reading); one call per row of step 6's check/written, settled and reviewed (its
"meta"); per try in requests/tries.jsonl (the drafting calls in "meta", the story check in "check_meta"); one call
per row of requests/outside_review.jsonl. Step 6's runs.jsonl only sums its own rows and is not read. The projection
scales the request steps' cost per pilot story to the app's stories; the facts table is already made for every
story. Standard library only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env  # noqa: E402

HERE = Path(__file__).resolve().parents[1]


def rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def step_of(rel: str) -> str:
    if rel.startswith("facts/"):
        return "facts"
    if rel == "requests/tries.jsonl":
        return "draft + story check"
    if rel.startswith("requests/s6/check/either_or"):
        return "either-or reading"
    if rel.startswith("requests/s6/"):
        return "expected (step 6)"
    if rel == "requests/outside_review.jsonl":
        return "outside review"
    if "gradable" in rel:
        return "gradable"
    if "readings" in rel:
        return "two readings"
    return rel


def costs(app: str) -> dict[str, list[float]]:
    """{step: [dollars, calls]} for one app."""
    out: dict[str, list[float]] = {}
    root = env.app_out(app)
    for path in sorted(root.rglob("*.jsonl")):
        rel = str(path.relative_to(root))
        if path.name == "runs.jsonl":
            continue
        dollars = calls = 0.0
        for r in rows(path):
            if path.name.endswith("calls.jsonl"):
                dollars += r.get("cost_usd") or 0
                calls += 1
                continue
            for key in ("meta", "check_meta"):
                m = r.get(key)
                if isinstance(m, dict) and m.get("cost_usd") is not None:
                    dollars += m["cost_usd"]
                    calls += m.get("calls", 1) if key == "meta" else 1
        if calls:
            got = out.setdefault(step_of(rel), [0.0, 0])
            got[0] += dollars
            got[1] += calls
    return out


def main() -> None:
    total = {"facts": 0.0, "requests": 0.0, "projected": 0.0}
    for app in sys.argv[1:]:
        info = json.loads((HERE / "apps" / app / "stories.json").read_text())
        pilot = json.loads((HERE / "apps" / app / "pilot.json").read_text())
        by_step = costs(app)
        facts = by_step.get("facts", [0.0, 0])[0]
        req = sum(v[0] for k, v in by_step.items() if k != "facts")
        projected = facts + req / pilot["size"] * info["stories"]
        print(f"{app}: {info['stories']} stories, pilot {pilot['size']}")
        for k, (d, c) in sorted(by_step.items()):
            print(f"  {k:<22} ${d:8.2f}  {int(c):5d} calls")
        print(f"  request steps per pilot story ${req / pilot['size']:.3f}; "
              f"all {info['stories']} stories with the facts ${projected:.0f}")
        total["facts"] += facts
        total["requests"] += req
        total["projected"] += projected
    print(f"total: facts ${total['facts']:.2f}, pilot requests ${total['requests']:.2f}, "
          f"projected for every story ${total['projected']:.0f} "
          f"(≈ {total['projected'] / 25:.0f}–{total['projected'] / 22:.0f} points of one Ultra week at $22–25 a point)")


if __name__ == "__main__":
    main()
