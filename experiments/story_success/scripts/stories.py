"""The stories of one app (README.md §story) and the pilot drawn from them.

    python3 -I scripts/stories.py <app>     # writes apps/<app>/stories.jsonl, stories.json and pilot.json

The stories are the trajectory's: the stories ../story_support/scripts/trajectory.py counts for the app, listed in
its trajectory.json ("real_order"), that is the S stories that mark some state and every X story, less those the
latest measured release's API does not support and those the first one's already does. Each row keeps what
../../extended_app_success/scripts/stories.py kept (n, sid, fid, release, class, story, and the feature's title and
what the user can now do) and nothing else: not the feature's API operations or evidence, not the state marks
(principle 2). Each story gets a number n (1, 2, ...) in ../story_support/'s order of stories.jsonl.

Everything is read from ../story_support/ as committed at HEAD (git show), whatever the working tree holds, and
stories.json records that commit and the sha256 of each file read, with the counts and the app's stated purpose
(../story_support/inputs/apps.json "about"), which the facts writer reads from here.

The pilot (pilot.json) is PILOT stories drawn with the seed "<PILOT_SEED>-<app>", each from a different feature: as
many X stories as their share of the app's stories gives (at least one when the app has X stories), the rest S.
Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
SUPPORT = "experiments/story_support"
PILOT = 15
PILOT_SEED = 20261127


def head(path: str) -> tuple[bytes, str]:
    """A file as HEAD holds it, and the commit HEAD is."""
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    data = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True,
                          check=True).stdout
    return data, commit


def jsonl(data: bytes) -> list[dict]:
    return [json.loads(line) for line in data.decode().splitlines() if line.strip()]


def select(app: str) -> tuple[list[dict], dict]:
    read, commit = {}, None
    for name in ("stories.jsonl", "features.jsonl", "trajectory.json"):
        data, commit = head(f"{SUPPORT}/apps/{app}/api_set/{name}")
        read[name] = data
    apps, _ = head(f"{SUPPORT}/inputs/apps.json")
    last: dict[str, dict] = {}
    for row in jsonl(read["stories.jsonl"]):
        last[row["sid"]] = row  # the last attempt of each story is the one ../story_support/ kept
    features = {f["fid"]: f for f in jsonl(read["features.jsonl"])}
    trajectory = json.loads(read["trajectory.json"])
    taken_ids = set(trajectory["real_order"])
    if len(taken_ids) != trajectory["n"]:
        raise SystemExit(f"{app}: trajectory.json lists {len(taken_ids)} stories, not its n = {trajectory['n']}")
    taken = []
    for sid, row in last.items():
        if sid not in taken_ids:
            continue
        f = features[row["fid"]]
        taken.append({"n": len(taken) + 1, "sid": sid, "fid": row["fid"], "release": row["release"],
                      "class": row["class"], "story": row["story"],
                      "feature": {"title": f["title"], "user_can_now": f["user_can_now"]}})
    classes = Counter(s["class"] for s in taken)
    if len(taken) != trajectory["n"] or classes["S"] != trajectory["n_s"] or classes["X"] != trajectory["n_x"]:
        raise SystemExit(f"{app}: {len(taken)} stories {dict(classes)}, not the trajectory's {trajectory['n']} "
                         f"(S {trajectory['n_s']}, X {trajectory['n_x']})")
    info = {"app": app, "stories": len(taken), "S": classes["S"], "X": classes["X"],
            "features": len({s["fid"] for s in taken}), "about": json.loads(apps)[app]["about"],
            "source": {"commit": commit, "files": {
                f"{SUPPORT}/apps/{app}/api_set/{n}": hashlib.sha256(d).hexdigest() for n, d in read.items()} | {
                f"{SUPPORT}/inputs/apps.json": hashlib.sha256(apps).hexdigest()}}}
    return taken, info


def pilot(app: str, taken: list[dict]) -> dict:
    rng = random.Random(f"{PILOT_SEED}-{app}")
    xs = [s for s in taken if s["class"] == "X"]
    n_x = max(1, round(PILOT * len(xs) / len(taken))) if xs else 0
    picked, used = [], set()
    for cls, k in (("X", n_x), ("S", PILOT - n_x)):
        pool = [s for s in taken if s["class"] == cls]
        rng.shuffle(pool)
        for s in pool:
            if len([p for p in picked if p["class"] == cls]) == k:
                break
            if s["fid"] not in used:
                picked.append(s)
                used.add(s["fid"])
    if len(picked) != PILOT:
        raise SystemExit(f"{app}: drew {len(picked)} pilot stories from different features, not {PILOT}")
    return {"seed": f"{PILOT_SEED}-{app}", "size": PILOT, "x": n_x,
            "n": sorted(s["n"] for s in picked), "sid": [s["sid"] for s in sorted(picked, key=lambda s: s["n"])]}


def main() -> None:
    app = sys.argv[1]
    taken, info = select(app)
    out = HERE / "apps" / app
    out.mkdir(parents=True, exist_ok=True)
    (out / "stories.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in taken))
    (out / "stories.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    p = pilot(app, taken)
    (out / "pilot.json").write_text(json.dumps(p, indent=1) + "\n")
    print(f"{app}: {info['stories']} stories (S {info['S']}, X {info['X']}) from {info['features']} features; "
          f"pilot {p['n']} ({p['x']} X)")


if __name__ == "__main__":
    main()
