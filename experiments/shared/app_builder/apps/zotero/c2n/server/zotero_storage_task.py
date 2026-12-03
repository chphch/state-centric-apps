"""`zotero_storage_task` · server: follows zotero.storageTasks (Zotero 1.0.0, data_access.js#Zotero.Item.prototype.erase and
zotero.js#getStorageDirectory): the folder `storage/<itemID>/` of the deleted attachment is removed with everything in it when
it exists (nothing when it does not, as for a linked file); the task is then `done`.
"""
from __future__ import annotations

import shutil
from typing import Any

from _common import done, inside, storage

PENDING = "t.status IS NULL"


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"status": "failed", "error": reason[:2000]}


def run(row: dict[str, Any]) -> dict[str, Any]:
    folder = inside(storage(), str(int(row["itemID"])))
    if folder is not None and folder != storage().resolve() and folder.is_dir():
        shutil.rmtree(folder)
    return done()
