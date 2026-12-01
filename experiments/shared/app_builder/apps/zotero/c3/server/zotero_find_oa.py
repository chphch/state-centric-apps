"""`zotero_find_oa` · server: follows zotero.oaLookups. For a row with no outcome it asks the open-access resolver
(`open_access.find`) for the item's DOI: a DOI in one of the item's fields (a `doi.org` url, or `10.<digits>/...` in any field);
without one, for the item's url. It writes `found` with the url and version of the best copy (published before accepted before
submitted), else `notFound`. When attach is 1, a copy is found and the item has no PDF attachment yet, it adds a child attachment
of type 14 in the item's library (linkMode 1, mimeType `application/pdf`, title `Full Text PDF`, `Accepted Version` or `Submitted
Version`, with url and accessDate) and a `download` fileTasks row for the found url, and writes attachmentItemID. An unreachable
resolver fails the row with the reason.
"""
from __future__ import annotations

import re
from typing import Any

import _common as C

PENDING = "t.status IS NULL"
DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+")
RANK = {"publishedVersion": 0, "acceptedVersion": 1, "submittedVersion": 2}
TITLES = {"publishedVersion": "Full Text PDF", "acceptedVersion": "Accepted Version", "submittedVersion": "Submitted Version"}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return C.failed_row(reason)


def _values(db: Any, item_id: int) -> list[tuple[str, str]]:
    return [(r["fieldName"], r["value"]) for r in db.query(
        f'SELECT f."fieldName", v."value" FROM {db.base}."itemData" d JOIN {db.base}.fields f ON f."fieldID" = d."fieldID" '
        f'JOIN {db.base}."itemDataValues" v ON v."valueID" = d."valueID" WHERE d."itemID" = %s', [item_id])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    item_id = int(row["itemID"])
    item = C.one(db, f'SELECT "groupID" FROM {db.base}.items WHERE "itemID" = %s', [item_id])
    if item is None:
        raise C.Refused("the item no longer exists")
    values = _values(db, item_id)
    doi = next((m.group(0) for _, v in values for m in [DOI.search(v)] if m), None)
    url = next((v for f, v in values if f == "url"), None)
    answer = C.outside("open_access", "find", doi=doi, url=None if doi else url)
    copies = [c for c in (answer.get("copies") or [answer]) if c.get("found", True) and c.get("url")]
    if not copies:
        return {"columns": {"status": "notFound", "error": None}, "also": []}
    best = min(copies, key=lambda c: RANK.get(c.get("version"), 9))
    columns: dict[str, Any] = {"status": "found", "url": best["url"], "version": best.get("version"), "error": None}
    also: list[tuple[str, list[Any]]] = []
    has_pdf = C.one(db, f'SELECT 1 AS n FROM {db.base}."itemAttachments" WHERE "sourceItemID" = %s AND "mimeType" = %s',
                    [item_id, "application/pdf"])
    if row["attach"] and not has_pdf:
        when = C.stamp(db)
        new = db.query(f'SELECT COALESCE(MAX("itemID"), 0) + 1 AS n FROM {db.base}.items')[0]["n"]
        top = db.query(f'SELECT COALESCE(MAX("valueID"), 0) AS n FROM {db.base}."itemDataValues"')[0]["n"]
        also.append((f'INSERT INTO {db.base}.items ("itemID", "itemTypeID", "dateAdded", "dateModified", "groupID") '
                     'VALUES (%s, 14, %s, %s, %s)', [new, when, when, item["groupID"]]))
        for n, (field, text) in enumerate([("title", TITLES.get(best.get("version"), "Full Text PDF")), ("url", best["url"]),
                                           ("accessDate", when)], 1):
            fid = C.one(db, f'SELECT "fieldID" FROM {db.base}.fields WHERE "fieldName" = %s', [field])["fieldID"]
            have = C.one(db, f'SELECT "valueID" FROM {db.base}."itemDataValues" WHERE "value" = %s', [text])
            if have:
                vid = have["valueID"]
            else:
                top += 1
                vid = top
                also.append((f'INSERT INTO {db.base}."itemDataValues" ("valueID", "value") VALUES (%s, %s)', [vid, text]))
            also.append((f'INSERT INTO {db.base}."itemData" ("itemID", "fieldID", "valueID") VALUES (%s, %s, %s)', [new, fid, vid]))
        also.append((f'INSERT INTO {db.base}."itemAttachments" ("itemID", "sourceItemID", "linkMode", "mimeType") '
                     'VALUES (%s, %s, 1, %s)', [new, item_id, "application/pdf"]))
        task = db.query(f'SELECT COALESCE(MAX("taskID"), 0) + 1 AS n FROM {db.base}."fileTasks"')[0]["n"]
        also.append((f'INSERT INTO {db.base}."fileTasks" ("taskID", "itemID", "action", "url", "fileName", "contentType", "dateAdded") '
                     'VALUES (%s, %s, %s, %s, %s, %s, %s)', [task, new, "download", best["url"], "file.pdf", "application/pdf", when]))
        columns["attachmentItemID"] = new
    return {"columns": columns, "also": also}
