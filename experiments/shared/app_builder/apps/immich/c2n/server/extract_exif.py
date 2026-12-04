"""`extract_exif` · server: follows immich.background_tasks. A waiting `extract-exif` task reads the asset's original
file with the release's exifr (_exif.read: the base's script, ../../1.6.0_10-dev/server/extract_exif.py) and adds the
asset's immich.exif row with the base's columns, each NULL when missing, 0 or empty, and city, state and country NULL:
the body does no geocoding (the deployment keeps Mapbox off). When the file gives a time offset for when it was taken,
it also sets the asset's timeZone to `UTC+HH:MM` or `UTC-HH:MM` (assets.T5 then sets localDateTime). The row's own
triggers follow its insert: exif.T1 (the search words), exif.T2 (the place, from reverse_geocode), exif.T3 (the
asset's fileCreatedAt) and exif.T4 (the workflows that run when metadata is read).

When the asset already has an exif row, one the user added (exif.A2), the body adds none and does not fail: it fills
that row's other columns from the file and keeps its latitude and longitude (so the city, state and country exif.T2
set from them stay). A run fails, and adds or fills no row, where the base's does: the file cannot be read or has no
EXIF, a value does not fit its integer column (a file over 2 GiB), or the asset is gone; the body checks the last two
before it returns, so that the write in the outcome's transaction does not fail there. Bull's three tries are
_release.tries.
"""
from __future__ import annotations

from typing import Any

import _exif
import _release

PENDING = "t.status = 'waiting' AND t.name = 'extract-exif'"
USER_KEPT = ("latitude", "longitude")  # what an exif row the user added keeps when the file is read


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    values = _exif.read(row["originalPath"])
    if not _release.asset_exists(db, row["assetId"]):
        raise _release.AttemptFailed(_release.EXIF_FOREIGN_KEY)
    if db.query(f'SELECT 1 FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(row["assetId"])]):
        kept = [c for c in _exif.COLUMNS if c not in USER_KEPT]  # the user's row: its position stays
        sets = ", ".join(f'"{c}" = %s' for c in kept)
        out: list[Any] = [(f'UPDATE {db.rel("exif")} SET {sets} WHERE "assetId"::text = %s',
                           [*(values.get(c) for c in kept), str(row["assetId"])])]
    else:
        names = ", ".join(f'"{c}"' for c in ("assetId", *_exif.COLUMNS))
        marks = ", ".join(["%s"] * (1 + len(_exif.COLUMNS)))
        out = [(f"INSERT INTO {db.rel('exif')} ({names}) VALUES ({marks})",
                [str(row["assetId"]), *(values.get(c) for c in _exif.COLUMNS)])]
    if values.get("timeZone"):
        out.append((f'UPDATE {db.rel("assets")} SET "timeZone" = %s WHERE id::text = %s',
                    [values["timeZone"], str(row["assetId"])]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
