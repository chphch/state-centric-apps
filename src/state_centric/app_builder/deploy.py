"""Step 3 of the app builder, App generator (README.md, step 3), on runs.HOST: the app's server over its
PostgreSQL app state, the state documentation, and the client app built, installed on an emulator and connected. Each
command is a step-3 run (runs.py) whose folder keeps what it made; the secrets stay in SECRETS/<deployment> on
the host (mode 700, files 600), never in a run folder or this repository.

A deployment is named after the app and its version together (App.deployment: wger 2.0 is wger_2_0), so that two
releases of one app, or an app and its confirmation copy, are up side by side: its database <deployment>_deploy, its
tmux session ab-<deployment>-server, its secrets SECRETS/<deployment>, its client app dev.statecentric.client.<deployment>,
a new app's own PostgreSQL container ab-<deployment>-db and the client's build folder WORK/build/<deployment>. Their
ports are app.json's (deploy.port and the cluster's), one per app.json.

    python3 -I deploy.py APP_JSON up [--replace]   the app's database, its users' login roles and tokens, the server
                                                   (tmux session ab-<deployment>-server) and the state documentation
    python3 -I deploy.py APP_JSON upgrade [--drop NAME] [--fill FILE]   the latest state spec and rules over the rows
                                                   of the running app, after a pg_dump; refused, with a list, when they
                                                   drop or retype what holds data, unless --drop names it
                                                   (<app>.<table> or <app>.<table>.<column>, again for each); FILE is
                                                   SQL that gives rows from before what the new version expects
                                                   (../exoapp/upgrade.py)
    python3 -I deploy.py APP_JSON client           build the client app, install it on the emulator (started when it is
                                                   not up) for the first user, and wait until it asks the server
    python3 -I deploy.py APP_JSON sql USER SQL [--session NAME]   one statement as USER, as the user's agent sends it
    python3 -I deploy.py APP_JSON status           the server, the database, the emulator and the client app
    python3 -I deploy.py APP_JSON findings         what step 4's latest run sends back to this step: failures it puts
                                                   on a server- or device-side function (code_findings); up shows
                                                   them too and keeps them in its run as code_findings.json
    python3 -I deploy.py APP_JSON down [--keep-env]   stop the server, drop the database, remove the client app and
                                                   secrets; then stop the emulator when no client app of ours is left on
                                                   it, and take the original app's environment down (a port's
                                                   deploy.env), unless --keep-env: other work keeps databases on that
                                                   environment's PostgreSQL (experiment 1's conditions), which its down
                                                   would remove with its container
    python3 -I deploy.py emulator up|down          the emulator the client apps run on (EMULATOR, AVD api36 read-only)

What is up, and for how long. The server, the client app on the emulator and a port's original app are up for step 4
to test (README.md, section 실행 환경과 산출물): step 4's run takes them all down with `down` when it ends, and the
next `up` (a port: with the original app's environment and the template made again) brings them back.

What is deployed. The state spec and the translated rules are step 2's latest run (`<version>.compiled.json`) and
the step-1 run that run read (its run.json `inputs`), so the two always belong together; an app.json may name files
instead (`deploy.schema`, `deploy.rules`: a test app). `up` copies both into the run folder as schema.md and
rules.compiled.json and writes deploy.json (what, where, which code; no secret) and agent_description.md
(../exoapp/agent_description.py: what the framework registers with the user's agent, with the server's address).
The live server writes into the run's server/ folder: console.log, requests.jsonl (every request; no token) and what
the server-side bodies record. A later run of step 3 starts from the files of this one (runs.py), not that folder.

app.json's "deploy":
    port          the server's port on the host's loopback (the emulator reaches it as 10.0.2.2:<port>)
    device_wait   seconds a COMMIT waits for the device's answer (no default)
    users         the app users that get a login role and tokens; the first one's device is the emulator
    cluster       {"own": <port>}: a PostgreSQL 16 container ab-<deployment>-db of the deployment's own (a new app), or
                  {"port": <port>, "password_file": "<the superuser's password>"}: the app's server (a port)
    template      a port: the database whose copy the app state goes over; `up` makes it with `env snapshot` when
                  the cluster does not have it
    env           a port: a script beside app.json that runs the original app and its PostgreSQL server (the cluster)
                  with the commands `up`, `snapshot NAME` and `down` (Firefly III: apps/fireflyiii/pg_env.py)
    base, owner   a port: the schema of the app's own tables and the role that owns them (pg.emit create=False)
    bodies        a folder beside app.json with the server-side bodies (server_worker.load_bodies)
    files         {"root": "<folder>", "functions": ["<SQL function>", ...]}: the files the server sends
                  (../exoapp/server.py, Files); a relative root is beside app.json; without it, none
    acts_for      the SQL function that says who may act for whom (../exoapp/server.py, Acting for another); without it, nobody
    max_body, max_sessions, pool   the server's limits per request and user (../exoapp/server.py, server.json)
    one_worker    true: one worker runs the rows of all server functions in turn; absent or false: each function's queue
                  has a worker of its own, so a long action of one holds up no other's (../exoapp/server_worker.py)
    trace         true: build the app state with pg.emit(trace=True) and have the server write server/trace.jsonl, the
                  trace the debugging process reads (../exoapp/README.md, section trace); absent or false: no trace,
                  and the app state and the server are what they are without it
The time zone the app runs in is the state spec's **Time zone** line, not
a deploy setting: pg.emit makes it the database's for every session, so the local times the app state writes and the
*_tz columns the app fills are the app's (Firefly III 6.7.9, 2026-11-25: the port wrote Etc/UTC where the app writes
America/Los_Angeles). An app.json that still names deploy.time_zone is refused. The clock the app reads is the app
state's, exoapp.now(), which an experiment freezes (../exoapp/pg.py, Time): `up` refuses an app state in which
anything still reads PostgreSQL's own clock (pg.clock_report names each one), a port's own column defaults included.

A port's app state goes over a copy of the app's own database (pg.emit create=False) in the app's own PostgreSQL
server, as a port of a real app does; a new app's (create=True) goes in an empty database. Every login role has a
password (the servers ask for one), and each user gets an agent token and a device token, drawn here: the server
keeps their SHA-256 only (../exoapp/server.py). Standard library and psycopg only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http import client as http_client
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(HERE))
import applock  # noqa: E402
import runs  # noqa: E402

SECRETS = Path.home() / ".cache" / "app-builder"
WORK = Path(os.environ.get("APP_BUILDER_WORK") or Path.home() / "state-centric" / "work").expanduser()  # builds go to
# WORK/build/<deployment>
PG_IMAGE = "postgres@sha256:07abc3f43c9395b0bdbbab36bc25ddb0e8d83cd4fcafb5fb7d6abe14ff156dd8"  # postgres:16 (16.16)
SDK = Path.home() / "Android" / "Sdk"
ADB, EMULATOR_BIN = SDK / "platform-tools" / "adb", SDK / "emulator" / "emulator"
JAVA_HOME = os.environ.get("JAVA_HOME") or "/usr/lib/jvm/java-17-openjdk-amd64"
GRADLE_VERSION, AGP_VERSION = "9.8.1", "9.4.1"  # Gradle as we built with; AGP as client_app/build.gradle pins
START_WAIT = 60.0  # seconds a server that was started has to answer
AVD, EMULATOR_PORT = "api36", 5562  # our own read-only instance: another session's emulator is left alone
EMULATOR = f"emulator-{EMULATOR_PORT}"
CLIENT = HERE / "client_app"
CLIENT_MAIN = "dev.statecentric.client.Main"
CLIENT_PREFIX = "dev.statecentric.client."  # App.package: every client app of ours


def say(text: str) -> None:
    print(text, flush=True)


def sh(cmd: list[str], *, check: bool = True, timeout: float = 600, env: dict[str, str] | None = None,
       stdin: bytes | None = None) -> subprocess.CompletedProcess:
    done = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env, input=stdin, check=False)
    if check and done.returncode != 0:
        out = (done.stdout or b"").decode(errors="replace")[-3000:] + (done.stderr or b"").decode(errors="replace")[-3000:]
        raise SystemExit(f"{' '.join(map(str, cmd))[:160]} failed with exit {done.returncode}\n{out}")
    return done


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_secret(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


# ── the app's settings ───────────────────────────────────────────────────────────────────────────────────────────
def deployment_name(name: str, version: str) -> str:
    """wger 2.0 -> wger_2_0, fireflyiii 6.7.9-fmt -> fireflyiii_6_7_9_fmt: letters, digits and _, starting with the
    app's name, so it is a PostgreSQL name, a tmux session name and a Java package part as it is."""
    return re.sub(r"[^a-z0-9]+", "_", f"{name}_{version}".lower()).strip("_")


class App:
    def __init__(self, app_json: str | Path):
        path = Path(app_json).resolve()
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.home, self.name, self.version, self.prefix = path.parent, raw["name"], raw["version"], raw["prefix"]
        d = raw.get("deploy")
        if not d:
            raise SystemExit(f"{path}: no \"deploy\" settings (deploy.py's docstring lists them)")
        for need in ("port", "device_wait", "users", "cluster"):
            if need not in d:
                raise SystemExit(f"{path}: deploy.{need} is missing")
        if "time_zone" in d:
            raise SystemExit(f"{path}: deploy.time_zone is gone: the time zone is the state spec's **Time zone** line "
                             "instead; remove it from app.json")
        self.d = d
        self.port, self.device_wait, self.users = int(d["port"]), float(d["device_wait"]), [str(u) for u in d["users"]]
        # the app and its version, as a name PostgreSQL, tmux and a Java package all take (no '.', no '-')
        self.deployment = deployment_name(self.name, self.version)
        self.secrets = SECRETS / self.deployment
        self.db = f"{self.deployment}_deploy"
        self.create = "own" in d["cluster"]
        self.session = f"ab-{self.deployment}-server"
        self.package = f"dev.statecentric.client.{self.deployment}"
        self.container = f"ab-{self.deployment}-db"  # a new app's own PostgreSQL

    # what is deployed
    def inputs(self) -> tuple[Path, Path, dict[str, Any]]:
        """The state spec, the translated rules, and where they came from."""
        if self.d.get("schema") or self.d.get("rules"):
            schema, rules = (self.home / self.d["schema"]).resolve(), (self.home / self.d["rules"]).resolve()
            return schema, rules, {"from": "app.json"}
        two = runs.latest(self.name, self.version, "step2")
        if two is None:
            raise SystemExit(f"{self.name} {self.version}: step 2 has not run")
        info = json.loads((two / "run.json").read_text(encoding="utf-8"))
        one_name = (info.get("inputs") or {}).get("step1")
        if not one_name:
            raise SystemExit(f"{two}: its run.json names no step-1 run it read")
        one = runs.step_dir(self.name, self.version, "step1") / one_name
        return one / f"{self.version}.md", two / f"{self.version}.compiled.json", {"step1": one_name, "step2": two.name}

    # the PostgreSQL server
    @property
    def db_port(self) -> int:
        c = self.d["cluster"]
        return int(c["own"] if self.create else c["port"])

    def superuser_password(self) -> str:
        c = self.d["cluster"]
        path = self.secrets / "pg_password" if self.create else Path(c["password_file"]).expanduser()
        return path.read_text(encoding="utf-8").strip()

    def admin(self, dbname: str = "postgres") -> str:
        from psycopg.conninfo import make_conninfo
        return make_conninfo("", host="127.0.0.1", port=self.db_port, user="postgres",
                             password=self.superuser_password(), dbname=dbname, connect_timeout=10)

    def own_cluster(self) -> None:
        """A new app's own PostgreSQL 16, with the prepared transactions a COMMIT that waits for a device needs."""
        name, port = self.container, self.db_port
        if not (self.secrets / "pg_password").exists():
            write_secret(self.secrets / "pg_password", secrets.token_urlsafe(24))
        if sh(["docker", "container", "inspect", name], check=False).returncode != 0:
            password = (self.secrets / "pg_password").read_text(encoding="utf-8").strip()
            sh(["docker", "run", "-d", "--name", name, "--restart", "unless-stopped", "-e",
                f"POSTGRES_PASSWORD={password}", "-p", f"127.0.0.1:{port}:5432", PG_IMAGE, "-c",
                "max_prepared_transactions=50",
                # while a transaction stays open, PostgreSQL keeps a record of what the other SERIALIZABLE ones have read
                "-c", "max_pred_locks_per_transaction=256"])
        deadline = time.monotonic() + 120
        while sh(["docker", "exec", name, "pg_isready", "-q", "-U", "postgres"], check=False).returncode != 0:
            if time.monotonic() > deadline:
                raise SystemExit(f"{name} did not get ready")
            time.sleep(1)
        time.sleep(1)

    # a port's original app (deploy.env): its PostgreSQL server is the cluster the app state goes in
    def env(self, *args: str) -> None:
        script = self.d.get("env")
        if not script:
            return
        done = sh([sys.executable, "-I", str(self.home / script), *args], timeout=1800)
        say((done.stdout or b"").decode(errors="replace").strip())

    def env_up(self) -> None:
        """The original app and its cluster, started only when the cluster does not answer (`env up` writes a new
        token into the app's database each time), and the template, made only when the cluster does not have it;
        under the app's lock (applock), which a run already holding it keeps."""
        if not self.d.get("env"):
            return
        with applock.holding(applock.key_for_port(self.db_port), purpose=f"env up, {self.name} {self.version}"):
            if not self.cluster_answers():
                say("the original app's environment is down: starting it")
                self.env("up")
            with connect(self.admin()) as c:
                has = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [self.d["template"]]).fetchone()
            if not has:
                self.env("snapshot", self.d["template"])

    def cluster_answers(self) -> bool:
        try:
            with connect(self.admin()) as c:
                c.execute("SELECT 1")
            return True
        except Exception:  # noqa: BLE001 - no password file yet, or nothing listening: the environment is down
            return False


def connect(conninfo: str):
    import psycopg
    return psycopg.connect(conninfo, autocommit=True)


def column_types(c: Any, app: str) -> dict[str, dict[str, str]]:
    """The SQL type of each column of the tables the agent sees (schema `app`), as the deployed database has it, for
    the state documentation (agent_description.describe)."""
    out: dict[str, dict[str, str]] = {}
    for table, column, kind in c.execute(
            "SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a JOIN pg_class c "
            "ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND "
            "a.attnum > 0 AND NOT a.attisdropped", [app]).fetchall():
        out.setdefault(table, {})[column] = kind
    return out


def http(method: str, url: str, body: dict | None = None, token: str | None = None,
         timeout: float = 30) -> tuple[int, Any]:
    """The status (0: no answer) and the body, read as JSON or, when it is none, as text."""
    def read(data: bytes) -> Any:
        try:
            return json.loads(data) if data else None
        except ValueError:
            return data.decode(errors="replace")

    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode())
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, read(r.read())
    except urllib.error.HTTPError as e:
        return e.code, read(e.read())
    except (OSError, http_client.HTTPException) as e:  # what listens there may not speak HTTP at all
        return 0, str(e)


def health(app: App) -> dict | None:
    """What the server on the app's port answers to /health, whichever program it is; None without such an answer."""
    status, out = http("GET", f"http://127.0.0.1:{app.port}/health", timeout=5)
    return out if status == 200 and isinstance(out, dict) else None


def free_port(app: App, wait: float = 10.0) -> None:
    """Refuse when another program listens on the app's port; the app's own server, just stopped, is given `wait`
    seconds to leave it."""
    deadline = time.monotonic() + wait
    while True:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the server listens
            try:
                s.bind(("127.0.0.1", app.port))
                return
            except OSError as e:
                if time.monotonic() > deadline:
                    raise SystemExit(f"another program listens on the port {app.port} ({e.strerror}): stop it, or give "
                                     f"the app another deploy.port in app.json") from None
        time.sleep(0.2)


def agent_file(app: App, user: str) -> dict[str, str]:
    return json.loads((app.secrets / f"agent-{user}.json").read_text(encoding="utf-8"))


def run_sql(app: App, user: str, statement: str, session: str | None = None) -> dict[str, Any]:
    a = agent_file(app, user)
    status, out = http("POST", a["url"] + "/sql", {"sql": statement, "session": session}, a["token"], timeout=120)
    if status != 200 or not isinstance(out, dict):
        raise SystemExit(f"/sql as {user}: HTTP {status} {out}")
    return out


def tmux_has(session: str) -> bool:
    return sh(["tmux", "has-session", "-t", session], check=False).returncode == 0


# ── what step 4 sends back to this step ──────────────────────────────────────────────────────────────────────────
CODE_CAUSES = ("server_code", "device_code")  # step 4's causes that come back to this step (README.md §단계 4)


def code_findings(name: str, version: str) -> tuple[str | None, list[dict[str, Any]]]:
    """What step 4's latest run sends back to this step (README.md §단계 4, 고칠 곳 찾기): its failures whose cause is
    a server- or device-side function of the minimal code library, from a port's twin triage (triage.json) or a
    story-built app's (<version>.story_triage.jsonl, story_tester.py triage), each with the functions involved when
    step 4 named them and why. This step's code is the bodies the developer writes (app.json's bodies, client_app/),
    so the findings are shown to whoever deploys and kept with the deploy: (that step-4 run's name, the findings)."""
    run = runs.latest(name, version, "step4")
    if run is None:
        return None, []
    items: list[Any] = []
    story = run / f"{version}.story_triage.jsonl"
    if story.exists():
        items += [json.loads(x) for x in story.read_text(encoding="utf-8").splitlines() if x.strip()]
    twin = run / "triage.json"
    if twin.exists():
        got = json.loads(twin.read_text(encoding="utf-8"))
        items += list(got.values()) if isinstance(got, dict) else list(got)
    out = []
    for t in items:
        if not isinstance(t, dict) or t.get("cause") not in CODE_CAUSES:
            continue
        code = [f for f in t.get("code") or [] if isinstance(f, dict)]
        out.append({"where": t.get("id") or t.get("case"), "story": t.get("story"), "cause": t["cause"],
                    "side": t["cause"].split("_")[0], "functions": [f.get("name") for f in code], "code": code,
                    "rules": list(t.get("rules") or []), "why": str(t.get("why", ""))})
    return run.name, out


def show_findings(found_in: str | None, found: list[dict[str, Any]]) -> None:
    if not found:
        say(f"step 4 ({found_in or 'no run yet'}) sends nothing back to step 3")
        return
    say(f"step 4's run {found_in} sends {len(found)} failure(s) back to step 3, the minimal code library's server- or "
        f"device-side code:")
    for f in found:
        named = ", ".join(n for n in f["functions"] if n) or "functions not named"
        say(f"  {f['where']} ({f['side']}: {named}): {f['why']}")


# ── up ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def up(app: App, replace: bool) -> None:
    from exoapp import pg
    from exoapp import schema as S

    schema_path, rules_path, origin = app.inputs()
    with runs.Run.open(app.name, app.version, "step3", "deploy") as run:
        schema, rules = S.load(schema_path), pg.load_rules(rules_path)
        problems = pg.check(schema, rules)
        if problems:
            raise SystemExit("the rules do not fit the state spec:\n" + "\n".join(problems[:40]))
        say(f"schema {schema_path} ({schema.sha256[:12]}), rules {rules_path}")
        found_in, found = code_findings(app.name, app.version)
        if found:  # what this deploy's bodies are to answer, kept with it
            show_findings(found_in, found)
            run.file("code_findings.json").write_text(
                json.dumps({"step4": found_in, "findings": found}, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8")
        if app.create:
            app.own_cluster()
        else:
            app.env_up()
        with connect(app.admin()) as c:
            exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [app.db]).fetchone()
            if exists and not replace:
                raise SystemExit(f"{app.db} exists: `upgrade` brings it to the latest state spec with its rows, and "
                                 "`up --replace` drops it and makes it again")
            stop_server(app)
            free_port(app)
            if exists:
                c.execute(f"DROP DATABASE {pg.ident(app.db)} WITH (FORCE)")
            if app.create:
                c.execute(f"CREATE DATABASE {pg.ident(app.db)}")
            else:
                template = app.d["template"]
                if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [template]).fetchone():
                    raise SystemExit(f"the template database {template} does not exist: make it first, or name the "
                                     f"original app's environment as deploy.env, whose `snapshot` makes it")
                c.execute(f"CREATE DATABASE {pg.ident(app.db)} TEMPLATE {pg.ident(template)}")
        import runtime_tester  # noqa: PLC0415 - the users' password is derived the way a twin run derives it
        user_password = runtime_tester.users_password(app.superuser_password())
        sql = pg.emit(schema, rules, base=app.d.get("base"), create=app.create, owner=app.d.get("owner"),
                      trace=bool(app.d.get("trace")))
        with connect(app.admin(app.db)) as c:
            c.execute(sql)
            login_roles(c, app, schema.name, user_password)
            c.execute("ANALYZE")  # the rows are in, and the app state added tables, columns and indexes to them
            types = column_types(c, schema.name)
            clock = pg.clock_report(c, schema.name, app.d.get("base") or f"{schema.name}_app")
        if clock:  # the app state reads the app's clock only (../exoapp/pg.py, Time)
            raise SystemExit(f"{app.db} reads PostgreSQL's own clock, not the app's (exoapp.now()):\n" + "\n".join(clock))
        say("nothing in the app state reads PostgreSQL's clock but exoapp.now()")
        say(f"built the app state in {app.db} ({'a new app' if app.create else 'a port over ' + app.d['template']}), "
            f"login roles for {', '.join(app.users)}")

        serve_version(app, run, schema, rules, (schema_path, rules_path, origin), types, user_password,
                      made="new app" if app.create else f"port over {app.d['template']}")
        say(f"deployed: {run.folder}")


def serve_version(app: App, run: runs.Run, schema: Any, rules: Any, inputs: tuple[Path, Path, dict[str, Any]],
                  types: dict[str, dict[str, str]], user_password: str, made: str, keep_tokens: bool = False) -> None:
    """The server and the state documentation of the version that the app's database now holds: its secrets, its
    configuration, the server started and asked once by every user, and the run's record. With keep_tokens a user who has
    tokens keeps them."""
    from exoapp import agent_description

    schema_path, rules_path, origin = inputs
    # secrets: the roles' password, the tokens, the server's config
    tokens = {u: {kind: token_of(app, kind, u) if keep_tokens else secrets.token_urlsafe(32)
                  for kind in ("agent", "device")} for u in app.users}
    hashed = {kind: {hashlib.sha256(t[kind].encode()).hexdigest(): u for u, t in tokens.items()}
              for kind in ("agent", "device")}
    write_secret(app.secrets / "tokens.json", json.dumps(hashed, indent=1))
    for u, t in tokens.items():
        write_secret(app.secrets / f"agent-{u}.json",
                     json.dumps({"url": f"http://127.0.0.1:{app.port}", "token": t["agent"]}))
        write_secret(app.secrets / f"device-{u}.json",
                     json.dumps({"url": f"http://10.0.2.2:{app.port}", "token": t["device"]}))
    live = run.file("server")
    live.mkdir(exist_ok=True)
    schema_copy, rules_copy = run.file("schema.md"), run.file("rules.compiled.json")
    shutil.copyfile(schema_path, schema_copy)
    shutil.copyfile(rules_path, rules_copy)
    bodies = (app.home / app.d["bodies"]).resolve() if app.d.get("bodies") else None
    conf = {"app": schema.name, "listen": "127.0.0.1", "port": app.port,
            "db": {"admin": app.admin(), "dbname": app.db, "user_password": user_password},
            "schema": str(schema_copy), "rules": str(rules_copy), "tokens": str(app.secrets / "tokens.json"),
            "device_wait": app.device_wait, "idle": 900, "bodies": str(bodies) if bodies else None,
            "worker": {"base": app.d.get("base"), "role": app.d.get("owner"), "one": bool(app.d.get("one_worker"))},
            "run_dir": str(live),
            "log": str(live / "requests.jsonl"),
            **{k: app.d[k] for k in ("max_body", "max_sessions", "pool", "acts_for") if k in app.d}}
    if app.d.get("files"):
        conf["files"] = {**app.d["files"], "root": str((app.home / app.d["files"]["root"]).expanduser().resolve())}
    if app.d.get("trace"):
        conf["trace"] = str(live / "trace.jsonl")
        conf["documentation"] = str(run.file("agent_description.md"))  # written below; the server reads it later
    write_secret(app.secrets / "server.json", json.dumps(conf, indent=1))

    h = start_server(app, live)
    smoke = {u: run_sql(app, u, "SELECT me() AS me") for u in app.users}
    for u, out in smoke.items():  # me() has the app's id type (Firefly III's is an integer)
        if not out.get("ok") or [str(r.get("me")) for r in out["result"]] != [u]:
            raise SystemExit(f"the first statement as {u} answered {out}")
    say(f"each user's agent reaches the app as that user: {', '.join(app.users)}")

    description = agent_description.describe(schema, rules, types)
    run.file("agent_description.md").write_text(
        description + f"\nThe app's server: `POST http://127.0.0.1:{app.port}/sql` with "
        '{"sql": ..., "params": ..., "session": ...} and the user\'s agent token '
        f"(in {app.secrets}/agent-<user>.json).\n", encoding="utf-8")
    record = {"app": app.name, "version": app.version, "inputs": origin,
              "schema": {"file": str(schema_path), "sha256": sha256(schema_path)},
              "rules": {"file": str(rules_path), "sha256": sha256(rules_path)},
              "database": {"host": "127.0.0.1", "port": app.db_port, "dbname": app.db, "made": made},
              "users": app.users, "server": {"session": app.session, "url": f"http://127.0.0.1:{app.port}",
                                             "device_wait": app.device_wait, "health": h},
              "secrets": str(app.secrets)}
    run.file("deploy.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def token_of(app: App, kind: str, user: str) -> str:
    """The user's agent or device token as an earlier deploy drew it, or a new one."""
    path = app.secrets / f"{kind}-{user}.json"
    return json.loads(path.read_text(encoding="utf-8"))["token"] if path.exists() else secrets.token_urlsafe(32)


def start_server(app: App, live: Path) -> dict[str, Any]:
    """The server on SECRETS' server.json, in tmux, from this code; its console goes to live/console.log. Its /health,
    once it answers with the app, the state spec and the rules of that server.json: the port is asked, and another
    program may be the one that answers there."""
    from exoapp import schema as S

    conf = json.loads((app.secrets / "server.json").read_text(encoding="utf-8"))
    schema = S.load(Path(conf["schema"]))
    version = {"app": schema.name, "schema": schema.sha256[:12], "rules": sha256(Path(conf["rules"]))[:12]}

    def console() -> str:
        path = live / "console.log"
        return path.read_text(encoding="utf-8", errors="replace")[-3000:] if path.exists() else ""

    free_port(app)
    command = (f"cd {shlex.quote(str(HERE))} && exec {shlex.quote(sys.executable)} -I deploy.py "
               f"{shlex.quote(str(app.home / 'app.json'))} serve >> {shlex.quote(str(live / 'console.log'))} 2>&1")
    sh(["tmux", "new-session", "-d", "-s", app.session, command])
    deadline, h = time.monotonic() + START_WAIT, None
    while h is None or {k: h.get(k) for k in version} != version:
        time.sleep(0.5)
        h = health(app)
        if not tmux_has(app.session):
            raise SystemExit(f"the server ended as it started\n{console()}")
        if time.monotonic() > deadline:
            raise SystemExit(f"the server did not answer /health in {START_WAIT:g} s; the port answers {h}\n{console()}")
    say(f"server {app.session} on 127.0.0.1:{app.port}: {json.dumps(h)}")
    return h


def stop_server(app: App) -> bool:
    """Stop the server; whether it was running."""
    if not tmux_has(app.session):
        return False
    sh(["tmux", "kill-session", "-t", app.session])
    say(f"stopped the running server {app.session}")
    return True


def login_roles(c: Any, app: App, name: str, password: str) -> None:
    """A login role in the app's database for each of the app's users."""
    from exoapp import pg

    for u in app.users:
        c.execute(pg.user_sql(name, u, password=password))
        # a role made earlier on this server (a twin run's) keeps its password unless it is set again
        c.execute(f"ALTER ROLE {pg.ident(pg.role_name(name, u))} PASSWORD {pg.literal(password)}")


# ── upgrade ──────────────────────────────────────────────────────────────────────────────────────────────────────
def upgrade(app: App, drop: list[str], fill: Path | None) -> None:
    """The app's latest state spec and rules over the rows of the running app (../exoapp/upgrade.py). What stands in the
    way is told while the version from before still runs; an upgrade that fails leaves it running."""
    from exoapp import pg
    from exoapp import schema as S
    from exoapp import upgrade as U

    schema_path, rules_path, origin = app.inputs()
    with runs.Run.open(app.name, app.version, "step3", "upgrade") as run:
        schema, rules = S.load(schema_path), pg.load_rules(rules_path)
        say(f"schema {schema_path} ({schema.sha256[:12]}), rules {rules_path}")
        over = {"base": app.d.get("base"), "create": app.create}
        filled = fill.read_text(encoding="utf-8") if fill is not None else None
        with connect(app.admin()) as c:
            if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [app.db]).fetchone():
                raise SystemExit(f"{app.db} does not exist: `up` makes the app's first version")
        with connect(app.admin(app.db)) as c:
            stands = U.problems(c, schema, rules, drop=drop, **over)
        if stands:
            raise SystemExit("not upgraded, the version from before goes on:\n" + "\n".join(stands) +
                             "\n`--drop NAME` lets the data of a table or column go; `--fill FILE` is SQL that copies it first")
        ran = stop_server(app)
        try:
            free_port(app)
            kept = back_up(app, run.file("backup") / f"{app.db}.dump")
            with connect(app.admin(app.db)) as c:
                done = U.upgrade(c, schema, rules, owner=app.d.get("owner"), trace=bool(app.d.get("trace")), drop=drop,
                                 fill=filled, **over)
        except BaseException as e:  # the database is as it was
            if ran:
                try:
                    start_server(app, Path(json.loads((app.secrets / "server.json").read_text(encoding="utf-8"))["run_dir"]))
                except SystemExit as again:
                    raise SystemExit(f"not upgraded: {e}\nand the version from before did not start again: {again}") from e
                say("not upgraded: the version from before is running again")
            if isinstance(e, U.UpgradeError):
                raise SystemExit(str(e)) from None
            raise
        say(f"upgraded {app.db}; the database as it was is in {kept}")
        for line in done.lines():
            say(f"  {line}")
        import runtime_tester  # noqa: PLC0415 - as in `up`
        user_password = runtime_tester.users_password(app.superuser_password())
        with connect(app.admin(app.db)) as c:
            login_roles(c, app, schema.name, user_password)
            types = column_types(c, schema.name)
        serve_version(app, run, schema, rules, (schema_path, rules_path, origin), types, user_password,
                      made=f"upgraded; as it was: {kept}", keep_tokens=True)
        say(f"deployed: {run.folder}")


def back_up(app: App, path: Path) -> Path:
    """A pg_dump (-Fc) of the app's database, readable by its owner only, and read back once."""
    path.parent.mkdir(mode=0o700, exist_ok=True)
    there = ["docker", "exec", "-i", app.container] if app.create else \
        ["docker", "run", "--rm", "-i", "--network", "host", "-e", "PGPASSWORD", PG_IMAGE]
    at = ["-U", "postgres"] + ([] if app.create else ["-h", "127.0.0.1", "-p", str(app.db_port)])
    env = {**os.environ, "PGPASSWORD": app.superuser_password()}
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        done = subprocess.run([*there, "pg_dump", *at, "-Fc", app.db], stdout=f, stderr=subprocess.PIPE, env=env, check=False)
    with open(path, "rb") as f:
        listed = subprocess.run([*there, "pg_restore", "--list"], stdin=f, capture_output=True, env=env, check=False)
    if done.returncode or listed.returncode or b"TABLE DATA" not in listed.stdout:
        raise SystemExit(f"the dump of {app.db} failed: {(done.stderr + listed.stderr).decode(errors='replace')[-2000:]}")
    return path


def serve(app: App) -> None:
    from exoapp import server
    server.serve(json.loads((app.secrets / "server.json").read_text(encoding="utf-8")))


# ── the emulator and the client app ──────────────────────────────────────────────────────────────────────────────
def adb(*args: str, check: bool = True, stdin: bytes | None = None, timeout: float = 120) -> str:
    done = sh([str(ADB), "-s", EMULATOR, *args], check=check, stdin=stdin, timeout=timeout)
    return (done.stdout or b"").decode(errors="replace")


def emulator_up() -> None:
    if adb("get-state", check=False).strip() == "device":
        return
    log = WORK / "console" / "emulator.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "ANDROID_SDK_ROOT": str(SDK), "ANDROID_HOME": str(SDK)}
    with open(log, "ab") as f:
        subprocess.Popen([str(EMULATOR_BIN), "-avd", AVD, "-read-only", "-port", str(EMULATOR_PORT), "-no-window",
                          "-no-audio", "-no-snapshot", "-no-boot-anim", "-gpu", "swiftshader_indirect"],
                         stdout=f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        if adb("shell", "getprop", "sys.boot_completed", check=False, timeout=20).strip() == "1":
            say(f"emulator {EMULATOR} ({AVD}, read-only) booted")
            return
        time.sleep(3)
    raise SystemExit(f"emulator {EMULATOR} did not boot in 240 s (see {log})")


def emulator_down() -> None:
    if adb("get-state", check=False).strip() == "device":
        adb("emu", "kill", check=False)
        say(f"emulator {EMULATOR} stopped")
    else:
        say(f"emulator {EMULATOR} was not running")


def gradle() -> Path:
    dists = Path.home() / ".gradle" / "wrapper" / "dists" / f"gradle-{GRADLE_VERSION}-bin"
    found = sorted(dists.glob(f"*/gradle-{GRADLE_VERSION}/bin/gradle"))
    if not found:
        raise SystemExit(f"no Gradle {GRADLE_VERSION} under {dists}")
    return found[0]


def client(app: App) -> None:
    with runs.Run.open(app.name, app.version, "step3", "client") as run:
        if health(app) is None:
            raise SystemExit(f"the server of {app.name} is not up: `up` first")
        build = WORK / "build" / app.deployment / "client_app"
        if build.exists():
            shutil.rmtree(build)
        shutil.copytree(CLIENT, build)
        env = {**os.environ, "JAVA_HOME": JAVA_HOME, "ANDROID_HOME": str(SDK), "ANDROID_SDK_ROOT": str(SDK)}
        started = time.monotonic()
        done = sh([str(gradle()), "-p", str(build), "--no-daemon", "--console=plain", f"-PappName={app.deployment}",
                   "assembleDebug"], env=env, timeout=1800)
        (run.file("gradle.log")).write_bytes(done.stdout + done.stderr)
        apk = build / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
        kept = run.file(f"client-{app.deployment}.apk")
        shutil.copyfile(apk, kept)
        say(f"built {kept.name} in {time.monotonic() - started:.0f} s")

        emulator_up()
        user = app.users[0]
        adb("install", "-r", "-g", str(kept), timeout=300)
        adb("shell", "pm", "grant", app.package, "android.permission.POST_NOTIFICATIONS", check=False)
        config = (app.secrets / f"device-{user}.json").read_bytes()
        adb("shell", f"run-as {app.package} sh -c 'mkdir -p files && cat > files/device.json'", stdin=config)
        adb("shell", "am", "force-stop", app.package)
        adb("shell", "am", "start", "-n", f"{app.package}/{CLIENT_MAIN}")
        deadline, h = time.monotonic() + 90, None
        while time.monotonic() < deadline:
            h = health(app)
            if h and h.get("devices", 0) >= 1:
                break
            time.sleep(2)
        if not h or h.get("devices", 0) < 1:
            raise SystemExit(f"the client app did not reach the server in 90 s; logcat:\n{logcat()}")
        say(f"the client app on {EMULATOR} follows {app.name} as {user}: {json.dumps(h)}")
        record = {"app": app.name, "package": app.package, "user": user,
                  "apk": {"file": kept.name, "sha256": sha256(kept)}, "gradle": GRADLE_VERSION, "agp": AGP_VERSION,
                  "java": JAVA_HOME, "emulator": {"serial": EMULATOR, "avd": AVD, "read_only": True},
                  "device_follows": h.get("device follows"), "health": h}
        run.file("client.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def logcat(lines: int = 40) -> str:
    return "\n".join(adb("logcat", "-d", "-s", "statecentric", check=False).splitlines()[-lines:])


def notifications(package: str) -> list[str]:
    """The notifications the package shows now, one line each (dumpsys)."""
    out = adb("shell", "dumpsys", "notification", "--noredact", check=False)
    return [line.strip() for line in out.splitlines() if f"pkg={package}" in line and "NotificationRecord" in line]


# ── status and down ──────────────────────────────────────────────────────────────────────────────────────────────
def status(app: App) -> None:
    say(f"server {app.session}: {'running' if tmux_has(app.session) else 'not running'}; health {health(app)}")
    try:
        with connect(app.admin()) as c:
            say(f"database {app.db}: {'exists' if c.execute('SELECT 1 FROM pg_database WHERE datname = %s', [app.db]).fetchone() else 'none'}")
    except Exception as e:  # noqa: BLE001
        say(f"database server: {type(e).__name__}: {e}")
    up_ = adb("get-state", check=False).strip() == "device"
    say(f"emulator {EMULATOR}: {'up' if up_ else 'down'}")
    if up_:
        installed = app.package in adb("shell", "pm", "list", "packages", app.package, check=False)
        say(f"client app {app.package}: {'installed' if installed else 'not installed'}")


def down(app: App, keep_env: bool = False) -> None:
    from exoapp import pg

    with runs.Run.open(app.name, app.version, "step3", "down"):
        stop_server(app)
        if adb("get-state", check=False).strip() == "device":
            adb("uninstall", app.package, check=False)
            say(f"removed {app.package} from {EMULATOR}")
            # the emulator is there for the client apps: with none of ours left on it, it stops too
            others = adb("shell", "pm", "list", "packages", CLIENT_PREFIX, check=False).split()
            if others:
                say(f"{EMULATOR} stays up for {', '.join(p.removeprefix('package:') for p in others)}")
            else:
                emulator_down()
        try:
            with connect(app.admin()) as c:
                c.execute(f"DROP DATABASE IF EXISTS {pg.ident(app.db)} WITH (FORCE)")
                say(f"dropped {app.db}")
        except Exception as e:  # noqa: BLE001 - an own cluster may be gone already
            say(f"database: {type(e).__name__}: {e}")
        if app.create:
            sh(["docker", "rm", "-f", app.container], check=False)
            say(f"removed the container {app.container}")
        if app.secrets.exists():
            shutil.rmtree(app.secrets)
            say(f"removed {app.secrets}")
        if not app.create and not keep_env:  # a port's original app and its cluster, the template with them
            with applock.holding(applock.key_for_port(app.db_port), purpose=f"deploy down, {app.name} {app.version}"):
                app.env("down")
        elif not app.create:
            say("the original app's environment stays up (--keep-env)")


def main(argv: list[str] | None = None) -> int:
    if socket.gethostname() != runs.HOST:
        raise SystemExit(f"deploy.py runs on {runs.HOST} (set APP_BUILDER_HOST to this machine)")
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["emulator"]:
        if args[1:] == ["up"]:
            emulator_up()
        elif args[1:] == ["down"]:
            emulator_down()
        else:
            raise SystemExit("emulator up|down")
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app_json")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("up")
    s.add_argument("--replace", action="store_true")
    s = sub.add_parser("upgrade")
    s.add_argument("--drop", action="append", default=[], metavar="NAME")
    s.add_argument("--fill", type=Path, metavar="FILE")
    sub.add_parser("client")
    sub.add_parser("serve")
    s = sub.add_parser("sql")
    s.add_argument("user")
    s.add_argument("statement")
    s.add_argument("--session")
    sub.add_parser("status")
    sub.add_parser("findings")
    sub.add_parser("down").add_argument("--keep-env", action="store_true")
    a = ap.parse_args(args)
    app = App(a.app_json)
    if a.command == "up":
        up(app, a.replace)
    elif a.command == "upgrade":
        upgrade(app, a.drop, a.fill)
    elif a.command == "client":
        client(app)
    elif a.command == "serve":
        serve(app)
    elif a.command == "sql":
        say(json.dumps(run_sql(app, a.user, a.statement, a.session), ensure_ascii=False, indent=1))
    elif a.command == "status":
        status(app)
    elif a.command == "findings":
        show_findings(*code_findings(app.name, app.version))
    else:
        down(app, a.keep_env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
