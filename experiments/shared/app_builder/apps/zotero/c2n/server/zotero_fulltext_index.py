"""`zotero_fulltext_index` · server: follows zotero.fulltextTasks (Zotero 1.0.0's indexing, fulltext.js#indexItems, indexFile,
indexPDF and indexWords, rewritten for a stored file). For a row with no outcome it reads the attachment's file: for linkMode 0
and 1 `storage/<itemID>/<file name>` (the path `<itemID>/<file name>`), for linkMode 2 the path when it lies inside the storage
folder (the server sees no other part of the user's computer, so a linked file elsewhere is not found). Text and HTML (mimeType
`text/…`) are read with the attachment's character set and HTML's markup removed; a PDF goes through pdftotext, and pdfinfo for
its page count; an EPUB gives the text of its content documents in reading order and its navigation (the table of contents). In the outcome's transaction it then writes
the attachment's index as the app's indexing does: its zotero.fulltextItemWords rows are deleted; its zotero.fulltextItems row
(added when it has none) gets version 1, indexedPages and totalPages for a PDF or indexedChars and totalChars otherwise, content
(the first 500000 characters), and a new textVersion from the counter (one more than the largest, as items.T3 takes it) when the
row is new or its content changed; a zotero.fulltextWords row is added for each word not there yet, and the attachment's
zotero.fulltextItemWords rows; for an EPUB its zotero.epubChapters rows are replaced by one row per navigation entry (orderIndex
from 0, the entry's label, the CFI of its start). The task is then `done`. An attachment that is gone, a missing or unreadable file, or a type that
is none of these fails the task with the reason and leaves the index as it was.
"""
from __future__ import annotations

import html
import re
import subprocess
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

import _common as C

PENDING = "t.status IS NULL"
LIMIT = 500000


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return C.failed_row(reason)


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return html.unescape(text)


def _pdf(file: Path) -> tuple[str, int | None]:
    try:
        text = subprocess.run(["pdftotext", str(file), "-"], capture_output=True, text=True, timeout=120, check=False)
        info = subprocess.run(["pdfinfo", str(file)], capture_output=True, text=True, timeout=60, check=False)
    except FileNotFoundError:
        raise C.Refused("the server cannot read PDFs (no pdftotext)") from None
    if text.returncode != 0:
        raise C.Refused(f"file unreadable: {text.stderr.strip()[:200]}")
    pages = re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)
    return text.stdout, int(pages.group(1)) if pages else None


def _epub(file: Path) -> tuple[str, list[tuple[str, str]]]:
    """The text of the content documents in reading order, and the navigation's entries in order: (label, CFI of the
    entry's start). An entry's CFI is the step to its content document in the spine (`/6/<2·(position+1)>`) and the
    start of that document's body (`!/4/2`)."""
    with zipfile.ZipFile(file) as z:
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_name = container.find(".//{*}rootfile").get("full-path")
        opf = ET.fromstring(z.read(opf_name))
        base = opf_name.rsplit("/", 1)[0] + "/" if "/" in opf_name else ""
        manifest = [i for i in opf.iter() if i.tag.endswith("}item") or i.tag == "item"]
        items = {i.get("id"): i.get("href") for i in manifest}
        spine = [r.get("idref") for r in opf.iter() if r.tag.endswith("itemref") and r.get("idref") in items]
        parts = [_strip_html(z.read(base + items[i]).decode("utf-8", "replace")) for i in spine]
        place = {items[i].split("#")[0]: n for n, i in enumerate(spine)}
        entries: list[tuple[str, str]] = []
        nav = next((i for i in manifest if "nav" in (i.get("properties") or "").split()), None)
        ncx = next((i for i in manifest if i.get("media-type") == "application/x-dtbncx+xml"), None)
        if nav is not None:  # EPUB 3: the toc <nav>'s links, in document order
            doc = ET.fromstring(z.read(base + nav.get("href")))
            tocs = [n for n in doc.iter() if n.tag.endswith("}nav") and "toc" in
                    (n.get("{http://www.idpf.org/2007/ops}type") or n.get("epub:type") or "toc")]
            for a in (tocs[0].iter() if tocs else []):
                if a.tag.endswith("}a") and a.get("href"):
                    entries.append(("".join(a.itertext()).strip(), a.get("href")))
        elif ncx is not None:  # EPUB 2: the NCX's navPoints, in document order
            doc = ET.fromstring(z.read(base + ncx.get("href")))
            for point in doc.iter():
                if point.tag.endswith("navPoint"):
                    label = next((t.text or "" for t in point.iter() if t.tag.endswith("}text")), "")
                    src = next((c.get("src") for c in point if c.tag.endswith("content")), None)
                    if src:
                        entries.append((label.strip(), src))
    chapters = []
    for label, href in entries:
        n = place.get(href.split("#")[0])
        if n is not None and label:
            chapters.append((label, f"epubcfi(/6/{2 * (n + 1)}!/4/2)"))
    return "\n".join(parts), chapters


def _words(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for w in re.findall(r"[^\W_]+", text.lower()):
        seen.setdefault(w, None)
    return list(seen)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    item_id = int(row["itemID"])
    att = C.one(db, f'SELECT a."path", a."mimeType", a."linkMode", c."charset" FROM {db.base}."itemAttachments" a '
                    f'LEFT JOIN {db.base}.charsets c ON c."charsetID" = a."charsetID" WHERE a."itemID" = %s', [item_id])
    if att is None:
        raise C.Refused("the attachment no longer exists")
    path = str(att["path"] or "")
    root = C.storage()
    if att["linkMode"] in (0, 1) and path.startswith(f"{item_id}/") or att["linkMode"] == 2 and path:
        file = C.inside(root, path)  # an absolute path stays itself, and only one inside the storage folder is taken
    else:
        file = None
    if file is None or not file.is_file():
        raise C.Refused(f"file not found: {path}")
    mime = str(att["mimeType"] or "")
    pages = None
    chapters: list[tuple[str, str]] | None = None
    if mime.startswith("text/"):
        text = file.read_bytes().decode(att["charset"] or "utf-8", "replace")
        if "html" in mime:
            text = _strip_html(text)
    elif mime == "application/pdf":
        text, pages = _pdf(file)
    elif mime == "application/epub+zip":
        text, chapters = _epub(file)
    else:
        raise C.Refused(f"file type not indexed: {mime or 'unknown'}")
    content = text[:LIMIT]
    old = C.one(db, f'SELECT "content", "textVersion" FROM {db.base}."fulltextItems" WHERE "itemID" = %s', [item_id])
    if old is None or old["content"] != content or old["textVersion"] is None:
        version = db.query(f'SELECT COALESCE(MAX("textVersion"), 0) + 1 AS n FROM {db.base}."fulltextItems"')[0]["n"]
    else:
        version = old["textVersion"]
    counts = ([pages, pages, None, None] if mime == "application/pdf" else [None, None, len(content), len(text)])
    words = _words(content)
    also: list[tuple[str, list[Any]]] = [
        (f'DELETE FROM {db.base}."fulltextItemWords" WHERE "itemID" = %s', [item_id]),
        (f'DELETE FROM {db.base}."fulltextItems" WHERE "itemID" = %s', [item_id]),
        (f'INSERT INTO {db.base}."fulltextItems" ("itemID", "version", "indexedPages", "totalPages", "indexedChars", '
         '"totalChars", "content", "textVersion") VALUES (%s, 1, %s, %s, %s, %s, %s, %s)', [item_id, *counts, content, version]),
        (f'INSERT INTO {db.base}."fulltextWords" ("wordID", "word") SELECT (SELECT COALESCE(MAX("wordID"), 0) FROM '
         f'{db.base}."fulltextWords") + row_number() OVER (ORDER BY n.o), n.w FROM unnest(%s::text[]) WITH ORDINALITY n(w, o) '
         f'WHERE NOT EXISTS (SELECT 1 FROM {db.base}."fulltextWords" x WHERE x."word" = n.w)', [words]),
        (f'INSERT INTO {db.base}."fulltextItemWords" ("wordID", "itemID") SELECT "wordID", %s FROM {db.base}."fulltextWords" '
         'WHERE "word" = ANY(%s::text[])', [item_id, words]),
    ]
    if chapters is not None:  # an EPUB's table of contents is replaced with its index
        also.append((f'DELETE FROM {db.base}."epubChapters" WHERE "itemID" = %s', [item_id]))
        for n, (label, cfi) in enumerate(chapters):
            also.append((f'INSERT INTO {db.base}."epubChapters" ("itemID", "orderIndex", "label", "cfi") VALUES (%s, %s, %s, %s)',
                         [item_id, n, label, cfi]))
    return C.done(also)
