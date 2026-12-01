"""What grading on casablanca needs beside a measured phase that is still running (../README.md §채점, §결과): the
recorded runs to grade and a start database to grade them against that the phase does not copy from. It changes no
grading rule: the grading itself is run.py's grade-<app>-<cond> stage (story_grade.py, causes.py) pointed at what
this writes.

    python3 -I scripts/grade_casa.py prepare --app A --cond c1|c2|c3 --tag TAG --date D [--only-cids F | --skip-cids F]
                                             [--start-db DB]
    python3 -I scripts/grade_casa.py drop    --app A --cond c1|c2|c3 --date D

prepare writes, under $STORY_SUCCESS_OUT/runs/<app>-<cond>-<date>/ (README §결과's folder):
  - input/<cid>/seed<n>: a link to each run of runs/<tag>/<app>/<cond>/ that the driver recorded (its folder holds
    record.json, which the driver writes last; harness/driver.py), for the plan's seed (analysis.json). A run still
    under way or one the driver will start again is not linked, and is counted in grading.json.
  - the grading copy of the condition's start database, ss_<app>_<cond>_grade<date>, in the condition's own
    PostgreSQL: copied from the start database the runs copy (condition 1: the API pool's template) under the runs'
    own copy lock (harness/common.py copy_lock, the lock file of runs/<tag>/<app>/<cond>/), so neither waits on a
    session of the other's, with what a copy lacks (runtime_tester.prepare_copy, as checks.py's grade copy has it);
    every table's hash is compared with the start hashes the runs' end states were captured against
    (runs/<tag>/<app>/<cond>/start.<db>.tables.json), and a difference stops it.
  - grading.json: the commit, the source folder, the copy and the schemas to pass story_grade.py, the counts.
The superuser's conninfo for --admin goes to ~/.ss-grade/<app>-<cond>.conninfo (mode 600), not beside the outputs.
--only-cids / --skip-cids (a file, one cid a line) link only those requests' runs, or all but those: runs of one tag
that started from different start databases are graded in separate folders, each against its own start. --start-db
copies the grading database from DB instead of the start the condition's manifest names now, for runs whose start has
since been frozen again; the hash comparison with the start the runs captured is the same, so DB must equal it.
drop removes the copy. Standard library and psycopg (casablanca's python3).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pgapp  # noqa: E402  (sets the import path: the harness, the app builder)
import env  # noqa: E402

import capture  # noqa: E402  (../harness/capture.py)
import common  # noqa: E402  (../harness/common.py: copy_lock)

HERE = Path(__file__).resolve().parents[1]
SEEDS = tuple(json.loads((HERE / "analysis.json").read_text(encoding="utf-8"))["seeds"])
POOL_RELEASE = {"tasksorg": "8.7.1", "wger": "2.0", "immich": "1.105.1", "listenbrainz": "v-2022-03-16.0",
                "zotero": "3.0.8"}  # ../harness/pools.py
SECRETS = Path.home() / ".ss-grade"


def commit() -> str:
    f = HERE.parents[1] / "COMMIT"  # a deployed copy (casa.py) has no .git
    return f.read_text(encoding="utf-8").strip() if f.exists() else "unknown"


def where(app: str, cond: str) -> tuple[object, str, str, list[str] | None]:
    """The condition's cluster, the start database its runs copy, the schemas, and the users a copy is prepared for
    (None for condition 1's original app, whose copies the pool makes without prepare_copy)."""
    if cond == "c1":
        import pools  # noqa: PLC0415 - ../harness
        pool = pools.pool_for(app, POOL_RELEASE[app])
        manifest = json.loads((env.app_out(app) / "c1" / "frozen" / "manifest.json").read_text(encoding="utf-8"))
        return pool.cluster(), manifest["template"], pool.base_schema, None
    c = pgapp.Cond(app, cond)
    manifest = json.loads((env.app_out(app) / cond / "frozen" / "manifest.json").read_text(encoding="utf-8"))
    return c, manifest["start"], c.base, [c.person]


def grade_db(app: str, cond: str, date: str) -> str:
    return f"ss_{app}_{cond}_grade{date}"


def cid_file(path: Path | None) -> set[str] | None:
    return None if path is None else {x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()}


def prepare(app: str, cond: str, tag: str, date: str, only: set[str] | None = None, skip: set[str] | None = None,
            start_db: str | None = None) -> None:
    out = env.out_root() / "runs"
    src = out / tag / app / cond
    dest = out / f"{app}-{cond}-{date}"
    if not src.is_dir():
        raise SystemExit(f"{src} is not there")
    inp = dest / "input"
    inp.mkdir(parents=True, exist_ok=True)
    linked, under_way = 0, []
    for run in sorted(src.glob("*/seed*")):
        if run.parent.name.startswith(".") or run.name not in {f"seed{s}" for s in SEEDS}:
            continue
        if (only is not None and run.parent.name not in only) or (skip and run.parent.name in skip):
            continue
        if not (run / "record.json").exists():
            under_way.append(f"{run.parent.name}/{run.name}")
            continue
        link = inp / run.parent.name / run.name
        link.parent.mkdir(exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(run.resolve())
        linked += 1
    stale = [p for p in inp.glob("*/seed*") if not (p / "record.json").exists()]
    if stale:
        raise SystemExit(f"links in {inp} to runs without a record: {stale[:5]}")
    holder, start, base, users = where(app, cond)
    cluster = holder if users is None else holder.cluster
    name = grade_db(app, cond, date)
    source = start_db or start
    with common.copy_lock(src):
        if users is None:
            cluster.drop(name)
            cluster.copy(source, name)
        else:
            holder.copy(source, name, users)
    want = json.loads((src / f"start.{start}.tables.json").read_text(encoding="utf-8"))
    have = capture.table_hashes(cluster, name, base)
    differ = sorted(t for t in set(want) | set(have) if want.get(t) != have.get(t))
    if differ:
        cluster.drop(name)
        raise SystemExit(f"{name} (from {source}) differs from {start} as the runs captured it in {differ[:10]}")
    SECRETS.mkdir(mode=0o700, exist_ok=True)
    conninfo = SECRETS / f"{app}-{cond}.conninfo"
    conninfo.write_text(cluster.admin + "\n", encoding="utf-8")
    os.chmod(conninfo, 0o600)
    record = {"app": app, "cond": cond, "tag": tag, "date": date, "commit": commit(), "source": str(src),
              "start": start, **({"copied_from": start_db} if start_db else {}),
              **({"only_cids": len(only)} if only is not None else {}), **({"skip_cids": len(skip)} if skip else {}),
              "grade_db": name, "base": base, "tables": len(have), "admin_file": str(conninfo),
              "seeds": list(SEEDS), "recorded_runs_linked": linked, "not_recorded": under_way}
    (dest / "grading.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k != "not_recorded"} | {"not_recorded": len(under_way)}))


def drop(app: str, cond: str, date: str) -> None:
    holder, _, _, users = where(app, cond)
    cluster = holder if users is None else holder.cluster
    cluster.drop(grade_db(app, cond, date))
    print(f"dropped {grade_db(app, cond, date)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("prepare", "drop"))
    ap.add_argument("--app", required=True, choices=env.APPS)
    ap.add_argument("--cond", required=True, choices=("c1", "c2", "c3"))
    ap.add_argument("--tag", default="e2wger")
    ap.add_argument("--date", required=True)
    ap.add_argument("--only-cids", type=Path)
    ap.add_argument("--skip-cids", type=Path)
    ap.add_argument("--start-db")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare(a.app, a.cond, a.tag, a.date, cid_file(a.only_cids), cid_file(a.skip_cids), a.start_db)
    else:
        drop(a.app, a.cond, a.date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
