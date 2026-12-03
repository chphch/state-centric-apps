"""`generate_thumbnails` · server: follows immich.background_tasks. A waiting `generate-thumbnails` task reads the
asset's original at its originalPath (a video's frame at its first second, _media.video_frame), applies the asset's
rows of immich.asset_edits in sequence order (_media.edited; the original is never written), and writes a JPEG preview
whose longest side is 1440 pixels and a 250-pixel WebP thumbnail (250 pixels on its short side) to the paths that
immich.asset_files describes, overwriting the files there: the path of the asset's row of that type when it has one,
else `upload/<userId>/thumbs/<assetId>-<type>.<jpeg or webp>`. It adds the asset's `preview` and `thumbnail` rows
when it has none, and otherwise sets their updatedAt. A file that cannot be read or decoded, or an asset that is gone,
fails the attempt; Bull's three tries are _release.tries.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'generate-thumbnails'"
KINDS = (("preview", "jpeg"), ("thumbnail", "webp"))  # asset_files.type and its file's extension


def edits(db: Any, asset_id: Any) -> list[dict[str, Any]]:
    return db.query(f'SELECT action, parameters FROM {db.rel("asset_edits")} WHERE "assetId" = %s '
                    "ORDER BY sequence, id", [str(asset_id)])


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    img = _media.edited(_media.image_of(_release.read_file(a["originalPath"]), a.get("type")), edits(db, a["id"]))
    data = {"preview": _media.jpeg(img, 1440), "thumbnail": _media.webp(img, 250)}
    at = _ext.now(db)
    out: list[Any] = []
    for kind, ext in KINDS:
        have = _ext.file_row(db, a["id"], kind)
        path = have["path"] if have else f"upload/{a['userId']}/thumbs/{a['id']}-{kind}.{ext}"
        _release.write_file(path, data[kind])
        if have:
            out.append((f'UPDATE {db.rel("asset_files")} SET "updatedAt" = %s WHERE id = %s', [at, str(have["id"])]))
        else:  # added unless a row of that type came meanwhile (asset_files.S1: one of each)
            out.append((f'INSERT INTO {db.rel("asset_files")} (id, "assetId", type, path, "createdAt", "updatedAt") '
                        f'SELECT %s, %s, %s, %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM {db.rel("asset_files")} '
                        'WHERE "assetId" = %s AND type = %s)',
                        [_ext.new_id(), str(a["id"]), kind, path, at, at, str(a["id"]), kind]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
