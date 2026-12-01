"""Zotero's side of a twin run (../../runtime_tester.py, AppAPI): the internal objects Zotero hands to extensions, on casablanca,
for release 3.0.8 or 1.0.0, over a profile made from the PostgreSQL database the run serves (zotero_env.py explains the
mirror and the bridge).

    api = ZoteroAPI("3.0.8")
    api.start(db, now)          push database `db`'s mirror rows into a new profile and start the app over it, its clock
                                stopped at `now` (zotero_env.serve)
    api.call("POST /bridge/items", {"code": "var i = new Zotero.Item('book'); i.setField('title', 'A'); return i.save();"})
    api.call("POST /connector/saveItems", {"items": [...]})       3.0.8: the connector HTTP server, behind the door
    api.settle()                the profile's SQLite rows replace database `db`'s mirror tables (mirror.py pull)
    api.reset()                 after the served database was made again (an isolated run): start over it
    api.stop()

An operation is "<METHOD> <path>". What an outside extension does with the objects Zotero hands to it is a call of the bridge
with a JavaScript body (Zotero's own API is JavaScript objects, not routes), so the routes under /bridge name families of
that JavaScript, which api_operations.py lists with the release's code for each, and every one is the same call: the
arguments are {"code": "<JavaScript run as the body of function(Zotero, args, Components)>", "args": <JSON the code reads as
`args`>}. call returns the JSON value the code returns, or raises RuntimeError with the error the code threw (a refusal the
twin run compares with the port's). The connector routes (3.0.8) are the app's own HTTP server's: a POST's arguments are its
JSON body; the answer is its JSON or text.

Writes are done when a call answers (Zotero's database calls are synchronous): `settle` only moves the rows. The app writes
its database through one connection that keeps the file locked while it runs; the rows are read with the lock ignored
(mirror.py open_sqlite), which is exact when no call is in flight, as after a call.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import zotero_env  # noqa: E402

BRIDGE_PREFIX = "/bridge"
CONNECTOR_PREFIXES = ("/connector/", "/translate/")


class ZoteroAPI:
    def __init__(self, release: str, base: str | None = None, twin: bool = False):
        self.env = zotero_env.release(release, twin)
        self.db: str | None = None
        self.now: Any = None

    def start(self, db: str, now: Any = None) -> None:
        zotero_env.serve(self.env, db, now)
        self.db, self.now = db, now

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        if self.db is None:
            raise RuntimeError("ZoteroAPI: start() first")
        method, path = operation.split(" ", 1)
        arguments = dict(arguments or {})
        if path == BRIDGE_PREFIX or path.startswith(BRIDGE_PREFIX + "/"):
            if "code" not in arguments:
                raise RuntimeError(f"{operation}: the arguments need a `code`")
            answer = zotero_env.call(self.env, arguments["code"], arguments.get("args"))
            if not answer.get("ok"):
                raise RuntimeError(f"{operation}: {str(answer.get('error'))[:800]}")
            return answer.get("value")
        if path.startswith(CONNECTOR_PREFIXES):
            body = None if method == "GET" else json.dumps(arguments)
            status, text = zotero_env.request(self.env, method, path, body)
            if status >= 400:
                raise RuntimeError(f"{operation}: HTTP {status} {text[:500]}")
            if not text:
                return None
            try:
                return json.loads(text)
            except ValueError:
                return text
        raise RuntimeError(f"{operation}: no such route")

    def settle(self) -> None:
        """Write the profile's SQLite rows into the served database's mirror tables, so the rows a twin run reads are
        the app's state after the calls (raise RuntimeError when they cannot be read)."""
        if self.db is None:
            return
        try:
            zotero_env.pull(self.env, self.db, zotero_env.profile_dir(self.env, "serving"))
        except SystemExit as e:
            raise RuntimeError(f"settle: the profile's rows could not be written to {self.db}: {e}") from None

    def reset(self) -> None:
        """The served database was just made again from the template: a new profile from it, and the app started over it at
        the same moment."""
        if self.db is not None:
            self.start(self.db, self.now)

    def stop(self) -> None:
        zotero_env.stop(self.env)
