"""`zotero_recognize_document` · server: follows zotero.documentRecognitions (Zotero's recognizer, `Zotero.Recognize` in the app,
rewritten for a stored file). For a row with no outcome it reads the saved document, a top-level attachment of linkMode 0 or 1,
from the storage folder (`storage/<itemID>/<file name>`, as `zotero_attachment_file` gives it). A PDF: the text of its first
pages (pdftotext, when the server has it); an ISBN in that text is looked up (`zotero_recognizer.lookup_isbn`), else the text goes
to Zotero's recognizer service (`zotero_recognizer.recognize_pdf`). An EPUB: the package file's metadata (title, creators,
publisher, date, language, ISBN) is read from the file, and its ISBN is looked up. With a match it adds, in the outcome's
transaction, a regular item in the attachment's library (its type from the match, `book` for an EPUB) with its itemData and
itemCreators rows, sets the attachment's sourceItemID to that item (itemAttachments.T1 and T2 run), and writes status
`recognized` and parentItemID. Without a match it writes `failed` with `no metadata found`; an attachment that is gone or no
longer top-level, a missing file or a type that is neither PDF nor EPUB fails the row with that reason; an unreachable service is
tried again and then fails the row with the reason.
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
TYPES = ("application/pdf", "application/epub+zip")


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return C.failed_row(reason, parentItemID=None)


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
        if "," in name:
            last, _, first = name.partition(",")
        else:
            first, _, last = name.rpartition(" ")
        found["creators"].append({"firstName": first.strip(), "lastName": last.strip()})
    for ident in text("identifier"):
        digits = re.sub(r"[^0-9Xx]", "", ident)
        if len(digits) in (10, 13):
            found["isbn"] = digits
    return found


def _pdf_text(path: Any) -> str:
    try:
        out = subprocess.run(["pdftotext", "-l", "3", str(path), "-"], capture_output=True, text=True, timeout=60, check=False)
    except FileNotFoundError:  # no pdftotext on this server: the recognizer gets no text and finds no match
        return ""
    return out.stdout


def _isbn(text: str) -> str | None:
    m = re.search(r"ISBN(?:-1[03])?:?\s*((?:97[89][-\s]?)?(?:\d[-\s]?){9}[\dXx])", text)
    return re.sub(r"[^0-9Xx]", "", m.group(1)) if m else None


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    item_id = int(row["itemID"])
    att = C.one(db, f'SELECT a."path", a."mimeType", a."linkMode", a."sourceItemID", i."libraryID" FROM {db.base}."itemAttachments" a '
                    f'JOIN {db.base}.items i ON i."itemID" = a."itemID" WHERE a."itemID" = %s', [item_id])
    if att is None:
        raise C.Refused("the attachment is no longer a top-level attachment")
    if att["sourceItemID"] is not None:
        raise C.Refused("the attachment is no longer a top-level attachment")
    if att["mimeType"] not in TYPES:
        raise C.Refused("not a PDF or EPUB")
    path = str(att["path"] or "")
    folder = C.inside(C.storage(), str(item_id))
    name = path.split("/", 1)[-1] if path.startswith(f"{item_id}/") else ""
    file = folder / name if folder is not None and name else None
    if file is None or not file.is_file():
        raise C.Refused(f"file not found: {path}")
    if att["mimeType"] == "application/epub+zip":
        match = _epub(file)
        if match.get("isbn"):
            match = C.outside("zotero_recognizer", "lookup_isbn", isbn=match["isbn"]).get("match") or match
    else:
        text = _pdf_text(file)
        isbn = _isbn(text)
        match = C.outside("zotero_recognizer", "lookup_isbn", isbn=isbn).get("match") if isbn else None
        if not match:
            match = C.outside("zotero_recognizer", "recognize_pdf", text=text).get("match")
    if not match or not match.get("title"):
        raise C.Refused("no metadata found")
    when = C.stamp(db)
    kind = C.one(db, f'SELECT "itemTypeID" FROM {db.base}."itemTypes" WHERE "typeName" = %s', [match.get("itemType") or "book"])
    type_id = kind["itemTypeID"] if kind else 2
    new = db.query(f'SELECT COALESCE(MAX("itemID"), 0) + 1 AS n FROM {db.base}.items')[0]["n"]
    also: list[tuple[str, list[Any]]] = [
        (f'INSERT INTO {db.base}.items ("itemID", "itemTypeID", "dateAdded", "dateModified", "libraryID") '
         'VALUES (%s, %s, %s, %s, %s)', [new, type_id, when, when, att["libraryID"]])]
    top = db.query(f'SELECT COALESCE(MAX("valueID"), 0) AS n FROM {db.base}."itemDataValues"')[0]["n"]
    for key, field in FIELDS.items():
        value = match.get(key)
        if not value:
            continue
        fid = C.one(db, f'SELECT "fieldID" FROM {db.base}.fields WHERE "fieldName" = %s', [field])
        if fid is None:
            continue
        have = C.one(db, f'SELECT "valueID" FROM {db.base}."itemDataValues" WHERE "value" = %s', [str(value)])
        if have:
            vid = have["valueID"]
        else:
            top += 1
            vid = top
            also.append((f'INSERT INTO {db.base}."itemDataValues" ("valueID", "value") VALUES (%s, %s)', [vid, str(value)]))
        also.append((f'INSERT INTO {db.base}."itemData" ("itemID", "fieldID", "valueID") VALUES (%s, %s, %s)',
                     [new, fid["fieldID"], vid]))
    first = db.query(f'SELECT COALESCE(MAX("creatorID"), 0) + 1 AS n FROM {db.base}.creators')[0]["n"]
    for n, c in enumerate(match.get("creators") or []):
        also.append((f'INSERT INTO {db.base}.creators ("creatorID", "firstName", "lastName", "fieldMode") VALUES (%s, %s, %s, 0)',
                     [first + n, c.get("firstName") or "", c.get("lastName") or ""]))
        also.append((f'INSERT INTO {db.base}."itemCreators" ("itemID", "creatorID", "creatorTypeID", "orderIndex") '
                     'VALUES (%s, %s, 1, %s)', [new, first + n, n]))
    also.append((f'UPDATE {db.base}."itemAttachments" SET "sourceItemID" = %s WHERE "itemID" = %s', [new, item_id]))
    return {"columns": {"status": "recognized", "parentItemID": new, "error": None}, "also": also}
