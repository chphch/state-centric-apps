"""`read_resource` · server: follows joplin.resource_reads (the state spec's App code; delivery at least once).

A pending row: the attachment resource_id's file is resources/<id>.<extension of the MIME type>, the path
`resource_path` gives. Its bytes go to content and the state is `done`; when resource_id names no row of
joplin.resources, or the file is missing, the row fails with `Cannot access <path>` (<path> is that path, or the
resource_id when it names no row). No other row changes and the file stays as it is.
"""
from __future__ import annotations

from typing import Any

from _common import Permanent, failed as _failed, resources_dir
from _joplin_items import resource_file_name

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    rid = str(row["resource_id"])
    rows = db.query(f"SELECT mime FROM {db.base}.resources WHERE id = %s", [rid])
    if not rows:
        raise Permanent(f"Cannot access {rid}")
    path = resources_dir() / resource_file_name(rid, rows[0]["mime"])
    try:
        data = path.read_bytes()
    except OSError as e:
        raise Permanent(f"Cannot access {path}") from e
    return {"columns": {"state": "done", "content": data, "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
