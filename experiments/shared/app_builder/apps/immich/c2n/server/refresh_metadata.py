"""`refresh_metadata` · server: follows immich.background_tasks. A waiting `refresh-metadata` task reads the asset's
original again as `extract_exif` does (_exif.read) and writes the values to the asset's immich.exif row, adding the
row when there is none, except the columns in the row's lockedProperties, which keep what the user set; city, state
and country follow the position the row ends with (reverse_geocode). An added row runs exif.T4 itself; for a row read
again, the body queues the runs of the owner's enabled workflows whose triggerType is asset_metadata_extracted, as the
state spec says. A file that cannot be read fails the attempt, and the row stays as it was.
"""
from __future__ import annotations

from typing import Any

import _ext
import _exif
import _release

PENDING = "t.status = 'waiting' AND t.name = 'refresh-metadata'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    values = _exif.read(a["originalPath"])
    have = db.query(f'SELECT * FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(a["id"])])
    if not have:
        values.update(_exif.place(db, values.get("latitude"), values.get("longitude")))
        columns = ("assetId", *_exif.COLUMNS, *_exif.PLACE)
        names = ", ".join(f'"{c}"' for c in columns)
        return [(f"INSERT INTO {db.rel('exif')} ({names}) VALUES ({', '.join(['%s'] * len(columns))})",
                 [str(a["id"]), *(values.get(c) for c in columns[1:])])]
    row_now = have[0]
    locked = set(row_now.get("lockedProperties") or [])
    changed = {c: values.get(c) for c in _exif.COLUMNS if c not in locked}
    lat = row_now["latitude"] if "latitude" in locked else changed.get("latitude")
    lng = row_now["longitude"] if "longitude" in locked else changed.get("longitude")
    changed.update(_exif.place(db, lat, lng))
    setters = ", ".join(f'"{c}" = %s' for c in changed)
    return [(f'UPDATE {db.rel("exif")} SET {setters} WHERE "assetId"::text = %s', [*changed.values(), str(a["id"])]),
            *_exif.queue_workflows(db, a, "asset_metadata_extracted")]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
