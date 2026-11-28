"""The stories condition 3's developer seat receives (../README.md §조건 3): for each app, the first N stories of the
median order (../inputs/median_order.json) as plain story sentences, in the order they arrive, under new ids s001, s002,
... The ids story_support gave them carry the release whose API first had the story's feature and the feature's id, and
the story rows carry judgments; none of that may reach the developer seat, who sees only the stories and the
first-release port (principle 2). So the developer seat gets stories.md only, and map.json, which ties each new id back to
story_support's id for scoring, stays with the experiment.

    python3 -I experiments/story_success/scripts/condition3_stories.py

Reads story_support's stories at the commit median_order.json names, so another session's uncommitted work there does
not leak in. Writes experiments/story_success/inputs/condition3/<app>/stories.md and map.json. Standard library only.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
INPUTS = REPO / "experiments" / "story_success" / "inputs"


def main() -> int:
    median = json.loads((INPUTS / "median_order.json").read_text())
    commit = median["story_support_commit"]
    for app, entry in median["apps"].items():
        rows = subprocess.run(["git", "-C", str(REPO), "show",
                               f"{commit}:experiments/story_support/apps/{app}/api_set/stories.jsonl"],
                              capture_output=True, text=True, check=True).stdout.splitlines()
        text = {}
        for line in rows:
            if line.strip():
                r = json.loads(line)
                text[r["sid"]] = " ".join(r["story"].split())
        missing = [s for s in entry["stories"] if s not in text]
        if missing:
            raise SystemExit(f"{app}: {len(missing)} stories of the median order are not in stories.jsonl at {commit[:12]}")
        out = INPUTS / "condition3" / app
        out.mkdir(parents=True, exist_ok=True)
        ids = {f"s{k:03d}": sid for k, sid in enumerate(entry["stories"], start=1)}
        (out / "stories.md").write_text("".join(f"- {new}: {text[sid]}\n" for new, sid in ids.items()))
        (out / "map.json").write_text(json.dumps({"story_support_commit": commit, "order_index": entry["order_index"],
                                                  "ids": ids}, indent=1) + "\n")
        print(f"{app}: {len(ids)} stories -> {(out / 'stories.md').relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
