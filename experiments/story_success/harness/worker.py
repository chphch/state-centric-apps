"""One agent run inside the sandbox (sandbox.py starts it in a container with no Docker socket, no secrets folder and
no write access outside its run folder): shared/eval/runner.py's CodeAct loop (solve, unchanged) over one of the two
interfaces of ../README.md §세 조건, with PooledModel as the model. The run's spec says everything it needs; the run
reaches its app only through the URL and credential in the spec, as that one user.

    python3 -I worker.py SPEC.json     writes run.json beside SPEC.json; exits 3 with no run.json when no model
                                       endpoint answered (the run is run again)

SPEC.json:
    {"run_id": "...", "kind": "sql" | "api", "prompt": "<the whole prompt text, the task in it>",
     "now": "<ISO 8601 with offset>", "zone": "<IANA zone>", "seed": 100, "max_steps": 40,
     "model": {"state": "<endpoints.json>", "name": "google/gemma-4-31B-it"},
     "app": "<prefix>", "app_description": "<one line>",
     # kind sql:
     "server": {"url": "http://127.0.0.1:<port>", "token": "<the run's agent token>"},
     "documentation": {"usage": "<text>", "tables": [{"name": "<prefix>.<table>", "summary": "...", "doc": "..."}]},
     # kind api:
     "api": {"base": "http://127.0.0.1:<port>", "headers": {...}, "functions": [<api_functions.py's spec>]}}

The SQL interface is what the state-centric agent gets (../README.md §조건 2, 3): apis.sql.execute(sql, params) posts
the statement to our server's /sql as the run's user and returns the result, or raises with the server's error;
apis.sql.show_table_descriptions(app_name) and show_table_doc(app_name, table_name) give the state documentation a
table at a time. The API interface is the API agent's (§조건 1): shared/eval/appframe.function_apis over one
function per operation, each an HTTP request to the app as the user. Both get apis.supervisor and apis.api_docs.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED_EVAL = HERE.parents[1] / "shared" / "eval"
sys.path[:0] = [str(SHARED_EVAL), str(HERE)]
import runner  # noqa: E402  (shared/eval/runner.py: solve)
from apis import SUPERVISOR_DOC, Apis, App, Supervisor  # noqa: E402
import pooled_model  # noqa: E402

HTTP_TIMEOUT = 300  # seconds one statement or API request may take


class Model:
    """PooledModel with its context error turned into runner's, which solve() ends the run on."""

    def __init__(self, pooled: pooled_model.PooledModel):
        self.pooled = pooled

    def __call__(self, messages):
        try:
            return self.pooled(messages)
        except pooled_model.ContextFull as e:
            raise runner.ContextFull(str(e)) from e


def _post(url: str, body: dict[str, Any], headers: dict[str, str]) -> Any:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
        return json.loads(r.read())


def sql_apis(spec: dict[str, Any], supervisor: Supervisor) -> tuple[Apis, list[dict[str, Any]]]:
    server, app = spec["server"], spec["app"]
    docs = spec["documentation"]
    tables = {t["name"]: t for t in docs["tables"]}
    calls: list[dict[str, Any]] = []
    auth = {"Authorization": f"Bearer {server['token']}"}

    def execute(sql: str, params: Any = None) -> Any:
        record: dict[str, Any] = {"sql": sql, "params": params}
        calls.append(record)
        started = time.time()
        try:
            out = _post(f"{server['url']}/sql", {"sql": sql, "params": params, "session": "agent"}, auth)
        except urllib.error.HTTPError as e:
            out = {"ok": False, "error": f"HTTP {e.code}: {e.read()[:1000].decode(errors='replace')}"}
        record["seconds"] = round(time.time() - started, 3)
        if out.get("ok"):
            record["outcome"] = "taken"
            return out.get("result")
        record["outcome"], record["error"] = "refused", str(out.get("error"))[:2000]
        raise Exception(record["error"])

    def show_table_descriptions(app_name: str) -> list[dict[str, str]]:
        if app_name != app:
            raise Exception(f"No app named '{app_name}' found.")
        return [{"name": t["name"], "description": t["summary"]} for t in docs["tables"]]

    def show_table_doc(app_name: str, table_name: str) -> str:
        if app_name != app:
            raise Exception(f"No app named '{app_name}' found.")
        name = table_name if "." in table_name else f"{app}.{table_name}"
        if name not in tables:
            raise Exception(f"No table named '{table_name}' found in the {app} app.")
        return tables[name]["doc"]

    # the usage paragraph (docs["usage"]) is in the prompt itself, where the state-centric prompt names it
    descriptions = [{"name": app, "description": spec["app_description"]}, SUPERVISOR_DOC]
    return Apis({"sql": App("sql", {"execute": execute, "show_table_descriptions": show_table_descriptions,
                                    "show_table_doc": show_table_doc}),
                 "supervisor": App("supervisor", {"complete_task": supervisor.complete_task}),
                 "api_docs": App("api_docs", {"show_app_descriptions": lambda: descriptions})}), calls


def http_function(base: str, headers: dict[str, str], f: dict[str, Any], log: list[dict[str, Any]]):
    """One operation as a function of named arguments: path parameters fill the path, the rest go in the query of a
    GET or HEAD and in the JSON body otherwise. A DELETE's arguments go in the body too, and a DELETE without any
    sends none: of condition 1's apps only Immich's DELETEs take arguments (the ids to delete, a force flag), and it
    reads them from the JSON body (its controllers' @Body; adapter.py's header says so too); wger's take none and
    ListenBrainz has no DELETE. The app's answer comes back as JSON when it is JSON, else as text; a 4xx or 5xx answer
    raises with its body. Every request is logged with its status."""
    method, path_t, path_params = f["method"], f["path"], list(f.get("path_params") or [])

    def call(**kwargs: Any) -> Any:
        path = path_t
        for p in path_params:
            if p not in kwargs:
                raise Exception(f"{f['name']} needs the argument '{p}'")
            path = path.replace("{" + p + "}", urllib.parse.quote(str(kwargs.pop(p)), safe=""))
        data, url, hdrs = None, base.rstrip("/") + path, {"Accept": "application/json", **headers}
        if method in ("GET", "HEAD"):
            if kwargs:
                url += ("&" if "?" in url else "?") + urllib.parse.urlencode(kwargs, doseq=True)
        elif method == "DELETE" and not kwargs:
            pass
        else:
            data = json.dumps(kwargs).encode()
            hdrs["Content-Type"] = "application/json"
        entry: dict[str, Any] = {"method": method, "url": url[len(base.rstrip('/')):]}
        log.append(entry)
        started = time.time()
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                status, text = r.status, r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            entry.update(status=e.code, seconds=round(time.time() - started, 3))
            with e:  # the refused answer's connection is closed, not left to the collector
                body = e.read()[:2000].decode(errors="replace")
            raise Exception(f"HTTP {e.code}: {body}") from None
        entry.update(status=status, seconds=round(time.time() - started, 3))
        try:
            return json.loads(text) if text.strip() else None
        except ValueError:
            return text

    return call


def api_apis(spec: dict[str, Any], supervisor: Supervisor) -> tuple[Apis, list[dict[str, Any]], list[dict]]:
    import appframe  # noqa: PLC0415 - shared/eval/appframe.py: function_apis
    api, http_log = spec["api"], []
    functions = {f["name"]: appframe.Function(call=http_function(api["base"], api.get("headers") or {}, f, http_log),
                                              description=f["description"], parameters=f.get("parameters") or [])
                 for f in api["functions"]}
    apis, calls = appframe.function_apis(spec["app"], spec["app_description"], functions, supervisor)
    return apis, calls, http_log


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def loopback_only() -> None:
    """Sockets of this process connect only to this machine's loopback, where the run's app, our server and the model
    forwards listen. The container shares the host's network (those all bind 127.0.0.1 there), so without this the
    agent's code could reach other machines; with it, a connection elsewhere raises PermissionError."""
    import socket  # noqa: PLC0415

    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def allowed(sock: socket.socket, address: Any) -> bool:
        return sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple) \
            and str(address[0]) in LOOPBACK

    def connect(self, address):  # noqa: ANN001
        if not allowed(self, address):
            raise PermissionError(f"network access to {address!r} is not allowed: only this machine's apps")
        return real_connect(self, address)

    def connect_ex(self, address):  # noqa: ANN001
        if not allowed(self, address):
            raise PermissionError(f"network access to {address!r} is not allowed: only this machine's apps")
        return real_connect_ex(self, address)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


def main(argv: list[str]) -> int:
    spec_path = Path(argv[1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    out = spec_path.parent / "run.json"
    loopback_only()
    os.environ["TZ"] = spec["zone"]  # the user's zone for the agent's code
    time.tzset()
    now = datetime.fromisoformat(spec["now"])
    supervisor = Supervisor()
    http_log: list[dict[str, Any]] = []
    if spec["kind"] == "sql":
        apis, calls = sql_apis(spec, supervisor)
    else:
        apis, calls, http_log = api_apis(spec, supervisor)
    pooled = pooled_model.PooledModel(Path(spec["model"]["state"]), spec["model"]["name"], int(spec["seed"]),
                                      spec["run_id"])
    started = time.time()
    try:
        result = runner.solve(spec["prompt"], apis, supervisor, Model(pooled), int(spec["max_steps"]), now)
    except pooled_model.NoEndpoint as e:
        print(f"[worker] {spec['run_id']}: {e}; no run.json", file=sys.stderr)
        return 3
    result.update({"run_id": spec["run_id"], "kind": spec["kind"], "seed": spec["seed"], "now": spec["now"],
                   "model": spec["model"]["name"], "calls": calls, "http": http_log, "model_steps": pooled.steps,
                   "wall_seconds": round(time.time() - started, 1)})
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    print(f"[worker] {spec['run_id']}: steps {result['steps']}, completed {result['completed']}, "
          f"answer {str(result['answer'])[:80]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
