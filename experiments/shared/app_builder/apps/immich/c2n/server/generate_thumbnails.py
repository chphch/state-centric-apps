"""`generate_thumbnails` · server: follows immich.background_tasks. A waiting `generate-thumbnails` task reads the
asset's original (a video's first frame) and makes its unedited thumbnail (WebP, 250 pixels on the short side), preview
(JPEG, 1440 pixels on the long side) and, for a photo whose format clients cannot open (a RAW file, HEIC), a fullsize
JPEG, as new files under upload/thumbs/<userId>/, in place of the asset's unedited rows of those kinds in
immich.asset_files, each row with its file's width and height in pixels (the replaced files asset_files.T1 then
deletes); then an asset.update event for the owner. The original is
only read. A format Pillow cannot decode fails the attempt with that reason (_media.open_image), as a video ffmpeg
cannot read does; Bull's three tries are _release.tries.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'generate-thumbnails'"
FULLSIZE_MIMES = ("dng", "heic", "heif", "x-adobe-dng", "x-canon-cr2", "x-nikon-nef", "x-sony-arw", "raw")


def needs_fullsize(a: dict[str, Any]) -> bool:
    mime = (a.get("mimeType") or "").lower().rsplit("/", 1)[-1]
    return (a.get("type") or "").upper() == "IMAGE" and mime in FULLSIZE_MIMES


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    img = _media.image_of(_release.read_file(a["originalPath"]), a.get("type"))
    folder, stem = f"upload/thumbs/{a['userId']}", f"{a['id']}-{_ext.new_id()[:8]}"
    made = [{"type": "thumbnail", "path": f"{folder}/{stem}-thumbnail.webp", "data": _media.webp(img, 250)},
            {"type": "preview", "path": f"{folder}/{stem}-preview.jpeg", "data": _media.jpeg(img, 1440)}]
    if needs_fullsize(a):
        made.append({"type": "fullsize", "path": f"{folder}/{stem}-fullsize.jpeg", "data": _media.jpeg(img)})
    for f in made:
        _release.write_file(f["path"], f["data"])
        f["width"], f["height"] = _media.size_of(f["data"])  # immich.asset_files keeps each file's size
    kinds = ["thumbnail", "preview", "fullsize"]
    return [*_ext.replace_files(db, a["id"], kinds, False, made),
            _ext.event(db, a["userId"], "asset.update", {"assetId": str(a["id"])})]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
