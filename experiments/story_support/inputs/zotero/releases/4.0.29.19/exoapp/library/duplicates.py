"""Duplicate detection of Zotero 4.0.29.19 (the "Duplicate Items" view).

Standard library only. Reads a sqlite3 connection holding the stored tables
items, itemData, itemDataValues, deletedItems, itemCreators, creators,
creatorData, fields, baseFieldMappings; `schema` prefixes table names.
"""

import re

try:
    from . import isbn as _isbn
except ImportError:  # pragma: no cover - flat import
    import isbn as _isbn


def load_diacritics_map(utilities_js_path):
    """[(regex, base)] from the app's _diacriticsRemovalMap, lowercase list
    first then uppercase, in file order.

    basis: chrome/content/zotero/xpcom/utilities.js "_diacriticsRemovalMap"
    """
    with open(utilities_js_path, encoding="utf-8") as f:
        src = f.read()
    start = src.index('"_diacriticsRemovalMap"')
    body = src[start:]
    up = body.index("uppercase:")
    low = body.index("lowercase:")
    end = len(body)  # no other {'base': ...} entries follow the map

    def entries(text):
        out = []
        for base, letters in re.findall(r"\{'base':'([^']+)',\s*'letters':/\[([^\]]+)\]/g\}", text):
            chars = "".join(chr(int(h, 16)) for h in re.findall(r"\\u([0-9A-Fa-f]{4})", letters))
            out.append((re.compile("[" + re.escape(chars) + "]"), base))
        return out
    upper = entries(body[up:low])
    lower = entries(body[low:end])
    return lower + upper


def remove_diacritics(s, table):
    """basis: chrome/content/zotero/xpcom/utilities.js "removeDiacritics" """
    if re.match(r"^[a-zA-Z0-9_-]*$", s):
        return s
    for rx, base in table:
        s = rx.sub(base, s)
    return s


def _normalize(s, table):
    """basis: chrome/content/zotero/xpcom/duplicates.js#_findDuplicates (normalizeString)"""
    s = "%s" % s
    if s == "":
        return ""
    s = remove_diacritics(s, table) if table else s
    return re.sub(r"[ !-/:-@\[-`{-~]+", " ", s).strip().lower()


class _Forest(object):
    """basis: chrome/content/zotero/xpcom/duplicates.js Zotero.DisjointSetForest"""

    def __init__(self):
        self.parent, self.rank = {}, {}

    def find(self, x):
        if x not in self.parent:
            self.parent[x], self.rank[x] = x, 0
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])
        return self.parent[x]

    def union(self, x, y):
        a, b = self.find(x), self.find(y)
        if a == b:
            return
        if self.rank[a] < self.rank[b]:
            self.parent[a] = b
        elif self.rank[a] > self.rank[b]:
            self.parent[b] = a
        else:
            self.parent[b] = a
            self.rank[a] += 1


def _process(rows, forest, compare=None, reprocess=False):
    i, n = 0, len(rows)
    while i < n:
        j, last = i + 1, False
        while j < n:
            if compare:
                m = compare(rows[i], rows[j])
                if m == -1:
                    break
                if m == 0:
                    j += 1
                    continue
            elif not rows[i][1] or not rows[j][1] or rows[i][1] != rows[j][1]:
                break
            forest.union(rows[i][0], rows[j][0])
            last = j
            j += 1
        if not reprocess and last:
            i = last
        i += 1


def find_duplicates(conn, library_id, diacritics=None, schema=None):
    """Sets (lists of itemIDs, each ≥ 2) the Duplicate Items view of
    `library_id` shows. Matches: books with the same valid ISBN; items with
    the same DOI starting '10.' (case-insensitive); items (not notes or
    attachments) with the same normalized title (fields 110-113) unless both
    have DOIs or ISBNs that differ or years more than 1 apart, and that have
    no creators on either side or share a last name + first initial among
    the first 10 creators. Trashed items are left out.

    `library_id` None is the personal library: the app's DB layer turns
    "libraryID=?" with a NULL parameter into "libraryID IS NULL" in SELECTs.

    basis: chrome/content/zotero/xpcom/duplicates.js#_findDuplicates, #getSearchObject;
    chrome/content/zotero/xpcom/db.js#getStatement (NULL parameter rewrite)
    """
    t = (lambda n: "%s.%s" % (schema, n)) if schema else (lambda n: n)
    fid = lambda name: conn.execute("SELECT fieldID FROM %s WHERE fieldName=?" % t("fields"), (name,)).fetchone()[0]
    lib_sql = "libraryID IS ?"  # IS matches NULL to NULL and a number to the same number
    base = ("SELECT itemID, value FROM {i} JOIN {d} USING (itemID) JOIN {v} USING (valueID) "
            "WHERE " + lib_sql + " ").format(i=t("items"), d=t("itemData"), v=t("itemDataValues"))
    not_deleted = " AND itemID NOT IN (SELECT itemID FROM %s)" % t("deletedItems")
    forest = _Forest()

    rows = conn.execute(base + "AND itemTypeID=? AND fieldID=?" + not_deleted,
                        (library_id, 2, fid("ISBN"))).fetchall()
    isbn_cache = {}
    rows = [(i, _isbn.clean_isbn("" + str(v)) or False) for i, v in rows]
    for i, v in rows:
        if v:
            isbn_cache[i] = v
    rows.sort(key=lambda r: (bool(r[1]), r[1] or ""))
    _process(rows, forest)

    rows = conn.execute(base + "AND fieldID=?" + not_deleted, (library_id, fid("DOI"))).fetchall()
    rows = [(i, str(v).strip().upper()) for i, v in rows if re.match(r"^10\.", str(v))]
    doi_cache = dict(rows)
    rows.sort(key=lambda r: r[1])
    _process(rows, forest)

    date_id = fid("date")
    date_fields = [date_id] + [r[0] for r in conn.execute(
        "SELECT fieldID FROM %s WHERE baseFieldID=?" % t("baseFieldMappings"), (date_id,)).fetchall()]
    year_cache = {}
    for i, y in conn.execute(
            ("SELECT itemID, SUBSTR(value, 1, 4) AS year FROM {i} JOIN {d} USING (itemID) JOIN {v} USING (valueID) "
             "WHERE libraryID IS ? AND fieldID IN (%s) AND SUBSTR(value, 1, 4) != '0000'" % ",".join("?" * len(date_fields))
             ).format(i=t("items"), d=t("itemData"), v=t("itemDataValues")) + not_deleted + " ORDER BY value",
            [library_id] + date_fields).fetchall():
        year_cache[i] = y

    creators_cache = {}

    def creators_of(item_id):
        if item_id not in creators_cache:
            creators_cache[item_id] = conn.execute(
                "SELECT lastName, firstName, fieldMode FROM {ic} JOIN {c} USING (creatorID) JOIN {cd} "
                "USING (creatorDataID) WHERE itemID=? ORDER BY orderIndex LIMIT 10".format(
                    ic=t("itemCreators"), c=t("creators"), cd=t("creatorData")), (item_id,)).fetchall()
        return creators_cache[item_id]

    rows = conn.execute(base + "AND fieldID BETWEEN 110 AND 113 AND itemTypeID NOT IN (1, 14)" + not_deleted,
                        (library_id,)).fetchall()
    rows = [(i, _normalize(v, diacritics)) for i, v in rows]
    rows.sort(key=lambda r: r[1])

    def compare(a, b):
        if not a[1] or not b[1] or a[1] != b[1]:
            return -1
        x, y = a[0], b[0]
        if x in doi_cache and y in doi_cache and doi_cache[x] != doi_cache[y]:
            return 0
        if x in isbn_cache and y in isbn_cache and isbn_cache[x] != isbn_cache[y]:
            return 0
        if x in year_cache and y in year_cache and abs(int(year_cache[x]) - int(year_cache[y])) > 1:
            return 0
        ac, bc = creators_of(x), creators_of(y)
        if not ac and not bc:
            return 1
        if not ac or not bc:
            return 0
        for al, af, am in ac:
            a_last = _normalize(al, diacritics)
            a_init = _normalize(af, diacritics)[:1] if am == 0 else False
            for bl, bf, bm in bc:
                if a_last == _normalize(bl, diacritics) and a_init == (
                        _normalize(bf, diacritics)[:1] if bm == 0 else False):
                    return 1
        return 0

    _process(rows, forest, compare, reprocess=True)
    groups = {}
    for x in list(forest.parent):
        groups.setdefault(forest.find(x), []).append(x)
    return [sorted(g) for g in groups.values() if len(g) > 1]
