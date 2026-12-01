"""Joplin's side of a twin run (../../runtime_tester.py, AppAPI): the app's own interfaces on casablanca, for release
v1.4.10 (the Data REST API of `joplin server start`, and the terminal app's command line) or v0.10.65 (the command
line alone), over a profile made from the PostgreSQL database the run serves (joplin_env.py explains the mirror).

    api = JoplinAPI("v1.4.10")
    api.start(db, now)          push database `db`'s mirror rows into a new profile and start the app over it, its clock
                                stopped at `now` (joplin_env.serve); the Data API token is read from the database
    api.call("POST /folders", {"title": "Inbox"})
    api.call("PUT /notes/<id>", {"title": "New title"})
    api.call("CLI mknote", {"args": ["A note"]})
    api.settle()                the profile's SQLite rows replace database `db`'s mirror tables (mirror.py pull)
    api.reset()                 after the served database was made again (an isolated run): start over it
    api.stop()

An operation is "<METHOD> <path>" for the REST API (v1.4.10) and "CLI <command>" for the command line (both
releases). A REST GET's arguments are its query, any other call's are its JSON body, as experiment 1's API functions
send them (harness/worker.py http_function); the path may carry a query of its own ("GET /notes?fields=id,title"), and
the person's token goes in the query as `token`, which is how the release takes it. `POST /resources` takes an upload:
its arguments are {"data": {"filename": "a.txt", "text": "..."}} (or "base64"), and any other key goes in the form's
`props` JSON, as the release reads it. A command's arguments are {"args": [positional...], "options": [flags...] or
{flag: value}, "stdin": text, "files": {path: text}}; the files (under /tmp, which the command reads: an import, an
attachment) are written in the container first; it runs as `joplin --profile <p> <command> <options> <args>` in the container, so the
sequences a user types (`use Inbox`, then `mknote ...`: the current notebook is the setting `activeFolderId`) are
sequences of calls. call returns the JSON the REST API answers, or its text, or None for an empty answer; a command's
output as text. It raises RuntimeError with the answer when the REST API answers 4xx or 5xx or a command exits with a
non-zero status (a refusal the twin run compares with the port's).

Writes are done when a call answers: the command line and the server do not start the release's background
services (joplin_env.py §Time), so `settle` only moves the rows. The REST server and the commands share one profile:
a command is a second process on the SQLite file (which holds), and the settings a command saves at its end are not
seen by the server's process until it starts again (agent default: the twin run's cases mix the two interfaces only
where the first is the REST API's and the second reads, or the other way round after `reset`).

The app runs on casablanca and its REST API listens on 127.0.0.1 there (joplin_env.py), so a caller elsewhere needs a
tunnel to its port (twin_smoke.py opens one). The token is read from the database at each start and never written here.
"""
from __future__ import annotations

import base64
import json
import os
import shlex
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import joplin_env  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}


class JoplinAPI:
    def __init__(self, release: str, base: str | None = None):
        self.env = joplin_env.release(release)
        self.base = base or self.env.base_url
        self.token: str | None = None
        self.db: str | None = None
        self.now: Any = None
        self.opener = urllib.request.build_opener()

    def start(self, db: str, now: Any = None) -> None:
        joplin_env.serve(self.env, db, now)
        self.db, self.now = db, now
        self.token = joplin_env.token(self.env, db) if self.env.rest else None

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        if self.db is None:
            raise RuntimeError("JoplinAPI: start() first")
        if operation.startswith("CLI "):
            return self.command(operation[4:].strip(), arguments or {})
        if not self.env.rest:
            raise RuntimeError(f"Joplin {self.env.tag} has no REST API: {operation!r}")
        return self.rest(operation, arguments)

    # ── the command line ────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def argv(command: str, arguments: dict[str, Any]) -> list[str]:
        options = arguments.get("options") or []
        if isinstance(options, dict):
            flat: list[str] = []
            for flag, value in options.items():
                flat += [flag] if value is True else [flag, str(value)]
            options = flat
        return [command, *[str(x) for x in options], *[str(x) for x in arguments.get("args") or []]]

    def command(self, command: str, arguments: dict[str, Any]) -> str:
        for path, text in (arguments.get("files") or {}).items():  # files the command reads (import, attach), in /tmp
            joplin_env.ssh(["docker", "exec", "-i", f"{self.env.key}-app", "sh", "-c", f"cat > {shlex.quote(path)}"],
                           stdin=text)
            device = os.environ.get("JOPLIN_PORT_DEVICE")  # the port's bodies read the same file (twin_smoke.py)
            if device:
                target = Path(device + "/" + path.lstrip("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        code, out, err = joplin_env.cli(self.env, self.argv(command, arguments), stdin=arguments.get("stdin"))
        if code != 0:
            raise RuntimeError(f"CLI {command}: exit {code}: {(out + err).strip()[:500]}")
        return out.rstrip("\n")

    # ── the REST API ────────────────────────────────────────────────────────────────────────────────────────────
    def rest(self, operation: str, arguments: dict[str, Any] | None) -> Any:
        method, path = operation.split(" ", 1)
        route, _, own_query = path.partition("?")
        query = urllib.parse.parse_qsl(own_query, keep_blank_values=True)
        query.append(("token", self.token or ""))
        headers = {"Accept": "application/json"}
        body = None
        arguments = dict(arguments or {})
        if method == "GET":
            query += [(k, v) for k, vs in arguments.items() for v in (vs if isinstance(vs, list) else [vs])]
        elif method == "POST" and route.rstrip("/") == "/resources" and "data" in arguments:
            body, headers["Content-Type"] = self.multipart(arguments)
        elif method == "DELETE" and not arguments:
            pass
        else:
            body = json.dumps(arguments).encode()
            headers["Content-Type"] = "application/json"
        url = self.base + route + "?" + urllib.parse.urlencode(query)
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=120) as r:
                text = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:500]}") from None
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    @staticmethod
    def multipart(arguments: dict[str, Any]) -> tuple[bytes, str]:
        """The form the release's resource upload reads: `props` (JSON of the resource's own fields) and the file in
        `data`."""
        data = arguments["data"]
        content = base64.b64decode(data["base64"]) if "base64" in data else str(data.get("text", "")).encode()
        props = {k: v for k, v in arguments.items() if k != "data"}
        b = uuid.uuid4().hex
        parts = [f'--{b}\r\nContent-Disposition: form-data; name="props"\r\n\r\n{json.dumps(props)}\r\n'.encode(),
                 (f'--{b}\r\nContent-Disposition: form-data; name="data"; filename="{data.get("filename", "file")}"\r\n'
                  f'Content-Type: {data.get("content_type", "application/octet-stream")}\r\n\r\n').encode(),
                 content, f"\r\n--{b}--\r\n".encode()]
        return b"".join(parts), f"multipart/form-data; boundary={b}"

    # ── the rows ────────────────────────────────────────────────────────────────────────────────────────────────
    def settle(self) -> None:
        """Write the profile's SQLite rows into the served database's mirror tables, so the rows a twin run reads are
        the app's state after the calls (raise RuntimeError when they cannot be read)."""
        if self.db is None:
            return
        try:
            joplin_env.pull(self.env, self.db, joplin_env.profile_dir(self.env, "serving"))
        except SystemExit as e:
            raise RuntimeError(f"settle: the profile's rows could not be written to {self.db}: {e}") from None

    def reset(self) -> None:
        """The served database was just made again from the template (an isolated twin run drops it, which the app
        does not notice: it holds no connection): a new profile from it, and the app started over it at the same
        moment."""
        if self.db is not None:
            self.start(self.db, self.now)

    def stop(self) -> None:
        joplin_env.stop(self.env)
        self.token = None
