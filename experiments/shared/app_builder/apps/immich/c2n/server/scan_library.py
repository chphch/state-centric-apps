"""`scan_library` · server: follows immich.background_tasks. A waiting `scan-library` task (libraries.T1 adds one when a
library is added or its folders or patterns change) walks the folders in the importPaths of the library in the row's
libraryId on the server's disk (the app container's, where the server keeps its files), skipping the paths that match
one of its exclusionPatterns and the files that are not an image or a video by their extension (KINDS).

For each such file that is not yet an asset of the library it adds a row of immich.assets: the library's ownerId as
userId, its id as libraryId, the file's path as originalPath and as deviceAssetId, deviceId `Library Import`, type and
mimeType from the extension, createdAt and modifiedAt from the file's modification time (in the form the base's
device times take), checksum the file's SHA-1, fileSizeInByte its size in bytes, and isFavorite 0; the insert runs
assets.T2 and assets.T4 (the upload processing) as an upload does. A file the owner already has as a `Library Import`
asset of another library (the same deviceAssetId) is left to that library: the app's unique key on deviceAssetId,
userId and deviceId refuses a second.

It sets deletedAt to now for the library's assets whose file is gone or now excluded and that are not in the trash,
and clears it for the library's assets in the trash whose file is there again (assets.T12 follows for live photos).
Then it sets the library's refreshedAt to now. A library that is gone fails the attempt; Bull's three tries are
_release.tries.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'scan-library'"
DEVICE = "Library Import"
KINDS = {"jpg": ("IMAGE", "image/jpeg"), "jpeg": ("IMAGE", "image/jpeg"), "png": ("IMAGE", "image/png"),
         "gif": ("IMAGE", "image/gif"), "webp": ("IMAGE", "image/webp"), "heic": ("IMAGE", "image/heic"),
         "heif": ("IMAGE", "image/heif"), "dng": ("IMAGE", "image/dng"), "mp4": ("VIDEO", "video/mp4"),
         "mov": ("VIDEO", "video/quicktime"), "avi": ("VIDEO", "video/x-msvideo")}
LIST = r"""for p in "$@"; do [ -d "$p" ] && find "$p" -type f -printf '%T@\t%s\t%p\n' 2>/dev/null; done; true"""
SHA1 = r"""for f in "$@"; do sha1sum -- "$f"; done"""


def excluded(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path, p.replace("**/", "*/")) for p in patterns)


def device_time(epoch: float) -> str:
    """The file's time as the base's createdAt and modifiedAt hold a device's: ISO 8601 with no offset."""
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000")


def walk(roots: list[str], patterns: list[str]) -> dict[str, tuple[float, int]]:
    """{path: (modification time, size in bytes)} of the files the library takes under its folders."""
    found: dict[str, tuple[float, int]] = {}
    if not roots:
        return found
    for line in _release._in_container(["sh", "-c", LIST, "sh", *roots]).decode(errors="replace").splitlines():
        stamp, _, rest = line.partition("\t")
        size, _, path = rest.partition("\t")
        if path and _ext.ext_of(path, "") in KINDS and not excluded(path, patterns):
            found[path] = (float(stamp), int(size))
    return found


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    libs = db.query(f"SELECT * FROM {db.rel('libraries')} WHERE id = %s", [str(row.get("libraryId"))])
    if not libs:
        raise _release.AttemptFailed(f"the library {row.get('libraryId')} is gone")
    lib = libs[0]
    owner = str(lib["ownerId"])
    roots = [str(p).rstrip("/") or "/" for p in (lib.get("importPaths") or [])]
    found = walk(roots, [str(p) for p in (lib.get("exclusionPatterns") or [])])
    have = {r["originalPath"]: r for r in db.query(
        f'SELECT id, "originalPath", "deletedAt" FROM {db.rel("assets")} WHERE "libraryId" = %s', [str(lib["id"])])}
    taken = {r["deviceAssetId"] for r in db.query(
        f'SELECT "deviceAssetId" FROM {db.rel("assets")} WHERE "userId"::text = %s AND "deviceId" = %s',
        [owner, DEVICE])}
    new = sorted(p for p in found if p not in have and p not in taken)
    sums: dict[str, str] = {}
    if new:
        for line in _release._in_container(["sh", "-c", SHA1, "sh", *new], timeout=1800).decode().splitlines():
            digest, _, path = line.partition("  ")
            sums[path] = digest
    at = _ext.now(db)
    out: list[Any] = []
    for path in new:
        kind, mime = KINDS[_ext.ext_of(path)]
        when = device_time(found[path][0])
        out.append((f'INSERT INTO {db.rel("assets")} ("deviceAssetId", "userId", "deviceId", type, "originalPath", '
                    '"createdAt", "modifiedAt", "isFavorite", "mimeType", checksum, "fileSizeInByte", "libraryId") '
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, false, %s, %s, %s, %s)",
                    [path, owner, DEVICE, kind, path, when, when, mime, sums.get(path), found[path][1],
                     str(lib["id"])]))
    for path, a in sorted(have.items()):
        here = path in found
        if not here and a.get("deletedAt") is None:
            out.append((f'UPDATE {db.rel("assets")} SET "deletedAt" = %s WHERE id::text = %s', [at, str(a["id"])]))
        elif here and a.get("deletedAt") is not None:
            out.append((f'UPDATE {db.rel("assets")} SET "deletedAt" = NULL WHERE id::text = %s', [str(a["id"])]))
    out.append((f'UPDATE {db.rel("libraries")} SET "refreshedAt" = %s WHERE id = %s', [at, str(lib["id"])]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
