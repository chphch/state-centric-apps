"""`apply_edits` · server: follows immich.background_tasks. A waiting `apply-edits` task reads the asset's original,
which it never writes, applies the asset's immich.asset_edits in position order (_media.edited), and writes an edited
thumbnail, preview and fullsize as new files under upload/thumbs/<userId>/, in place of the asset's rows of
immich.asset_files whose isEdited is true, each new row with its file's width and height in pixels; then an
asset.edit.ready event for the owner with the asset's id and its edits. An asset whose edits are gone by the time the
task runs (asset_edits.T1 then took the edited files away already) gets no edited files.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'apply-edits'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    edits = db.query(f'SELECT action, parameters, position FROM {db.rel("asset_edits")} WHERE "assetId" = %s '
                     "ORDER BY position", [str(a["id"])])
    if not edits:
        return []
    img = _media.edited(_media.image_of(_release.read_file(a["originalPath"]), a.get("type")), edits)
    folder, stem = f"upload/thumbs/{a['userId']}", f"{a['id']}-edited-{_ext.new_id()[:8]}"
    made = [{"type": "thumbnail", "path": f"{folder}/{stem}-thumbnail.webp", "data": _media.webp(img, 250)},
            {"type": "preview", "path": f"{folder}/{stem}-preview.jpeg", "data": _media.jpeg(img, 1440)},
            {"type": "fullsize", "path": f"{folder}/{stem}-fullsize.jpeg", "data": _media.jpeg(img)}]
    for f in made:
        _release.write_file(f["path"], f["data"])
        f["width"], f["height"] = _media.size_of(f["data"])  # immich.asset_files keeps each file's size
    shown = [{"position": e["position"], "action": e["action"], "parameters": e["parameters"]} for e in edits]
    return [*_ext.replace_files(db, a["id"], ["thumbnail", "preview", "fullsize"], True, made),
            _ext.event(db, a["userId"], "asset.edit.ready", {"assetId": str(a["id"]), "edits": shown})]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
