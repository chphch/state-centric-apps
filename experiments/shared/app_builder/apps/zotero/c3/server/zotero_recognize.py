"""`zotero_recognize` · server: follows zotero.recognizeTasks (Zotero's recognizer: `Zotero.Recognize` in the app, rewritten
for a stored file). For a row with no outcome it waits until the attachment's file is in the storage folder, then finds the
metadata. A PDF: the text of its first pages (pdftotext, when the server has it) goes to Zotero's recognizer service
(`zotero_recognizer.recognize_pdf`). An EPUB: the package file's metadata (title, creators, publisher, date, language, ISBN) is
read from the file, and the ISBN is looked up (`zotero_recognizer.lookup_isbn`). With a match it adds a regular item in the
attachment's library (type from the match, `book` for an EPUB) with its itemData and itemCreators rows, sets the attachment's
sourceItemID to that item, and writes parentItemID, status `recognized` and dateDone; without a match it writes `notRecognized`;
a missing file or an unreachable service fails the task with the reason.
"""
from __future__ import annotations

import re
import subprocess
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

import _common as C

PENDING = "t.status IS NULL"
FIELDS = {"title": "title", "publisher": "publisher", "date": "date", "language": "language", "isbn": "ISBN", "doi": "DOI",
          "publication": "publicationTitle"}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return C.failed_row(reason, dateDone=C.stamp(db))


def _epub(path: Any) -> dict[str, Any]:
    with zipfile.ZipFile(path) as z:
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_name = container.find(".//{*}rootfile").get("full-path")
        opf = ET.fromstring(z.read(opf_name))
    meta = opf.find("{*}metadata")
    text = lambda tag: [e.text.strip() for e in meta.findall(f"{{*}}{tag}") if e.text and e.text.strip()]  # noqa: E731
    found: dict[str, Any] = {"itemType": "book", "title": (text("title") or [None])[0],
                             "publisher": (text("publisher") or [None])[0], "date": (text("date") or [None])[0],
                             "language": (text("language") or [None])[0], "creators": []}
    for name in text("creator"):
        last, _, first = name.partition(",") if "," in name else (name.rsplit(" ", 1)[-1], "", name.rsplit(" ", 1)[0] if " " in name else "")
        found["creators"].append({"firstName": first.strip(), "lastName": last.strip()})
    for ident in text("identifier"):
        digits = re.sub(r"[^0-9Xx]", "", ident)
        if len(digits) in (10, 13):
            found["isbn"] = digits
    return found


def _pdf_text(path: Any) -> str:
    out = subprocess.run(["pdftotext", "-l", "3", str(path), "-"], capture_output=True, text=True, timeout=60, check=False)
    return out.stdout


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    item_id = int(row["itemID"])
    att = C.one(db, f'SELECT a."path", a."mimeType", i."groupID" FROM {db.base}."itemAttachments" a '
                    f'JOIN {db.base}.items i ON i."itemID" = a."itemID" WHERE a."itemID" = %s', [item_id])
    if att is None:
        raise C.Refused("the attachment no longer exists")
    pending = C.one(db, f'SELECT 1 AS n FROM {db.base}."fileTasks" WHERE "itemID" = %s AND "status" IS NULL', [item_id])
    if pending:
        raise C.Unavailable("the attachment's file is still being stored")
    folder = C.inside(C.storage(), str(item_id))
    name = str(att["path"] or "").split("/", 1)[-1]
    file = folder / name if folder is not None and name else None
    if file is None or not file.is_file():
        raise C.Refused("the attachment's file is not in the storage folder")
    if att["mimeType"] == "application/epub+zip":
        match = _epub(file)
        if match.get("isbn"):
            looked = C.outside("zotero_recognizer", "lookup_isbn", isbn=match["isbn"]).get("match")
            match = looked or match
    else:
        match = C.outside("zotero_recognizer", "recognize_pdf", text=_pdf_text(file)).get("match")
    when = C.stamp(db)
    if not match or not match.get("title"):
        return {"columns": {"status": "notRecognized", "error": None, "dateDone": when}, "also": []}
    new = db.query(f'SELECT COALESCE(MAX("itemID"), 0) + 1 AS n FROM {db.base}.items')[0]["n"]
    types = {"book": 2, "journalArticle": 6, "conferencePaper": 11, "webpage": 13}
    also: list[tuple[str, list[Any]]] = [
        (f'INSERT INTO {db.base}.items ("itemID", "itemTypeID", "dateAdded", "dateModified", "groupID") VALUES (%s, %s, %s, %s, %s)',
         [new, types.get(match.get("itemType"), 2), when, when, att["groupID"]])]
    top = db.query(f'SELECT COALESCE(MAX("valueID"), 0) AS n FROM {db.base}."itemDataValues"')[0]["n"]
    for key, field in FIELDS.items():
        text = match.get(key)
        if not text:
            continue
        fid = C.one(db, f'SELECT "fieldID" FROM {db.base}.fields WHERE "fieldName" = %s', [field])
        if fid is None:
            continue
        have = C.one(db, f'SELECT "valueID" FROM {db.base}."itemDataValues" WHERE "value" = %s', [str(text)])
        if have:
            vid = have["valueID"]
        else:
            top += 1
            vid = top
            also.append((f'INSERT INTO {db.base}."itemDataValues" ("valueID", "value") VALUES (%s, %s)', [vid, str(text)]))
        also.append((f'INSERT INTO {db.base}."itemData" ("itemID", "fieldID", "valueID") VALUES (%s, %s, %s)', [new, fid["fieldID"], vid]))
    for n, c in enumerate(match.get("creators") or []):
        cid = db.query(f'SELECT COALESCE(MAX("creatorID"), 0) + 1 AS n FROM {db.base}.creators')[0]["n"] + n
        also.append((f'INSERT INTO {db.base}.creators ("creatorID", "firstName", "lastName", "fieldMode") VALUES (%s, %s, %s, 0)',
                     [cid, c.get("firstName") or "", c.get("lastName") or ""]))
        also.append((f'INSERT INTO {db.base}."itemCreators" ("itemID", "creatorID", "creatorTypeID", "orderIndex") VALUES (%s, %s, 1, %s)',
                     [new, cid, n]))
    also.append((f'UPDATE {db.base}."itemAttachments" SET "sourceItemID" = %s WHERE "itemID" = %s', [new, item_id]))
    return {"columns": {"status": "recognized", "parentItemID": new, "error": None, "dateDone": when}, "also": also}
