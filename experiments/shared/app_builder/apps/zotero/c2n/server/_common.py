"""What the server-side bodies of Zotero's c2n (1.0.0 extended by the stories Figure 2's red line supports at 3.0.8) share (a helper, not a body:
../../../../../exoapp/server_worker.py load_bodies).

Files. The app keeps an attachment's file in `<profile>/zotero/storage/<itemID>/`. The server works on the same folder the mirror
pushes (zotero_env.py), named by ZOTERO_PORT_STORAGE, else `storage/` in the deployment's server folder (EXOAPP_RUN_DIR); a name a
row gives is taken inside that folder only, so no row can make a body read, write or remove anything else on the machine.

Outside. Every call to another service (a web address, Zotero's recognizer, the open-access resolver, a word processor) goes through
`outside`, in the vocabulary of exoapp/outside.py. A process without a way out (outside.configured(): the deployment names the
outside-service stand-in) gets outside.Unavailable at once, which the worker tries again and then records as the row's failure with
the reason; nothing leaves casablanca. A service that refuses raises Refused, which a body keeps as the row's failure.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from exoapp import outside as O
from exoapp.server_worker import Permanent

Unavailable = O.Unavailable


class Refused(Permanent):
    """The task cannot be done and trying again cannot help (the service refused it, or the row asks for something that is not
    there): the worker writes the row's failure at once."""


def storage() -> Path:
    given = os.environ.get("ZOTERO_PORT_STORAGE")
    return Path(given) if given else Path(os.environ.get("EXOAPP_RUN_DIR", ".")) / "storage"


def inside(folder: Path, name: str) -> Path | None:
    target = (folder / name).resolve()
    root = folder.resolve()
    return target if target == root or root in target.parents else None


def outside(service: str, op: str, **fields: Any) -> Any:
    """The service's answer to the call. A field with no value is left out; a field the vocabulary does not have is refused."""
    given = {k: v for k, v in fields.items() if v is not None}
    O.check(service, op, given)
    try:
        return O.call(service, op, **given)
    except O.Refused as e:
        raise Refused(str(e)) from None


def one(db: Any, sql: str, params: list[Any]) -> dict[str, Any] | None:
    rows = db.query(sql, params)
    return rows[0] if rows else None


def now(db: Any) -> Any:
    """The app's clock (exoapp.now(): the transaction's start, or the moment a test froze it)."""
    return db.query("SELECT exoapp.now() AS now")[0]["now"]


def stamp(db: Any) -> str:
    """The app's clock as the app writes a time: YYYY-MM-DD HH:MM:SS in UTC."""
    return now(db).strftime("%Y-%m-%d %H:%M:%S")


def done(also: list[tuple[str, list[Any]]] | None = None, **columns: Any) -> dict[str, Any]:
    return {"columns": {"status": "done", "error": None, **columns}, "also": list(also or [])}


def failed_row(reason: str, **columns: Any) -> dict[str, Any]:
    return {"status": "failed", "error": reason[:2000], **columns}
