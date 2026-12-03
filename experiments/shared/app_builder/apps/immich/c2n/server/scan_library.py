"""`scan_library` · server: follows immich.background_tasks. A waiting `scan-library` task walks the importPaths of
the library in data.libraryId on the server's disk (the app container's, where the server keeps its files), skipping
files that match one of its exclusionPatterns and files of kinds the app does not take (by extension, KINDS). For each
file with no asset of the library it adds one to immich.assets: the library's owner as userId, the libraryId, deviceId
`Library Import`, deviceAssetId the file's name (its path when another of the owner's library assets has that name),
originalPath the file's path, createdAt and modifiedAt the file's modification time, type and mimeType from its
extension, isFavorite false and checksum the file's SHA-1, so assets.T2, T4, T5 and T6 follow as for an upload. For a
file whose modification time is not its asset's modifiedAt it sets modifiedAt and queues refresh-metadata and
generate-thumbnails tasks. An asset of the library whose file is gone, or no longer under importPaths, gets isOffline
true, and false again when its file is found. Then the library's refreshedAt is now.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'scan-library'"
KINDS = {"jpg": ("IMAGE", "image/jpeg"), "jpeg": ("IMAGE", "image/jpeg"), "png": ("IMAGE", "image/png"),
         "gif": ("IMAGE", "image/gif"), "webp": ("IMAGE", "image/webp"), "heic": ("IMAGE", "image/heic"),
         "heif": ("IMAGE", "image/heif"), "dng": ("IMAGE", "image/dng"), "mp4": ("VIDEO", "video/mp4"),
         "mov": ("VIDEO", "video/quicktime"), "avi": ("VIDEO", "video/x-msvideo")}
LIST = r"""for p in "$@"; do [ -d "$p" ] && find "$p" -type f -printf '%T@\t%p\n' 2>/dev/null; done; true"""
SHA1 = r"""for f in "$@"; do sha1sum -- "$f"; done"""


def excluded(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path, p.replace("**/", "*/")) for p in patterns)


def device_time(epoch: float) -> str:
    """The file's time as the base's createdAt and modifiedAt hold a device's: ISO 8601 with no offset."""
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000")


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    lib_id = _ext.data_of(row).get("libraryId")
    libs = db.query(f"SELECT * FROM {db.rel('libraries')} WHERE id = %s", [str(lib_id)])
    if not libs:
        raise _release.AttemptFailed(f"the library {lib_id} is gone")
    lib = libs[0]
    roots = [str(p).rstrip("/") for p in (lib.get("importPaths") or [])]
    patterns = [str(p) for p in (lib.get("exclusionPatterns") or [])]
    found: dict[str, float] = {}
    if roots:
        for line in _release._in_container(["sh", "-c", LIST, "sh", *roots]).decode(errors="replace").splitlines():
            stamp, _, path = line.partition("\t")
            if path and _ext.ext_of(path, "") in KINDS and not excluded(path, patterns):
                found[path] = float(stamp)
    have = {r["originalPath"]: r for r in db.query(
        f'SELECT id, "originalPath", "modifiedAt", "isOffline", "deviceAssetId" FROM {db.rel("assets")} '
        'WHERE "libraryId" = %s', [str(lib["id"])])}
    names = {r["deviceAssetId"] for r in have.values()}
    new = sorted(p for p in found if p not in have)
    sums: dict[str, str] = {}
    if new:
        for line in _release._in_container(["sh", "-c", SHA1, "sh", *new], timeout=1800).decode().splitlines():
            digest, _, path = line.partition("  ")
            sums[path] = digest
    out: list[Any] = []
    for path in new:
        kind, mime = KINDS[_ext.ext_of(path)]
        name = path.rsplit("/", 1)[-1]
        device_asset = path if name in names else name
        names.add(device_asset)
        when = device_time(found[path])
        out.append((f'INSERT INTO {db.rel("assets")} ("deviceAssetId", "userId", "deviceId", type, "originalPath", '
                    '"createdAt", "modifiedAt", "isFavorite", "mimeType", checksum, "libraryId") '
                    "VALUES (%s, %s, 'Library Import', %s, %s, %s, %s, false, %s, %s, %s)",
                    [device_asset, str(lib["ownerId"]), kind, path, when, when, mime, sums.get(path), str(lib["id"])]))
    for path, a in have.items():
        here = path in found
        if bool(a.get("isOffline")) == here:
            out.append((f'UPDATE {db.rel("assets")} SET "isOffline" = %s WHERE id::text = %s',
                        [not here, str(a["id"])]))
        if here and a.get("modifiedAt") != device_time(found[path]):
            asset = _ext.asset(db, a["id"])
            out += [(f'UPDATE {db.rel("assets")} SET "modifiedAt" = %s WHERE id::text = %s',
                     [device_time(found[path]), str(a["id"])]),
                    _ext.task(db, "refresh-metadata", lib["ownerId"], asset),
                    _ext.task(db, "generate-thumbnails", lib["ownerId"], asset)]
    out.append((f'UPDATE {db.rel("libraries")} SET "refreshedAt" = %s WHERE id = %s', [_ext.now(db), str(lib["id"])]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
