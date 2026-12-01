"""Replay a documented resolution path without overwriting the experiment or earlier oracle attempts.

Run on casablanca from committed code. The new attempts use oracle.py's unchanged runners and grading,
with the auditor's concrete path added to the existing expected-outcome guidance. Prepared instances are
reused; each runner still copies the initial state. Nothing tears down or changes the original evidence.
"""
from __future__ import annotations

import argparse
import fcntl
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--only", nargs="+", help="app/condition/request identities to replay")
    args = p.parse_args()
    original = oracle.root()
    output = args.out.resolve()
    if output == original.resolve() or original.resolve().is_relative_to(output):
        p.error("replays need a separate output directory")
    output.mkdir(parents=True, exist_ok=True)
    run_lock = (output / ".resolution.lock").open("a")
    fcntl.flock(run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    plan = json.loads(args.plan.read_text())
    shutil.copy2(args.plan, output / "PLAN.json")
    standard_second = oracle.SECOND
    identities = {f"{r['app']}/{r['cond']}/{r['cid']}" for r in plan["cases"]}
    if args.only and not set(args.only) <= identities:
        p.error("--only contains a request absent from the replay plan")
    for row in plan["cases"]:
        app, cond, cid = row["app"], row["cond"], row["cid"]
        if args.only and f"{app}/{cond}/{cid}" not in args.only:
            continue
        destination = output / app / cond
        destination.mkdir(parents=True, exist_ok=True)
        source = original / app / cond
        for name in ("prepared.json", "functions.json"):
            if (source / name).exists():
                shutil.copy2(source / name, destination / name)
        (destination / "a2").mkdir(exist_ok=True)
        metadata = [source / "a2" / "pool.json", *(source / "a2").glob("start.*.tables.json")]
        for path in metadata:
            if path.exists():
                shutil.copy2(path, destination / "a2" / path.name)
        if cond == "c1":
            pool = json.loads((destination / "a2" / "pool.json").read_text())
            if not (destination / "a2" / f"start.{pool['template']}.tables.json").is_file():
                raise SystemExit("original API pool's initial-state hashes are missing")
            # The instances and template are shared with the original oracle: reuse its lock inodes too.
            for name in [".copy.lock", *(f".lease.{inst['name']}.lock" for inst in pool["instances"])]:
                target = source / "a2" / name
                target.touch(exist_ok=True)
                link = destination / "a2" / name
                if not link.exists():
                    link.symlink_to(target)
                elif link.resolve() != target.resolve():
                    raise SystemExit(f"replay must reuse the original pool lock: {name}")
        if (source / "a1").exists() and not (destination / "a1").exists():
            (destination / "a1").symlink_to(source / "a1", target_is_directory=True)
        oracle.root = lambda: output
        oracle.SECOND = standard_second + "\n\nAn independent audit proposes this concrete path; verify its facts through your tools:\n" + row["path"]
        print(f"REPLAY {app}/{cond}/{cid}", flush=True)
        result = oracle.attempt_unit(app, cond, cid, 2)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if result.get("error"):
            raise SystemExit(f"replay failed: {result['error']}")
        oracle.grade(app, cond, 2)
        oracle.computed(app, cond)
    print("All resolution replays have finished; inspect their grades and computed judgments.", flush=True)
    run_lock.close()


if __name__ == "__main__":
    main()