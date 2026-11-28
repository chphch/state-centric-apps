"""Three things done with grading files (grade.py's grades.jsonl: one record per run, keyed by request, arm and seed).
Standard library only.

    python3 grade_files.py same <first> <second> [--arm ARM ...]
        Whether <second> holds the records of <first> and no others, each equal in every field, over the given arms
        in both files when --arm is given: a regrade's control (regrade_fixed.py with REGRADE_NO_RULES=1) against the
        grading it repeats. Prints the counts and the first runs that differ with their fields; exits 1 when anything differs.
    python3 grade_files.py merge <folder> --take ARM=FILE [--take ARM=FILE ...]
        One <folder>/grades.jsonl from each named arm's records in its file, written by grade.write_grades in the
        order a grading of one folder holding every arm writes them (arm, request, seed). Stops when a file has no
        record of its arm or two files give the same run. For a measurement whose arms were graded apart (one ran
        anew, the other's runs are an earlier measurement's), so that the frozen aggregation reads both.
    python3 grade_files.py code-only <folder> <out>
        <out>/grades.jsonl: <folder>'s records with every verdict set to its code_verdict, and <folder>'s COMMIT, so
        that the same aggregation gives the numbers code alone gives; an answer code could not read counts as not
        correct (../../REQUIREMENTS.md §평가, principle 4).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import grade  # write_grades

Key = tuple[str, str, int]


def records(path: Path) -> dict[Key, dict[str, Any]]:
    out: dict[Key, dict[str, Any]] = {}
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            key = (r["cid"], r["arm"], r["seed"])
            if key in out:
                raise SystemExit(f"{path}: {key} is graded twice")
            out[key] = r
    return out


def same(first: Path, second: Path, arms: list[str]) -> int:
    a, b = records(first), records(second)
    if arms:
        a, b = ({k: r for k, r in x.items() if k[1] in arms} for x in (a, b))
    missing, extra = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    differ = {k: sorted(f for f in set(a[k]) | set(b[k]) if a[k].get(f) != b[k].get(f))
              for k in sorted(set(a) & set(b)) if a[k] != b[k]}
    print(f"{first}{' (' + ', '.join(arms) + ')' if arms else ''}: {len(a)} runs; {second}: {len(b)} runs; "
          f"{len(a) - len(missing) - len(differ)} equal in every field, {len(differ)} differ, {len(missing)} missing, "
          f"{len(extra)} extra")
    for k, fields in list(differ.items())[:20]:
        print(f"  differ {k}: {', '.join(fields)}")
    for k in missing[:10]:
        print(f"  missing {k}")
    for k in extra[:10]:
        print(f"  extra {k}")
    return 1 if missing or extra or differ else 0


def merge(folder: Path, takes: list[str]) -> None:
    got: dict[Key, dict[str, Any]] = {}
    for take in takes:
        arm, _, file = take.partition("=")
        if not arm or not file:
            raise SystemExit(f"--take {take!r}: give ARM=FILE")
        mine = {k: r for k, r in records(Path(file)).items() if k[1] == arm}
        if not mine:
            raise SystemExit(f"{file} has no record of arm {arm}")
        twice = sorted(set(mine) & set(got))
        if twice:
            raise SystemExit(f"{len(twice)} runs are given twice, the first {twice[0]}")
        got.update(mine)
    folder.mkdir(parents=True, exist_ok=True)
    grade.write_grades(folder, [got[k] for k in sorted(got, key=lambda k: (k[1], k[0], k[2]))])


def code_only(folder: Path, out: Path) -> None:
    rows = list(records(folder / "grades.jsonl").values())
    changed = sum(r["verdict"] != r["code_verdict"] for r in rows)
    out.mkdir(parents=True, exist_ok=True)
    if (folder / "COMMIT").exists():
        (out / "COMMIT").write_text((folder / "COMMIT").read_text())
    grade.write_grades(out, [{**r, "verdict": r["code_verdict"]} for r in rows])
    print(f"{changed} verdicts set back to code's")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("same")
    s.add_argument("first", type=Path)
    s.add_argument("second", type=Path)
    s.add_argument("--arm", action="append", default=[])
    m = sub.add_parser("merge")
    m.add_argument("folder", type=Path)
    m.add_argument("--take", action="append", required=True, help="ARM=FILE")
    c = sub.add_parser("code-only")
    c.add_argument("folder", type=Path)
    c.add_argument("out", type=Path)
    a = ap.parse_args()
    if a.command == "same":
        sys.exit(same(a.first, a.second, a.arm))
    if a.command == "merge":
        merge(a.folder, a.take)
    else:
        code_only(a.folder, a.out)


if __name__ == "__main__":
    main()
