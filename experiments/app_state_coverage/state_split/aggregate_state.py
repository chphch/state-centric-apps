"""Shares of agent functions inside the app-state boundary, from final.tsv and adjudicated.tsv.

Run: python3 aggregate_state.py   (from this folder)
"""
import csv
import pathlib
from collections import Counter, defaultdict

HERE = pathlib.Path(__file__).resolve().parent
KINDS = ["all", "records", "device", "playback", "comms", "outside", "other"]


def main():
    final = [r for r in csv.DictReader(open(HERE.parent / "final.tsv"), delimiter="\t") if r["label"] != "N"]
    split = {(r["row_idx"], r["function"]): r for r in csv.DictReader(open(HERE / "adjudicated.tsv"), delimiter="\t")}
    for variant in ("final", "follows"):
        by = defaultdict(Counter)
        for r in final:
            if r["label"] in ("R", "W"):
                z = "rw"
            elif (r["row_idx"], r["function"]) in split:
                z = split[(r["row_idx"], r["function"])][variant]
            else:
                z = "OUT"  # U and C stay outside the boundary
            by["all"][z] += 1
            by[r["app_kind"]][z] += 1
        print(f"== {variant}")
        for k in KINDS:
            c = by[k]
            n = sum(c.values())
            print(f"{k:9} n={n:3}  stored {c['rw'] / n:4.0%}  +runtime {(c['rw'] + c['AR']) / n:4.0%}  "
                  f"+OS {(c['rw'] + c['AR'] + c['OS']) / n:4.0%}  (rw={c['rw']} AR={c['AR']} OS={c['OS']})")


if __name__ == "__main__":
    main()
