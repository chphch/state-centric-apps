"""Saved searches, item views and duplicate detection of Zotero 6.0.0, evaluated
against the stored tables with sqlite3.

Standard library only. `conn` is a sqlite3 connection to the stored tables
(zotero.sqlite layout); conditions are rows of zotero.savedSearchConditions as
dicts {"condition", "operator", "value", "required"}.
"""

import datetime
import re
import unicodedata

from zotero_items import clean_isbn, is_sql_datetime, _str_to_date_parts
from zotero_keys import is_valid_object_key
from zotero_fulltext import semantic_splitter, find_text_in_items

NOTE_PREFIX = '<div class="zotero-note znv1">'
NOTE_SUFFIX = "</div>"
_NOTE_FIELD = "SUBSTR(note, %d, LENGTH(note) - %d)" % (1 + len(NOTE_PREFIX), len(NOTE_PREFIX) + len(NOTE_SUFFIX))
_CREATOR_FIELD = "TRIM(firstName || ' ' || lastName)"

_TF = {"true": True, "false": True}
_IS = {"is": True, "isNot": True}
_TEXT4 = {"is": True, "isNot": True, "contains": True, "doesNotContain": True}
_DATE = {"is": True, "isNot": True, "isBefore": True, "isAfter": True, "isInTheLast": True}
_CONTAINS = {"contains": True, "doesNotContain": True}

# name -> definition. Basis: chrome/content/zotero/xpcom/data/searchConditions.js#init
CONDITIONS = {
    "deleted": {"operators": _TF},
    "noChildren": {"operators": _TF},
    "unfiled": {"operators": _TF},
    "retracted": {"operators": _TF},
    "publications": {"operators": _TF},
    "includeParentsAndChildren": {"operators": _TF},
    "includeParents": {"operators": _TF},
    "includeChildren": {"operators": _TF},
    "recursive": {"operators": _TF},
    "joinMode": {"operators": {"any": True, "all": True}},
    "quicksearch-titleCreatorYear": {"operators": _TEXT4, "noLoad": True},
    "quicksearch-titleCreatorYearNote": {"operators": _TEXT4, "noLoad": True},
    "quicksearch-fields": {"operators": _TEXT4, "noLoad": True},
    "quicksearch-everything": {"operators": _TEXT4, "noLoad": True},
    "quicksearch": {"operators": _TEXT4, "noLoad": True},
    "blockStart": {"noLoad": True},
    "blockEnd": {"noLoad": True},
    "collectionID": {"operators": _IS, "noLoad": True},
    "savedSearchID": {"operators": _IS, "noLoad": True},
    "collection": {"operators": _IS, "table": "collectionItems", "field": "collectionID"},
    "savedSearch": {"operators": _IS, "special": True},
    "dateAdded": {"operators": _DATE, "table": "items", "field": "dateAdded"},
    "dateModified": {"operators": _DATE, "table": "items", "field": "dateModified"},
    "itemTypeID": {"operators": _IS, "table": "items", "field": "itemTypeID", "special": True},
    "itemType": {"operators": _IS, "table": "items", "field": "typeName"},
    "fileTypeID": {"operators": _IS, "table": "itemAttachments", "field": "fileTypeID"},
    "tagID": {"operators": _IS, "table": "itemTags", "field": "tagID", "special": True},
    "tag": {"operators": _TEXT4, "table": "itemTags", "field": "name"},
    "note": {"operators": _CONTAINS, "table": "itemNotes", "field": _NOTE_FIELD},
    "childNote": {"operators": _CONTAINS, "table": "items", "field": _NOTE_FIELD},
    "creator": {"operators": _TEXT4, "table": "itemCreators", "field": _CREATOR_FIELD},
    "lastName": {"operators": _TEXT4, "table": "itemCreators", "field": "lastName", "special": True},
    "author": {"operators": _TEXT4, "table": "itemCreators", "field": _CREATOR_FIELD},
    "editor": {"operators": _TEXT4, "table": "itemCreators", "field": _CREATOR_FIELD},
    "bookAuthor": {"operators": _TEXT4, "table": "itemCreators", "field": _CREATOR_FIELD},
    "field": {"operators": dict(_TEXT4, beginsWith=True), "table": "itemData", "field": "value", "template": True},
    "datefield": {"operators": _DATE, "table": "itemData", "field": "value", "template": True},
    "year": {"operators": _TEXT4, "table": "itemData", "field": "SUBSTR(value, 1, 4)", "special": True},
    "numberfield": {"operators": dict(_TEXT4, isLessThan=True, isGreaterThan=True), "table": "itemData",
                    "field": "value", "template": True},
    "libraryID": {"operators": _IS, "table": "items", "field": "libraryID", "special": True, "noLoad": True},
    "key": {"operators": {"is": True, "isNot": True, "beginsWith": True}, "table": "items", "field": "key",
            "special": True, "noLoad": True, "inlineFilter": True},
    "itemID": {"operators": _IS, "table": "items", "field": "itemID", "special": True, "noLoad": True},
    "annotationText": {"operators": _CONTAINS, "table": "itemAnnotations", "field": "text", "special": True},
    "annotationComment": {"operators": _CONTAINS, "table": "itemAnnotations", "field": "comment", "special": True},
    "fulltextWord": {"operators": _CONTAINS, "table": "fulltextItemWords", "field": "word",
                     "flags": {"leftbound": True}, "special": True},
    "fulltextContent": {"operators": _CONTAINS, "special": False},
    "tempTable": {"operators": {"is": True}},
}
_DATEFIELD_ALIASES = ("accessDate", "date")
_NUMBERFIELD_ALIASES = ("pages", "numPages", "numberOfVolumes", "section", "seriesNumber", "issue")
_FIELD_EXCLUDED = ("accessDate", "date", "pages", "section", "seriesNumber", "issue")


def parse_condition(condition):
    """`name/mode` → (name, mode or None).
    Basis: chrome/content/zotero/xpcom/data/searchConditions.js#parseCondition."""
    if "/" in condition:
        name, mode = condition.split("/", 1)
        return name, mode
    return condition, None


def _definition(conn, name):
    if name in CONDITIONS:
        return name, CONDITIONS[name]
    if name in _DATEFIELD_ALIASES:
        return "datefield", CONDITIONS["datefield"]
    if name in _NUMBERFIELD_ALIASES:
        return "numberfield", CONDITIONS["numberfield"]
    if conn is not None:
        row = conn.execute("SELECT 1 FROM fieldsCombined WHERE fieldName=?", (name,)).fetchone()
        if row and name not in _FIELD_EXCLUDED:
            return "field", CONDITIONS["field"]
    return None, None


def has_operator(condition, operator, conn=None):
    """True when `operator` is allowed for `condition` (a name or field alias);
    raises ValueError for an unknown condition.
    Basis: chrome/content/zotero/xpcom/data/searchConditions.js#hasOperator."""
    name, _mode = parse_condition(condition)
    base, definition = _definition(conn, name)
    if definition is None:
        raise ValueError("Invalid condition '%s' in hasOperator()" % name)
    if not operator and "operators" not in definition:
        return True
    return bool(definition.get("operators", {}).get(operator))


def parse_search_string(text):
    """Split a quick search into words and "quoted phrases".
    Basis: chrome/content/zotero/xpcom/data/searchConditions.js#parseSearchString."""
    parts = re.split(r"\s*(\"[^\"]*\")\s*|\"\s|\s\"|^\"|\"$|'\s|\s'|^'|'$|\s", text, flags=re.M)
    out = []
    for part in parts:
        if not part:
            continue
        if part[0] == '"' and part[-1] == '"' and len(part) >= 2:
            out.append({"text": part[1:-1], "inQuotes": True})
        else:
            out.append({"text": part, "inQuotes": False})
    return out


def _expand(conn, conditions, library_id):
    """Apply addCondition's shortcuts. Basis: chrome/content/zotero/xpcom/data/search.js#addCondition."""
    out = []

    def add(condition, operator=None, value=None, required=False):
        name, mode = parse_condition(condition)
        if name.startswith("quicksearch"):
            for part in parse_search_string(value or ""):
                if name == "quicksearch-titleCreatorYearNote":
                    add("note", operator, part["text"])
                    continue
                add("blockStart")
                if operator == "contains" and is_valid_object_key(part["text"]):
                    add("key", "is", part["text"])
                if name.startswith("quicksearch-titleCreatorYear"):
                    for f in ("title", "publicationTitle", "shortTitle", "court", "year"):
                        add(f, operator, part["text"])
                else:
                    add("field", operator, part["text"])
                    add("tag", operator, part["text"])
                    add("note", operator, part["text"])
                add("creator", operator, part["text"])
                if name == "quicksearch-everything":
                    add("annotationText", operator, part["text"])
                    add("annotationComment", operator, part["text"])
                    if part["inQuotes"]:
                        add("fulltextContent", operator, part["text"])
                    else:
                        for split in semantic_splitter(part["text"]):
                            add("fulltextWord", operator, split)
                add("blockEnd")
            if name == "quicksearch-titleCreatorYear":
                add("noChildren", "true")
            elif name == "quicksearch-titleCreatorYearNote":
                add("itemType", "is", "note")
            return
        if name == "collectionID":
            row = conn.execute("SELECT libraryID, key FROM collections WHERE collectionID=?", (int(value),)).fetchone()
            if not row or (library_id and row[0] != library_id):
                return
            return add("collection", operator, row[1], required)
        if name == "savedSearchID":
            row = conn.execute("SELECT libraryID, key FROM savedSearches WHERE savedSearchID=?", (int(value),)).fetchone()
            if not row or (library_id and row[0] != library_id):
                return
            return add("savedSearch", operator, row[1], required)
        if name in ("collection", "savedSearch") and isinstance(value, str) and "_" in value:
            value = value.split("_")[1]
        if isinstance(value, str):
            value = unicodedata.normalize("NFC", value)
        out.append({"condition": name, "mode": mode, "operator": operator, "value": value,
                    "required": bool(required)})

    for c in conditions:
        add(c["condition"], c.get("operator"), c.get("value"), c.get("required"))
    return out


def _field_id(conn, name):
    row = conn.execute("SELECT fieldID FROM fieldsCombined WHERE fieldName=?", (name,)).fetchone()
    return row[0] if row else None


def _type_fields_from_base(conn, base_field_id):
    return [r[0] for r in conn.execute(
        "SELECT fieldID FROM baseFieldMappingsCombined WHERE baseFieldID=?", (base_field_id,))]


def _str_to_date(value):
    """Year, 0-based month, day and the leftover words of a date condition value.
    Approximates Zotero.Date.strToDate (absent submodule, questions Q22)."""
    year, month, day = _str_to_date_parts(value)
    tokens = re.findall(r"\S+", value)
    part = " ".join(t for t in tokens if not re.fullmatch(r"[\d/.\-,]+", t)
                    and t.lower().strip(".,") not in _MONTH_WORDS)
    return {"year": year, "month": (month - 1) if month else None, "day": day, "part": part}


_MONTH_WORDS = {"jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
                "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov",
                "november", "dec", "december"}


def _descendant_collections(conn, collection_id):
    out = []
    stack = [collection_id]
    while stack:
        cid = stack.pop()
        for (child,) in conn.execute("SELECT collectionID FROM collections WHERE parentCollectionID=?", (cid,)):
            out.append(child)
            stack.append(child)
    return out


def _build_query(conn, conds, library_id, use_left_bound, today, fulltext_texts, search_key=None):
    """Port of Zotero.Search._buildQuery. Returns (sql, params, flags)."""
    sql = "SELECT itemID FROM items"
    params = []
    any_sql = ""
    any_params = []
    built = []
    last = None
    flags = {}
    has_primary = False
    for c in conds:
        name = c["condition"]
        base, d = _definition(conn, name)
        if d is None:
            raise ValueError("Invalid condition '%s'" % name)
        if d.get("table") or base in ("savedSearch", "tempTable"):
            if (last and ((not last["alias"] and base == last["name"] and name == base)
                          or (last["alias"] and last["alias"] == (name if name != base else None)))
                    and c["operator"] and c["operator"].startswith("is")
                    and c["operator"] == last["operator"] and d.get("inlineFilter")):
                if not isinstance(last["value"], list):
                    last["value"] = [last["value"]]
                last["value"].append(c["value"])
                continue
            last = {"name": base, "alias": name if name != base else None, "table": d.get("table"),
                    "field": d.get("field"), "operator": c["operator"], "value": c["value"],
                    "flags": d.get("flags"), "required": c["required"], "inlineFilter": d.get("inlineFilter")}
            built.append(last)
            has_primary = True
            continue
        if base in ("deleted", "noChildren", "includeParentsAndChildren", "includeParents", "includeChildren",
                    "unfiled", "retracted", "publications", "recursive"):
            flags[base] = c["operator"] == "true"
            continue
        if base == "joinMode":
            flags["joinMode"] = (c["operator"] or "all").upper()
            continue
        if base == "fulltextContent":
            continue
        if base in ("blockStart", "blockEnd"):
            built.append({"name": base})
            continue
        raise ValueError("Unhandled special condition " + name)

    deleted = flags.get("deleted")
    not_ = "" if deleted else "NOT "
    op = "OR" if deleted else "AND"
    sql += (" WHERE (itemID %s IN (SELECT itemID FROM deletedItems) "
            "%s itemID %sIN (SELECT itemID FROM itemNotes WHERE parentItemID IS NOT NULL AND "
            "parentItemID IN (SELECT itemID FROM deletedItems)) "
            "%s itemID %sIN (SELECT itemID FROM itemAttachments WHERE parentItemID IS NOT NULL AND "
            "parentItemID IN (SELECT itemID FROM deletedItems)))") % (not_, op, not_, op, not_)
    if flags.get("noChildren"):
        sql += (" AND (itemID NOT IN (SELECT itemID FROM itemNotes WHERE parentItemID IS NOT NULL) "
                "AND itemID NOT IN (SELECT itemID FROM itemAttachments WHERE parentItemID IS NOT NULL))")
    if flags.get("unfiled"):
        sql += (" AND (itemID NOT IN (SELECT itemID FROM collectionItems) AND itemID NOT IN "
                "(SELECT itemID FROM itemAttachments WHERE parentItemID IS NOT NULL "
                "UNION SELECT itemID FROM itemNotes WHERE parentItemID IS NOT NULL)) "
                "AND itemID NOT IN (SELECT itemID FROM publicationsItems)")
    if flags.get("retracted"):
        sql += " AND (itemID IN (SELECT itemID FROM retractedItems WHERE flag=0))"
    if flags.get("publications"):
        sql += " AND (itemID IN (SELECT itemID FROM publicationsItems))"
    if library_id is not None:
        sql += " AND (itemID IN (SELECT itemID FROM items WHERE libraryID=?))"
        params.append(library_id)

    ipc = flags.get("includeParentsAndChildren")
    ip = flags.get("includeParents")
    ic = flags.get("includeChildren")
    join_mode = flags.get("joinMode", "ALL")
    qs_sets = []
    in_qs = False
    qs_sql = ""
    qs_params = []
    if has_primary:
        sql += " AND "
        for cond in built:
            skip_ops = False
            open_parens = 0
            cond_sql = ""
            select_open = 0
            cond_select = ""
            cparams = []
            force_none = False
            if cond.get("table"):
                cond_select += "itemID "
                if cond["operator"] in ("isNot", "doesNotContain"):
                    cond_select += "NOT "
                cond_select += "IN ("
                select_open = 1
                cond_sql += "SELECT itemID FROM " + cond["table"] + " WHERE ("
                open_parens = 1
            n = cond["name"]
            if n in ("field", "datefield", "numberfield"):
                if cond["alias"]:
                    base_id = _field_id(conn, cond["alias"])
                    cparams.append(base_id)
                    type_fields = _type_fields_from_base(conn, base_id)
                    if type_fields:
                        cond_sql += "fieldID IN (?," + ",".join("?" * len(type_fields)) + ") AND "
                        cparams.extend(type_fields)
                    else:
                        cond_sql += "fieldID=? AND "
                cond_sql += "valueID IN (SELECT valueID FROM itemDataValues WHERE "
                open_parens += 1
            elif n == "year":
                date_id = _field_id(conn, "date")
                cparams.append(date_id)
                date_fields = _type_fields_from_base(conn, date_id)
                if date_fields:
                    cond_sql += "fieldID IN (?," + ",".join("?" * len(date_fields)) + ") AND "
                    cparams.extend(date_fields)
                else:
                    cond_sql += "fieldID=? AND "
                cond_sql += "valueID IN (SELECT valueID FROM itemDataValues WHERE "
                open_parens += 1
            elif n in ("collection", "savedSearch"):
                table = "collections" if n == "collection" else "savedSearches"
                idcol = "collectionID" if n == "collection" else "savedSearchID"
                lib = library_id
                row = None
                if lib is not None:
                    row = conn.execute("SELECT %s FROM %s WHERE libraryID=? AND key=?" % (idcol, table),
                                       (lib, cond["value"])).fetchone()
                else:
                    row = conn.execute("SELECT %s FROM %s WHERE key=?" % (idcol, table),
                                       (cond["value"],)).fetchone()
                if n == "savedSearch" and row and search_key == cond["value"]:
                    continue
                if not row:
                    force_none = True
                    cond_sql += "itemID IN (0)"
                elif n == "collection":
                    ids = [row[0]]
                    if flags.get("recursive"):
                        ids += _descendant_collections(conn, row[0])
                    cond_sql += "collectionID IN (" + ", ".join(str(i) for i in ids) + ")"
                else:
                    sub = [dict(zip(("condition", "operator", "value", "required"), r)) for r in conn.execute(
                        "SELECT condition, operator, value, required FROM savedSearchConditions "
                        "WHERE savedSearchID=? ORDER BY searchConditionID", (row[0],))]
                    sub_ids = run_search(conn, sub, library_id, use_left_bound=use_left_bound,
                                         fulltext_texts=fulltext_texts, today=today, _search_key=cond["value"])
                    cond_sql += "itemID " + ("NOT " if cond["operator"] == "isNot" else "") + "IN ("
                    cond_sql += ",".join(str(i) for i in sub_ids) + ")"
                skip_ops = True
            elif n == "itemType":
                cond_sql += "itemTypeID IN (SELECT itemTypeID FROM itemTypesCombined WHERE "
                open_parens += 1
            elif n == "fileTypeID":
                pats = [r[0] for r in conn.execute(
                    "SELECT mimeType FROM fileTypeMimeTypes WHERE fileTypeID=?", (int(cond["value"]),))]
                if not pats:
                    raise ValueError("Invalid fileTypeID '%s'" % cond["value"])
                cond_sql += " OR ".join("contentType LIKE ?" for _ in pats)
                cparams.extend(p + "%" for p in pats)
                skip_ops = True
            elif n == "tag":
                cond_sql += "tagID IN (SELECT tagID FROM tags WHERE "
                open_parens += 1
            elif n in ("creator", "lastName"):
                cond_sql += "creatorID IN (SELECT creatorID FROM creators WHERE "
                open_parens += 1
            elif n in ("author", "editor", "bookAuthor"):
                row = conn.execute("SELECT creatorTypeID FROM creatorTypes WHERE creatorType=?", (n,)).fetchone()
                cond_sql += "creatorTypeID = %s AND creatorID IN (SELECT creatorID FROM creators WHERE " % (
                    row[0] if row else "NULL")
                open_parens += 1
            elif n == "childNote":
                cond_sql += "itemID IN (SELECT parentItemID FROM itemNotes WHERE "
                open_parens += 1
            elif n == "fulltextWord":
                cond_sql += "wordID IN (SELECT wordID FROM fulltextWords WHERE "
                open_parens += 1
            elif n == "tempTable":
                ids = cond["value"] if isinstance(cond["value"], (list, tuple, set)) else []
                cond_sql += "itemID IN (" + ",".join(str(int(i)) for i in ids) + ")"
                skip_ops = True
            elif n in ("blockStart", "blockEnd"):
                skip_ops = True

            if not skip_ops:
                field = cond["field"]
                operator = cond["operator"]
                value = cond["value"]
                if n in ("dateAdded", "dateModified", "datefield") and not is_sql_datetime(value):
                    if operator in ("is", "isNot"):
                        parse, alt, freeform = True, "__", True
                    elif operator == "isBefore":
                        parse, alt, freeform = True, "00", False
                    elif operator == "isAfter":
                        parse, alt, freeform = True, "__", False
                    elif operator == "isInTheLast":
                        parse, alt, freeform = False, None, False
                    else:
                        raise ValueError("Invalid date field operator in search")
                    if n in ("dateAdded", "dateModified") or cond["alias"] == "accessDate":
                        cond_sql += "DATE(" + field + ", 'localtime')"
                    else:
                        cond_sql += "SUBSTR(" + field + ", 1, 10)"
                    if parse:
                        go = False
                        today_d = today or datetime.date.today()
                        lc = (value or "").lower()
                        if lc == "yesterday":
                            value = (today_d - datetime.timedelta(days=1)).isoformat()
                        elif lc == "today":
                            value = today_d.isoformat()
                        elif lc == "tomorrow":
                            value = (today_d + datetime.timedelta(days=1)).isoformat()
                        parts = _str_to_date(value or "")
                        sqldate = ("%04d" % parts["year"]) if parts["year"] else "____"
                        sqldate += "-" + (("%02d" % (parts["month"] + 1)) if parts["month"] is not None else alt)
                        sqldate += "-" + (("%02d" % parts["day"]) if parts["day"] else alt)
                        if sqldate != "____-__-__":
                            go = True
                            if operator in ("is", "isNot"):
                                cond_sql += " LIKE ?"
                            elif operator == "isBefore":
                                cond_sql += "<? AND " + field + ">'0000-00-00'"
                            elif operator == "isAfter":
                                cond_sql += ">?"
                            cparams.append(sqldate)
                        if freeform and parts["part"]:
                            go = True
                            for p in parts["part"].split(" "):
                                cond_sql += " AND SUBSTR(" + field + ", 12, 100) LIKE ?"
                                cparams.append("%" + p + "%")
                        if not go:
                            cond_sql += "=0"
                    else:
                        cond_sql += ">DATE('NOW', 'localtime', ?)"
                        cparams.append("-" + str(value))
                else:
                    op_append = ""
                    if operator in ("isLessThan", "isGreaterThan"):
                        cond_sql += "CAST(" + field + " AS INT)"
                        op_append = (" AND (TYPEOF(" + field + ") = 'integer' OR CAST(CAST(" + field
                                     + " AS INT) AS STRING) = " + field + ")")
                    elif n in ("dateAdded", "dateModified"):
                        # ISO 8601 text in UTC: DATETIME() reads `T` or a space and
                        # returns the `YYYY-MM-DD HH:MM:SS` form the app writes, so
                        # the text comparison with the SQL date-time value holds.
                        cond_sql += "DATETIME(" + field + ")"
                    else:
                        cond_sql += field
                    if operator in ("contains", "doesNotContain"):
                        cond_sql += " LIKE ?"
                        if cond.get("flags") and cond["flags"].get("leftbound") and use_left_bound:
                            cparams.append(str(value) + "%")
                        else:
                            cparams.append("%" + str(value) + "%")
                    elif operator in ("is", "isNot"):
                        if cond.get("inlineFilter"):
                            src = value if isinstance(value, list) else [value]
                            vals = ["'%s'" % v for v in src if is_valid_object_key(v)]
                            if not vals:
                                continue
                            cond_sql += (" IN (%s)" % ", ".join(vals)) if len(vals) > 1 else ("=" + vals[0])
                        elif isinstance(value, str) and re.match(r"^[1-9]+[0-9]*$", value):
                            cond_sql += " LIKE ?"
                            cparams.append(value)
                        elif value is None:
                            cond_sql += " IS NULL"
                        else:
                            cond_sql += "=?"
                            cparams.append(value)
                    elif operator == "beginsWith":
                        cond_sql += " LIKE ?"
                        cparams.append(str(value) + "%")
                    elif operator == "isLessThan":
                        cond_sql += "<?" + op_append
                        cparams.append(int(value))
                    elif operator == "isGreaterThan":
                        cond_sql += ">?" + op_append
                        cparams.append(int(value))
                    elif operator == "isBefore":
                        cond_sql += "<?"
                        cparams.append(value)
                    elif operator == "isAfter":
                        cond_sql += ">?"
                        cparams.append(value)
            cond_sql += ")" * open_parens
            if not force_none and n not in ("blockStart", "blockEnd"):
                base_sql, base_params = cond_sql, list(cparams)
                if ipc or ip:
                    parent_sql = ("SELECT itemID FROM items WHERE itemID IN (SELECT parentItemID FROM "
                                  "itemAttachments WHERE itemID IN (" + base_sql + ")) OR itemID IN "
                                  "(SELECT parentItemID FROM itemNotes WHERE itemID IN (" + base_sql + ")) ")
                    cond_sql += " UNION " + parent_sql
                    cparams += base_params + base_params
                if ipc or ic:
                    children_sql = ("SELECT itemID FROM itemAttachments WHERE parentItemID IN (" + base_sql
                                    + ") UNION SELECT itemID FROM itemNotes WHERE parentItemID IN ("
                                    + base_sql + ")")
                    cond_sql += " UNION " + children_sql
                    cparams += base_params + base_params
            cond_sql = cond_select + cond_sql + ")" * select_open
            if n == "blockStart":
                in_qs = True
                qs_sql = ""
                qs_params = []
                continue
            if n == "blockEnd":
                in_qs = False
                qs_sets.append((qs_sql[:-4], qs_params))
                continue
            if in_qs:
                qs_sql += cond_sql + " OR "
                qs_params += cparams
            elif not cond["required"] and join_mode == "ANY":
                any_sql += cond_sql + " OR "
                any_params += cparams
            else:
                sql += cond_sql + " AND "
                params += cparams
        if any_sql:
            sql += "(" + any_sql[:-4] + ")"
            params += any_params
        else:
            sql = sql[:-5]
        if qs_sets:
            sql = "SELECT itemID FROM items WHERE itemID IN (" + sql + ") AND ((" + ") AND (".join(
                s for s, _ in qs_sets) + "))"
            for _, p in qs_sets:
                params += p
    return sql, params, dict(flags, hasPrimary=has_primary, joinMode=join_mode)


def run_search(conn, conditions, library_id=None, *, use_left_bound=True, fulltext_texts=None,
               today=None, scope_ids=None, scope_include_children=False, _search_key=None):
    """Item ids matching a search (saved search conditions or built conditions).

    Applies the app's defaults: trashed items and children of trashed items are
    excluded unless `deleted true`; `library_id` limits to one library;
    `joinMode any` ORs non-required conditions; quick-search blocks are ANDed;
    `fulltextContent` conditions are checked in `fulltext_texts` (itemID → text
    scanned, see zotero_fulltext.find_text_in_items); `includeParents`/
    `includeChildren` add related items. `scope_ids` limits results to those
    items (and their children when scope_include_children), as views do.
    Basis: chrome/content/zotero/xpcom/data/search.js#search, #_buildQuery;
    chrome/content/zotero/xpcom/data/searchConditions.js#init.
    """
    conds = _expand(conn, conditions, library_id)
    sql, params, flags = _build_query(conn, conds, library_id, use_left_bound, today, fulltext_texts, _search_key)
    if scope_ids is not None:
        scope = ",".join(str(int(i)) for i in scope_ids) or "NULL"
        wrapped = "SELECT itemID FROM items WHERE itemID IN (" + sql + ") AND (itemID IN (" + scope + ")"
        if scope_include_children:
            wrapped += (" OR itemID IN (SELECT itemID FROM itemAttachments WHERE parentItemID IN (" + scope
                        + ")) OR itemID IN (SELECT itemID FROM itemNotes WHERE parentItemID IN (" + scope + "))")
        sql = wrapped + ")"
    ids = [r[0] for r in conn.execute(sql, params)]
    join_any = flags["joinMode"] == "ANY" or any(c["condition"] == "blockStart" for c in conds)
    full_results = None
    for c in conds:
        if c["condition"] != "fulltextContent":
            continue
        if full_results is None:
            full_results = list(ids) if (join_any and flags["hasPrimary"]) else []
        num_splits = None
        if c["mode"] and c["mode"].startswith("regexp"):
            if join_any:
                have = set(full_results)
                q = "SELECT itemID FROM items" + (" WHERE libraryID=?" if library_id is not None else "")
                rows = conn.execute(q, (library_id,) if library_id is not None else ())
                scope = [r[0] for r in rows if r[0] not in have]
            else:
                scope = list(ids)
        else:
            splits = semantic_splitter(c["value"] or "")
            word_matches = run_search(conn, [{"condition": "fulltextWord", "operator": c["operator"], "value": s}
                                             for s in splits], library_id, use_left_bound=use_left_bound)
            num_splits = len(splits)
            if join_any:
                have = set(full_results)
                scope = [i for i in word_matches if i not in have]
            else:
                words = set(word_matches)
                scope = [i for i in ids if i in words]
        if num_splits == 1:
            filtered = scope
        elif scope:
            texts = {i: (fulltext_texts or {}).get(i) for i in scope}
            found = set(find_text_in_items(texts, c["value"], c["mode"]))
            filtered = [i for i in scope if (c["operator"] == "contains") == (i in found)]
        else:
            filtered = []
        if join_any:
            full_results += filtered
            ids = [i for i in ids if i not in set(filtered)]
        else:
            ids = filtered
            full_results = filtered
    if full_results is not None:
        seen = []
        for i in full_results:
            if i not in seen:
                seen.append(i)
        ids = seen
    has_post = any(c["condition"] == "fulltextContent" for c in conds)
    if has_post and (flags.get("includeParentsAndChildren") or flags.get("includeParents")
                     or flags.get("includeChildren")) and ids:
        idlist = ",".join(str(i) for i in ids)
        extra = set()
        if flags.get("includeParentsAndChildren") or flags.get("includeParents"):
            extra.update(r[0] for r in conn.execute(
                "SELECT parentItemID FROM itemAttachments WHERE itemID IN (%s) AND parentItemID IS NOT NULL "
                "UNION SELECT parentItemID FROM itemNotes WHERE itemID IN (%s) AND parentItemID IS NOT NULL"
                % (idlist, idlist)))
        if flags.get("includeParentsAndChildren") or flags.get("includeChildren"):
            extra.update(r[0] for r in conn.execute(
                "SELECT itemID FROM itemAttachments WHERE parentItemID IN (%s) UNION "
                "SELECT itemID FROM itemNotes WHERE parentItemID IN (%s)" % (idlist, idlist)))
        for i in sorted(extra):
            if i not in ids:
                ids.append(i)
    return ids


def view_items(conn, row_id, search_text="", mode="fields", tags=(), recursive_collections=False,
               use_left_bound=True, fulltext_texts=None):
    """Item ids a collection-tree row shows (before sorting and child expansion).

    Rows: `L<libraryID>`, `C<collectionID>`, `S<savedSearchID>`, `P<libraryID>`,
    `T<libraryID>`, `U<libraryID>`, `R<libraryID>`, `D<libraryID>`. The quick
    search uses condition `quicksearch-<mode>` (pref search.quicksearch-mode);
    each selected tag adds `tag is <name>`. Library and collection rows show
    top-level items but let the filters match child items.
    Basis: chrome/content/zotero/xpcom/collectionTreeRow.js#getSearchObject;
    chrome/content/zotero/collectionTree.jsx#_expandRow.
    """
    kind, ref = row_id[0], int(row_id[1:])
    include_children = False
    if kind == "S":
        library_id = conn.execute("SELECT libraryID FROM savedSearches WHERE savedSearchID=?", (ref,)).fetchone()[0]
        inner = [dict(zip(("condition", "operator", "value", "required"), r)) for r in conn.execute(
            "SELECT condition, operator, value, required FROM savedSearchConditions WHERE savedSearchID=? "
            "ORDER BY searchConditionID", (ref,))]
    elif kind == "C":
        library_id, key = conn.execute(
            "SELECT libraryID, key FROM collections WHERE collectionID=?", (ref,)).fetchone()
        inner = [{"condition": "libraryID", "operator": "is", "value": library_id},
                 {"condition": "noChildren", "operator": "true"},
                 {"condition": "collection", "operator": "is", "value": key}]
        if recursive_collections:
            inner.append({"condition": "recursive", "operator": "true"})
        include_children = True
    elif kind == "D":
        library_id = ref
        inner = [{"condition": "tempTable", "operator": "is",
                  "value": [i for group in find_duplicates(conn, ref) for i in group]}]
    else:
        library_id = ref
        inner = [{"condition": "libraryID", "operator": "is", "value": ref}]
        if kind == "L":
            inner.append({"condition": "noChildren", "operator": "true"})
            include_children = True
        elif kind == "P":
            inner.append({"condition": "publications", "operator": "true"})
        elif kind == "T":
            inner.append({"condition": "deleted", "operator": "true"})
        elif kind == "U":
            inner.append({"condition": "unfiled", "operator": "true"})
        elif kind == "R":
            inner.append({"condition": "retracted", "operator": "true"})
        else:
            raise ValueError("Invalid search mode " + row_id)
    scope = run_search(conn, inner, library_id, use_left_bound=use_left_bound, fulltext_texts=fulltext_texts)
    outer = [{"condition": "libraryID", "operator": "is", "value": library_id}]
    if kind == "T":
        outer.append({"condition": "deleted", "operator": "true"})
    if search_text:
        outer.append({"condition": "quicksearch-" + mode, "operator": "contains", "value": search_text})
    for tag in tags:
        outer.append({"condition": "tag", "operator": "is", "value": tag})
    return run_search(conn, outer, library_id, use_left_bound=use_left_bound, fulltext_texts=fulltext_texts,
                      scope_ids=scope, scope_include_children=include_children)


def _remove_diacritics(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def _normalize(s):
    s = str(s)
    if s == "":
        return ""
    s = _remove_diacritics(s)
    s = re.sub(r"[ !-/:-@\[-`{-~]+", " ", s)
    return s.strip().lower()


def find_duplicates(conn, library_id):
    """Groups of item ids the Duplicate Items view shows (each group has 2+ items).

    Books with the same valid ISBN; items with the same DOI (`10.` prefix, case
    ignored); regular items with the same normalized title (diacritics removed,
    ASCII punctuation to spaces, lower case) unless both have different DOIs, both
    have different ISBNs, both have years more than one apart, or neither shares
    a creator last name + first initial (two items without creators match).
    Trashed items are ignored.
    Basis: chrome/content/zotero/xpcom/duplicates.js#_findDuplicates.
    """
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def fid(name):
        return _field_id(conn, name)

    def tid(name):
        row = conn.execute("SELECT itemTypeID FROM itemTypesCombined WHERE typeName=?", (name,)).fetchone()
        return row[0] if row else None

    not_deleted = "AND itemID NOT IN (SELECT itemID FROM deletedItems)"
    isbn_cache = {}
    rows = conn.execute("SELECT itemID, value FROM items JOIN itemData USING (itemID) JOIN itemDataValues "
                        "USING (valueID) WHERE libraryID=? AND itemTypeID=? AND fieldID=? " + not_deleted,
                        (library_id, tid("book"), fid("ISBN"))).fetchall()
    pairs = []
    for item_id, value in rows:
        v = clean_isbn(str(value))
        if v:
            isbn_cache[item_id] = v
            pairs.append((v, item_id))
    _union_equal(pairs, union)
    doi_cache = {}
    pairs = []
    for item_id, value in conn.execute(
            "SELECT itemID, value FROM items JOIN itemData USING (itemID) JOIN itemDataValues USING (valueID) "
            "WHERE libraryID=? AND fieldID=? AND value LIKE ? " + not_deleted, (library_id, fid("DOI"), "10.%")):
        v = str(value).strip().upper()
        doi_cache[item_id] = v
        pairs.append((v, item_id))
    _union_equal(pairs, union)
    date_id = fid("date")
    date_fields = [date_id] + _type_fields_from_base(conn, date_id)
    year_cache = {}
    for item_id, year in conn.execute(
            "SELECT itemID, SUBSTR(value, 1, 4) FROM items JOIN itemData USING (itemID) JOIN itemDataValues "
            "USING (valueID) WHERE libraryID=? AND fieldID IN (%s) AND SUBSTR(value, 1, 4) != '0000' %s "
            "ORDER BY value" % (",".join("?" * len(date_fields)), not_deleted), [library_id] + date_fields):
        year_cache[item_id] = year
    title_id = fid("title")
    title_ids = _type_fields_from_base(conn, title_id) + [title_id]
    skip_types = "(%s, %s)" % (tid("attachment"), tid("note"))
    rows = conn.execute(
        "SELECT itemID, value FROM items JOIN itemData USING (itemID) JOIN itemDataValues USING (valueID) "
        "WHERE libraryID=? AND fieldID IN (%s) AND itemTypeID NOT IN %s %s"
        % (",".join(str(i) for i in title_ids), skip_types, not_deleted), (library_id,)).fetchall()
    titles = sorted(((_normalize(v), i) for i, v in rows), key=lambda t: t[0])
    creators = {}
    for item_id, last, first, mode in conn.execute(
            "SELECT itemID, lastName, firstName, fieldMode FROM items JOIN itemCreators USING (itemID) "
            "JOIN creators USING (creatorID) WHERE libraryID=? AND itemTypeID NOT IN %s %s "
            "ORDER BY itemID, orderIndex" % (skip_types, not_deleted), (library_id,)):
        creators.setdefault(item_id, []).append(
            (_normalize(last), _normalize(first)[:1] if mode == 0 else False))

    def match(a, b):
        if not a[0] or not b[0] or a[0] != b[0]:
            return -1
        ai, bi = a[1], b[1]
        if ai in doi_cache and bi in doi_cache and doi_cache[ai] != doi_cache[bi]:
            return 0
        if ai in isbn_cache and bi in isbn_cache and isbn_cache[ai] != isbn_cache[bi]:
            return 0
        if ai in year_cache and bi in year_cache and abs(int(year_cache[ai]) - int(year_cache[bi])) > 1:
            return 0
        ac, bc = creators.get(ai), creators.get(bi)
        if not ac and not bc:
            return 1
        if not ac or not bc:
            return 0
        return 1 if any(x == y for x in ac for y in bc) else 0

    for i in range(len(titles)):
        j = i + 1
        while j < len(titles):
            m = match(titles[i], titles[j])
            if m == -1:
                break
            if m == 1:
                union(titles[i][1], titles[j][1])
            j += 1
    groups = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    return [sorted(g) for g in groups.values() if len(g) > 1]


def _union_equal(pairs, union):
    pairs.sort()
    for k in range(1, len(pairs)):
        if pairs[k][0] and pairs[k][0] == pairs[k - 1][0]:
            union(pairs[k - 1][1], pairs[k][1])
