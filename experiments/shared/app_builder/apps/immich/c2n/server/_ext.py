"""What the extension's new bodies share beside _release and _media (a helper, not a body): the app's clock, reading
the rows a task is about, and the writes of immich.asset_files that go with an outcome (its `also`). Every write runs
as the tables' owner in the outcome's transaction, so the tables' triggers run on it as on any app write.

The state spec's tables are the app's own over its database (schema public): db.rel(<table>) names them, and their
camelCase columns are quoted. The new tables keep the port's types (pg.port_type): a time column in UTC is a
timestamp with time zone, a bool is boolean, a json column jsonb and a blob bytea.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import _release


def jsonb(value: Any) -> Any:
    from psycopg.types.json import Jsonb  # noqa: PLC0415 - the server's driver; the bodies load without it
    return Jsonb(value)


def new_id() -> str:
    return str(uuid.uuid4())


def now(db: Any) -> dt.datetime:
    """The app's clock, exoapp.now(), read through the database as every other part of the app reads it (the frozen
    moment of exoapp_sys.clock when there is one, as a test or a run of the experiment freezes it; else the
    database's), to the second as the bodies write times. Python's clock would put the real time into a row the app's
    rules and the tests read in the app's time."""
    value = db.query("SELECT exoapp.now() AS now")[0]["now"]
    if isinstance(value, str):  # a stand-in db in a test may answer the text of a time
        value = dt.datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.replace(microsecond=0)


def asset(db: Any, asset_id: Any) -> dict[str, Any]:
    """The asset's row; AttemptFailed when it is gone (the state spec: the attempt fails when the asset is gone)."""
    rows = db.query(f"SELECT * FROM {db.rel('assets')} WHERE id::text = %s", [str(asset_id)])
    if not rows:
        raise _release.AttemptFailed(f"the asset {asset_id} is gone")
    return rows[0]


def file_row(db: Any, asset_id: Any, kind: str) -> dict[str, Any] | None:
    """The asset's row of immich.asset_files of that type (`preview` or `thumbnail`; asset_files.S1: one of each)."""
    rows = db.query(f'SELECT * FROM {db.rel("asset_files")} WHERE "assetId" = %s AND type = %s', [str(asset_id), kind])
    return rows[0] if rows else None


def ext_of(path: str, default: str = "jpg") -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else default
