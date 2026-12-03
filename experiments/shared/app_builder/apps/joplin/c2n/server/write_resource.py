"""`write_resource` · server: follows joplin.resource_writes (the state spec's App code; delivery at least once).

A pending row: content replaces the whole file of the attachment resource_id, resources/<id>.<extension of the MIME
type> (the path `resource_path` gives), as a save of `watch_resource` does: the resource keeps its id, title, MIME type
and file name, and its updated_time and user_updated_time are stamped now; the state is `done`. When the resource has
no row or the file cannot be written, the row fails with `Cannot access <path>` and nothing changes. The new bytes are
written to a temporary file beside the old one and moved over it, so a failed write leaves the old file whole.
"""
from __future__ import annotations

import os
from typing import Any

from _common import Permanent, failed as _failed, now_ms, resources_dir
from _joplin_items import resource_file_name

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    rid = str(row["resource_id"])
    rows = db.query(f"SELECT mime FROM {db.base}.resources WHERE id = %s", [rid])
    if not rows:
        raise Permanent(f"Cannot access {rid}")
    path = resources_dir() / resource_file_name(rid, rows[0]["mime"])
    tmp = path.with_name(path.name + ".writing")
    try:
        tmp.write_bytes(bytes(row["content"] or b""))
        os.replace(tmp, path)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise Permanent(f"Cannot access {path}") from e
    now = now_ms(db)
    also = [(f"UPDATE {db.base}.resources SET updated_time = %s, user_updated_time = %s WHERE id = %s", [now, now, rid])]
    return {"columns": {"state": "done", "error": None}, "also": also}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
