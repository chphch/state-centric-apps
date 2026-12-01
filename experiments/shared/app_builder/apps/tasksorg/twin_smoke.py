"""Step 4's twin copies (../../runtime_tester.py) for Tasks.org 8.7.1 or 4.6.8: the cases ../../case_writer.py wrote from
the release's operations (api_operations.py), each as the call a program on the phone makes (adapter.py, on an emulator)
and as the SQL an agent sends as the same user for the same change. Run it on casablanca, after step 3's deployment
(`deploy.py apps/tasksorg/<release>/app.json up`).

    python3 -I twin_smoke.py 8.7.1|4.6.8 [--shared] [--keep] [--triage | --triage-all] [--leave-up]

It is a run of step 4 (../../runs.py) that tests the state spec and the translated rules in step 3's latest run. The
copies are made from a snapshot of the mirror (tasksorg_env.py): the app's side loads one into the emulator and dumps the
app's rows back after settle() (adapter.py), the port's side is built over another (pg.emit(create=False)). Cases are
isolated (each from the start state) unless --shared. The emulator's clock cannot be stopped, so the app's stamps
differ from the port's by the milliseconds a call takes: IGNORE names the columns the app stamps (a task's created and
modified, ...) and a twin run compares them for being set, not for their value.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2]
for p in (str(HERE), str(HERE.parent.parent), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import tasksorg_env as E  # noqa: E402
from adapter import TasksorgAPI  # noqa: E402

MOMENT = dt.datetime(2026, 10, 19, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=-7)))  # the facts' "today"
# Columns the app stamps with the device's clock, which runs on (README, Tasks.org §시계): values differ by milliseconds.
IGNORE: dict[str, set[str]] = {"tasks": {"created", "modified"}}
MATCH: dict[str, list[str]] = {}
# The app draws a new row's remoteId (a 64-bit random number, tasksorg_new_remote_id on the port's side) for each copy
# of the twin run, so the two copies' values cannot be equal: compared for being set (state spec tasks.T1).
PRESENCE: dict[str, set[str]] = {"tasks": {"remoteId"}, "tagdata": {"remoteId"}, "userActivity": {"remoteId"}}


def admin(r: E.Release, db: str = "postgres") -> str:
    return f"host=127.0.0.1 port={r.db_port} user=postgres password={E.cluster_password(r)} dbname={db}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("release", choices=sorted(E.RELEASES))
    ap.add_argument("--shared", action="store_true", help="one pair of copies for every case")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--leave-up", action="store_true")
    ap.add_argument("--triage", action="store_true")
    ap.add_argument("--triage-all", action="store_true")
    args = ap.parse_args(argv)
    if not E.ON_HOST:
        raise SystemExit("twin_smoke.py runs on casablanca (the emulator and the mirror are there)")
    import runs  # noqa: PLC0415
    import runtime_tester as RT  # noqa: PLC0415
    import case_writer  # noqa: PLC0415
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415
    from exoapp.agent_interface import DeviceAnswer  # noqa: PLC0415
    from port import Config  # noqa: PLC0415
    r = E.release(args.release)
    cfg = Config.load(HERE / r.tag / "app.json")
    user = str(r.app_json["deploy"]["users"][0])
    with cfg.open_run("step4", "twin") as run:
        three = runs.latest(cfg.name, cfg.version, "step3")
        if three is None or not (three / "schema.md").exists() or not (three / "rules.compiled.json").exists():
            raise SystemExit(f"step 3 has deployed nothing to test: run `deploy.py apps/tasksorg/{r.tag}/app.json up` first")
        schema, rules = S.load(three / "schema.md"), pg.load_rules(three / "rules.compiled.json")
        written = case_writer.load_cases(cfg.file(".cases.jsonl"), user)
        expected_file = cfg.file(".twin_expected.json")
        expected = RT.load_expected(expected_file) if expected_file.exists() else []
        agent = None
        if any(getattr(c, "request", None) for c in written):
            import test_agent  # noqa: PLC0415
            run.file("agent").mkdir(exist_ok=True)
            agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                         (three / "agent_description.md").read_text(encoding="utf-8"),
                                         device_wait=10, log_dir=run.file("agent"))
        cluster = RT.Cluster(admin(r), user_password=RT.users_password(E.cluster_password(r)))
        template = f"{r.key}_twin_tpl"
        E.psql(r, f"DROP DATABASE IF EXISTS {template} WITH (FORCE)")
        E.snapshot(r, template)
        try:
            report = RT.run_twin(written, TasksorgAPI(r.tag), cluster=cluster, template=template, schema=schema,
                                 rules=rules, base="public", owner=E.OWNER, ignore=IGNORE, presence=PRESENCE, now=MOMENT,
                                 expected=expected, device=lambda changes: DeviceAnswer(True, None), device_wait=10,
                                 keep=args.keep, prefix=f"{r.key}twin", match=MATCH, isolated=not args.shared,
                                 agent=agent)
            summary = report.summary()
            run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
            print(json.dumps(summary, indent=1, default=str)[:60000])
            firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
            if firsts:
                print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                if args.triage or args.triage_all:
                    compiled = json.loads(cfg.file(".compiled.json").read_text())
                    verdicts = {}
                    for name in firsts if args.triage_all else firsts[:1]:
                        verdicts[name] = RT.triage(report, name, cluster=cluster, template=template, schema=schema,
                                                   rules=rules, base="public", owner=E.OWNER, now=MOMENT,
                                                   device=lambda changes: DeviceAnswer(True, None), device_wait=10,
                                                   compiled=compiled)
                        print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                    run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n", encoding="utf-8")
        finally:
            E.psql(r, f"DROP DATABASE IF EXISTS {template} WITH (FORCE)")
            if not (args.leave_up or args.keep):
                import deploy  # noqa: PLC0415
                deploy.down(deploy.App(HERE / r.tag / "app.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
