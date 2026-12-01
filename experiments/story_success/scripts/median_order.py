"""The median order of condition 3 (../README.md §조건 3): for each app, the stories the extended first-release port
receives — the first N stories of the random order whose number of supported stories after N arrivals equals the
median of story_support's 10,000 random orders, N being the stories the API implements by the half-way release.

It runs story_support's own code at one commit (default HEAD) on that commit's files, unpacked by `git archive` into
a temporary folder, so another session's uncommitted work in experiments/story_support/ does not leak in. It calls that
code's trajectory.run(app) unchanged and only catches the arguments it gives random_orders (the stories, what each
needs, the first release's state), then draws the same orders again with the same seed and keeps the first one whose
count after N arrivals is the median (../README.md §정할 것 2). It checks that its own per-arrival medians equal the
ones random_orders returns, and that N and the median equal the committed trajectory.json, and stops if not.

    python3 -I experiments/story_success/scripts/median_order.py [--commit SHA]

Writes experiments/story_success/inputs/median_order.json. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "experiments" / "story_success" / "inputs" / "median_order.json"
HALF_WAY = {"immich": "v1.105.1", "listenbrainz": "v-2022-03-16.0", "wger": "2.0",
            "tasksorg": "8.7.1", "joplin": "v1.4.10", "zotero": "3.0.8"}  # ../README.md §앱


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout.strip()


def unpack(commit: str, into: Path) -> Path:
    # story_support's scripts load ../shared/eval/llm.py by path, so that folder comes from the same commit too
    archive = subprocess.run(["git", "-C", str(REPO), "archive", commit, "experiments/story_support",
                              "experiments/shared/eval"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(into)], input=archive, check=True)
    return into / "experiments" / "story_support"


def replay(need: dict, stories: list[str], base: frozenset, orders: int, seed: int, n_at: int) -> dict:
    """The generator of trajectory.random_orders step by step (same seed, same shuffles), keeping per order its
    supported count after each arrival; returns the per-arrival medians, the median at n_at and the first order that
    reaches it."""
    rng = random.Random(seed)
    n = len(stories)
    idx = {s: k for k, s in enumerate(stories)}
    items = sorted({i for s in stories for i in need[s] - base})
    bringers = {i: [idx[s] for s in stories if i in need[s]] for i in items}
    own = [[i for i in need[s] if i not in base] for s in stories]
    counts = [[0] * (n + 1) for _ in range(n + 1)]
    at_n, firsts = [], []
    order = list(range(n))
    for _ in range(orders):
        rng.shuffle(order)
        pos = [0] * n
        for k, s in enumerate(order):
            pos[s] = k + 1
        t_item = {i: min(pos[s] for s in b) for i, b in bringers.items()}
        when = [max((t_item[i] for i in own[s]), default=0) for s in range(n)]
        at = [0] * (n + 1)
        for w in when:
            at[w] += 1
        y = at[0]
        for k in range(1, n + 1):
            y += at[k]
            counts[k][y] += 1
            if k == n_at:
                at_n.append(y)
        firsts.append([stories[s] for s in order[:n_at]])

    def pct(row: list[int], q: float) -> int:
        target, acc = q * orders, 0
        for y, c in enumerate(row):
            acc += c
            if acc >= target:
                return y
        return n

    medians = [pct(counts[k], .5) for k in range(1, n + 1)]
    median = medians[n_at - 1]
    pick = next(k for k, y in enumerate(at_n) if y == median)
    return {"medians": medians, "median": median, "index": pick, "stories": firsts[pick],
            "ties": sum(1 for y in at_n if y == median)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", default="HEAD", help="the story_support commit to read (default HEAD)")
    ap.add_argument("--only", nargs="+", help="draw only these apps and put them into the file as it is (the other apps' "
                                              "entries and the commit they were drawn at stay; give the commit they "
                                              "were drawn at, the file's story_support_commit)")
    a = ap.parse_args()
    commit = git("rev-parse", a.commit)
    result = {"story_support_commit": commit,
              "rule": "the first of story_support's random orders (trajectory.random_orders, its seed and count) whose "
                      "supported count after N arrivals equals the median of all of them; N = the stories the API "
                      "implements by the half-way release",
              "apps": {}}
    with tempfile.TemporaryDirectory() as tmp:
        root = unpack(commit, Path(tmp))
        sys.path.insert(0, str(root / "scripts"))
        import trajectory  # noqa: PLC0415 - the committed module, from the unpacked folder
        caught: dict = {}
        original = trajectory.random_orders

        def catching(need, stories, base):
            caught.update(need=need, stories=list(stories), base=base)
            return original(need, stories, base)

        trajectory.random_orders = catching
        for app, tag in {k: v for k, v in HALF_WAY.items() if not a.only or k in a.only}.items():
            caught.clear()
            out = trajectory.run(app)
            step = next(s for s in out["steps"] if s["tag"] == tag)
            n_at = step["x"]
            got = replay(caught["need"], caught["stories"], caught["base"], trajectory.RANDOM_ORDERS,
                         trajectory.RANDOM_SEED, n_at)
            committed = json.loads((root / "apps" / app / "api_set" / "trajectory.json").read_text())
            if got["medians"] != out["random"]["median"] or got["medians"] != committed["random"]["median"]:
                raise SystemExit(f"{app}: the replayed medians differ from random_orders' or the committed file's")
            if n_at != next(s["x"] for s in committed["steps"] if s["tag"] == tag):
                raise SystemExit(f"{app}: N differs from the committed trajectory.json")
            result["apps"][app] = {"half_way_release": tag, "stories_total": out["n"], "N": n_at,
                                   "median_supported": got["median"], "orders_at_the_median": got["ties"],
                                   "order_index": got["index"], "stories": got["stories"]}
            print(f"{app}: N={n_at} of {out['n']}, median supported {got['median']} "
                  f"({got['ties']} orders reach it), order #{got['index']}")
    if a.only:
        kept = json.loads(OUT.read_text(encoding="utf-8"))
        if kept["story_support_commit"] != commit:
            raise SystemExit(f"--only draws at the file's commit {kept['story_support_commit']}, not {commit}")
        kept["apps"].update(result["apps"])
        result = kept
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
