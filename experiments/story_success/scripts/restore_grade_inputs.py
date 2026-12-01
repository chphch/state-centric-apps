"""Restore missing input links after grades from different starts were merged.

    python3 -I scripts/restore_grade_inputs.py --destination DIR --source DIR [--source DIR ...]

Each missing run must have an identical grade in a source folder, a recorded run,
and a conversation at the grade's recorded relative path. Validate every row before
creating links; never replace an existing run or change a grade. The provenance file
records the source grade hashes and the restored run and record hashes.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(folder: Path) -> dict:
    result = {}
    for line in (folder / "grades.jsonl").read_text().splitlines():
        row = json.loads(line)
        key = row["cid"], row["seed"]
        if key in result:
            raise ValueError(f"{folder}: duplicate grade {key}")
        result[key] = row
    return result


def restore(destination: Path, sources: list[Path]) -> dict:
    with (destination / ".input-links.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        grades = rows(destination)
        source_rows = [(folder, rows(folder)) for folder in sources]
        planned = []
        for key, row in grades.items():
            relative = Path(row["paths"]["conversation"])
            if relative.parts != (row["cid"], f"seed{row['seed']}", "run.json"):
                raise ValueError(f"{key}: unexpected conversation path {relative}")
            link = destination / "input" / relative.parent
            if (link / "run.json").is_file() and (link / "record.json").is_file():
                continue
            if link.exists() or link.is_symlink():
                raise ValueError(f"{link}: incomplete existing input; refusing to replace it")
            candidates = []
            for folder, original in source_rows:
                run = folder / "input" / relative.parent
                if original.get(key) == row and (run / "run.json").is_file() and (run / "record.json").is_file():
                    candidates.append(run.resolve())
            if not candidates or len(set(candidates)) != 1:
                raise ValueError(f"{key}: need one recorded source with an identical grade; found {candidates}")
            planned.append((link, candidates[0]))
        provenance_path = destination / "restored_inputs.json"
        provenance = json.loads(provenance_path.read_text()) if provenance_path.exists() else {"links": {}}
        provenance.update({"grades_sha256": digest(destination / "grades.jsonl"),
                           "source_grades_sha256": {str(p / "grades.jsonl"): digest(p / "grades.jsonl") for p in sources}})
        for link, source in planned:
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(source, target_is_directory=True)
            provenance["links"][str(link.relative_to(destination))] = {
                "source": str(source), "run_sha256": digest(source / "run.json"),
                "record_sha256": digest(source / "record.json")}
        temporary = provenance_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(provenance, indent=1) + "\n")
        temporary.replace(provenance_path)
        return {"grades": len(grades), "restored_now": len(planned), "provenance": str(provenance_path)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--source", type=Path, action="append", required=True)
    args = parser.parse_args()
    print(json.dumps(restore(args.destination, args.source)))