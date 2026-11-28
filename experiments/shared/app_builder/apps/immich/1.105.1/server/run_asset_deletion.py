"""`run_asset_deletion` · server: follows immich.jobs, the `asset-deletion` jobs (Immich v1.105.1,
server/src/services/asset.service.ts#handleAssetDeletion, the audit row from
server/src/subscribers/audit.subscriber.ts#afterRemove).

The asset is loaded with trashed ones (assetRepository.getById, withDeleted); a missing one fails the job. When it is
its stack's primary asset, a stack of more than two assets gets another of them as its primary asset, and a smaller
stack is deleted. Then the asset's row is deleted: the app's foreign keys take its exif, faces, album, tag, shared-link,
memory, activity, job-status, smart-info and smart-search rows with it, and empty other assets' livePhotoVideoId and
albums' albumThumbnailAssetId. The audit row (ASSET, DELETE, the owner) is added, and for an asset of an UPLOAD library
the owner's quotaUsageInBytes goes down by its file size (userRepository.updateUsage, which runs even for 0). Then the
jobs: an `asset-deletion` for its live-photo video, and `delete-files` with the thumbnail, preview and encoded video
and, unless its library is deleted, the sidecar and the original.

Known difference. The app takes as the stack's new primary asset the first other asset its relation returns, in no
set order; this body takes the one with the lowest id.
"""
from __future__ import annotations

from typing import Any

from _common import data, done, failed, pending, queue  # noqa: F401 - failed is this body's failure outcome
from exoapp.server_worker import Permanent

PENDING = pending("asset-deletion")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    asset_id = data(row).get("id")
    b = db.base
    found = db.query(
        f'SELECT a.id, a."ownerId", a."stackId", a."livePhotoVideoId", a."thumbnailPath", a."previewPath", '
        f'a."encodedVideoPath", a."sidecarPath", a."originalPath", l.type AS library_type, '
        f'l."deletedAt" AS library_deleted, e."fileSizeInByte" AS size FROM {b}.assets a '
        f'JOIN {b}.libraries l ON l.id = a."libraryId" LEFT JOIN {b}.exif e ON e."assetId" = a.id '
        "WHERE a.id::text = %s", [str(asset_id)])
    if not found:
        raise Permanent(f"asset-deletion: no asset {asset_id}")
    a = found[0]
    also: list[tuple[str, list[Any]]] = []
    if a["stackId"] is not None:
        stack = db.query(f'SELECT "primaryAssetId" FROM {b}.asset_stack WHERE id = %s', [a["stackId"]])
        if stack and stack[0]["primaryAssetId"] == a["id"]:
            members = [r["id"] for r in db.query(f'SELECT id FROM {b}.assets WHERE "stackId" = %s ORDER BY id',
                                                 [a["stackId"]])]
            if len(members) > 2:
                also.append((f'UPDATE {b}.asset_stack SET "primaryAssetId" = %s WHERE id = %s',
                             [next(m for m in members if m != a["id"]), a["stackId"]]))
            else:
                also.append((f"DELETE FROM {b}.asset_stack WHERE id = %s", [a["stackId"]]))
    also.append((f"DELETE FROM {b}.assets WHERE id = %s", [a["id"]]))
    also.append((f'INSERT INTO {b}.audit ("entityType", "entityId", action, "ownerId", "createdAt") '
                 "VALUES ('ASSET', %s, 'DELETE', %s, exoapp.now())", [a["id"], a["ownerId"]]))
    if a["library_type"] == "UPLOAD":
        also.append((f'UPDATE {b}.users SET "quotaUsageInBytes" = "quotaUsageInBytes" - %s WHERE id = %s',
                     [int(a["size"] or 0), a["ownerId"]]))
    if a["livePhotoVideoId"]:
        also.append(queue(db, "asset-deletion", {"id": str(a["livePhotoVideoId"])}))
    files = [a["thumbnailPath"], a["previewPath"], a["encodedVideoPath"]]
    if a["library_deleted"] is None:
        files += [a["sidecarPath"], a["originalPath"]]
    also.append(queue(db, "delete-files", {"files": files}))
    return done(also)
