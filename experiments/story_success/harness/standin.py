"""The outside-service stand-in of experiment 1 (../README.md §정할 것 3): one program on casablanca that takes the place of
every service outside the apps that the requests need (the vocabulary is ../../shared/exoapp/outside.py CATALOG), for
the three conditions alike. It records every call it receives into the run's standin.jsonl and answers each with the
value fixed in advance for the run's request (../scripts/outside.py write: <app>/standin/values.json), or with the
operation's fixed default when the request fixes none. Run it on casablanca. Standard library only.

    python3 -I harness/standin.py up                 start it; STATE/standin.json gets its address
    python3 -I harness/standin.py status             its address, health, and the runs registered now
    python3 -I harness/standin.py down               stop it and remove its network
    python3 -I harness/standin.py serve --out OUT --port 8080    what `up` runs in the container

Where it runs, and why. A container of the sandbox's image (sandbox.py) on its own Docker network ss-standin-net,
made --internal: what runs in it has no way off casablanca, and no port is published, so nothing outside casablanca can
reach it. casablanca's processes reach it at the container's address on that network (the servers of conditions 2
and 3 and the bodies they run, state_runner.py); a container reaches it once attached to the network. The container
has no capabilities, a read-only root, the deployed code read-only, $STORY_SUCCESS_OUT read-only but for runs/ (where it
writes each run's standin.jsonl) and STATE (where it reads the registrations), and casablanca's uid.

Which run a call belongs to. A runner registers each run before the run's app can call out: register() writes
STATE/leases/<key>.json ({app, cond, cid, seed, run_dir}) under a random key, and the process that runs the app's
server-side bodies gets the stand-in's address and the key in its environment (env(): exoapp/outside.py's
EXOAPP_OUTSIDE_URL, EXOAPP_OUTSIDE_RUN), which the client sends with each call. release() removes the registration
when the run's queues are drained. A call with no registered key is refused (HTTP 403) and kept in
STATE/unattributed.jsonl: the stand-in never answers a call it cannot put in a run.

What a call gets back. The request's calls of the same service and operation whose fixed fields (values.json "match")
are all in the call (../scripts/receipts.py, the grader's rule) are candidates; the one with the most fixed fields
answers, the first of them on a tie. Otherwise the operation's default (DEFAULT): an empty result for a read, an
acceptance for a call that makes the service do or keep something. A call the vocabulary does not have is refused
(HTTP 400) and recorded. Each record is the call's service, op and fields as sent, with _at, _run and _answer (which
value answered).

    reg = register(run_dir, app, cond, cid, seed)   # None when the stand-in is not up (then a body's call fails closed)
    os.environ.update(env(reg)); ...; release(reg)
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "shared"
sys.path[:0] = [str(SHARED), str(HERE.parent / "scripts"), str(HERE)]
from exoapp import outside as OX  # noqa: E402
import receipts  # noqa: E402

NETWORK, CONTAINER, PORT = "ss-standin-net", "ss-standin", 8080
APPS = ("immich", "listenbrainz", "wger")
KEY = re.compile(r"[0-9a-f]{32}")
HEALTH_WAIT = 60  # seconds `up` waits for the server to answer
REQUIRED_ENV = "STANDIN_REQUIRED"
ENV_KEYS = (OX.URL_ENV, OX.RUN_ENV)  # what env() sets


def out_root() -> Path | None:
    v = os.environ.get("STORY_SUCCESS_OUT")
    return Path(v) if v else None


def state_dir(out: Path | None = None) -> Path | None:
    out = out or out_root()
    return out / "standin-state" if out else None


def _id(service: str, fields: dict[str, Any]) -> str:
    return f"{service}-" + hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()[:12]


def default(service: str, op: str, fields: dict[str, Any]) -> Any:
    """The answer to a call the request fixes no value for, in CATALOG's shape for the operation."""
    made = {"create_playlist": lambda: {"id": _id(service, fields), "url": None},
            "post_review": lambda: {"review_id": _id(service, fields), "url": None},
            "webhook": lambda: {"status": 200, "reply": {}},
            "add_events": lambda: {"added": len(fields.get("events") or [])},
            "send": lambda: {"accepted": True},
            "get_playlist_tracks": lambda: {"name": fields.get("playlist"), "tracks": []},
            "reverse": lambda: {"city": None, "state": None, "country": None},
            "translate": lambda: {"text": None},
            "product": lambda: {"found": False, "barcode": fields.get("barcode")},
            "detect": lambda: {"language": None, "confidence": 0.0},
            "fetch": lambda: {"status": 404, "content_type": None, "file_name": None, "content": None},
            "recognize_pdf": lambda: {"match": None}, "lookup_isbn": lambda: {"match": None},
            "find": lambda: {"copies": []}, "run_task": lambda: {"ok": True}}
    empty = {"lookup_recording": "recordings", "cover_colour": "releases", "cover_art": "covers",
             "recommended_tracks": "tracks", "similar_users": "users", "fresh_releases": "releases", "radio": "tracks",
             "list_playlists": "playlists", "search_tracks": "tracks", "get_loved_tracks": "tracks",
             "search": "places", "read_text": "texts"}
    if op == "similar_artists":
        return {"artists": [], "tracks": []}
    if op in made:
        return made[op]()
    return {empty[op]: []}


# ── the server, in the container ─────────────────────────────────────────────────────────────────────────────────
class Stand:
    def __init__(self, out: Path):
        self.out, self.state = out, state_dir(out)
        self.lock = threading.Lock()
        self.values: dict[str, dict[str, Any]] = {}
        self.mtimes: dict[str, float] = {}

    def load(self) -> None:
        for app in APPS:
            path = self.out / app / "standin" / "values.json"
            m = path.stat().st_mtime if path.exists() else 0.0
            if m != self.mtimes.get(app):
                self.values[app] = json.loads(path.read_text(encoding="utf-8"))["requests"] if m else {}
                self.mtimes[app] = m

    def lease(self, key: str) -> dict[str, Any] | None:
        if not KEY.fullmatch(key or ""):
            return None
        path = self.state / "leases" / f"{key}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def append(self, path: Path, row: dict[str, Any]) -> None:
        with self.lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    def answer(self, lease: dict[str, Any], service: str, op: str, fields: dict[str, Any]) -> tuple[Any, dict]:
        with self.lock:
            self.load()
        calls = ((self.values.get(lease["app"]) or {}).get(lease["cid"]) or {}).get("calls") or []
        best = None
        for i, c in enumerate(calls):
            if c["service"] == service and c["op"] == op and receipts.matches(c.get("match") or {}, fields):
                if best is None or len(c.get("match") or {}) > len(calls[best].get("match") or {}):
                    best = i
        if best is None:
            return default(service, op, fields), {"by": "default"}
        return calls[best]["returns"], {"by": "request", "call": best}

    def call(self, key: str, body: Any) -> tuple[int, dict[str, Any]]:
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")
        lease = self.lease(key)
        if lease is None:
            self.append(self.state / "unattributed.jsonl", {"_at": now, "key_given": bool(key), "body": body})
            return 403, {"error": "no run is registered under this key"}
        service, op = (body or {}).get("service"), (body or {}).get("op")
        fields = (body or {}).get("fields") if isinstance((body or {}).get("fields"), dict) else {}
        run = {k: lease.get(k) for k in ("app", "cond", "cid", "seed")}
        record = {"service": service, "op": op, **fields, "_at": now, "_run": run}
        try:
            OX.check(str(service), str(op), fields)
        except OX.BadCall as e:
            code, out, how = 400, {"error": str(e)}, {"by": "refused", "why": str(e)}
        else:
            value, how = self.answer(lease, service, op, fields)
            code, out = 200, {"value": value}
        try:  # never answer a call that is not recorded in its run
            self.append(Path(lease["run_dir"]) / "standin.jsonl", {**record, "_answer": how})
        except OSError as e:
            self.append(self.state / "unattributed.jsonl", {"_at": now, "run": run, "body": body,
                                                            "why": f"cannot record in the run's folder: {e}"})
            return 500, {"error": "the stand-in cannot record this call"}
        return code, out


def serve(out: Path, port: int) -> None:
    stand = Stand(out)
    stand.load()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict[str, Any]) -> None:
            data = json.dumps(body, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                with stand.lock:
                    stand.load()
                self._send(200, {"ok": True, "values": {a: len(v) for a, v in stand.values.items()}})
            else:
                self._send(404, {"error": "no such path"})

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            if self.path != "/call":
                stand.append(stand.state / "unattributed.jsonl",
                             {"_at": dt.datetime.now(dt.timezone.utc).isoformat(), "path": self.path,
                              "host": self.headers.get("Host"), "body": raw[:2000].decode(errors="replace")})
                self._send(404, {"error": "no such path"})
                return
            try:
                body = json.loads(raw.decode() or "null")
            except ValueError:
                self._send(400, {"error": "the body is not JSON"})
                return
            code, out_ = stand.call(self.headers.get(OX.RUN_HEADER, ""), body)
            self._send(code, out_)

        def log_message(self, fmt: str, *args: Any) -> None:  # one line per request, to the container's log
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


# ── on casablanca: start, stop, and the runners' registrations ──────────────────────────────────────────────────
def _docker(*args: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    if check and done.returncode != 0:
        raise SystemExit(f"docker {' '.join(args[:3])}: {done.stderr.strip()[:500]}")
    return done.stdout.strip()


def address() -> str | None:
    ip = _docker("inspect", "-f", "{{(index .NetworkSettings.Networks \"%s\").IPAddress}}" % NETWORK, CONTAINER,
                 check=False)
    return f"http://{ip}:{PORT}" if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip or "") else None


def healthy(url: str | None, timeout: float = 3) -> dict[str, Any] | None:
    if not url:
        return None
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as res:
            return json.loads(res.read().decode())
    except (OSError, ValueError):
        return None


def up() -> None:
    import common  # noqa: PLC0415 - beside this file: the deployed code's folder
    import sandbox  # noqa: PLC0415
    out, state = out_root(), state_dir()
    if out is None:
        raise SystemExit("STORY_SUCCESS_OUT is not set (casa.py jobs set it)")
    (state / "leases").mkdir(parents=True, exist_ok=True)
    os.chmod(state, 0o700)
    os.chmod(state / "leases", 0o700)
    (out / "runs").mkdir(parents=True, exist_ok=True)
    image = sandbox.ensure_image()
    if not _docker("network", "ls", "-q", "-f", f"name=^{NETWORK}$"):
        _docker("network", "create", "--internal", NETWORK)
    internal = _docker("network", "inspect", "-f", "{{.Internal}}", NETWORK)
    if internal != "true":
        raise SystemExit(f"{NETWORK} exists and is not --internal; remove it first")
    _docker("rm", "-f", CONTAINER, check=False)
    code = common.code_dir().resolve()
    _docker("run", "-d", "--name", CONTAINER, "--network", NETWORK, "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "1g", "--cpus", "2",
            "--user", f"{os.getuid()}:{os.getgid()}", "--tmpfs", "/tmp:rw,size=64m", "--restart", "unless-stopped",
            "-v", f"{code}:/code:ro", "-v", f"{out}:{out}:ro", "-v", f"{out / 'runs'}:{out / 'runs'}:rw",
            "-v", f"{state}:{state}:rw", image, "python3", "-I", "/code/experiments/story_success/harness/standin.py",
            "serve", "--out", str(out), "--port", str(PORT))
    url = None
    deadline = time.monotonic() + HEALTH_WAIT
    while time.monotonic() < deadline:
        url = address()
        if healthy(url):
            break
        time.sleep(0.5)
    health = healthy(url)
    if not health:
        logs = _docker("logs", "--tail", "20", CONTAINER, check=False)
        raise SystemExit(f"the stand-in did not answer at {url} in {HEALTH_WAIT} s:\n{logs}")
    info = {"url": url, "container": CONTAINER, "network": NETWORK, "image": image, "code": str(code),
            "commit": common.commit(), "started": dt.datetime.now(dt.timezone.utc).isoformat(), "values": health["values"]}
    (state / "standin.json").write_text(json.dumps(info, indent=1) + "\n")
    print(f"stand-in up at {url} (network {NETWORK}, internal; values: {health['values']})")


def down() -> None:
    _docker("rm", "-f", CONTAINER, check=False)
    attached = _docker("network", "inspect", "-f", "{{range .Containers}}{{.Name}} {{end}}", NETWORK, check=False)
    if attached.strip():
        print(f"{NETWORK} kept: still attached: {attached.strip()}")
    else:
        _docker("network", "rm", NETWORK, check=False)
    state = state_dir()
    if state and (state / "standin.json").exists():
        (state / "standin.json").unlink()
    print("stand-in down")


def status() -> None:
    state = state_dir()
    info = json.loads((state / "standin.json").read_text()) if state and (state / "standin.json").exists() else {}
    url = address()
    leases = sorted((state / "leases").glob("*.json")) if state and (state / "leases").exists() else []
    print(json.dumps({"url": url, "health": healthy(url), "recorded": info, "registered_runs": len(leases)}, indent=1))


def register(run_dir: Path, app: str, cond: str | None, cid: str, seed: int) -> dict[str, Any] | None:
    """Register a run before its app can call out. When the stand-in is not up: None (a body's call then fails
    closed), or, with STANDIN_REQUIRED=1 in the environment (the measured phase), RuntimeError. Creates the run's
    standin.jsonl, empty, so a run that called nothing shows that it was registered. The run's folder must be under
    $STORY_SUCCESS_OUT/runs/, the one folder the stand-in writes in."""
    state = state_dir()
    url = address() if state is not None and (state / "standin.json").exists() else None
    runs = (out_root() / "runs").resolve() if out_root() else None
    why = ("the outside-service stand-in is not up (harness/standin.py up)" if not healthy(url) else
           f"{run_dir} is not under {runs}, where the stand-in records" if runs not in Path(run_dir).resolve().parents
           else None)
    if why:
        if os.environ.get(REQUIRED_ENV) == "1":
            raise RuntimeError(f"{why} ({REQUIRED_ENV}=1)")
        return None
    key = secrets.token_hex(16)
    lease = {"key": key, "app": app, "cond": cond, "cid": cid, "seed": seed, "run_dir": str(Path(run_dir).resolve()),
             "at": dt.datetime.now(dt.timezone.utc).isoformat()}
    (Path(run_dir) / "standin.jsonl").touch()
    tmp = state / "leases" / f".{key}.part"
    tmp.write_text(json.dumps(lease))
    os.replace(tmp, state / "leases" / f"{key}.json")
    return {"key": key, "url": url}


def env(reg: dict[str, Any] | None) -> dict[str, str]:
    """The environment of the process that runs the bodies; {} without a registration."""
    return {OX.URL_ENV: reg["url"], OX.RUN_ENV: reg["key"]} if reg else {}


def set_env(reg: dict[str, Any] | None) -> None:
    """This process's environment for the bodies it runs itself (the queues drained after the server stops)."""
    for k in ENV_KEYS:
        os.environ.pop(k, None)
    os.environ.update(env(reg))


def release(reg: dict[str, Any] | None) -> None:
    state = state_dir()
    if reg and state:
        (state / "leases" / f"{reg['key']}.json").unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--port", type=int, default=PORT)
    sub.add_parser("up")
    sub.add_parser("down")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        serve(a.out, a.port)
    elif a.cmd == "up":
        up()
    elif a.cmd == "down":
        down()
    else:
        status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
