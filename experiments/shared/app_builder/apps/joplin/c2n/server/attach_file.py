"""`attach_file` · server: follows joplin.attach_requests (Joplin v0.10.65, CliClient/app/command-attach.js#action).

A pending row: the file at file_path (a path on the device, _common.device) must exist, else `Cannot access <path>`.
The MIME type comes from the file's extension (mime.getType); a file whose extension has none fails here with
`No MIME type for the extension of <path>` and changes nothing (the app copies the file, adds the resource row and then
throws on the missing type: a half-done change this body does not repeat, the state spec says so). Otherwise the
resource gets a new id and the file's name without its extension as title, the file is written to
resources/<id>.<extension of the type> (a JPEG or PNG is shrunk to fit 1920x1920, never enlarged; others are copied),
the row is added to resources (its four times now), and the note's body gets two newlines and the resource's link
appended, its updated_time and user_updated_time stamped.
"""
from __future__ import annotations

import os
from typing import Any

from _common import Permanent, device, failed as _failed, insert, new_id, now_ms, resources_dir
from _joplin_effects import store_attachment
from _joplin_items import resource_file_name, resource_markdown_tag
from _joplin_mime import mime_from_path

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    path = str(row["file_path"])
    source = device(path)
    if not source.exists():
        raise Permanent(f"Cannot access {path}")
    mime = mime_from_path(path)
    if not mime:
        raise Permanent(f"No MIME type for the extension of {path}")
    notes = db.query(f"SELECT id, body FROM {db.base}.notes WHERE id = %s AND is_conflict = 0", [row["note_id"]])
    if not notes:
        raise Permanent(f"Cannot find note {row['note_id']}")
    rid, now = new_id(), now_ms(db)
    title = os.path.splitext(os.path.basename(path))[0]
    store_attachment(str(source), str(resources_dir() / resource_file_name(rid, mime)), mime, "cli")
    body = (notes[0]["body"] or "") + "\n\n" + resource_markdown_tag(rid, mime, title)
    also = [
        insert(db, "resources", {"id": rid, "title": title, "mime": mime, "filename": "", "created_time": now,
                                 "updated_time": now, "user_created_time": now, "user_updated_time": now}),
        (f"UPDATE {db.base}.notes SET body = %s, updated_time = %s, user_updated_time = %s WHERE id = %s",
         [body, now, now, row["note_id"]]),
    ]
    return {"columns": {"state": "done", "resource_id": rid, "error": None}, "also": also}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
