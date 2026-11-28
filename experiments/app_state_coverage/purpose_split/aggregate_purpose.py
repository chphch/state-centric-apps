"""Shares of the counted functions that an agent can perform through the app's state.

A function counts as covered when the original judgment labels it R or W, when the
follows reading of state_split counts it as the app's runtime state (AR), or when
this re-judgment labels it S or A. The rest are external (OS and OUT of state_split,
X here), the app's special computation (K) or the screen itself (H).
Run from anywhere: python3 aggregate_purpose.py; counts_by_category() serves the figure script
"""
import collections
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent

NAMED = ("Productivity", "Finance", "Education", "Health & Fitness")
GROUPS = ("read", "write", "runtime", "via screen", "agent computes",
          "external", "special", "screen")
COVERED = GROUPS[:5]


def read_tsv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def group_of(row, follows, purpose):
    key = (row["row_idx"], row["function"])
    label = row["label"]
    if label == "R":
        return "read"
    if label == "W":
        return "write"
    if label in ("E", "X"):
        return "runtime" if follows[key] == "AR" else "external"
    return {"S": "via screen", "A": "agent computes", "X": "external",
            "K": "special", "H": "screen"}[purpose[key]]


def line(name, counts, n_apps):
    n = sum(counts.values())
    covered = sum(counts[g] for g in COVERED)
    rest = "  ".join(f"{g} {counts[g]}" for g in GROUPS)
    share = 100 * covered / n
    return f"{name:18s} apps {n_apps:2d}  functions {n:3d}  covered {share:5.1f}%  ({rest})"


def counts_by_category():
    """Return ({category: Counter of groups}, {category: set of apps})."""
    category = {r["repo"]: r["play_category"]
                for r in read_tsv(HERE.parent / "play_category.tsv")}
    follows = {(r["row_idx"], r["function"]): r["follows"]
               for r in read_tsv(HERE.parent / "state_split" / "adjudicated.tsv")}
    purpose = {(r["row_idx"], r["function"]): r["final"]
               for r in read_tsv(HERE / "adjudicated.tsv")}
    rows = [r for r in read_tsv(HERE.parent / "final.tsv") if r["label"] != "N"]
    counts = collections.defaultdict(collections.Counter)
    apps = collections.defaultdict(set)
    for r in rows:
        c = category[r["repo"]]
        counts[c][group_of(r, follows, purpose)] += 1
        apps[c].add(r["repo"])
    return counts, apps


def main():
    counts, apps = counts_by_category()
    for c in sorted(counts, key=lambda c: -sum(counts[c].values())):
        print(line(c, counts[c], len(apps[c])))
    named = collections.Counter()
    for c in NAMED:
        named.update(counts[c])
    print(line("named four", named, sum(len(apps[c]) for c in NAMED)))
    total = collections.Counter()
    for c in counts:
        total.update(counts[c])
    print(line("all", total, sum(len(a) for a in apps.values())))


if __name__ == "__main__":
    main()
