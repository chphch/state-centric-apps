"""Reading an asset's file metadata for `extract_exif` (a helper, not a body).

SCRIPT is the base's extract_exif script (../../1.6.0_10-dev/server/extract_exif.py, the release's exifr in the app
container) with one value added: the time offset of when the photo was taken (exifr's OffsetTimeOriginal, else
OffsetTime) as `UTC+HH:MM` or `UTC-HH:MM`, the form of assets.timeZone, or null. As in the base, a file that cannot be
read, has no EXIF (exifr gives nothing), or holds a date that is not a valid time fails the attempt. The exif row's
columns stay the base's (COLUMNS): this state spec's immich.exif has no description or time zone, and its city, state
and country are not read from the file.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import _release

_BASE = Path(__file__).resolve().parents[2] / "1.6.0_10-dev" / "server" / "extract_exif.py"
_base: dict[str, Any] = {"__file__": str(_BASE), "__name__": "_immich_base_extract_exif"}
exec(compile(_BASE.read_text(encoding="utf-8"), str(_BASE), "exec"), _base)  # noqa: S102 - its SCRIPT and COLUMNS

ADDED = r"""
  const offset = exifData['OffsetTimeOriginal'] || exifData['OffsetTime'] || null;
  newExif.timeZone = typeof offset === 'string' && /^[+-]\d{2}:\d{2}$/.test(offset) ? 'UTC' + offset : null;
"""
MARK = "  newExif.longitude = exifData['longitude'] || null;\n"
if MARK not in _base["SCRIPT"]:
    raise RuntimeError(f"{_BASE}: its script no longer sets longitude where _exif.py adds its lines")
SCRIPT = _base["SCRIPT"].replace(MARK, MARK + ADDED, 1)
COLUMNS = _base["COLUMNS"]  # the exif row's columns from the file, assetId aside
INTEGERS = _base["INTEGERS"]
INT_MAX = _base["INT_MAX"]


def read(path: str) -> dict[str, Any]:
    """The file's metadata: the exif row's columns and `timeZone`, the asset's time zone from the file's offset."""
    values = _release.node(SCRIPT, path or "")
    for column in INTEGERS:
        v = values.get(column)
        if v is not None and (not isinstance(v, int) or not -INT_MAX - 1 <= v <= INT_MAX):
            raise _release.AttemptFailed(f'value "{v}" is out of range for type integer')
    return values
