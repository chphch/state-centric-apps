"""Duplicate detection of Zotero 3.0.8 ('Duplicate Items' view and merge).

`db` is a dict of table name -> list of row dicts in stored form (items, itemData,
itemDataValues, deletedItems, itemCreators, creators, creatorData).

Standard library only.
"""
import re as _re

try:
    from . import text as _text
except ImportError:
    import text as _text

BOOK_TYPE_ID, ISBN_FIELD_ID, DOI_FIELD_ID = 2, 11, 26
TITLE_FIELD_IDS = (110, 111, 112, 113)  # title, caseName, nameOfAct, subject ("fieldID BETWEEN 110 AND 113")


def normalize_string(s):
    """basis: xpcom/duplicates.js#_findDuplicates normalizeString — diacritics removed, ASCII
    punctuation -> space, the first run of spaces collapsed, lower-cased."""
    s = "" if s is None else str(s)
    if s == "":
        return ""
    s = _text.remove_diacritics(s)
    s = _re.sub(r"[!-/:-@\[-`{-~]", " ", s)
    s = _re.sub(r" +", " ", s, count=1)
    return s.lower()


class _Forest(object):
    def __init__(self):
        self.parent, self.rank, self.order = {}, {}, []

    def find(self, x):
        if x not in self.parent:
            self.parent[x], self.rank[x] = x, 0
            self.order.append(x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            self.parent[ra] = rb
        elif self.rank[ra] > self.rank[rb]:
            self.parent[rb] = ra
        else:
            self.parent[rb] = ra
            self.rank[ra] += 1


def find_duplicates(db, library_id, collate=None):
    """Sets of duplicate item ids in one library (None = personal), trashed items excluded.

    1. books with the same ISBN value; 2. items with the same DOI value starting '10.';
    3. regular items whose normalized title (title/caseName/nameOfAct/subject) is equal and that
       share a creator by normalized last name and normalized first name minus its first character
       (the app takes firstName.substr(1)), or both have no creators.
    Rows are compared in value order (`collate` is the sort key for titles, default str).
    Returns a list of sets (each with 2+ ids).

    basis: xpcom/duplicates.js#_findDuplicates, #DisjointSetForest
    """
    collate = collate or (lambda v: str(v))
    items = {r["itemID"]: r for r in db.get("items", []) if (r.get("libraryID") or None) == (library_id or None)}
    deleted = {r["itemID"] for r in db.get("deletedItems", [])}
    values = {r["valueID"]: r["value"] for r in db.get("itemDataValues", [])}
    forest = _Forest()

    def rows_for(pred):
        out = []
        for r in db.get("itemData", []):
            it = items.get(r["itemID"])
            if not it or r["itemID"] in deleted:
                continue
            if pred(it, r, values.get(r["valueID"])):
                out.append({"itemID": r["itemID"], "value": values.get(r["valueID"])})
        return out

    def process(rows, compare=None, reprocess=False):
        i = 0
        n = len(rows)
        while i < n:
            j, last = i + 1, None
            while j < n:
                if compare:
                    m = compare(rows[i], rows[j])
                    if m == -1:
                        break
                    if m == 0:
                        j += 1
                        continue
                elif rows[i]["value"] != rows[j]["value"]:
                    break
                forest.union(rows[i]["itemID"], rows[j]["itemID"])
                last = j
                j += 1
            if not reprocess and last:
                i = last
            i += 1

    isbn = rows_for(lambda it, r, v: it["itemTypeID"] == BOOK_TYPE_ID and r["fieldID"] == ISBN_FIELD_ID)
    isbn.sort(key=lambda r: str(r["value"]))
    process(isbn)
    doi = rows_for(lambda it, r, v: r["fieldID"] == DOI_FIELD_ID and _re.search(r"^10.", str(v)))
    doi.sort(key=lambda r: str(r["value"]))
    process(doi)

    data = {r["creatorDataID"]: r for r in db.get("creatorData", [])}
    cdata = {r["creatorID"]: data.get(r["creatorDataID"], {}) for r in db.get("creators", [])}
    creators = {}
    for r in sorted(db.get("itemCreators", []), key=lambda r: r["orderIndex"]):
        creators.setdefault(r["itemID"], []).append(cdata.get(r["creatorID"], {}))

    def compare_titles(a, b):
        at, bt = normalize_string(a["value"]), normalize_string(b["value"])
        if not at or not bt:
            return -1
        if at != bt:
            return -1
        ac, bc = creators.get(a["itemID"], [])[:10], creators.get(b["itemID"], [])[:10]
        if not ac and not bc:
            return 1
        if not ac or not bc:
            return 0
        for x in ac:
            xl = normalize_string(x.get("lastName"))
            xf = normalize_string((x.get("firstName") or "")[1:]) if x.get("fieldMode") == 0 else False
            for y in bc:
                yl = normalize_string(y.get("lastName"))
                yf = normalize_string((y.get("firstName") or "")[1:]) if y.get("fieldMode") == 0 else False
                if xl == yl and xf == yf:
                    return 1
        return 0

    titles = rows_for(lambda it, r, v: r["fieldID"] in TITLE_FIELD_IDS and it["itemTypeID"] not in (1, 14))
    titles.sort(key=lambda r: collate(r["value"]))
    process(titles, compare_titles, True)

    groups = {}
    for x in forest.order:
        groups.setdefault(forest.find(x), set()).add(x)
    return [g for g in groups.values() if len(g) > 1]
