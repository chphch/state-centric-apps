"""`import_share` · server: follows joplin.shared_imports (the state spec's App code; the file handling is
`attach_file`'s).

A pending row takes the notebook folder_id, else the notebook the setting `activeFolderId` names, either one a row of
folders whose deleted_time is NULL; with none the row is `failed` with error `No notebook to add the note to`. It adds
one note to that notebook with the row's title (`''` for NULL) and body (`''` for NULL), the columns and times that
`notes.T1` gives an added note (now; source `joplin`, source_application `net.cozic.joplin-cli`). Then, for each path
of file_paths in order, the file (a path on the device, _common.device) is attached as `attach_file` does: MIME type
from the extension, a resource row (also blob_updated_time, `resources.T3`), the file in resources/ (a JPEG or PNG
shrunk to fit 1920x1920), and two newlines and the resource's link appended to the note's body. A file that does not
exist (`Cannot access <path>`), whose extension has no MIME type (`No MIME type for the extension of <path>`) or that
cannot be stored is skipped and named in error, one line each; the state is `done` with note_id all the same.
"""
from __future__ import annotations

import json
import os
from typing import Any

from _common import device, failed as _failed, insert, new_id, now_ms, resources_dir
from _joplin_effects import store_attachment
from _joplin_items import resource_file_name, resource_markdown_tag
from _joplin_mime import mime_from_path

PENDING = "t.state = 'pending'"


def _paths(value: Any) -> list[str]:
    if isinstance(value, str):
        value = json.loads(value or "null")
    return [str(p) for p in value or []]


def _notebook(db: Any, folder_id: Any) -> str | None:
    if not folder_id:
        return None
    rows = db.query(f"SELECT id FROM {db.base}.folders WHERE id = %s AND deleted_time IS NULL", [folder_id])
    return rows[0]["id"] if rows else None


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    folder = _notebook(db, row.get("folder_id"))
    if folder is None and not row.get("folder_id"):
        active = db.query(f"SELECT value FROM {db.base}.settings WHERE \"key\" = 'activeFolderId'")
        folder = _notebook(db, active[0]["value"] if active else None)
    if folder is None:
        return {"columns": {"state": "failed", "error": "No notebook to add the note to"}}
    now, note_id = now_ms(db), new_id()
    body = row.get("body") or ""
    also: list[tuple[str, list[Any]]] = []
    errors: list[str] = []
    for path in _paths(row.get("file_paths")):
        source = device(path)
        if not source.exists():
            errors.append(f"Cannot access {path}")
            continue
        mime = mime_from_path(path)
        if not mime:
            errors.append(f"No MIME type for the extension of {path}")
            continue
        rid = new_id()
        title = os.path.splitext(os.path.basename(path))[0]
        try:
            store_attachment(str(source), str(resources_dir() / resource_file_name(rid, mime)), mime, "cli")
        except (OSError, RuntimeError) as e:
            errors.append(f"Cannot attach {path}: {e}")
            continue
        also.append(insert(db, "resources", {"id": rid, "title": title, "mime": mime, "filename": "",
                                             "created_time": now, "updated_time": now, "user_created_time": now,
                                             "user_updated_time": now, "blob_updated_time": now}))
        body += "\n\n" + resource_markdown_tag(rid, mime, title)
    also.insert(0, insert(db, "notes", {
        "id": note_id, "parent_id": folder, "title": row.get("title") or "", "body": body, "is_conflict": 0,
        "created_time": now, "updated_time": now, "user_created_time": now, "user_updated_time": now,
        "source": "joplin", "source_application": "net.cozic.joplin-cli"}))
    return {"columns": {"state": "done", "note_id": note_id, "error": "\n".join(errors) or None}, "also": also}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
