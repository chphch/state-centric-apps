"""Figure 7's counts on the shared story population, from the final graded folders (run on casablanca).

    python3 -I scripts/shared_counts.py > figure7_counts.json

For each app and condition: the stories completed among the app's population, the successes outside Figure 2's
support sets, the code-only and reader counts, and the paired counts the evaluation text quotes (Ported losses and
gains, Built gains, those classified no_place, Built failures with a cause other than no_place). Every grade file read
is hashed. The population is inputs/shared_stories.json's stories, except an app in SAMPLE, which keeps the kept
stories of its earlier evaluated sample (inputs/feasibility_population.json) until its full grading is in.
Grades: runs/<app>-<cond>-<DATES[app]>/grades.jsonl after the place reader (story_grade.py place); ListenBrainz
condition 1 is graded in two cohorts (old and new start snapshots), read from both; causes from the merged folder.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DATES = {"immich": "20261203", "listenbrainz": "20261202", "wger": "20261202", "tasksorg": "20261201",
         "zotero": "20261201", "joplin": "20261201"}
# The apps whose condition 2 is the red-line app (../../../REQUIREMENTS.md §평가 1a): its grades are of that date,
# and its tick's set is the stories it was built from (inputs/condition2/<app>/map.json) and the others judged
# supported on its State catalog (inputs/figure2_bound.json sets.redline, feasible.py redline).
# The other apps' condition 2 is still the port (c2p) until theirs is graded.
REDLINE = {"tasksorg": "20261204", "zotero": "20261204", "wger": "20261204b"}
SAMPLE: set[str] = set()
SPLIT = {("listenbrainz", "c1"): ("old", "new")}
CONDS = (("c1", "api"), ("c2", "same"), ("c3", "random"))


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def population(root: Path, app: str, shared: dict) -> dict[str, str]:
    """The app's cid -> sid of the stories Figure 7 draws."""
    if app not in SAMPLE:
        return {cid: sid for sid, cid in shared[app]["stories"].items()}
    kept = set(json.loads((HERE / "inputs/feasibility_population.json").read_text())["apps"][app]["kept"])
    return {r["cid"]: r["sid"] for r in read_jsonl(root / app / "requests/request_set.jsonl")
            if r["sid"] in kept and not r.get("excluded")}


def redline_set(app: str) -> set[str]:
    """The red-line condition 2's tick set: the stories the app was built from and the others judged supported on its
    State catalog (inputs/figure2_bound.json sets.redline, written by feasible.py redline and bound)."""
    sets = json.loads((HERE / "inputs" / "figure2_bound.json").read_text())["apps"][app]["sets"]
    if "redline" not in sets:
        raise ValueError(f"{app}: figure2_bound.json has no red-line set; run feasible.py redline and bound")
    return set(sets["redline"])


def count(root: Path) -> dict:
    runs = root / "runs"
    shared = json.loads((HERE / "inputs/shared_stories.json").read_text())["apps"]
    support = json.loads((HERE / "inputs/figure2_bound.json").read_text())["apps"]
    budgets = json.loads((HERE / "inputs/median_order.json").read_text())["apps"]
    output = {}
    for app in shared:
        mapping = population(root, app, shared)
        counts, outside, hashes, codes, reads, successes, causes = [], [], {}, [], [], [], []
        for cond, key in CONDS:
            folder = runs / f"{app}-{cond}-{REDLINE[app] if cond == 'c2' and app in REDLINE else DATES[app]}"
            paths = [Path(f"{folder}{s}") / "grades.jsonl" for s in SPLIT.get((app, cond), ("",))]
            causes.append({mapping[r["cid"]]: r["final"] for r in read_jsonl(folder / "causes.jsonl")
                           if r["cid"] in mapping})
            seen, success = set(), set()
            code_only = readers = 0
            for file in paths:
                hashes[str(file.relative_to(runs))] = hashlib.sha256(file.read_bytes()).hexdigest()
                for row in read_jsonl(file):
                    cid = row["cid"]
                    if cid not in mapping:
                        continue
                    if cid in seen or row["seed"] != 100 or row["sid"] != mapping[cid] or row["decided_by"] == "pending":
                        raise ValueError(f"{file}: invalid grade {cid}")
                    seen.add(cid)
                    code_only += row["code_verdict"] == "correct"
                    readers += row["decided_by"] != "code"
                    if row["verdict"] == "correct":
                        success.add(row["sid"])
            if seen != mapping.keys():
                raise ValueError(f"{app}/{cond}: missing grades: {sorted(mapping.keys() - seen)[:5]}")
            counts.append(len(success))
            successes.append(success)
            outside.append(len(success - redline_set(app) if cond == "c2" and app in REDLINE
                               else success - set(support[app]["sets"][key])))
            codes.append(code_only)
            reads.append(readers)
        api, ported, built = successes
        no_place = {sid for sid in built - api if causes[0][sid] == "no_place"}
        failed = set(mapping.values()) - built
        output[app] = {
            "population": "sample" if app in SAMPLE else "shared", "date": DATES[app],
            "c2": {"kind": "redline", "date": REDLINE[app]} if app in REDLINE else {"kind": "ported", "date": DATES[app]},
            "n": len(mapping), "completed": counts, "outside": outside, "hashes": hashes,
            "code_only": codes, "readers": reads, "ported_losses": len(api - ported),
            "ported_gains": len(ported - api),
            "ported_gains_outside": len((ported - api) - set(support[app]["sets"]["api"])),
            "built_gains": len(built - api),
            "built_gains_outside": len((built - api) - set(support[app]["sets"]["api"])),
            "built_gains_no_place": len(no_place),
            "no_place_not_built_from": len(no_place - set(budgets[app]["stories"])),
            "built_failed_with_state": sum(causes[2][sid] not in ("no_place", "disputed") for sid in failed)}
    return output


if __name__ == "__main__":
    print(json.dumps(count(Path(os.environ["STORY_SUCCESS_OUT"]))))
