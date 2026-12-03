"""`import_enex` · server: follows joplin.enex_imports (Joplin v0.10.65, CliClient/app/command-import-enex.js#action,
CliClient/app/import-enex.js#importEnex and its helpers).

A pending row: the notebook is the one in folders whose title is notebook_title (the file name without its extension
when that is NULL) and that is not in the trash (deleted_time 0 or NULL), added with that title when none has it, also
when only notebooks in the trash have it (without the checks of mkbook); its id goes to folder_id. A notebook or note it
adds is top-level and outside the trash (parent_id '', deleted_time 0), as the app's own adds are (folders.T5, notes.T7).
The .enex file at file_path (a path on the device, _common.device) is read by _joplin_enex.read_enex_notes, which
gives, per note, its columns, its tag titles and its resources with their bytes. For each note: a resource whose id has
no row yet is added (title and filename from its file name, mime from the Evernote data, its four times now; a
resource with no id gets a new uuid) and its bytes are written to resources/<id>.<extension>; each tag title uses the
tag with that title or adds one, and links it to the note; the note is added with the file's times (updated_time is
created_time when missing, user_created_time and user_updated_time are those two) and source_application
`net.cozic.joplin-cli`. The counts are written as they stand, the errors the reading reports to error; the state is
`done`, or `failed` when the file cannot be read.
"""
from __future__ import annotations

import os
from typing import Any

from _common import Permanent, device, failed as _failed, insert, new_id, now_ms, resources_dir
from _joplin_enex import read_enex_notes
from _joplin_items import resource_file_name

PENDING = "t.state = 'pending'"
NOTE_COLUMNS = ("id", "parent_id", "title", "body", "created_time", "updated_time", "latitude", "longitude", "altitude",
                "author", "is_todo", "todo_due", "todo_completed", "order", "source")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    path = str(row["file_path"])
    title = row["notebook_title"]
    if title is None:
        title = os.path.splitext(os.path.basename(path))[0]
    now = now_ms(db)
    also: list[tuple[str, list[Any]]] = []
    found = db.query(f"SELECT id FROM {db.base}.folders WHERE title = %s AND COALESCE(deleted_time, 0) = 0 "
                     "ORDER BY id LIMIT 1", [title])
    if found:
        folder_id = found[0]["id"]
    else:
        folder_id = new_id()
        also.append(insert(db, "folders", {"id": folder_id, "title": title, "created_time": now, "updated_time": now,
                                           "user_created_time": now, "user_updated_time": now, "parent_id": "",
                                           "deleted_time": 0}))
    source = device(path)
    try:
        notes, errors = read_enex_notes(str(source), folder_id)
    except OSError as e:
        raise Permanent(f"Cannot read {path}: {e}") from e
    except Exception as e:  # the app's sax parser reports a malformed file and the import ends  # noqa: BLE001
        raise Permanent(f"{type(e).__name__}: {e}") from e
    counts = {"notes_created": 0, "resources_created": 0, "notes_tagged": 0}
    known_resources = {r["id"] for r in db.query(f"SELECT id FROM {db.base}.resources")}
    tags = {r["title"]: r["id"] for r in db.query(f"SELECT id, title FROM {db.base}.tags ORDER BY id DESC")}
    for note in notes:
        for res in note.get("resources", []):
            rid = res.get("id") or new_id()
            res["id"] = rid
            if rid in known_resources:
                continue
            known_resources.add(rid)
            name = resource_file_name(rid, res.get("mime"))
            (resources_dir() / name).write_bytes(res.get("data") or b"")
            also.append(insert(db, "resources", {
                "id": rid, "title": res.get("title") or "", "mime": res.get("mime") or "", "filename":
                res.get("filename") or "", "created_time": now, "updated_time": now, "user_created_time": now,
                "user_updated_time": now}))
            counts["resources_created"] += 1
        values = {c: note[c] for c in NOTE_COLUMNS if note.get(c) is not None}
        values.update(parent_id=folder_id, is_conflict=0, deleted_time=0, source_application="net.cozic.joplin-cli",
                      user_created_time=note.get("created_time"), user_updated_time=note.get("updated_time"))
        also.append(insert(db, "notes", values))
        counts["notes_created"] += 1
        for tag in note.get("tags", []):
            if tag not in tags:
                tags[tag] = new_id()
                also.append(insert(db, "tags", {"id": tags[tag], "title": tag, "created_time": now,
                                                "updated_time": now, "user_created_time": now,
                                                "user_updated_time": now}))
            also.append(insert(db, "note_tags", {"id": new_id(), "note_id": note["id"], "tag_id": tags[tag],
                                                 "created_time": now, "updated_time": now, "user_created_time": now,
                                                 "user_updated_time": now}))
            counts["notes_tagged"] += 1
    columns = {"state": "done", "folder_id": folder_id, **counts,
               "error": "\n".join(str(e) for e in errors) or None}
    return {"columns": columns, "also": also}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
