"""Reading an asset's file metadata, which `extract_exif` and `refresh_metadata` share (a helper, not a body).

SCRIPT is the base's extract_exif script (../../1.6.0_10-dev/server/extract_exif.py, the release's exifr in the app
container) with what this version adds: the description from the file's ImageDescription, and the time zone from its
time offset (OffsetTimeOriginal, else OffsetTime) as `UTC+HH:MM`, the form of exif.timeZone. As in the base, a file
that cannot be read, has no EXIF (exifr gives nothing), or holds a date that is not a valid time fails the attempt.
The place names come from the state spec's SQL function reverse_geocode(latitude, longitude), which the library's
statements call too.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import _release

_BASE = Path(__file__).resolve().parents[2] / "1.6.0_10-dev" / "server" / "extract_exif.py"
_base: dict[str, Any] = {"__file__": str(_BASE), "__name__": "_immich_base_extract_exif"}
exec(compile(_BASE.read_text(encoding="utf-8"), str(_BASE), "exec"), _base)  # noqa: S102 - its SCRIPT and COLUMNS

ADDED = r"""
  newExif.description = exifData['ImageDescription'] || null;
  const offset = exifData['OffsetTimeOriginal'] || exifData['OffsetTime'] || null;
  newExif.timeZone = typeof offset === 'string' && /^[+-]\d{2}:\d{2}$/.test(offset) ? 'UTC' + offset : null;
"""
MARK = "  newExif.longitude = exifData['longitude'] || null;\n"
if MARK not in _base["SCRIPT"]:
    raise RuntimeError(f"{_BASE}: its script no longer sets longitude where _exif.py adds its lines")
SCRIPT = _base["SCRIPT"].replace(MARK, MARK + ADDED, 1)
COLUMNS = (*_base["COLUMNS"], "description", "timeZone")
INTEGERS = _base["INTEGERS"]
INT_MAX = _base["INT_MAX"]
PLACE = ("city", "state", "country")


def read(path: str) -> dict[str, Any]:
    """The file's metadata as the exif row's columns."""
    values = _release.node(SCRIPT, path or "")
    for column in INTEGERS:
        v = values.get(column)
        if v is not None and (not isinstance(v, int) or not -INT_MAX - 1 <= v <= INT_MAX):
            raise _release.AttemptFailed(f'value "{v}" is out of range for type integer')
    return values


def place(db: Any, latitude: Any, longitude: Any) -> dict[str, Any]:
    """city, state and country of a position by the library's reverse_geocode; all None without a position."""
    if latitude is None or longitude is None:
        return dict.fromkeys(PLACE)
    rows = db.query("SELECT * FROM immich.reverse_geocode(%s, %s)", [float(latitude), float(longitude)])
    if not rows:
        return dict.fromkeys(PLACE)
    r = rows[0]
    if set(PLACE) <= set(r):
        return {k: r[k] for k in PLACE}
    only = next(iter(r.values()))  # one column: a record or JSON with the three
    if isinstance(only, dict):
        return {k: only.get(k) for k in PLACE}
    if isinstance(only, (list, tuple)) and len(only) == 3:
        return dict(zip(PLACE, only))
    return dict.fromkeys(PLACE)


def queue_workflows(db: Any, asset: dict[str, Any], trigger: str) -> list[Any]:
    """A queued run of immich.workflow_runs for each enabled workflow of the asset's owner with that triggerType."""
    import _ext  # noqa: PLC0415
    flows = db.query(f'SELECT id FROM {db.rel("workflows")} WHERE "ownerId" = %s AND coalesce(enabled, true) '
                     'AND "triggerType" = %s ORDER BY "createdAt", id', [str(asset["userId"]), trigger])
    return [(f'INSERT INTO {db.rel("workflow_runs")} (id, "workflowId", "assetId", status, "createdAt") '
             "VALUES (%s, %s, %s, 'queued', %s)", [_ext.new_id(), str(f["id"]), str(asset["id"]), _ext.now(db)])
            for f in flows]
