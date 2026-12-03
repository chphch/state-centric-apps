"""`run_workflow` · server: follows immich.workflow_runs. A queued run runs the enabled steps of its workflow in
position order, with each step's config and the run's asset, and ends `completed`, `halted` (a filter step let it go
no further; stoppedAtStepId is that step) or `failed` (a step gave an error; stoppedAtStepId and error say which and
why), with startedAt and finishedAt; workflow_runs.T2 then deletes the run when its workflow's logEnabled is 0. A run
whose workflow is turned off when it starts ends `halted` with no step.

The plugins. The state spec runs a step's method in its plugin's WebAssembly sandbox; no plugin package is installed
on this server, so the methods run here are this body's own, chosen by the method's name (METHODS), each doing what
the state spec's host functions let a plugin do; a step whose method has no implementation here fails the run with
that reason. Every write goes through the workflow owner's own login (owner_connection), so the owner's state rules
apply to it as to the owner's statements: adding to an album is album_assets.A2, setting a date or a place exif.A2.

The web request. A `web-request` step sends its config's method, URL, headers and body, with the file name of the
run's asset's original and the day it was taken, through the one helper every outside call of these bodies takes
(_outside.send, kind http: the outside-service stand-in's home_assistant webhook when the server has one) and records
the request in the run's requests with the answer. When the call reaches no service, the answer is null (response
null), and the step ends without an error, as the state spec says for a URL the server cannot reach.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

import _ext
import _outside

PENDING = "t.status = 'queued'"


class StepError(Exception):
    """A step's error: the run fails at that step with this text."""


def owner_connection(db: Any, user_id: str):
    """A connection as the workflow owner's login role, made the way deploy.py makes it (its password derived from the
    server's superuser password, runtime_tester.users_password)."""
    import psycopg  # noqa: PLC0415

    from exoapp import pg  # noqa: PLC0415
    info = db._worker.conn.info  # noqa: SLF001 - the worker's admin connection names the server
    password = hashlib.sha256(f"app-users:{info.password}".encode()).hexdigest()[:32]
    return psycopg.connect(host=info.host, port=info.port, dbname=info.dbname, user=pg.role_name("immich", user_id),
                           password=password, autocommit=True, connect_timeout=10)


def as_owner(conn: Any, statements: list[tuple[str, list[Any]]]) -> list[list[dict[str, Any]]]:
    """Statements in one transaction as the owner; the rows each returns. A refusal is the step's error."""
    import psycopg  # noqa: PLC0415
    out = []
    try:
        conn.execute("BEGIN")
        for sql, params in statements:
            cur = conn.execute(sql, params)
            out.append([dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
                       if cur.description else [])
        conn.execute("COMMIT")
    except psycopg.Error as e:
        conn.execute("ROLLBACK")
        raise StepError(str(e).splitlines()[0]) from e
    return out


def album_named(conn: Any, name: str) -> str | None:
    rows = as_owner(conn, [("SELECT id FROM immich.albums WHERE \"albumName\" = %s AND \"ownerId\" = me()::text "
                            'ORDER BY "createdAt" LIMIT 1', [name])])[0]
    return str(rows[0]["id"]) if rows else None


def add_to_album(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    album = config.get("albumId") or (album_named(conn, config["albumName"]) if config.get("albumName") else None)
    if album is None and config.get("albumName") and config.get("create", True):
        return create_album(conn, asset, config, ctx)
    if album is None:
        raise StepError(f"no album {config.get('albumName') or config.get('albumId')!r} of the owner")
    as_owner(conn, [('INSERT INTO immich.album_assets ("albumId", "assetId") VALUES (%s, %s)',
                     [str(album), str(asset["id"])])])
    return True


def create_album(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    """An album holding the asset, made in one transaction (the album's id is the app's: RETURNING gives it)."""
    import psycopg  # noqa: PLC0415
    try:
        conn.execute("BEGIN")
        album = conn.execute('INSERT INTO immich.albums ("albumName", description) VALUES (%s, %s) RETURNING id',
                             [config.get("albumName") or "", config.get("description") or ""]).fetchone()[0]
        conn.execute('INSERT INTO immich.album_assets ("albumId", "assetId") VALUES (%s, %s)',
                     [str(album), str(asset["id"])])
        conn.execute("COMMIT")
    except psycopg.Error as e:
        conn.execute("ROLLBACK")
        raise StepError(str(e).splitlines()[0]) from e
    return True


def add_tags(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    """Each tag of config.tags (a name, or a full path of the owner's tags) on the asset; a name the owner has no tag
    of becomes a new top-level tag."""
    for value in config.get("tags") or []:
        rows = as_owner(conn, [("SELECT id FROM immich.tags WHERE value = %s", [value])])[0]
        if not rows:
            rows = as_owner(conn, [("INSERT INTO immich.tags (name) VALUES (%s) RETURNING id",
                                    [str(value).rsplit("/", 1)[-1]])])[0]
        as_owner(conn, [('INSERT INTO immich.tag_assets ("tagId", "assetId") VALUES (%s, %s)',
                         [str(rows[0]["id"]), str(asset["id"])])])
    return True


def set_metadata(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    cols = {k: config[k] for k in ("dateTimeOriginal", "timeZone", "latitude", "longitude", "description")
            if k in config}
    if not cols:
        raise StepError("the step's config sets none of dateTimeOriginal, timeZone, latitude, longitude, description")
    have = as_owner(conn, [('SELECT 1 FROM immich.exif WHERE "assetId"::text = %s', [str(asset["id"])])])[0]
    if have:
        sets = ", ".join(f'"{k}" = %s' for k in cols)
        as_owner(conn, [(f'UPDATE immich.exif SET {sets} WHERE "assetId"::text = %s',
                         [*cols.values(), str(asset["id"])])])
    else:
        names = ", ".join(f'"{k}"' for k in ("assetId", *cols))
        as_owner(conn, [(f"INSERT INTO immich.exif ({names}) VALUES ({', '.join(['%s'] * (1 + len(cols)))})",
                         [str(asset["id"]), *cols.values()])])
    return True


def web_request(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    url = str(config.get("url") or "")
    if not url.startswith(("http://", "https://")):
        raise StepError(f"a web request needs an http or https URL, not {url!r}")
    request = {"method": config.get("method") or "GET", "url": url, "headers": config.get("headers") or {},
               "body": config.get("body")}
    taken = str(asset.get("localDateTime") or asset.get("createdAt") or "")[:10]  # localDateTime falls back to it
    about = {"file_name": str(asset.get("originalPath") or "").rsplit("/", 1)[-1] or None,
             "date": taken if len(taken) == 10 and taken[4] == "-" and taken[7] == "-" else None}
    ctx["requests"].append({**request, "response": _outside.send("http", request, **about)})
    return True


def filter_type(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    types = [str(t).upper() for t in (config.get("types") or ([config["type"]] if config.get("type") else []))]
    return not types or (asset.get("type") or "").upper() in types


def filter_favorite(conn: Any, asset: dict[str, Any], config: dict[str, Any], ctx: dict[str, Any]) -> bool:
    return bool(asset.get("isFavorite")) == bool(config.get("isFavorite", True))


METHODS = {"add-to-album": add_to_album, "create-album": create_album, "add-tags": add_tags, "tag-asset": add_tags,
           "set-location": set_metadata, "set-date": set_metadata, "set-metadata": set_metadata,
           "web-request": web_request, "http-request": web_request, "webhook": web_request,
           "filter-type": filter_type, "asset-type": filter_type, "filter-favorite": filter_favorite}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    started = _ext.now(db)
    flows = db.query(f"SELECT * FROM {db.rel('workflows')} WHERE id = %s", [str(row["workflowId"])])
    end = {"startedAt": started, "stoppedAtStepId": None, "error": None, "requests": None}
    if not flows or not flows[0].get("enabled", True):
        return {**end, "status": "halted", "finishedAt": _ext.now(db)}
    flow = flows[0]
    steps = db.query(f'SELECT s.id, s.config, m.name AS method, m.kind FROM {db.rel("workflow_steps")} s '
                     f'JOIN {db.rel("plugin_methods")} m ON m.id = s."methodId" WHERE s."workflowId" = %s '
                     "AND coalesce(s.enabled, true) ORDER BY s.position", [str(flow["id"])])
    asset = _ext.asset(db, row["assetId"])
    ctx: dict[str, Any] = {"requests": []}
    status, stopped, error = "completed", None, None
    conn = owner_connection(db, str(flow["ownerId"]))
    try:
        for s in steps:
            config = s["config"] if isinstance(s["config"], dict) else json.loads(s["config"] or "{}")
            fn = METHODS.get(s["method"])
            try:
                if fn is None:
                    raise StepError(f"no implementation of the method {s['method']!r} on this server")
                if not fn(conn, asset, config, ctx):
                    status, stopped = "halted", str(s["id"])
                    break
            except StepError as e:
                status, stopped, error = "failed", str(s["id"]), str(e)
                break
    finally:
        conn.close()
    return {**end, "status": status, "stoppedAtStepId": stopped, "error": error, "finishedAt": _ext.now(db),
            "requests": _ext.jsonb(ctx["requests"]) if ctx["requests"] else None}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return {"status": "failed", "error": reason, "finishedAt": _ext.now(db)}
