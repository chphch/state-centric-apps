"""Step 4's twin copies (../../runtime_tester.py) for Firefly III 6.7.9: a few hand-written cases over common writes
(a smoke run), or with --generated the cases ../../case_writer.py wrote from every write of the app's API (the full
run), each as the API requests and as the SQL statements an agent sends as the same user for the same change.

    python3 -I twin_smoke.py [--keep] [--cases tag,asset] [--triage] [--leave-up]   (on casablanca, with psycopg)
    python3 -I twin_smoke.py --generated [--triage-all] [--shared]        the written cases, with step 4's expected
                                                                          differences (<version>.twin_expected.json),
                                                                          each from the start state unless --shared

It needs a deployment (`deploy.py up`, which also starts `pg_env.py`) first, and takes it down when it ends
(`deploy.py down`; --leave-up or --keep leaves it up). It is a run of step 4 (../../runs.py): it tests what
step 3 deployed, the schema and the translated rules in step 3's latest run (schema.md, rules.compiled.json: the pair
step 2 checked, which the case writer's agent description also came from), so a later run of step 1 or 2 that was
not deployed is not what it tests; it takes the template with `pg_env.py snapshot`, runs the cases through
runtime_tester.run_twin, prints the report and the first differing case, keeps the report as report.json in the run's
folder, and removes the template. Run from another machine, it opens one ssh tunnel to casablanca for PostgreSQL
(55433) and the app's API (18080) and closes it at the end. Nothing here calls a model unless --triage finds a
difference that comes back without the agent: the cases are written by hand, and triage's replay needs no model. The
cases are a smoke test, not a sample of the app's writes.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2]
for p in (str(HERE), str(HERE.parent.parent), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import pg_env  # noqa: E402
import runs  # noqa: E402
import runtime_tester as RT  # noqa: E402
from adapter import FireflyAPI  # noqa: E402
from exoapp import pg  # noqa: E402
from exoapp.agent_interface import DeviceAnswer  # noqa: E402
from exoapp import schema as S  # noqa: E402
from port import Config  # noqa: E402

USER = "1"  # the one person pg_env.py up signs up: users.id 1
# The columns the app stamps with its own clock; the port's clock is frozen at another moment. Whether a row is
# deleted still counts: deleted_at is compared for being NULL or not, not for when.
IGNORE = {"*": {"created_at", "updated_at"}}
# A user an owner adds gets a random password on both sides (users.T1): only whether one is set is the state.
PRESENCE = {"*": {"deleted_at"}, "users": {"password"}}
# The app writes preference and configuration rows as it reads them (a missing one gets its default,
# Preferences::getForUser, AppConfiguration::get) and stamps preference lastActivity on every write request
# (Preferences::mark): rows the port does not write. Those tables are matched by their names, so the ids the two sides
# draw may part ways, and lastActivity, the app's bookkeeping of when the user was last active, is left out.
# journal_meta by journal and name, not id: a meta row one side writes and the other does not (or writes in another
# order) would move every later id and part every row after it (round 5, recurrences.trigger). account_meta by
# account and name, and a currency's link to an administration by both ids, for the same reason once an agent solves
# the request: it may write an account's meta rows in another order than the app's store (account_role, then
# currency_id), or add a currency link the API made under another id (2026-11-26, the first agent run: 2 cases whose
# rows were the same but for their ids).
MATCH = {"preferences": ["user_id", "name"], "configuration": ["name"],
         "journal_meta": ["transaction_journal_id", "name"], "account_meta": ["account_id", "name"],
         "transaction_currency_user_group": ["user_group_id", "transaction_currency_id"],
         # the audit entries of one change, by what they audit and the action: the app's single update writes them in
         # its code's order (description before amount), an agent's statements in the order it sends them (2026-11-27,
         # transactions.update: the same two entries with their ids swapped)
         "audit_log_entries": ["auditable_type", "auditable_id", "action"]}
DROP = {"preferences": {"name": ["lastActivity"]}}
# The app runs in the zone pg_env.py starts it in; the port's copies run in the state spec's (its **Time zone** line,
# which pg.emit sets on each copy's database).

FS = "fireflyiii"


def cases() -> list[RT.Case]:
    day = "2026-11-20T10:00:00+00:00"
    return [
        # The device is a stand-in that applies every change: no case writes a runtime table.
        RT.Case("tag", USER,
                [("POST /api/v1/tags", {"tag": "smoke-tag", "description": "a tag"})],
                [f"INSERT INTO {FS}.tags (tag, description) VALUES ('smoke-tag', 'a tag')"]),
        RT.Case("asset_account", USER,
                [("POST /api/v1/accounts", {"name": "Smoke checking", "type": "asset", "account_role": "defaultAsset"})],
                [f"INSERT INTO {FS}.accounts (account_type_id, name) VALUES "
                 f"((SELECT id FROM {FS}.account_types WHERE type = 'Asset account'), 'Smoke checking')"]),
        RT.Case("budget", USER,
                [("POST /api/v1/budgets", {"name": "Smoke budget"})],
                [f"INSERT INTO {FS}.budgets (name) VALUES ('Smoke budget')"]),
        RT.Case("withdrawal", USER,
                [("POST /api/v1/transactions", {"transactions": [{
                    "type": "withdrawal", "date": day, "amount": "12.50", "description": "Coffee",
                    "source_name": "Smoke checking", "destination_name": "Smoke cafe"}]})],
                ["BEGIN",
                 f"INSERT INTO {FS}.accounts (account_type_id, name) VALUES "
                 f"((SELECT id FROM {FS}.account_types WHERE type = 'Expense account'), 'Smoke cafe')",
                 f"WITH g AS (INSERT INTO {FS}.transaction_groups (title) VALUES (NULL) RETURNING id), "
                 f"j AS (INSERT INTO {FS}.transaction_journals (transaction_type_id, transaction_group_id, "
                 f"description, date) SELECT (SELECT id FROM {FS}.transaction_types WHERE type = 'Withdrawal'), g.id, "
                 f"'Coffee', '{day}' FROM g RETURNING id), "
                 f"s AS (INSERT INTO {FS}.transactions (transaction_journal_id, account_id, transaction_currency_id, "
                 f"amount) SELECT j.id, (SELECT id FROM {FS}.accounts WHERE name = 'Smoke checking'), "
                 f"(SELECT id FROM {FS}.transaction_currencies WHERE code = 'EUR'), -12.5 FROM j RETURNING id) "
                 f"INSERT INTO {FS}.transactions (transaction_journal_id, account_id, transaction_currency_id, amount) "
                 f"SELECT j.id, (SELECT id FROM {FS}.accounts WHERE name = 'Smoke cafe'), "
                 f"(SELECT id FROM {FS}.transaction_currencies WHERE code = 'EUR'), 12.5 FROM j",
                 "COMMIT"]),
        RT.Case("rename_withdrawal", USER,
                # the withdrawal above is the first group of the copy: id 1 (a fresh sequence from the template)
                [("PUT /api/v1/transactions/1", {"transactions": [{"description": "Coffee beans"}]})],
                [f"UPDATE {FS}.transaction_journals SET description = 'Coffee beans' WHERE description = 'Coffee'"]),
    ]


@contextlib.contextmanager
def tunnel():
    """One ssh master to casablanca forwarding PostgreSQL and the API to the same local ports; closed on exit. On
    casablanca itself there is nothing to forward."""
    if pg_env.ON_HOST:
        yield
        return
    sock = Path(tempfile.gettempdir()) / f"ffpg-{uuid.uuid4().hex[:8]}.sock"
    fwd = [x for port in (pg_env.DB_PORT, pg_env.APP_PORT) for x in ("-L", f"{port}:127.0.0.1:{port}")]
    base = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]
    subprocess.run([*base, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN", *fwd, pg_env.HOST],
                   check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "-S", str(sock), "-O", "exit", pg_env.HOST], capture_output=True, check=False)
        sock.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the two copies of the run (for a look afterwards)")
    ap.add_argument("--cases", help="comma-separated case names (later cases may depend on earlier ones)")
    ap.add_argument("--triage", action="store_true",
                    help="run triage (4e) on the first differing case: replays without an agent, and makes one "
                         "model call only when the difference comes back")
    ap.add_argument("--template", default="ffpg_smoke_tpl")
    ap.add_argument("--generated", action="store_true",
                    help="the cases case_writer.py wrote (step 4's <version>.cases.jsonl), not the hand-written ones")
    ap.add_argument("--triage-all", action="store_true",
                    help="triage every case at which a difference first appears, not only the first")
    ap.add_argument("--shared", action="store_true",
                    help="with --generated: run the cases one after another on one pair of copies, not each from the "
                         "start (runtime_tester.run_twin isolated)")
    ap.add_argument("--leave-up", action="store_true",
                    help="leave step 3's deployment and the original app up at the end (another step-4 run follows)")
    args = ap.parse_args(argv)
    cfg = Config.load(HERE / "app.json")
    try:
        with cfg.open_run("step4", "twin" if args.generated else "twin-smoke") as run:
            return smoke(cfg, run, args)
    finally:
        take_down(args)


def take_down(args: argparse.Namespace) -> None:
    """What step 3 put up is for step 4 to test (README.md, section 실행 환경과 산출물): when the run ends, however it
    ends, deploy.py down stops the server, removes the client app, stops the emulator and takes the original app (this
    folder's pg_env.py) down. --keep leaves it up as well, since the kept copies live in the original app's PostgreSQL."""
    if args.leave_up or args.keep:
        print("left up: step 3's deployment and the original app (deploy.py APP_JSON down takes them down)", flush=True)
    elif not pg_env.ON_HOST:
        print(f"run `deploy.py apps/fireflyiii/app.json down` on {pg_env.HOST}: deploy.py runs there", flush=True)
    else:
        import deploy  # noqa: PLC0415
        deploy.down(deploy.App(HERE / "app.json"))


def smoke(cfg: Config, run, args: argparse.Namespace) -> int:
    three = runs.latest(cfg.name, cfg.version, "step3")
    if three is None or not (three / "schema.md").exists() or not (three / "rules.compiled.json").exists():
        raise SystemExit("step 3 has deployed nothing to test: run `deploy.py apps/fireflyiii/app.json up` first")
    schema = S.load(three / "schema.md")
    rules = pg.load_rules(three / "rules.compiled.json")
    print(f"testing the deployment of step 3's run {three.resolve().name}", flush=True)
    if args.generated:
        import case_writer  # noqa: PLC0415
        written = case_writer.load_cases(cfg.file(".cases.jsonl"), USER)
    else:
        written = cases()
    chosen = [c for c in written if not args.cases or c.name in args.cases.split(",")]
    expected_file = cfg.file(".twin_expected.json")
    expected = RT.load_expected(expected_file) if expected_file.exists() else []
    bindings = None  # the server-side bodies (server/): with them, the port's queues run after each case
    if (HERE / "server").is_dir():
        import os  # noqa: PLC0415
        from exoapp import server_worker  # noqa: PLC0415
        os.environ["EXOAPP_RUN_DIR"] = str(run.file("server"))
        run.file("server").mkdir(exist_ok=True)
        bindings = server_worker.bind(schema, server_worker.load_bodies(HERE / "server"))
    agent = None  # the user's agent solves each case that carries a request (../../test_agent.py)
    if any(c.request for c in chosen):
        import test_agent  # noqa: PLC0415
        agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                     (three / "agent_description.md").read_text(encoding="utf-8"),
                                     device_wait=10, log_dir=run.file("agent"))
        run.file("agent").mkdir(exist_ok=True)
    print(f"{len(chosen)} cases ({sum(1 for c in chosen if c.request)} solved by the agent), "
          f"{len(expected)} expected differences", flush=True)
    password = pg_env.ssh("cat ~/.cache/ffpg/pg_password").strip()
    user_password = RT.users_password(password)  # the same as the deployment's roles on this server have
    admin = f"host=127.0.0.1 port={pg_env.DB_PORT} user=postgres password={password} dbname=postgres"
    cluster = RT.Cluster(admin, user_password=user_password)
    now = dt.datetime.now(dt.timezone.utc)
    pg_env.serve(pg_env.DATABASE)  # a run that stopped early leaves the app over a dropped copy
    drop = ["docker", "exec", "ffpg-db", "psql", "-U", "postgres", "-q", "-c",
            f"DROP DATABASE IF EXISTS {args.template} WITH (FORCE)"]
    pg_env.ssh(drop)
    pg_env.snapshot(args.template)
    try:
        with tunnel():
            report = RT.run_twin(chosen, FireflyAPI(), cluster=cluster, template=args.template, schema=schema,
                                 rules=rules, base="public", owner=pg_env.OWNER, ignore=IGNORE, now=now,
                                 expected=expected, device=lambda changes: DeviceAnswer(True, None), device_wait=10,
                                 keep=args.keep, prefix="ffsmoke", bindings=bindings, match=MATCH, drop=DROP,
                                 presence=PRESENCE,
                                 isolated=args.generated and not args.shared, agent=agent)
            summary = report.summary()
            run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
            print(json.dumps(summary, indent=1, default=str)[:60000])
            # a case at which a difference first appears, or that one side took and the other refused
            firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
            if firsts:
                print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                if args.triage or args.triage_all:
                    compiled = json.loads(cfg.file(".compiled.json").read_text())
                    verdicts = {}
                    for name in firsts if args.triage_all else firsts[:1]:
                        verdicts[name] = RT.triage(report, name, cluster=cluster, template=args.template,
                                                   schema=schema, rules=rules, base="public", owner=pg_env.OWNER,
                                                   now=now, device=lambda changes: DeviceAnswer(True, None),
                                                   device_wait=10, compiled=compiled, bindings=bindings)
                        print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                    run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n",
                                                       encoding="utf-8")
    finally:
        pg_env.serve(pg_env.DATABASE)
        pg_env.ssh(drop)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
