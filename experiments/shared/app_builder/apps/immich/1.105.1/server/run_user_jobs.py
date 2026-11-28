"""`run_user_jobs` · server: follows immich.jobs, the `user-deletion`, `user-delete-check` and `user-sync-usage` jobs
(Immich v1.105.1, server/src/services/user.service.ts#handleUserDelete, #handleUserDeleteCheck, #handleUserSyncUsage,
#isReadyForDeletion; server/src/repositories/user.repository.ts#syncUsage).

- user-deletion: the user, deleted ones too (a missing one fails the job), is removed when the job's force is true or
  their delete delay has passed (deletedAt more than `user.deleteDelay` days ago; else the job is skipped): their
  library, upload, profile, thumbnail and encoded-video folders are removed, then their albums, then, as the app fixed
  for the port does (the developer's answer 15: the release's foreign keys from tags made this job fail for a user
  with tags), the tag_asset rows of their tags and their tags, and then their row; the app's foreign keys take the
  rest of their rows with it.
- user-delete-check: `user-deletion` for each deleted user whose delay has passed.
- user-sync-usage: every user's quotaUsageInBytes becomes the sum of fileSizeInByte of their assets, trashed ones too,
  in UPLOAD libraries.

The folders are the port's, inside its media folder (_common.on_disk).
"""
from __future__ import annotations

import os
import shutil
from typing import Any

from _common import data, done, failed, on_disk, pending, queue, setting  # noqa: F401
from exoapp.server_worker import Permanent

PENDING = pending("user-deletion", "user-delete-check", "user-sync-usage")
READY = '("deletedAt" IS NOT NULL AND exoapp.now() - make_interval(days => %s) > "deletedAt")'


def _folders(user: dict[str, Any]) -> list[str]:
    """StorageCore.getLibraryFolder and getFolderLocation of the user, under the app's media folder ./upload."""
    uid = str(user["id"])
    return [os.path.join("upload", "library", user["storageLabel"] or uid)] + [
        os.path.join("upload", folder, uid) for folder in ("upload", "profile", "thumbs", "encoded-video")]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    name, job, b = row["name"], data(row), db.base
    delay = int(setting(db, "user.deleteDelay"))
    if name == "user-delete-check":
        users = db.query(f"SELECT id FROM {b}.users WHERE {READY} ORDER BY id", [delay])
        return done([queue(db, "user-deletion", {"id": str(u["id"])}) for u in users])
    if name == "user-sync-usage":
        return done([(f'UPDATE {b}.users u SET "quotaUsageInBytes" = (SELECT COALESCE(SUM(e."fileSizeInByte"), 0) '
                      f'FROM {b}.assets a LEFT JOIN {b}.libraries l ON l.id = a."libraryId" '
                      f'LEFT JOIN {b}.exif e ON e."assetId" = a.id WHERE a."ownerId" = u.id AND l.type = %s)',
                      ["UPLOAD"])])
    found = db.query(f'SELECT id, "storageLabel", {READY} AS ready FROM {b}.users WHERE id::text = %s',
                     [delay, str(job.get("id"))])
    if not found:
        raise Permanent(f"user-deletion: no user {job.get('id')}")
    user = found[0]
    if not job.get("force") and not user["ready"]:
        return done()  # skipped: not ready for deletion
    for folder in _folders(user):
        target = on_disk(folder)
        if target is not None:
            shutil.rmtree(target, ignore_errors=True)
    uid = user["id"]
    return done([(f'DELETE FROM {b}.albums WHERE "ownerId" = %s', [uid]),
                 (f'DELETE FROM {b}.tag_asset WHERE "tagsId" IN (SELECT id FROM {b}.tags WHERE "userId" = %s)', [uid]),
                 (f'DELETE FROM {b}.tags WHERE "userId" = %s', [uid]),
                 (f"DELETE FROM {b}.users WHERE id = %s", [uid])])
