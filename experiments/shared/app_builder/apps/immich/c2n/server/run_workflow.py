"""`run_workflow` · server: follows immich.workflow_runs. A `waiting` run (assets.T9, exif.T4 and tag_assets.T2 add
them) runs the steps of its workflow in immich.workflow_steps in position order on the run's asset: each step calls its
method in immich.plugin_methods with the step's config and the asset with its immich.exif row and its tags.

- A `filter` that answers no ends the run with status `stopped` and stoppedAtStepId that step.
- An `action` answers changes to the asset's isFavorite, visibility, description, rating, fileCreatedAt and timeZone,
  to its exif latitude and longitude, or tags to add (rows of immich.tag_assets of the owner's tags). A later step sees
  the changes of the steps before it.
- When every step has run the run is `completed`; when a method fails (a method this server does not carry out, a
  config that does not fit, a value the state rules would refuse) or the asset or workflow is gone, it is `failed` with
  error, and stoppedAtStepId stays NULL. finishedAt is the app's now.

The plugins. The state spec runs a method in its plugin's WebAssembly module; this server's plugin is its own,
`immich-core` (_core_plugin.py, installed by ../pg_env.py), and the methods are carried out here, by name (METHODS).
A method answers; the body writes, as the app: the actions' changes of the steps that ran (those before a failure
too) go into the outcome's `also`, as the tables' owner in the outcome's transaction, so the tables' triggers run on
them (assets.T5 for a new fileCreatedAt or timeZone, exif.T1 and exif.T2 for a new position). Each value is checked
here against the state rules it would meet (assets.S2, the exif columns), so that a refused value fails the step
rather than the outcome.

Tags a workflow adds start no run (tag_assets.T2: "other than by `run_workflow`"). The writes set the transaction's
`immich.writer` to `run_workflow` before they add the tags, for the trigger to read; and after them they delete the
waiting runs of `AssetTag` workflows that this same transaction added for the asset (their xmin is its id), so no such
run remains whichever way the trigger is written.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import json
import re
from typing import Any, Callable

import _ext

PENDING = "t.status = 'waiting'"
VISIBILITIES = ("timeline", "archive", "hidden", "locked")
OFFSET = re.compile(r"^UTC[+-]\d{2}:\d{2}$")
ASSET_COLUMNS = ("isFavorite", "visibility", "description", "rating", "fileCreatedAt", "timeZone")
EXIF_COLUMNS = ("latitude", "longitude")


class StepError(Exception):
    """A method failed: the run ends `failed` with this text."""


# ── the methods: (state, config) -> True/False for a filter, a change for an action ─────────────────────────────────
# state: {"asset": {...}, "exif": {...} | None, "tags": {tagId, ...}, "owner_tags": {tagId, ...}}
# change: {"asset": {column: value}, "exif": {column: value}, "tags": [tagId, ...]}

def _need(config: dict[str, Any], key: str) -> Any:
    if key not in config:
        raise StepError(f"the step's config has no {key}")
    return config[key]


def filter_file_name(state: dict[str, Any], config: dict[str, Any]) -> bool:
    pattern = _need(config, "pattern")
    if not isinstance(pattern, str) or not pattern:
        raise StepError("pattern is not a non-empty text")
    name = str(state["asset"].get("originalPath") or "").rsplit("/", 1)[-1]
    if config.get("caseSensitive"):
        return fnmatch.fnmatchcase(name, pattern)
    return fnmatch.fnmatchcase(name.lower(), pattern.lower())


def filter_tag(state: dict[str, Any], config: dict[str, Any]) -> bool:
    return str(_need(config, "tagId")) in state["tags"]


def action_hide(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    return {"asset": {"visibility": "hidden"}}


def action_favorite(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    favorite = config.get("favorite", True)
    if not isinstance(favorite, bool):
        raise StepError("favorite is not true or false")
    return {"asset": {"isFavorite": favorite}}


def time_zone(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise StepError(f"the time zone {value!r} is not a text")
    if OFFSET.match(value):
        return value
    try:
        import zoneinfo  # noqa: PLC0415
        zoneinfo.ZoneInfo(value)
    except Exception as e:  # noqa: BLE001 - an unknown or malformed name
        raise StepError(f"{value!r} is not an IANA time zone name or UTC+HH:MM") from e
    return value


def action_set_date_time(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    raw = _need(config, "dateTime")
    try:
        when = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError as e:
        raise StepError(f"dateTime {raw!r} is not an ISO 8601 time") from e
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    out = {"fileCreatedAt": when.astimezone(dt.timezone.utc).isoformat()}
    if config.get("timeZone") is not None:
        out["timeZone"] = time_zone(config["timeZone"])
    return {"asset": out}


def _number(config: dict[str, Any], key: str, low: float, high: float) -> float:
    v = _need(config, key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise StepError(f"{key} {v!r} is not a number from {low} to {high}")
    return float(v)


def action_set_location(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    lat, lng = _number(config, "latitude", -90, 90), _number(config, "longitude", -180, 180)
    if state["exif"] is None:
        raise StepError("the asset has no metadata row in immich.exif to set the position of")
    return {"exif": {"latitude": lat, "longitude": lng}}


def action_set_description(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    text = _need(config, "description")
    if not isinstance(text, str):
        raise StepError("description is not a text")
    return {"asset": {"description": text}}


def action_set_rating(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    rating = _need(config, "rating")
    if isinstance(rating, bool) or not isinstance(rating, int) or not 0 <= rating <= 5:
        raise StepError(f"rating {rating!r} is not a whole number from 0 to 5")
    return {"asset": {"rating": rating}}


def action_add_tag(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    tag = str(_need(config, "tagId"))
    if tag not in state["owner_tags"]:
        raise StepError(f"{tag} is not a tag of the workflow's owner")
    return {"tags": [tag]}


METHODS: dict[str, Callable[[dict[str, Any], dict[str, Any]], Any]] = {
    "filterFileName": filter_file_name, "filterTag": filter_tag, "actionHide": action_hide,
    "actionFavorite": action_favorite, "actionSetDateTime": action_set_date_time,
    "actionSetLocation": action_set_location, "actionSetDescription": action_set_description,
    "actionSetRating": action_set_rating, "actionAddTag": action_add_tag}
FILTERS = (filter_file_name, filter_tag)


# ── the run ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def writes(db: Any, asset: dict[str, Any], before: dict[str, Any], state: dict[str, Any], tags: list[str]) -> list[Any]:
    """The app's writes of the changes the actions answered."""
    out: list[Any] = []
    aid = str(asset["id"])
    cols = [c for c in ASSET_COLUMNS if state["asset"].get(c) != before["asset"].get(c)]
    if cols:
        sets = ", ".join(f'"{c}" = %s::timestamptz' if c == "fileCreatedAt" else f'"{c}" = %s' for c in cols)
        out.append((f'UPDATE {db.rel("assets")} SET {sets} WHERE id::text = %s',
                     [*(state["asset"][c] for c in cols), aid]))
    if state["exif"] is not None:
        cols = [c for c in EXIF_COLUMNS if state["exif"].get(c) != (before["exif"] or {}).get(c)]
        if cols:
            sets = ", ".join(f'"{c}" = %s' for c in cols)
            out.append((f'UPDATE {db.rel("exif")} SET {sets} WHERE "assetId"::text = %s',
                        [*(state["exif"][c] for c in cols), aid]))
    if tags:
        out.append(("SELECT set_config('immich.writer', 'run_workflow', true)", []))
        for tag in tags:
            out.append((f'INSERT INTO {db.rel("tag_assets")} ("tagId", "assetId") SELECT %s, %s WHERE NOT EXISTS '
                        f'(SELECT 1 FROM {db.rel("tag_assets")} WHERE "tagId" = %s AND "assetId" = %s)',
                        [tag, aid, tag, aid]))
        out.append((f"DELETE FROM {db.rel('workflow_runs')} r WHERE r.status = 'waiting' AND r.\"assetId\" = %s "
                    "AND r.xmin = (txid_current() %% 4294967296)::text::xid AND r.\"workflowId\" IN "
                    f"(SELECT w.id FROM {db.rel('workflows')} w WHERE w.\"triggerType\" = 'AssetTag')", [aid]))
        out.append(("SELECT set_config('immich.writer', '', true)", []))
    return out


def end(db: Any, status: str, stopped: Any = None, error: str | None = None,
        also: list[Any] | None = None, did: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"columns": {"status": status, "stoppedAtStepId": stopped, "error": error,
                                       "finishedAt": _ext.now(db)}, "also": also or []}
    if did:
        out["did"] = did
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    flows = db.query(f"SELECT * FROM {db.rel('workflows')} WHERE id = %s", [str(row["workflowId"])])
    if not flows:
        return end(db, "failed", error=f"the workflow {row['workflowId']} is gone")
    owner = str(flows[0]["ownerId"])
    assets = db.query(f"SELECT * FROM {db.rel('assets')} WHERE id::text = %s", [str(row["assetId"])])
    if not assets:
        return end(db, "failed", error=f"the asset {row['assetId']} is gone")
    asset = assets[0]
    if str(asset.get("userId")) != owner:
        return end(db, "failed", error="the asset is not the workflow owner's")
    exif = db.query(f'SELECT * FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(asset["id"])])
    owner_tags = {str(r["id"]) for r in db.query(f'SELECT id FROM {db.rel("tags")} WHERE "userId"::text = %s',
                                                 [owner])}
    tags = {str(r["tagId"]) for r in db.query(f'SELECT "tagId" FROM {db.rel("tag_assets")} WHERE "assetId" = %s',
                                              [str(asset["id"])])}
    before = {"asset": dict(asset), "exif": dict(exif[0]) if exif else None}
    state = {"asset": dict(asset), "exif": dict(exif[0]) if exif else None, "tags": set(tags),
             "owner_tags": owner_tags}
    added: list[str] = []
    steps = db.query(f'SELECT s.id, s.config, m.name AS method, m.kind FROM {db.rel("workflow_steps")} s '
                     f'LEFT JOIN {db.rel("plugin_methods")} m ON m.id = s."pluginMethodId" '
                     'WHERE s."workflowId" = %s ORDER BY s.position, s.id', [str(row["workflowId"])])
    status, stopped, error = "completed", None, None
    for s in steps:
        config = s["config"] if isinstance(s["config"], dict) else json.loads(s["config"] or "{}")
        try:
            fn = METHODS.get(s.get("method") or "")
            if fn is None:
                raise StepError(f"the method {s.get('method')!r} is not one this server carries out")
            if not isinstance(config, dict):
                raise StepError("the step's config is not a JSON object")
            if (s.get("kind") == "filter") != (fn in FILTERS):
                raise StepError(f"the method is a {s.get('kind')} here but this server carries it out otherwise")
            if s.get("kind") == "filter":
                if not fn(state, config):
                    status, stopped = "stopped", str(s["id"])
                    break
                continue
            change = fn(state, config)
            state["asset"].update(change.get("asset") or {})
            if change.get("exif"):
                state["exif"].update(change["exif"])
            for tag in change.get("tags") or []:
                if tag not in state["tags"]:
                    state["tags"].add(tag)
                    added.append(tag)
        except StepError as e:
            status, error = "failed", f"step {s['id']} ({s.get('method')}): {e}"
            break
    return end(db, status, stopped, error, writes(db, asset, before, state, added),
               did=f"ran {len(steps)} step(s) of workflow {row['workflowId']}: {status}")


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return {"status": "failed", "stoppedAtStepId": None, "error": reason, "finishedAt": _ext.now(db)}
