"""`run_library_jobs` · server: follows immich.jobs, the library jobs (Immich v1.105.1,
server/src/services/library.service.ts#handleQueueAssetRefresh, #handleAssetRefresh, #handleOfflineRemoval,
#handleDeleteLibrary, #handleQueueAllScan, #handleQueueCleanup, with the repositories' queries they call).

- library-refresh: an EXTERNAL library that is not deleted (else the job fails) has its import paths crawled, those
  validateImportPath accepts (not inside the app's media folder, an existing readable folder), for files of the
  supported image and video extensions, outside the exclusion patterns, hidden files left out (fast-glob's defaults).
  Its external assets that are not trashed are marked offline when not found and online when found again
  (assetRepository.getExternalLibraryAssetPaths, updateAll). The files found are queued as `library-refresh-asset`
  jobs: the new ones, or all of them with refreshAllFiles or refreshModifiedFiles. Then refreshedAt is stamped.
- library-refresh-asset: a file that cannot be read marks its asset offline, and fails the job when there is no
  asset. A new file becomes an asset (checksum SHA-1 of `path:<path>`, isExternal, its dates the file's modification
  time, its sidecar when `<path>.xmp` exists); a known one whose modification time or file name changed, or that was
  offline, or with force, gets its dates and file name again (and isOffline false). Then `metadata-extraction` with
  source `upload`, and for a video `video-conversion`.
- library-remove-offline: `asset-deletion` for the library's offline assets that are not trashed, oldest first.
- library-delete: `asset-deletion` for every asset of the library, trashed ones too; a library with none left is
  deleted. A missing library fails the job.
- library-queue-all-refresh: `library-queue-cleanup`, then `library-refresh` for each EXTERNAL library, deleted ones
  too, oldest first, with refreshModifiedFiles = not force and refreshAllFiles = force.
- library-queue-cleanup: `library-delete` for each deleted library that is visible, oldest first.

The files are the port's, inside its media folder (_common.on_disk), so an import path names a folder there.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import os
import uuid
from typing import Any

from _common import MEDIA_FOLDER, app_path, data, done, failed, on_disk, pending, queue  # noqa: F401
from exoapp.server_worker import Permanent

PENDING = pending("library-refresh", "library-refresh-asset", "library-remove-offline", "library-delete",
                  "library-queue-all-refresh", "library-queue-cleanup")
# server/src/utils/mime-types.ts#getSupportedFileExtensions: the image (raw and web) and video extensions
IMAGE = {".3fr", ".ari", ".arw", ".avif", ".bmp", ".cap", ".cin", ".cr2", ".cr3", ".crw", ".dcr", ".dng", ".erf",
         ".fff", ".gif", ".heic", ".heif", ".hif", ".iiq", ".insp", ".jpe", ".jpeg", ".jpg", ".jxl", ".k25", ".kdc",
         ".mrw", ".nef", ".orf", ".ori", ".pef", ".png", ".psd", ".raf", ".raw", ".rw2", ".rwl", ".sr2", ".srf",
         ".srw", ".svg", ".tif", ".tiff", ".webp", ".x3f"}
VIDEO = {".3gp", ".3gpp", ".avi", ".flv", ".insv", ".m2ts", ".m4v", ".mkv", ".mov", ".mp4", ".mpe", ".mpeg", ".mpg",
         ".mts", ".webm", ".wmv"}


def _valid_import_path(path: str) -> bool:
    """validateImportPath: not inside the app's media folder, a folder that exists and can be read."""
    absolute = app_path(path)
    if (absolute.rstrip("/") + "/").startswith(MEDIA_FOLDER + "/"):
        return False
    target = on_disk(path)
    return target is not None and target.is_dir() and os.access(target, os.R_OK)


def _crawl(import_paths: list[str], exclusions: list[str]) -> list[str]:
    """The app's paths of the supported files under the valid import paths, as storageRepository.walk finds them."""
    found: list[str] = []
    for path in import_paths:
        if not _valid_import_path(path):
            continue
        base, root = app_path(path), on_disk(path)
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or os.path.splitext(name)[1].lower() not in IMAGE | VIDEO:
                    continue
                full = os.path.join(base, os.path.relpath(os.path.join(folder, name), root))
                if any(fnmatch.fnmatch(full, pattern) for pattern in exclusions):
                    continue
                found.append(full)
    return found


def _library(db: Any, library_id: Any, *, with_deleted: bool) -> dict[str, Any]:
    rows = db.query(f'SELECT id, type, "ownerId", "importPaths", "exclusionPatterns", "deletedAt" FROM {db.base}.libraries '
                    "WHERE id::text = %s" + ("" if with_deleted else ' AND "deletedAt" IS NULL'), [str(library_id)])
    if not rows:  # libraryRepository.get is findOneOrFail
        raise Permanent(f"no library {library_id}")
    return rows[0]


def _mtime(stat: os.stat_result) -> dt.datetime:
    """A file's modification time as the app's Date holds it: to the millisecond, in UTC."""
    ms = int(stat.st_mtime * 1000)
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone.utc)


def refresh(db: Any, job: dict[str, Any]) -> dict[str, Any]:
    b = db.base
    library = _library(db, job.get("id"), with_deleted=False)
    if library["type"] != "EXTERNAL":
        raise Permanent("Can only refresh external libraries")
    crawled = _crawl(list(library["importPaths"] or []), list(library["exclusionPatterns"] or []))
    left = set(crawled)
    scan_all = bool(job.get("refreshAllFiles") or job.get("refreshModifiedFiles"))
    also: list[tuple[str, list[Any]]] = []
    offline, online = [], []
    for asset in db.query(f'SELECT id, "originalPath", "isOffline" FROM {b}.assets WHERE "libraryId" = %s '
                          'AND "isExternal" AND "deletedAt" IS NULL', [library["id"]]):
        missing = asset["originalPath"] not in left  # the app's trie, which loses each path an asset has
        if missing and not asset["isOffline"]:
            offline.append(asset["id"])
        if not missing and asset["isOffline"]:
            online.append(asset["id"])
        if not scan_all:
            left.discard(asset["originalPath"])
    for ids, value in ((offline, True), (online, False)):
        if ids:
            also.append((f'UPDATE {b}.assets SET "isOffline" = %s WHERE id = ANY(%s)', [value, ids]))
    for path in [p for p in crawled if p in left]:
        also.append(queue(db, "library-refresh-asset", {"id": str(library["id"]), "assetPath": path,
                                                        "ownerId": str(library["ownerId"]),
                                                        "force": bool(job.get("refreshAllFiles") or False)}))
    also.append((f'UPDATE {b}.libraries SET "refreshedAt" = exoapp.now() WHERE id = %s', [library["id"]]))
    return done(also)


def refresh_asset(db: Any, job: dict[str, Any]) -> dict[str, Any]:
    b = db.base
    path = os.path.normpath(job.get("assetPath") or "")
    existing = db.query(f'SELECT id, "fileModifiedAt", "originalFileName", "isOffline" FROM {b}.assets '
                        'WHERE "libraryId"::text = %s AND "originalPath" = %s', [str(job.get("id")), path])
    existing_row = existing[0] if existing else None
    target = on_disk(path)
    try:
        if target is None:
            raise FileNotFoundError(path)
        stat = target.stat()
    except OSError:
        if existing_row is not None:
            return done([(f'UPDATE {b}.assets SET "isOffline" = true WHERE id = %s', [existing_row["id"]])])
        raise Permanent("Cannot access file") from None
    mtime, file_name = _mtime(stat), os.path.basename(path)
    do_import, do_refresh = existing_row is None, bool(job.get("force"))
    also: list[tuple[str, list[Any]]] = []
    if existing_row is not None:
        if existing_row["fileModifiedAt"] != mtime or existing_row["originalFileName"] != file_name:
            do_refresh = True
        if existing_row["isOffline"]:
            also.append((f'UPDATE {b}.assets SET "isOffline" = false WHERE id = %s', [existing_row["id"]]))
            do_refresh = True
    if not do_import and not do_refresh:
        return done(also)
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMAGE | VIDEO:
        raise Permanent(f"Unsupported file type {path}")
    kind = "IMAGE" if ext in IMAGE else "VIDEO"
    sidecar = f"{path}.xmp" if (s := on_disk(f"{path}.xmp")) is not None and s.is_file() else None
    if do_import:
        if _library(db, job.get("id"), with_deleted=True)["deletedAt"] is not None:
            raise Permanent("Cannot import asset into deleted library")
        asset_id = str(uuid.uuid4())
        also.append((f'INSERT INTO {b}.assets (id, "ownerId", "libraryId", checksum, "originalPath", "deviceAssetId", '
                     '"deviceId", "fileCreatedAt", "fileModifiedAt", "localDateTime", type, "originalFileName", '
                     '"sidecarPath", "isExternal") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, true)',
                     [asset_id, job.get("ownerId"), job.get("id"), hashlib.sha1(f"path:{path}".encode()).digest(), path,
                      "".join(file_name.split()), "Library Import", mtime, mtime, mtime, kind, file_name, sidecar]))
    else:
        asset_id = str(existing_row["id"])
        also.append((f'UPDATE {b}.assets SET "fileCreatedAt" = %s, "fileModifiedAt" = %s, "originalFileName" = %s '
                     "WHERE id = %s", [mtime, mtime, file_name, asset_id]))
    also.append(queue(db, "metadata-extraction", {"id": asset_id, "source": "upload"}))
    if kind == "VIDEO":
        also.append(queue(db, "video-conversion", {"id": asset_id}))
    return done(also)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    name, job, b = row["name"], data(row), db.base
    if name == "library-refresh":
        return refresh(db, job)
    if name == "library-refresh-asset":
        return refresh_asset(db, job)
    if name == "library-remove-offline":
        ids = db.query(f'SELECT id FROM {b}.assets WHERE "libraryId"::text = %s AND "isOffline" AND "deletedAt" IS NULL '
                       'ORDER BY "createdAt", id', [str(job.get("id"))])
        return done([queue(db, "asset-deletion", {"id": str(r["id"])}) for r in ids])
    if name == "library-delete":
        library = _library(db, job.get("id"), with_deleted=True)
        ids = db.query(f'SELECT id FROM {b}.assets WHERE "libraryId" = %s', [library["id"]])
        also = [queue(db, "asset-deletion", {"id": str(r["id"])}) for r in ids]
        if not ids:
            also.append((f"DELETE FROM {b}.libraries WHERE id = %s", [library["id"]]))
        return done(also)
    if name == "library-queue-all-refresh":
        force = job.get("force")
        also = [queue(db, "library-queue-cleanup", {})]
        for lib in db.query(f"SELECT id FROM {b}.libraries WHERE type = 'EXTERNAL' ORDER BY \"createdAt\", id"):
            also.append(queue(db, "library-refresh", {"id": str(lib["id"]), "refreshModifiedFiles": not force,
                                                      "refreshAllFiles": bool(force or False)}))
        return done(also)
    if name == "library-queue-cleanup":
        libs = db.query(f'SELECT id FROM {b}.libraries WHERE "isVisible" AND "deletedAt" IS NOT NULL '
                        'ORDER BY "createdAt", id')
        return done([queue(db, "library-delete", {"id": str(r["id"])}) for r in libs])
    raise Permanent(f"run_library_jobs takes no {name} job")
