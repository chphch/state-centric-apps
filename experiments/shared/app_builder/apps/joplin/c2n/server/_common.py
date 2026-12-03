"""What Joplin v0.10.65's server-side bodies share (a helper, not a body: ../../../../../exoapp/server_worker.py
load_bodies). Each body is one `· server` function of the state spec and follows a queue table the port adds
(joplin.geolocation_lookups, attach_requests, enex_imports, exports): the original app keeps no record of these
operations (it does them inside the command that asks for them), so a body takes a `pending` row, does what the app's
command does with the files and the tables, and writes the outcome back to the row (state `done`, or `failed` with the
error). The writes the app makes to its other tables go in the outcome's `also`, so they commit with the row's new
state, as the app's owner role, where the access checks do not apply and the state constraints do.

Files. The app runs on a device: a path in a row (an Evernote file to import, a file to attach, a directory to export
to) is a path on that device, and the resources it keeps are files under its profile's `resources/`. The port's server
has no device, so a path a row names is taken inside DEVICE (the environment variable JOPLIN_PORT_DEVICE, else the
filesystem root: a test that runs the original app beside the port sets it to the folder it writes the app's files to)
and the resource files are kept under RESOURCES (JOPLIN_PORT_RESOURCES, else resources/ in the deployment's server
folder, EXOAPP_RUN_DIR). The bytes of a resource are not app state (the state spec's Out of scope).

Times are the app state's clock, exoapp.now(), in milliseconds, so a test that freezes it freezes these too.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

try:  # the worker's own class, so it does not retry what retrying cannot help (../../../../exoapp/server_worker.py)
    from exoapp.server_worker import Permanent
except ImportError:  # loaded without the worker, as the tests load it
    class Permanent(Exception):  # type: ignore[no-redef]
        """A failure of the app's own: retrying cannot help."""


def now_ms(db: Any) -> int:
    return int(db.query("SELECT (extract(epoch FROM exoapp.now()) * 1000)::bigint AS ms")[0]["ms"])


def new_id() -> str:
    return uuid.uuid4().hex


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"state": "failed", "error": reason[:2000]}


def device(path: str | None) -> Path:
    """Where the file the row names is: its path inside the device's folder."""
    root = os.environ.get("JOPLIN_PORT_DEVICE")
    p = str(path or "")
    return Path(root + "/" + p.lstrip("/")) if root else Path(p)


def resources_dir() -> Path:
    root = os.environ.get("JOPLIN_PORT_RESOURCES") or str(Path(os.environ.get("EXOAPP_RUN_DIR") or ".") / "resources")
    out = Path(root)
    out.mkdir(parents=True, exist_ok=True)
    return out


def insert(db: Any, table: str, values: dict[str, Any]) -> tuple[str, list[Any]]:
    """The write that adds a row of one of the app's tables: only the columns the values give."""
    cols = ", ".join('"' + c + '"' for c in values)
    return (f"INSERT INTO {db.base}.{table} ({cols}) VALUES ({', '.join(['%s'] * len(values))})", list(values.values()))
