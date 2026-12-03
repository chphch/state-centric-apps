"""`extract_exif` · server: follows immich.background_tasks (the base's function, which this version changes). A
waiting `extract-exif` task reads the asset's original with the release's exifr as the base's body does
(../../1.6.0_10-dev/server/extract_exif.py; _exif.SCRIPT), now with the description and the time zone too, names the
place with reverse_geocode(latitude, longitude), and adds the asset's immich.exif row. As in the base, the attempt
fails, and no row is added, when the file cannot be read or has no EXIF, a value does not fit its integer column, the
asset is gone, or the asset has an exif row already; Bull's three tries are _release.tries. The row's add runs exif.T1
(the search words), exif.T3 (the asset's localDateTime) and exif.T4 (the workflows that run when metadata is read).
"""
from __future__ import annotations

from typing import Any

import _exif
import _release

PENDING = "t.status = 'waiting' AND t.name = 'extract-exif'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    values = _exif.read(row["originalPath"])
    if not _release.asset_exists(db, row["assetId"]):
        raise _release.AttemptFailed(_release.EXIF_FOREIGN_KEY)
    if db.query(f'SELECT 1 FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(row["assetId"])]):
        raise _release.AttemptFailed('duplicate key value violates unique constraint "REL_c0117fdbc50b917ef9067740c4"')
    values.update(_exif.place(db, values.get("latitude"), values.get("longitude")))
    columns = ("assetId", *_exif.COLUMNS, *_exif.PLACE)
    names = ", ".join(f'"{c}"' for c in columns)
    return [(f"INSERT INTO {db.rel('exif')} ({names}) VALUES ({', '.join(['%s'] * len(columns))})",
             [str(row["assetId"]), *(values.get(c) for c in columns[1:])])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
