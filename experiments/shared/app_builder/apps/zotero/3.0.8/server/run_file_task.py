"""`run_file_task` · server: follows zotero.file_tasks (Zotero 3.0.8). `import` copies the file at source into the attachment's
storage directory (attachments.js#importFromFile, importSnapshotFromFile: a non-empty directory already there goes to
orphaned-files/; a snapshot, linkMode 1, copies the whole directory that holds the source file and keeps the file's name),
and writes itemAttachments.path `storage:<name>` and, when mimeType is NULL, the type found from the file (mime.js). `rename`
renames the attachment's file (item.js#renameAttachmentFile: a different file of the new name stops it), writes path, sets
storageHash NULL and syncState 0. `delete` removes storage/<itemKey>/. Writes go in the outcome's `also`.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from _common import done, inside, mime_of, move_orphaned, storage, valid_file_name

PENDING = "t.state = 'queued'"


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"state": "failed", "error": reason[:2000]}


def key_of(db: Any, item_id: int) -> str:
    rows = db.query(f'SELECT "key" FROM {db.base}.items WHERE "itemID" = %s', [item_id])
    if not rows:
        raise RuntimeError(f"item {item_id} does not exist")
    return rows[0]["key"]


def attachment(db: Any, item_id: int) -> dict[str, Any]:
    rows = db.query(f'SELECT "linkMode", "mimeType", "path" FROM {db.base}."itemAttachments" WHERE "itemID" = %s', [item_id])
    if not rows:
        raise RuntimeError(f"item {item_id} has no attachment row")
    return rows[0]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    kind = row["kind"]
    if kind == "delete":
        folder = inside(storage(), str(row["itemKey"] or ""))
        if folder is not None and folder.is_dir() and folder != storage().resolve():
            shutil.rmtree(folder)
        return done()
    item_id = int(row["itemID"])
    att = attachment(db, item_id)
    folder = inside(storage(), key_of(db, item_id))
    if folder is None:
        raise RuntimeError("the item's key does not make a folder")
    if kind == "import":
        source = Path(row["source"] or "")
        if not source.is_file():
            raise RuntimeError(f"no file at {source}")
        name = valid_file_name(source.name)
        if att["linkMode"] == 1:  # a snapshot: the whole directory that holds the file
            move_orphaned(folder)
            shutil.copytree(source.parent, folder)
        else:
            move_orphaned(folder)
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, folder / name)
        sets, params = ['"path" = %s'], [f"storage:{name}"]
        if att["mimeType"] is None:
            sets.append('"mimeType" = %s')
            params.append(mime_of(folder / name))
        return done([(f'UPDATE {db.base}."itemAttachments" SET {", ".join(sets)} WHERE "itemID" = %s', [*params, item_id])])
    if kind == "rename":
        old = (att["path"] or "")[len("storage:"):] if (att["path"] or "").startswith("storage:") else None
        if not old:
            raise RuntimeError("the attachment has no stored file")
        name = valid_file_name(str(row["source"] or ""))
        target = folder / name
        if target.exists() and name != old:
            raise RuntimeError(f"a file named {name} exists")
        if (folder / old).exists():
            (folder / old).rename(target)
        return done([(f'UPDATE {db.base}."itemAttachments" SET "path" = %s, "storageHash" = NULL, "syncState" = 0 '
                      'WHERE "itemID" = %s', [f"storage:{name}", item_id])])
    raise RuntimeError(f"unknown kind {kind!r}")
