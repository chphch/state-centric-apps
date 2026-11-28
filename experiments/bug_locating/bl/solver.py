"""The Solver (backend.py): the user's agent solving one request on a version of the app.

HarnessSolver is the first experiment's state-centric agent (../../story_success/harness/state_runner.py: CodeAct on
b200's Gemma-4 31B, temperature 0, one fresh copy of the start database and our server per run, the agent's code in the
harness's sandbox): `solve` writes the version's files and documentation where the harness reads them, runs one unit,
and reads back what the agent committed. It needs b200's model servers (endpoints.py's state folder), so a trial
without b200 uses ScriptedSolver, which does what a file says: for each request text the statements to send, as the
agent would have, run through the same backend as the replay, so the end state and the checks are read the same way.

Each solver also gives the debugging process its request-solving agent for the recompose test (`agent(version)`,
../../shared/debugging/confirm.py Agent): ScriptedSolver sends its statements; HarnessSolver runs the same sandboxed
worker with its statements relayed to the process's copy (Relay), so the agent's code never runs in this process."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import secrets
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from . import common
from .backend import Backend
from .version import Version


def _literal(v: Any) -> str:
    """A value as an SQL literal: what psycopg's client-side binding writes for the JSON types a call's params hold."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if not isinstance(v, str):
        v = json.dumps(v, ensure_ascii=False)
    return "'" + v.replace("'", "''") + "'"


def inline(sql: str, params: Any) -> str:
    """`sql` with its parameters written in, by psycopg's placeholder rules (%s, %b, %t in order, %(name)s by name, %%
    for a percent sign), so a statement the agent sent with params replays as the same statement. Without params the
    text is as sent: psycopg leaves a statement without params alone, percent signs included."""
    if params is None:
        return sql
    out, i, n = [], 0, 0
    while i < len(sql):
        ch = sql[i]
        if ch != "%":
            out.append(ch)
            i += 1
            continue
        nxt = sql[i + 1:i + 2]
        if nxt == "%":
            out.append("%")
            i += 2
        elif nxt in ("s", "b", "t"):
            out.append(_literal(params[n]))
            n += 1
            i += 2
        elif nxt == "(":
            end = sql.index(")", i)
            out.append(_literal(params[sql[i + 2:end]]))
            i = end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def committed(calls: list[dict[str, Any]]) -> list[str]:
    """The statements that took effect, from the agent's calls in order: a transaction's when its COMMIT was taken and
    none of its statements was refused, and a taken statement outside one (as test_agent.committed in the app builder).
    A statement sent with params comes back with them written in (inline): replaying the text alone loses the values."""
    out: list[str] = []
    tx: list[str] | None = None
    failed = False
    for c in calls:
        sql = inline(str(c.get("sql", "")), c.get("params")).strip()
        head = sql.split(None, 1)[0].upper() if sql else ""
        taken = not (c.get("error") or c.get("outcome") == "refused")
        if tx is None:
            if head in ("BEGIN", "START") and taken:
                tx, failed = [sql], False
            elif taken and head not in ("COMMIT", "END", "ROLLBACK", "ABORT"):
                out.append(sql)
            continue
        if head in ("COMMIT", "END"):
            if taken and not failed:
                out += tx + [sql]
            tx = None
        elif head in ("ROLLBACK", "ABORT"):
            tx = None
        else:
            tx.append(sql)
            failed = failed or not taken
    return out


def read_scripts(scripts: Any) -> dict[str, Any]:
    """{request text: script}, from that dict itself, or a JSON file holding it or a list of scripted candidates
    ({"candidate": {...}, "statements", ...}: run.py scripted-candidates)."""
    data = json.loads(Path(scripts).read_text(encoding="utf-8")) if isinstance(scripts, (str, Path)) else scripts
    if isinstance(data, list):
        return {e["candidate"]["request"]: {k: v for k, v in e.items() if k != "candidate"} for e in data}
    return data


def script_for(s: dict[str, Any], version: Version, seed: int) -> dict[str, Any]:
    """What a scripted agent does on a version in a run: the script's statements and answer, or those of
    `by_seed[str(seed)]` (a run it gets wrong: an agent-planning failure), or those of `unless_doc` when the version's
    documentation lacks `unless_doc.text` (what an agent misled by a documentation bug sends)."""
    from .version import doc_text  # noqa: PLC0415
    out = {"statements": list(s.get("statements") or []), "answer": s.get("answer")}
    alt = (s.get("by_seed") or {}).get(str(seed))
    if alt is not None:
        out = {"statements": list(alt.get("statements") or []), "answer": alt.get("answer")}
    doc = s.get("unless_doc")
    if doc and doc["text"] not in doc_text(version.doc):
        out = {"statements": list(doc.get("statements") or []), "answer": doc.get("answer")}
    return out


class ScriptedSolver:
    """scripts: {request text: {"statements": [...], "answer": text or None, "by_seed", "unless_doc"}} (script_for; a
    JSON file, a dict, or a list of scripted candidates). A request that is not in it is not done: the agent sends
    nothing. `calls` counts the runs."""

    def __init__(self, backend: Backend, scripts: dict[str, Any] | Path):
        self.backend = backend
        self.scripts = read_scripts(scripts)
        self.calls = 0

    def solve(self, version: Version, candidate: dict[str, Any], seed: int) -> dict[str, Any]:
        self.calls += 1
        s = script_for(self.scripts.get(candidate["request"], {"statements": []}), version, seed)
        statements = list(s.get("statements") or [])
        out = self.backend.replay(version, statements, candidate["user"], candidate["now"], initial=version.initial,
                                  checks=[c["sql"] for c in candidate["expected"]["checks"]])
        answer = s.get("answer")
        if answer == FROM_RESULT:  # the agent tells the user what its last read gave
            answer = first_value(next((x.get("result") for x in reversed(out["statements"])
                                       if x.get("outcome") == "taken" and x.get("result")), None))
        return {"statements": statements, "outcomes": out["statements"], "answer": answer,
                "check_rows": out["check_rows"], "state_hash": out["state_hash"], "start_hash": out["start_hash"],
                "ended": "done" if statements or s.get("answer") is not None else "failed: nothing sent"}

    def agent(self, version: Version) -> Callable[[dict[str, Any]], Any]:
        """The process's recompose agent: it sends the statements it holds for the request on the process's copy."""
        def run(task: dict[str, Any]) -> Any:
            self.calls += 1
            s = script_for(self.scripts.get(task["request"], {"statements": []}), version, 100 + int(task.get("run") or 0))
            last = None
            for sql in s.get("statements") or []:
                try:
                    got = task["execute"](sql)
                    last = got if got else last
                except Exception:  # noqa: BLE001 - a refused statement is what the agent sees; it goes on
                    pass
            return first_value(last) if s.get("answer") == FROM_RESULT else s.get("answer")
        return run


FROM_RESULT = "$result"  # a script's answer that is the first value its last read gave (a read request's answer)


def first_value(result: Any) -> str | None:
    """The first value of a statement's rows (a list of dicts, or replay's text of it), as the user is told it."""
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return result
    if isinstance(result, list) and result and isinstance(result[0], dict) and result[0]:
        v = next(iter(result[0].values()))
        return None if v is None else str(v)
    return None


_PATCH_LOCK = threading.Lock()
_START_LOCK = threading.Lock()
DOC_FILE = "documentation.json"  # beside a version's schema.md (HarnessSolver.three_for): the documentation it runs with


def _harness() -> Any:
    """../../story_success/harness (state_runner, sandbox, common), on sys.path, with App.documentation reading a
    version's own documentation when its folder holds one (DOC_FILE; a documentation bug must reach the agent as it
    is) and the harness's own otherwise. The documentation is the folder's, not a value swapped in for a run, so runs
    of different versions may go at once."""
    here = common.EXPERIMENTS / "story_success" / "harness"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import state_runner  # noqa: PLC0415
    return _patch(state_runner)


def _patch(sr: Any) -> Any:
    with _PATCH_LOCK:
        if not getattr(sr.App, "_bl_patched", False):
            own = sr.App.documentation

            def documentation(self_: Any, db: str) -> dict[str, Any]:
                f = Path(self_.schema_path).parent / DOC_FILE
                return common.read_json(f) if f.exists() else own(self_, db)
            sr.App.documentation = documentation
            sr.App._bl_patched = True
    return sr


def _facts_zone() -> tuple[str, str] | None:
    """The person's zone and the words the first experiment's prompts give it (its facts' ZONE and ZONE_TEXT, which
    driver.runner_rows and driver.zone_text read), or None when the file is not there."""
    import importlib.util  # noqa: PLC0415
    path = common.EXPERIMENTS / "extended_app_success" / "scripts" / "facts.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("bl_facts", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ZONE, module.ZONE_TEXT


class Relay:
    """Our server's /sql for one recompose run, on 127.0.0.1 with a token made for it: the sandboxed worker sends the
    agent's statements here (worker.py sql_apis, the same body and answer as exoapp/server.py), and each goes to the
    debugging process's `execute` on its copy (the user's agent interface there). Nothing else is served."""

    def __init__(self, execute: Callable[..., Any]):
        from exoapp.agent_interface import SQLError  # noqa: PLC0415
        from exoapp.server import to_json  # noqa: PLC0415
        self.token = secrets.token_urlsafe(24)
        relay = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # noqa: D401 - quiet
                pass

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/sql" or self.headers.get("Authorization") != f"Bearer {relay.token}":
                    self.send_response(403)
                    self.end_headers()
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                try:
                    out = {"ok": True, "result": execute(body.get("sql"), body.get("params"))}
                except SQLError as e:
                    out = {"ok": False, "error": str(e)}
                except Exception as e:  # noqa: BLE001 - what the agent sees, as the server reports a lost session
                    out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                data = json.dumps(out, ensure_ascii=False, default=to_json).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class HarnessSolver:
    """The first experiment's agent on b200 (state_runner.run_unit), bound to a version of the app.

    - The harness's App reads its cluster from app.json's deploy settings; ours is the experiment's own PostgreSQL
      (run.py init), so `app_json_for` writes a copy of app.json whose cluster is the backend's and whose paths are
      absolute, and every start database is built there.
    - The version's state spec and translated rules go in a folder shaped like step 3's (schema.md,
      rules.compiled.json), from which the harness's server runs, with the version's documentation beside them, which
      the agent gets in place of the one the harness would make (_harness: a documentation bug must reach the agent as
      it is). Runs may go at once (step 2's workers): what they share is written once, under a lock.
    - The start database is the version's start state (`initial`, a database of the backend's cluster) with that
      version's app state built over it and the clock at the request's time (state_runner.make_start), kept by what makes
      the version and the time.
    - A run whose run.json is there is not run again (an interrupted step goes on where it stopped); its statements are
      replayed on the backend to read the candidate's checks and the end state, as the grading reads them.

    `state` is endpoints.py's state folder (the model servers); `prompt` the first experiment's state-centric prompt."""

    def __init__(self, backend: Any, app_json: Path, prompt: Path, out: Path, state: Path, max_steps: int = 40,
                 name: str | None = None):
        self.backend, self.app_json, self.prompt, self.out, self.state, self.max_steps = \
            backend, Path(app_json), Path(prompt), Path(out), Path(state), max_steps
        self.calls = 0
        self.name = name
        # the app's name and description as the first experiment's driver gives them (driver.APPS_JSON), else app.json's
        apps = common.EXPERIMENTS / "story_support" / "inputs" / "apps.json"
        about = json.loads(apps.read_text(encoding="utf-8")) if apps.exists() else {}
        d = json.loads(self.app_json.read_text(encoding="utf-8"))
        a = about.get(d["name"]) or {}
        self.title, self.what = a.get("name") or d.get("title"), a.get("about") or d.get("what")

    def app_json_for(self) -> Path:
        path = self.out / "app.json"
        with _PATCH_LOCK:
            if getattr(self, "_app_json", None) is None:
                self._app_json = self._write_app_json(path)
        return self._app_json

    def _write_app_json(self, path: Path) -> Path:
        d = json.loads(self.app_json.read_text(encoding="utf-8"))
        home = self.app_json.resolve().parent
        dep = d["deploy"]
        dep["cluster"] = {"port": self.backend.port, "password_file": str(self.backend.password_file)}
        for key in ("bodies", "env"):
            if dep.get(key):
                dep[key] = str((home / dep[key]).resolve())
        common.write_json(path, d)
        return path

    def three_for(self, v: Version) -> Path:
        """The version's folder, written once (DONE marks it whole; runs at once of one version share it)."""
        d = self.out / "versions" / v.digest()[:16]
        with _PATCH_LOCK:
            if not (d / "DONE").exists():
                d.mkdir(parents=True, exist_ok=True)
                (d / "schema.md").write_text(v.schema, encoding="utf-8")
                common.write_json(d / "rules.compiled.json", v.rules)
                common.write_json(d / DOC_FILE, {k: v.doc[k] for k in ("usage", "tables") if k in v.doc})
                (d / "DONE").write_text(v.digest() + "\n")
        return d

    def zone(self, app: Any) -> tuple[str, str]:
        """The zone a request's time is given in, and its words: the person's, as the first experiment gives them
        (its facts' zone, in which the requests are made; driver.runner_rows), else the app's own zone."""
        facts = _facts_zone()
        if facts:
            return facts
        zone = app.schema.time_zone.name if app.schema.time_zone else "UTC"
        return zone, zone

    def start_for(self, sr: Any, app: Any, v: Version, now: str) -> str:
        start = "bl_start_" + hashlib.sha256(f"{v.digest()}|{now}".encode()).hexdigest()[:12]
        with _START_LOCK:  # runs at once of one version make its start database once
            if not _exists(app.cluster, start):
                sr.make_start(app, v.initial or self.backend.template, start, _moment(now, self.zone(app)[0]))
        return start

    def _run(self, sr: Any, v: Version, request: dict[str, Any], seed: int) -> dict[str, Any] | None:
        app_json, three = self.app_json_for(), self.three_for(v)
        app = sr.App(app_json, three)
        start = self.start_for(sr, app, v, request["now"])
        runs = self.out / "runs" / three.name
        run_dir = runs / request["cid"] / f"seed{seed}"
        if (run_dir / "run.json").exists():
            return common.read_json(run_dir / "run.json")
        print(sr.run_unit(app_json.resolve(), three.resolve(), start, request, seed, self.prompt.resolve(),
                          runs.resolve(), self.state.resolve(), self.max_steps, request["zone_text"],
                          title=self.title, what=self.what), flush=True)
        return common.read_json(run_dir / "run.json") if (run_dir / "run.json").exists() else None

    def request_of(self, app: Any, candidate: dict[str, Any]) -> dict[str, Any]:
        zone, zone_text = self.zone(app)
        return {"cid": common.opaque(candidate["id"]), "request": candidate["request"],
                "now": _moment(candidate["now"] or self.backend.now, zone).isoformat(), "zone": zone,
                "zone_text": zone_text, "name": self.name}

    def solve(self, version: Version, candidate: dict[str, Any], seed: int) -> dict[str, Any]:
        sr = _harness()
        sr.sandbox.ensure_image()
        self.calls += 1
        app = sr.App(self.app_json_for(), self.three_for(version))
        request = self.request_of(app, candidate)
        ran = self._run(sr, version, request, seed)
        if ran is None:
            return {"statements": [], "outcomes": [], "answer": None, "check_rows": [], "state_hash": None,
                    "start_hash": None, "ended": "failed: no run.json"}
        statements = committed(ran.get("calls") or [])
        out = self.backend.replay(version, statements, candidate["user"], candidate["now"], initial=version.initial,
                                  checks=[c["sql"] for c in candidate["expected"]["checks"]])
        return {"statements": statements, "outcomes": out["statements"], "answer": ran.get("answer"),
                "check_rows": out["check_rows"], "state_hash": out["state_hash"], "start_hash": out["start_hash"],
                "ended": "done" if ran.get("completed") else "failed: not completed", "steps": ran.get("steps"),
                "run": {"cid": request["cid"], "seed": seed, "version": version.digest()[:16]}}

    def agent(self, version: Version) -> Callable[[dict[str, Any]], Any]:
        """The process's recompose agent (confirm.Agent): the same worker, prompt and documentation as `solve`, in the
        same sandbox, with its statements relayed to the process's copy as the task's user; each run is seed 100 plus
        the run's number. The run's folder is kept under recompose/."""
        sr = _harness()

        def run(task: dict[str, Any]) -> Any:
            sr.sandbox.ensure_image()
            self.calls += 1
            three = self.three_for(version)
            app = sr.App(self.app_json_for(), three)
            zone, zone_text = self.zone(app)
            at = _moment(str(task.get("at") or self.backend.now), zone)
            seed = 100 + int(task.get("run") or 0)
            key = common.sha256_text(f"{version.digest()}|{task['request']}|{at.isoformat()}")[:12]
            run_dir = self.out / "recompose" / three.name / key / f"seed{seed}"
            if (run_dir / "run.json").exists():
                shutil.rmtree(run_dir)  # a recompose run is against this process's copy: always run again
            run_dir.mkdir(parents=True, exist_ok=True)
            doc = common.read_json(three / DOC_FILE)
            request = {"request": task["request"], "now": at.isoformat(), "name": self.name}
            prompt = sr.common.prompt(self.prompt, request, app=app.prefix, app_title=self.title or app.title,
                                      zone_text=zone_text, interface_usage=doc["usage"])
            relay = Relay(task["execute"])
            try:
                spec = {"run_id": f"{app.prefix}/recompose/{key}/seed{seed}", "kind": "sql", "prompt": prompt,
                        "now": at.isoformat(), "zone": zone, "seed": seed, "max_steps": self.max_steps,
                        "model": {"state": "/state/endpoints.json", "name": sr.common.MODEL}, "app": app.prefix,
                        "app_description": self.what or app.what, "server": {"url": relay.url, "token": relay.token},
                        "documentation": doc}
                (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
                os.chmod(run_dir / "spec.json", 0o600)
                sr.sandbox.run_worker(sr.common.code_dir(), run_dir, self.state, sr.RUN_TIMEOUT,
                                      name=f"bl-rc-{key}-{seed}")
                spec["server"]["token"] = "(taken out after the run)"
                (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
            finally:
                relay.stop()
            ran = common.read_json(run_dir / "run.json") if (run_dir / "run.json").exists() else None
            if ran is None:
                raise RuntimeError(f"the recompose run left no run.json ({run_dir})")
            return ran.get("answer")
        return run


def _exists(cluster: Any, name: str) -> bool:
    with cluster.connect() as c:
        return c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone() is not None


def _moment(text: str, zone: str) -> dt.datetime:
    """A request's time in `zone` (the prompt says the time there): a time without a zone is read as one there."""
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    t = dt.datetime.fromisoformat(text)
    return t.astimezone(ZoneInfo(zone)) if t.tzinfo else t.replace(tzinfo=ZoneInfo(zone))
