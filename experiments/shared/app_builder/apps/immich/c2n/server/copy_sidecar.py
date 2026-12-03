"""`copy_sidecar` · server: follows immich.background_tasks. A waiting `copy-sidecar` task, for a source asset with the
target in data.targetId, copies the source's sidecar file (its `sidecar` row of immich.asset_files) beside the
target's original: into the target's own sidecar file when the target has one (its row stays), else into
<target's originalPath>.xmp with a new `sidecar` row. A source with no sidecar is done with nothing written.
"""
from __future__ import annotations

from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'copy-sidecar'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    source = _ext.file_row(db, row["assetId"], "sidecar")
    if source is None:
        return []
    target = _ext.asset(db, _ext.data_of(row).get("targetId"))
    data = _release.read_file(source["path"])
    own = _ext.file_row(db, target["id"], "sidecar")
    if own is not None:
        _release.write_file(own["path"], data)
        return []
    path = f"{target['originalPath']}.xmp"
    _release.write_file(path, data)
    return [(f'INSERT INTO {db.rel("asset_files")} (id, "assetId", type, path, "isEdited", "createdAt") '
             "VALUES (%s, %s, 'sidecar', %s, false, %s)", [_ext.new_id(), str(target["id"]), path, _ext.now(db)])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
