"""Shares of the counted functions by Google Play category, for the scope of the paper's design goals (Section 3.1).

Each function falls in one of four groups: state (R, W, and the E/X functions that
state_split's follows reading counts as the app's runtime state), external (the
operating system or device, and other services or people), special (C, a
computation of the app's own) and screen (U). Run from anywhere: python3 aggregate_category.py
"""
import collections
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent

NAMED = ("Productivity", "Finance", "Education", "Health & Fitness")
GROUPS = ("state", "external", "special", "screen")


def read_tsv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def group_of(row, follows):
    label = row["label"]
    if label in ("R", "W"):
        return "state"
    if label == "U":
        return "screen"
    if label == "C":
        return "special"
    return "state" if follows[(row["row_idx"], row["function"])] == "AR" else "external"


def line(name, counts, n_apps):
    n = sum(counts.values())
    shares = "  ".join(f"{g} {100 * counts[g] / n:5.1f}%" for g in GROUPS)
    return f"{name:18s} apps {n_apps:2d}  functions {n:3d}  {shares}"


def main():
    category = {r["repo"]: r["play_category"] for r in read_tsv(HERE / "play_category.tsv")}
    follows = {(r["row_idx"], r["function"]): r["follows"]
               for r in read_tsv(HERE / "state_split/adjudicated.tsv")}
    rows = [r for r in read_tsv(HERE / "final.tsv") if r["label"] != "N"]
    missing = {r["repo"] for r in rows} - set(category)
    if missing:
        raise SystemExit(f"apps without a category: {sorted(missing)}")

    counts = collections.defaultdict(collections.Counter)
    apps = collections.defaultdict(set)
    for r in rows:
        c = category[r["repo"]]
        counts[c][group_of(r, follows)] += 1
        apps[c].add(r["repo"])

    for c in sorted(counts, key=lambda c: -sum(counts[c].values())):
        print(line(c, counts[c], len(apps[c])))
    named = collections.Counter()
    for c in NAMED:
        named.update(counts[c])
    print(line("named four", named, sum(len(apps[c]) for c in NAMED)))
    total = collections.Counter()
    for c in counts:
        total.update(counts[c])
    print(line("all", total, len({r["repo"] for r in rows})))


if __name__ == "__main__":
    main()
