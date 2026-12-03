"""The stories the new condition 2's developer seat receives (../../../REQUIREMENTS.md §평가 1a, @user 2026-12-04): for
each app, every story that Figure 2's red line counts as supported at the measured release (../inputs/median_order.json),
so that the app built from them supports the stories of the condition's tick. Those are the stories the red line has
taken by then (supported by that release's API or an earlier measured release's) and the ones the state those stories
need on the latest version also serves (trajectory.json steps[].exoapp_grow counts them). Taken stories come first in
the API's order, then the others by id, under new ids s001, s002, ... as in condition3_stories.py: the developer seat
sees only the story sentences and the first-release port (principle 2), and map.json, which ties each new id back to
story_support's id, stays with the experiment.

    python3 -I experiments/story_success/scripts/condition2_stories.py

Reads story_support at the commit HEAD has (its trajectory module and stories.jsonl), and checks that the count equals
the red line's value at that release. Writes experiments/story_success/inputs/condition2/<app>/stories.md and map.json.
Standard library only.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
INPUTS = REPO / "experiments" / "story_success" / "inputs"
sys.path.insert(0, str(REPO / "experiments" / "story_support" / "scripts"))

import trajectory as tj  # noqa: E402


def main() -> int:
    median = json.loads((INPUTS / "median_order.json").read_text())
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    for app, entry in median["apps"].items():
        s_ = tj.setup(app)
        tags = [v["tag"] for v in s_["rels"]]
        i = tags.index(entry["half_way_release"])
        api, allb, need, stories = s_["api"], s_["implemented_brings"], s_["need"], s_["stories"]
        ok = lambda v, s: bool(v.get(s, {}).get("supported"))
        taken = {s for s in allb if any(ok(api["support"].get(t, {}), s) for t in tags[:i + 1])}
        state = frozenset().union(*(allb[s] for s in taken))
        supported = [s for s in stories if s in taken or need[s] <= state]
        step = json.loads((s_["d"] / "trajectory.json").read_text())["steps"][i]
        if len(supported) != step["exoapp_grow"]:
            raise SystemExit(f"{app}: {len(supported)} stories, but the red line counts {step['exoapp_grow']}")
        first = [s for s in s_["real"] if s in taken and s in supported]
        order = first + sorted(s for s in supported if s not in set(first))
        rows = {r["sid"]: " ".join(r["story"].split()) for r in tj.st.read_jsonl(s_["d"] / "stories.jsonl")}
        out = INPUTS / "condition2" / app
        out.mkdir(parents=True, exist_ok=True)
        ids = {f"s{k:03d}": sid for k, sid in enumerate(order, start=1)}
        (out / "stories.md").write_text("".join(f"- {new}: {rows[sid]}\n" for new, sid in ids.items()))
        (out / "map.json").write_text(json.dumps({"story_support_commit": commit, "release": entry["half_way_release"],
                                                  "taken": len(first), "also_served": len(order) - len(first),
                                                  "ids": ids}, indent=1) + "\n")
        print(f"{app}: {len(ids)} stories ({len(first)} taken, {len(order) - len(first)} served by their state) "
              f"-> {(out / 'stories.md').relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
