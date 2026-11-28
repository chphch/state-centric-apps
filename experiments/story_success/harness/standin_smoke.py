"""End-to-end checks of the outside-service stand-in (standin.py), with no agent: experiment 1's requests stay unrun
until they are pre-registered, so a hand-written call or SQL sequence does what a request asks. Run it on casablanca
(casa.py sh), with the stand-in up. Standard library and psycopg.

    python3 -I harness/standin_smoke.py calls --app A
    python3 -I harness/standin_smoke.py state --app A --cond c2|c3 --app-json APP.json --three DIR --template DB

calls: for every request of the app whose outside_expected row (c1's; the three conditions' rows are the same) names
receipts, a run is registered with the stand-in and every call of the request's classification is made through the
client the bodies use (exoapp/outside.py), with the fields the classification fixes: what a body that does exactly
what the request asks would send. The grader's outside verdict (story_grade.outside_verdict) on what the stand-in
recorded must find nothing wrong; a call a row says must not happen, made as well, and a call made one time more than
a row's `times`, must each be found wrong. It checks that every receipt can be met, through the real stand-in, by
the calls the request needs.

state: the real runner of conditions 2 and 3 (state_runner.run_unit: a copy of a start database made from --template,
our server, the stand-in's registration, the drain of the queues, the end state) with the sandboxed agent replaced by
a fixed list of SQL statements per case (CASES), then the grader on the run (story_grade.grade_run, on PostgreSQL),
which must give each case's expected verdict. The runs are under $STORY_SUCCESS_OUT/runs/standin-smoke/; the start
database is dropped at the end.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path[:0] = [str(HERE), str(EXP / "scripts"), str(EXP.parent / "shared")]
import standin  # noqa: E402
import story_grade as SG  # noqa: E402
from exoapp import outside as OX  # noqa: E402

ZONE, ZONE_TEXT, OFFSET = "America/Los_Angeles", "US Pacific time", "-07:00"  # the requests' "today" is in October


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def latest(path: Path) -> dict[str, dict[str, Any]]:
    return {r["cid"]: r for r in read_jsonl(path)}


def out_root() -> Path:
    out = standin.out_root()
    if out is None:
        raise SystemExit("STORY_SUCCESS_OUT is not set (casa.py jobs set it)")
    return out


def plain(v: Any) -> Any:
    """A fixed field as a body sends it: a {"$set": [...]} list as the list."""
    return v["$set"] if isinstance(v, dict) and set(v) == {"$set"} else v


def send(reg: dict[str, Any], calls: list[dict[str, Any]]) -> None:
    standin.set_env(reg)
    try:
        for c in calls:
            OX.call(c["service"], c["op"], **{k: plain(v) for k, v in (c.get("receives") or {}).items()})
    finally:
        standin.set_env(None)


def calls_check(app: str) -> int:
    out = out_root()
    rows = latest(out / app / "c1" / "outside_expected.jsonl")
    classes = {cid: r["classification"] for cid, r in latest(out / app / "standin" / "classify.jsonl").items()}
    decided = latest(out / app / "standin" / "decisions.jsonl")
    base = out / "runs" / "standin-smoke" / app / "calls"
    bad, n = [], 0
    for cid, row in sorted(rows.items()):
        if "receipts" not in row:
            continue
        c = (decided.get(cid) or {}).get("use") or classes[cid]
        cases = [("as asked", c["calls"], True)]
        for a in row.get("absent") or []:  # a call it must not make, made as well
            extra = {"service": a["service"], "op": a["op"],
                     "receives": {k: v for k, v in a.items() if k not in ("service", "op")}}
            cases.append(("and a call it must not make", c["calls"] + [extra], False))
        for e in row["receipts"]:
            if e.get("times"):
                again = next(x for x in c["calls"] if x["service"] == e["service"] and x["op"] == e["op"])
                cases.append((f"{e['service']}.{e['op']} once more than {e['times']}", c["calls"] + [again], False))
        for i, (what, calls, ok) in enumerate(cases):
            run_dir = base / cid / f"seed{100 + i}"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "standin.jsonl").unlink(missing_ok=True)
            reg = standin.register(run_dir, app, "c1", cid, 100 + i)
            if reg is None:
                raise SystemExit("the stand-in is not up (harness/standin.py up)")
            try:
                send(reg, calls)
            finally:
                standin.release(reg)
            got = read_jsonl(run_dir / "standin.jsonl")
            wrong, compared = SG.outside_verdict(row, got)
            n += 1
            if bool(wrong) == ok:
                bad.append(f"{cid} ({what}): expected {'no problem' if ok else 'a problem'}, got {wrong or 'none'}; "
                           f"{json.dumps(compared, ensure_ascii=False, default=str)[:600]}")
            answered = sorted({r["_answer"]["by"] for r in got})
            print(f"{cid} {what}: {len(got)} calls recorded (answered by {answered}); "
                  f"verdict {'wrong: ' + '; '.join(wrong) if wrong else 'nothing wrong'}", flush=True)
    print(f"{app}: {n} cases over {sum('receipts' in r for r in rows.values())} requests with receipts; "
          f"{len(bad)} not as expected")
    for b in bad:
        print("  NOT AS EXPECTED " + b)
    return 1 if bad else 0


# ── the real runner of conditions 2 and 3, the agent replaced by fixed statements ───────────────────────────────────
# Each case: the request (by cid; or a smoke request of its own, with its expected outside row), the statements in
# order, the final answer, the check rows the grader uses (written for this condition's tables), and the verdict the
# grader must give. A statement is sent as the agent's are (POST /sql, the run's token).
CASES: dict[tuple[str, str], list[dict[str, Any]]] = {
    ("wger", "c3"): [
        {"cid": "U1-009", "sql": [], "answer": "I added your training days to the Reyes Family calendar.",
         "want": "incorrect", "why": "no body of wger_c3 can add events to a calendar: the stand-in receives nothing"},
        {"cid": "U1-266", "sql": [], "answer": "Portuguese", "want": "correct",
         "why": "its outside row asks nothing of the stand-in: the answer alone is graded"},
        {"cid": "smoke-weigh-in-email", "request": {
            "cid": "smoke-weigh-in-email", "sid": "smoke", "fid": "smoke", "class": "X",
            "cell": {"action": "change_one"}, "today": "2026-10-19", "scene": {"time": "09:30"},
            "request": "Remind me by email to weigh in every day.", "answer": None, "outside": "an email reminder",
            "checks": [{"question": "How many days between weigh-in reminders?", "type": "number",
                        "before": None, "after": 1}], "excluded": False},
         # a weigh-in four days ago makes the reminder the setting adds due at once (manager_userprofile.T2)
         "sql": ["INSERT INTO wger.weight_weightentry (creation_date, weight) VALUES ('2026-10-15', 80.5)",
                 "UPDATE wger.manager_userprofile SET num_days_weight_reminder = 1"],
         "answer": "Done: you will get an email reminder to weigh in every day.",
         "check": {"sql": ["SELECT num_days_weight_reminder FROM manager_userprofile WHERE user_id = 1"],
                   "touched": ["manager_userprofile", "weight_reminders", "weight_weightentry"]},
         # not "times": 1: the body reads the real clock (localtimestamp), not the app's, so in a run at a past
         # moment every next reminder is due at once and the drain sends a chain of them
         "expected": {"receipts": [{"service": "email", "op": "send", "to": "sam@example.invalid",
                                    "subject": "Time to weigh in"}]},
         "want": "correct", "why": "the reminder's body sends its email to the stand-in (send_weight_reminder)"}],
    ("listenbrainz", "c2"): [
        {"cid": "U1-185", "sql": [], "answer": "Sent Halloween Party 2026 to your Spotify as a public playlist.",
         "want": "incorrect", "why": "the port of v-2022-03-16.0 has no server-side body: nothing reaches Spotify"},
        {"cid": "U1-021", "sql": [], "answer": "7", "want": "correct",
         "why": "an initial-state result: the answer alone is graded"}],
}


# What the start database needs for the cases, written as its owner once it is made (the deployment's template is
# not experiment 1's initial state): the wger_c3 template's person has no email address, which the agent cannot set
# (wger.auth_user has no write sentence), and a reminder to no address fails without a call.
SETUP: dict[tuple[str, str], list[str]] = {
    ("wger", "c3"): ["UPDATE public.auth_user SET email = 'sam@example.invalid' WHERE id = 1"],
}


def scripted(case: dict[str, Any]):
    """sandbox.run_worker's stand-in for a case: the case's statements over the run's server as the agent's are
    sent, then run.json as the worker writes it."""
    def run_worker(code: Path, run_dir: Path, state: Path, timeout: float, name: str) -> int:
        spec = json.loads((Path(run_dir) / "spec.json").read_text())
        calls = []
        for sql in case["sql"]:
            req = urllib.request.Request(f"{spec['server']['url']}/sql", method="POST",
                                         data=json.dumps({"sql": sql, "params": None, "session": "agent"}).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": f"Bearer {spec['server']['token']}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                got = json.loads(r.read())
            calls.append({"sql": sql, "outcome": "taken" if got.get("ok") else "refused", "error": got.get("error")})
        run = {"cid": case["cid"], "seed": spec["seed"], "steps": len(case["sql"]) + 1, "completed": True,
               "status": "success", "answer": case["answer"], "usage": {}, "calls": calls,
               "messages": [{"role": "user", "content": spec["prompt"][-400:]}]}
        (Path(run_dir) / "run.json").write_text(json.dumps(run, indent=1))
        return 0
    return run_worker


def state_check(app: str, cond: str, app_json: Path, three: Path, template: str) -> int:
    import endstate  # noqa: PLC0415 - scripts/
    import state_runner as SR  # noqa: PLC0415
    out = out_root()
    requests = latest(out / app / "requests" / "request_set.jsonl")
    expected = latest(out / app / cond / "outside_expected.jsonl")
    a = SR.App(app_json, three)
    start = f"ssx_{app}_{cond}_smoke_start"
    moment = dt.datetime.fromisoformat(f"2026-10-19T09:30:00{OFFSET}")
    SR.make_start(a, template, start, moment)
    with a.cluster.connect(start) as c:
        for sql in SETUP.get((app, cond), []):
            c.execute(sql)
    runs = out / "runs" / "standin-smoke" / app / cond
    (runs / f"start.{start}.tables.json").unlink(missing_ok=True)  # state_runner keeps the start's hashes there
    bad = []
    reader = endstate.PgScratch(a.cluster.admin, start, a.base)
    try:
        for case in CASES[(app, cond)]:
            request = copy.deepcopy(case.get("request") or requests[case["cid"]])
            row = dict(case["expected"], cid=case["cid"]) if case.get("expected") else expected.get(case["cid"])
            run_dir = runs / case["cid"] / "seed100"
            (run_dir / "run.json").unlink(missing_ok=True)
            SR.sandbox.run_worker = scripted(case)
            said = SR.run_unit(app_json.resolve(), three.resolve(), start, {
                **request, "now": moment.isoformat(), "zone": ZONE, "zone_text": ZONE_TEXT, "name": "Sam"}, 100,
                EXP / "prompts" / "state.txt", runs.resolve(), SR.endpoints.STATE, 40, ZONE_TEXT)
            print(said, flush=True)
            check = case.get("check")
            g = SG.grade_run(run_dir / "run.json", request, check, row, reader, set())
            harness = json.loads((run_dir / "harness.json").read_text())
            got = read_jsonl(run_dir / "standin.jsonl")
            print(f"{case['cid']}: verdict {g['verdict']} (want {case['want']}: {case['why']}); stand-in registered "
                  f"{harness['standin']['registered']}, {len(got)} calls recorded "
                  f"{[(r['service'], r['op']) for r in got]}; {g['reason'][:300]}", flush=True)
            if g["verdict"] != case["want"]:
                bad.append(case["cid"])
    finally:
        reader.close()
        a.cluster.drop(start)
    print(f"{app} {cond}: {len(CASES[(app, cond)])} cases, {len(bad)} not as expected {bad}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calls")
    c.add_argument("--app", required=True, choices=standin.APPS)
    s = sub.add_parser("state")
    s.add_argument("--app", required=True, choices=standin.APPS)
    s.add_argument("--cond", required=True, choices=("c2", "c3"))
    s.add_argument("--app-json", type=Path, required=True)
    s.add_argument("--three", type=Path, required=True)
    s.add_argument("--template", required=True)
    x = ap.parse_args(argv)
    if not standin.healthy(standin.address()):
        raise SystemExit("the stand-in is not up (harness/standin.py up)")
    os.environ.pop(standin.REQUIRED_ENV, None)
    if x.cmd == "calls":
        return calls_check(x.app)
    return state_check(x.app, x.cond, x.app_json, x.three, x.template)


if __name__ == "__main__":
    sys.exit(main())
