"""The stories this experiment takes for one app (README.md §story): the S stories that ../story_support/ marked with
at least one column of the last release's state schema, and every X story. U stories and stories whose class the
three votes did not settle are left out and counted.

    python3 scripts/stories.py <app>      # writes apps/<app>/stories.jsonl and apps/<app>/stories.json (counts)

Each story gets a number n (1, 2, …) in ../story_support/'s order: the developer agent sees only the numbers, not the
release-tagged ids, so the ids do not tell it which release a story came from. Standard library only.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SUPPORT = HERE.parent / "story_support" / "apps"
SET = "api_set"  # the story set (../story_support/README.md §행: user story); the stories are SUPPORT / app / SET


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def select(app: str) -> tuple[list[dict], dict]:
    last: dict[str, dict] = {}
    for row in jsonl(SUPPORT / app / SET / "stories.jsonl"):
        last[row["sid"]] = row  # the last attempt of each story is the one ../story_support/ kept
    matrix = json.loads((SUPPORT / app / SET / "matrix.json").read_text())
    marks, missing = matrix["marks"], matrix.get("missing", {})
    features = {f["fid"]: f for f in jsonl(SUPPORT / app / SET / "features.jsonl")}

    taken, counts = [], Counter()
    for sid, row in last.items():
        cls = row["class"]
        if cls is None:
            counts["unsettled"] += 1
            continue
        if cls == "U":
            counts["U"] += 1
            continue
        if cls == "S" and not marks.get(sid):
            counts["S_unmarked"] += 1
            continue
        counts[cls] += 1
        if cls == "S" and sid in missing:
            counts["S_marked_with_missing"] += 1
        f = features[row["fid"]]
        taken.append({"n": len(taken) + 1, "sid": sid, "fid": row["fid"], "release": row["release"],
                      "class": cls, "story": row["story"],
                      "feature": {"title": f["title"], "user_can_now": f["user_can_now"]}})
    counts["taken"] = len(taken)
    counts["features"] = len({s["fid"] for s in taken})
    return taken, dict(counts)


def main() -> None:
    app = sys.argv[1]
    taken, counts = select(app)
    out = HERE / "apps" / app
    out.mkdir(parents=True, exist_ok=True)
    (out / "stories.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in taken))
    (out / "stories.json").write_text(json.dumps(counts, indent=1) + "\n")
    print(f"{app}: {counts}")


if __name__ == "__main__":
    main()
