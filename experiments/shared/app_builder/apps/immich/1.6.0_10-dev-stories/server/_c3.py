"""What the extension's new bodies share beside _release and _media (a helper, not a body): reading the rows a task is
about, and the app's writes that go with an outcome (its `also`): the files of immich.asset_files, the events of
immich.client_events and the tasks of immich.background_tasks. Every write runs as the tables' owner in the outcome's
transaction, so the tables' triggers run on it as on any app write.

The state spec's tables are the app's own over its database (schema public): db.rel(<table>) names them, and their
camelCase columns are quoted. The new tables keep the port's types (pg.port_type): a time column in UTC is a
timestamp with time zone, a bool is boolean and a json column jsonb.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import _release

TASK_COLUMNS = ("id", "name", "userId", "assetId", "originalPath", "resizePath", "status", "attemptsMade",
                "failedReason", "createdAt", "data")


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
    rows = db.query(f"SELECT * FROM {db.rel('assets')} WHERE id::text = %s", [str(asset_id)])
    if not rows:
        raise _release.AttemptFailed(f"the asset {asset_id} is gone")
    return rows[0]


def file_row(db: Any, asset_id: Any, kind: str, edited: bool = False) -> dict[str, Any] | None:
    rows = db.query(f'SELECT * FROM {db.rel("asset_files")} WHERE "assetId" = %s AND type = %s '
                    f'AND coalesce("isEdited", false) = %s ORDER BY "createdAt" DESC LIMIT 1',
                    [str(asset_id), kind, edited])
    return rows[0] if rows else None


def image_path(db: Any, a: dict[str, Any]) -> str:
    """The image an ML body sends for an asset: its unedited preview when it has one, else an IMAGE's original
    (the state spec's detect_faces and detect_duplicates)."""
    preview = file_row(db, a["id"], "preview")
    if preview is not None:
        return preview["path"]
    if (a.get("type") or "").upper() == "IMAGE" and a.get("originalPath"):
        return a["originalPath"]
    raise _release.AttemptFailed("the asset has no preview yet and is not a photo, so there is no image to send")


def replace_files(db: Any, asset_id: Any, kinds: list[str], edited: bool, made: list[dict[str, Any]]) -> list[Any]:
    """Writes that put the files `made` ({"type", "path", "width", "height"}: the size in pixels of an image or a video
    rendition, none for a playlist) in place of the asset's rows of `kinds` with that isEdited: the old rows are
    deleted (asset_files.T1 adds the delete-files task for their files) and the new ones added (asset_files.T2 stamps
    createdAt)."""
    out: list[Any] = [(f'DELETE FROM {db.rel("asset_files")} WHERE "assetId" = %s AND type = ANY(%s) '
                       f'AND coalesce("isEdited", false) = %s', [str(asset_id), kinds, edited])]
    for f in made:
        out.append((f'INSERT INTO {db.rel("asset_files")} (id, "assetId", type, path, "isEdited", width, height, '
                    '"createdAt") VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    [new_id(), str(asset_id), f["type"], f["path"], edited, f.get("width"), f.get("height"),
                     now(db)]))
    return out


def event(db: Any, user_id: Any, name: str, payload: dict[str, Any]) -> tuple[str, list[Any]]:
    """An event of immich.client_events for the clients of `user_id`."""
    return (f'INSERT INTO {db.rel("client_events")} ("userId", event, payload, "createdAt") VALUES (%s, %s, %s, %s)',
            [str(user_id), name, jsonb(payload), now(db)])


def task(db: Any, name: str, user_id: Any, a: dict[str, Any] | None = None,
         data: dict[str, Any] | None = None) -> tuple[str, list[Any]]:
    """A waiting task of immich.background_tasks, about asset `a` when given."""
    names = ", ".join(f'"{c}"' for c in TASK_COLUMNS)
    return (f"INSERT INTO {db.rel('background_tasks')} ({names}) VALUES ({', '.join(['%s'] * len(TASK_COLUMNS))})",
            [new_id(), name, str(user_id), str(a["id"]) if a else None, a.get("originalPath") if a else None,
             a.get("resizePath") if a else None, "waiting", 0, None, now(db),
             jsonb(data) if data is not None else None])


def data_of(row: dict[str, Any]) -> dict[str, Any]:
    d = row.get("data")
    return d if isinstance(d, dict) else {}


def ext_of(path: str, default: str = "jpg") -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else default
