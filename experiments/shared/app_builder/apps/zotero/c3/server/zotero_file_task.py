"""`zotero_file_task` · server: follows zotero.fileTasks (Zotero 1.0.0's `Zotero.Attachments.importFromURL` and `importFromFile`:
data_access.js and attachments.js). For a row with no outcome, in order: (1) it takes the file: for `download` it asks the web for
url (`web.fetch`; an HTTP error or an answer that is not a file fails the task), for `upload` it takes content. (2) It writes the
file into `storage/<itemID>/` as fileName (for a download without one, the name of the answer, else `file`), replacing a file of that
name and removing the attachment's previous file when the name differs. (3) It writes back to the attachment's itemAttachments row:
path `<itemID>/<fileName>`, mimeType from contentType (for a download without one, the answer's type; for an upload without one,
mimeType stays), storageHash the file's MD5 and storageModTime the app's clock in milliseconds. (4) It sets content NULL and status
`done`. The attachment's fulltextContent is left as it is. A failure writes `failed` and the reason, and the attachment stays as it was.
"""
from __future__ import annotations

import base64
import hashlib
import re
from typing import Any

import _common as C

PENDING = "t.status IS NULL"


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return C.failed_row(reason)


def _name(name: str) -> str:
    """A file name without the characters a folder does not take."""
    name = re.sub(r'[/\\?%*:|"<>\n\t]', "", name or "").strip()
    return name or "file"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    item_id = int(row["itemID"])
    att = C.one(db, f'SELECT "path", "mimeType" FROM {db.base}."itemAttachments" WHERE "itemID" = %s', [item_id])
    if att is None:
        raise C.Refused("the attachment no longer exists")
    answer: dict[str, Any] = {}
    if row["action"] == "download":
        answer = C.outside("web", "fetch", url=row["url"])
        status = int(answer.get("status") or 0)
        if status >= 400 or status == 0 or answer.get("content") is None:
            raise C.Refused(f"the address answered {status or 'nothing'}, not a file")
        data = base64.b64decode(answer["content"])
    else:
        data = bytes(row["content"] or b"")
    name = _name(row["fileName"] or answer.get("file_name") or "")
    folder = C.inside(C.storage(), str(item_id))
    if folder is None:
        raise C.Refused("the attachment's id does not make a folder")
    folder.mkdir(parents=True, exist_ok=True)
    old = str(att["path"] or "")
    if old.startswith(f"{item_id}/") and old.split("/", 1)[1] != name:
        (folder / old.split("/", 1)[1]).unlink(missing_ok=True)
    (folder / name).write_bytes(data)
    mime = row["contentType"] or (answer.get("content_type") if row["action"] == "download" else None) or att["mimeType"]
    ms = int(C.now(db).timestamp() * 1000)
    sql = (f'UPDATE {db.base}."itemAttachments" SET "path" = %s, "mimeType" = %s, "storageHash" = %s, "storageModTime" = %s '
           'WHERE "itemID" = %s')
    return C.done([(sql, [f"{item_id}/{name}", mime, hashlib.md5(data).hexdigest(), ms, item_id])], content=None)
