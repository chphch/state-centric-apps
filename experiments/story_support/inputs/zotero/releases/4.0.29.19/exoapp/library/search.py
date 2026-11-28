"""Saved-search conditions and evaluation of Zotero 4.0.29.19.

Standard library only. `run_search` evaluates conditions against a sqlite3
connection holding the stored tables (items, itemData, itemDataValues,
itemNotes, itemAttachments, deletedItems, itemCreators, creators,
creatorData, itemTags, tags, collections, collectionItems, savedSearches,
savedSearchConditions, annotations, fulltextWords, fulltextItemWords,
itemTypes, fields, baseFieldMappings, fileTypeMimeTypes); `schema` prefixes
table names (e.g. 'zotero').
"""

import datetime
import re

try:
    from . import dates
    from . import fulltext as _fulltext
except ImportError:  # pragma: no cover - flat import
    import dates
    import fulltext as _fulltext

_STD = ("is", "isNot", "contains", "doesNotContain")
_DATE = ("is", "isNot", "isBefore", "isAfter", "isInTheLast")
_TF = ("true", "false")
_CT = ("contains", "doesNotContain")

#: name → dict(operators, table, field, special, noLoad, template, flags). basis: search.js#_init
CONDITIONS = {
    "deleted": dict(operators=_TF), "noChildren": dict(operators=_TF), "unfiled": dict(operators=_TF),
    "includeParentsAndChildren": dict(operators=_TF), "includeParents": dict(operators=_TF),
    "includeChildren": dict(operators=_TF), "recursive": dict(operators=_TF),
    "joinMode": dict(operators=("any", "all")),
    "quicksearch-titleCreatorYear": dict(operators=_STD, noLoad=True),
    "quicksearch-fields": dict(operators=_STD, noLoad=True),
    "quicksearch-everything": dict(operators=_STD, noLoad=True),
    "quicksearch": dict(operators=_STD, noLoad=True),
    "blockStart": dict(noLoad=True), "blockEnd": dict(noLoad=True),
    "collectionID": dict(operators=("is", "isNot"), noLoad=True),
    "savedSearchID": dict(operators=("is", "isNot"), noLoad=True),
    "collection": dict(operators=("is", "isNot"), table="collectionItems", field="collectionID"),
    "savedSearch": dict(operators=("is", "isNot"), special=False),
    "dateAdded": dict(operators=_DATE, table="items", field="dateAdded"),
    "dateModified": dict(operators=_DATE, table="items", field="dateModified"),
    "itemTypeID": dict(operators=("is", "isNot"), table="items", field="itemTypeID", special=True),
    "itemType": dict(operators=("is", "isNot"), table="items", field="typeName"),
    "fileTypeID": dict(operators=("is", "isNot"), table="itemAttachments", field="fileTypeID"),
    "tagID": dict(operators=("is", "isNot"), table="itemTags", field="tagID", special=True),
    "tag": dict(operators=_STD, table="itemTags", field="name"),
    "note": dict(operators=_CT, table="itemNotes", field="note"),
    "childNote": dict(operators=_CT, table="items", field="note"),
    "creator": dict(operators=_STD, table="itemCreators", field="TRIM(firstName || ' ' || lastName)"),
    "lastName": dict(operators=_STD, table="itemCreators", field="lastName", special=True),
    "field": dict(operators=_STD, table="itemData", field="value", template=True),
    "datefield": dict(operators=_DATE, table="itemData", field="value", template=True),
    "year": dict(operators=_STD, table="itemData", field="SUBSTR(value, 1, 4)", special=True),
    "numberfield": dict(operators=_STD + ("isLessThan", "isGreaterThan"), table="itemData",
                        field="value", template=True),
    "libraryID": dict(operators=("is", "isNot"), table="items", field="libraryID", special=True, noLoad=True),
    "key": dict(operators=("is", "isNot", "beginsWith"), table="items", field="key", special=True, noLoad=True),
    "annotation": dict(operators=_CT, table="annotations", field="text"),
    "fulltextWord": dict(operators=_CT, table="fulltextItemWords", field="word",
                         flags={"leftbound": True}, special=True),
    "fulltextContent": dict(operators=_CT, special=False),
    "tempTable": dict(operators=("is",)),
}
DATEFIELD_ALIASES = ("accessDate", "date")
NUMBERFIELD_ALIASES = ("pages", "numPages", "numberOfVolumes", "section", "seriesNumber", "issue")
FIELD_EXCLUDED = ("accessDate", "date", "pages", "section", "seriesNumber", "issue")


def condition_spec(name, field_names):
    """Definition of a condition name, resolving field aliases ('title' →
    'field', 'date' → 'datefield', 'pages' → 'numberfield'); None if unknown.
    `field_names` are fields.fieldName values.

    basis: chrome/content/zotero/xpcom/search.js Zotero.SearchConditions#_init, #get
    """
    if name in CONDITIONS:
        return dict(CONDITIONS[name], name=name)
    if name in DATEFIELD_ALIASES:
        return dict(CONDITIONS["datefield"], name="datefield")
    if name in NUMBERFIELD_ALIASES:
        return dict(CONDITIONS["numberfield"], name="numberfield")
    if name in field_names and name not in FIELD_EXCLUDED:
        return dict(CONDITIONS["field"], name="field")
    return None


def parse_condition(condition):
    """'name/mode' → (name, mode or False).

    basis: chrome/content/zotero/xpcom/search.js Zotero.SearchConditions#parseCondition
    """
    pos = condition.find("/")
    if pos != -1:
        return condition[:pos], condition[pos + 1:]
    return condition, False


def has_operator(condition, operator, field_names):
    """True when `operator` is allowed for `condition`; raises ValueError for
    an unknown condition (as the app throws).

    basis: chrome/content/zotero/xpcom/search.js Zotero.SearchConditions#hasOperator
    """
    name, _ = parse_condition(condition)
    spec = condition_spec(name, field_names)
    if spec is None:
        raise ValueError("Invalid condition '%s' in hasOperator()" % name)
    ops = spec.get("operators")
    if not operator and ops is None:
        return True
    return bool(ops) and operator in ops


def parse_search_string(s):
    """Quick-search text → [{'text', 'inQuotes'}] (words and "phrases").

    basis: chrome/content/zotero/xpcom/search.js Zotero.SearchConditions#parseSearchString
    """
    parts = re.split(r"\s*(\"[^\"]*\")\s*|\"\s|\s\"|^\"|\"$|'\s|\s'|^'|'$|\s", s, flags=re.M)
    out = []
    for p in parts:
        if not p:
            continue
        if p[0] == '"' and p[-1] == '"':
            out.append({"text": p[1:-1], "inQuotes": True})
        else:
            out.append({"text": p, "inQuotes": False})
    return out


def parse_library_key_hash(value):
    """'<libraryID>_<key>' → (libraryID or None, key), None without key.

    basis: chrome/content/zotero/xpcom/data/dataObjects.js#parseLibraryKeyHash
    """
    parts = str(value).split("_")
    if len(parts) < 2 or not parts[1]:
        return None
    try:
        lib = int(parts[0])
    except ValueError:
        lib = 0
    return (lib or None, parts[1])


def load_conditions(rows, field_names):
    """Conditions of a saved search as the app loads them: rows of
    savedSearchConditions in searchConditionID order; unknown or noLoad
    conditions skipped; renumbered from 1. (The app also rewrites a legacy
    'itemTypeID' condition to 'itemType' with the type name; evaluating
    'itemTypeID' directly on items.itemTypeID gives the same items.)

    basis: chrome/content/zotero/xpcom/search.js#load
    """
    out = []
    for r in sorted(rows, key=lambda r: r["searchConditionID"]):
        name, mode = parse_condition(r["condition"])
        spec = condition_spec(name, field_names)
        if spec is None or spec.get("noLoad"):
            continue
        out.append({"id": len(out) + 1, "condition": name, "mode": mode,
                    "operator": r["operator"], "value": r["value"], "required": r["required"]})
    return out


def expand_quicksearch(mode, operator, text, splitter=_fulltext.semantic_splitter):
    """Conditions the items-list quick search adds for `mode`
    ('quicksearch-titleCreatorYear', 'quicksearch-fields',
    'quicksearch-everything').

    basis: chrome/content/zotero/xpcom/search.js#addCondition (quicksearch branch)
    """
    conds = []
    add = lambda c, o=None, v=None, r=None: conds.append(
        {"condition": c, "mode": False, "operator": o, "value": v, "required": r})
    for part in parse_search_string(text):
        add("blockStart")
        if operator == "contains" and len(part["text"]) == 8:
            add("key", "is", part["text"], False)
        if mode == "quicksearch-titleCreatorYear":
            for c in ("title", "publicationTitle", "shortTitle", "court", "year"):
                add(c, operator, part["text"], False)
        else:
            for c in ("field", "tag", "note"):
                add(c, operator, part["text"], False)
        add("creator", operator, part["text"], False)
        if mode == "quicksearch-everything":
            add("annotation", operator, part["text"], False)
            if part["inQuotes"]:
                add("fulltextContent", operator, part["text"], False)
            else:
                for w in splitter(part["text"]):
                    add("fulltextWord", operator, w, False)
        add("blockEnd")
    if mode == "quicksearch-titleCreatorYear":
        add("noChildren", "true")
    return conds


class _Ctx(object):
    def __init__(self, conn, schema, field_names, use_left_bound, today, locale, item_text):
        self.conn, self.schema = conn, schema
        self.field_names = field_names
        self.use_left_bound = use_left_bound
        self.today, self.locale, self.item_text = today, locale, item_text

    def t(self, name):
        return ("%s.%s" % (self.schema, name)) if self.schema else name

    def ids(self, sql, params=()):
        return [r[0] for r in self.conn.execute(sql, params).fetchall()]

    def field_id(self, name):
        r = self.conn.execute("SELECT fieldID FROM %s WHERE fieldName=?" % self.t("fields"), (name,)).fetchone()
        return r[0] if r else None

    def type_fields_from_base(self, base_id):
        return self.ids("SELECT fieldID FROM %s WHERE baseFieldID=?" % self.t("baseFieldMappings"), (base_id,))


def _descendant_collections(ctx, coll_id):
    out, todo = [], [coll_id]
    while todo:
        c = todo.pop(0)
        kids = ctx.ids("SELECT collectionID FROM %s WHERE parentCollectionID=?" % ctx.t("collections"), (c,))
        out += kids
        todo += kids
    return out


def _by_lkh(ctx, table, id_col, value):
    lkh = parse_library_key_hash(value) if value else None
    if not lkh:
        return None
    lib, key = lkh
    if lib:
        r = ctx.conn.execute("SELECT %s FROM %s WHERE libraryID=? AND key=?" % (id_col, ctx.t(table)),
                             (lib, key)).fetchone()
    else:
        r = ctx.conn.execute("SELECT %s FROM %s WHERE libraryID IS NULL AND key=?" % (id_col, ctx.t(table)),
                             (key,)).fetchone()
    return r[0] if r else None


def _saved_search(ctx, search_id):
    row = ctx.conn.execute("SELECT libraryID FROM %s WHERE savedSearchID=?" % ctx.t("savedSearches"),
                           (search_id,)).fetchone()
    rows = ctx.conn.execute("SELECT searchConditionID, condition, operator, value, required FROM %s "
                            "WHERE savedSearchID=?" % ctx.t("savedSearchConditions"), (search_id,)).fetchall()
    rows = [dict(zip(("searchConditionID", "condition", "operator", "value", "required"), r)) for r in rows]
    return load_conditions(rows, ctx.field_names), (row[0] if row else None)


def build_query(ctx, conditions, library_id="__unset__"):
    """(sql, params) selecting itemIDs for the non-post-filter conditions.

    basis: chrome/content/zotero/xpcom/search.js#_buildQuery
    """
    t = ctx.t
    sql, params, any_sql, any_params = "SELECT itemID FROM %s" % t("items"), [], "", []
    conds, flags, has_primary = [], {}, False
    for c in conditions:
        spec = condition_spec(c["condition"], ctx.field_names)
        if spec is None:
            raise ValueError("Invalid condition '%s'" % c["condition"])
        if spec.get("table") or spec["name"] in ("savedSearch", "tempTable"):
            conds.append(dict(name=spec["name"], alias=c["condition"] if spec["name"] != c["condition"] else False,
                              table=spec.get("table"), field=spec.get("field"), operator=c.get("operator"),
                              value=c.get("value"), flags=spec.get("flags"), required=c.get("required")))
            has_primary = True
        elif spec["name"] in ("deleted", "noChildren", "includeParentsAndChildren", "includeParents",
                              "includeChildren", "unfiled", "recursive"):
            flags[spec["name"]] = c.get("operator") == "true"
        elif spec["name"] == "joinMode":
            flags["joinMode"] = (c.get("operator") or "").upper()
        elif spec["name"] == "fulltextContent":
            continue
        elif spec["name"] in ("blockStart", "blockEnd"):
            conds.append({"name": spec["name"]})
        else:
            raise ValueError("Unhandled special condition " + c["condition"])

    sql += (" WHERE itemID " + ("" if flags.get("deleted") else "NOT ") + "IN (SELECT itemID FROM {d} UNION "
            "SELECT itemID FROM {n} WHERE sourceItemID IS NOT NULL AND sourceItemID IN (SELECT itemID FROM {d}) "
            "UNION SELECT itemID FROM {a} WHERE sourceItemID IS NOT NULL AND sourceItemID IN "
            "(SELECT itemID FROM {d}))").format(d=t("deletedItems"), n=t("itemNotes"), a=t("itemAttachments"))
    if flags.get("noChildren"):
        sql += (" AND (itemID NOT IN (SELECT itemID FROM {n} WHERE sourceItemID IS NOT NULL) AND itemID NOT IN "
                "(SELECT itemID FROM {a} WHERE sourceItemID IS NOT NULL))").format(n=t("itemNotes"), a=t("itemAttachments"))
    if flags.get("unfiled"):
        sql += (" AND (itemID NOT IN (SELECT itemID FROM {ci}) AND itemID NOT IN (SELECT itemID FROM {a} WHERE "
                "sourceItemID IS NOT NULL UNION SELECT itemID FROM {n} WHERE sourceItemID IS NOT NULL))").format(
            ci=t("collectionItems"), a=t("itemAttachments"), n=t("itemNotes"))
    if library_id != "__unset__":
        if library_id:
            sql += " AND (itemID IN (SELECT itemID FROM %s WHERE libraryID=?))" % t("items")
            params.append(library_id)
        else:
            sql += " AND (itemID IN (SELECT itemID FROM %s WHERE libraryID IS NULL))" % t("items")

    join_any = flags.get("joinMode") == "ANY"
    ipc, ip, ic = flags.get("includeParentsAndChildren"), flags.get("includeParents"), flags.get("includeChildren")
    qs_set, qs_params_set, in_qs, qs_sql, qs_params = None, None, False, "", []
    if has_primary:
        sql += " AND "
        for c in conds:
            skip_ops, open_p, cond_sql, sel_open, sel_sql, cp = False, 0, "", 0, "", []
            if c.get("table"):
                sel_sql = "itemID " + ("NOT " if c["operator"] in ("isNot", "doesNotContain") else "") + "IN ("
                sel_open = 1
                cond_sql += "SELECT itemID FROM %s WHERE (" % t(c["table"])
                open_p = 1
            name = c["name"]
            if name in ("field", "datefield", "numberfield"):
                if c["alias"]:
                    cp.append(ctx.field_id(c["alias"]))
                    tf = ctx.type_fields_from_base(cp[-1])
                    if tf:
                        cond_sql += "fieldID IN (" + ",".join("?" * (len(tf) + 1)) + ") AND "
                        cp += tf
                    else:
                        cond_sql += "fieldID=? AND "
                cond_sql += "valueID IN (SELECT valueID FROM %s WHERE " % t("itemDataValues")
                open_p += 1
            elif name == "year":
                cp.append(ctx.field_id("date"))
                tf = ctx.type_fields_from_base(cp[-1])
                if tf:
                    cond_sql += "fieldID IN (" + ",".join("?" * (len(tf) + 1)) + ") AND "
                    cp += tf
                cond_sql += "valueID IN (SELECT valueID FROM %s WHERE " % t("itemDataValues")
                open_p += 1
            elif name == "collection":
                col = _by_lkh(ctx, "collections", "collectionID", c["value"])
                if not col:
                    continue
                ids = [col] + (_descendant_collections(ctx, col) if flags.get("recursive") else [])
                cond_sql += "collectionID IN (" + ",".join("?" * len(ids)) + ")"
                cp += ids
                skip_ops = True
            elif name == "savedSearch":
                sid = _by_lkh(ctx, "savedSearches", "savedSearchID", c["value"])
                if not sid:
                    continue
                sub_conds, sub_lib = _saved_search(ctx, sid)
                cond_sql += "itemID " + ("NOT " if c["operator"] == "isNot" else "") + "IN ("
                if any(x["condition"] == "fulltextContent" for x in sub_conds):
                    cond_sql += ",".join(str(i) for i in run_conditions(ctx, sub_conds, sub_lib))
                else:
                    ssql, sparams = build_query(ctx, sub_conds, sub_lib)
                    cond_sql += ssql
                    cp += sparams
                cond_sql += ")"
                skip_ops = True
            elif name == "itemType":
                cond_sql += "itemTypeID IN (SELECT itemTypeID FROM %s WHERE " % t("itemTypes")
                open_p += 1
            elif name == "fileTypeID":
                pats = ctx.ids("SELECT mimeType FROM %s WHERE fileTypeID=?" % t("fileTypeMimeTypes"), (c["value"],))
                if not pats:
                    raise ValueError("Invalid fileTypeID '%s'" % c["value"])
                cond_sql += " OR ".join("mimeType LIKE ?" for _ in pats)
                cp += [p + "%" for p in pats]
                skip_ops = True
            elif name == "tag":
                cond_sql += "tagID IN (SELECT tagID FROM %s WHERE " % t("tags")
                open_p += 1
            elif name in ("creator", "lastName"):
                cond_sql += "creatorID IN (SELECT creatorID FROM %s NATURAL JOIN %s WHERE " % (
                    t("creators"), t("creatorData"))
                open_p += 1
            elif name == "childNote":
                cond_sql += "itemID IN (SELECT sourceItemID FROM %s WHERE " % t("itemNotes")
                open_p += 1
            elif name == "fulltextWord":
                cond_sql += "wordID IN (SELECT wordID FROM %s WHERE " % t("fulltextWords")
                open_p += 1
            elif name == "tempTable":
                raise ValueError("tempTable conditions exist only while the app runs")
            elif name in ("blockStart", "blockEnd"):
                skip_ops = True

            if not skip_ops:
                field = "note" if name == "childNote" else c["field"]
                if name in ("dateAdded", "dateModified", "datefield") and not dates.is_sql_datetime(c["value"]):
                    op = c["operator"]
                    if op in ("is", "isNot"):
                        parse, alt, freeform = True, "__", True
                    elif op == "isBefore":
                        parse, alt, freeform = True, "00", False
                    elif op == "isAfter":
                        parse, alt, freeform = True, "__", False
                    elif op == "isInTheLast":
                        parse = False
                    else:
                        raise ValueError("Invalid date field operator in search")
                    if name in ("dateAdded", "dateModified") or c["alias"] == "accessDate":
                        cond_sql += "DATE(%s, 'localtime')" % field
                    else:
                        cond_sql += "SUBSTR(%s, 1, 10)" % field
                    if parse:
                        go = False
                        dp = dates.str_to_date(c["value"], today=ctx.today, locale=ctx.locale)
                        sd = dates.lpad(dp["year"], "0", 4) if dp.get("year") else "____"
                        sd += "-" + (dates.lpad(dp["month"] + 1, "0", 2) if "month" in dp else alt)
                        sd += "-" + (dates.lpad(dp["day"], "0", 2) if dp.get("day") else alt)
                        if sd != "____-__-__":
                            go = True
                            if op in ("is", "isNot"):
                                cond_sql += " LIKE ?"
                            elif op == "isBefore":
                                cond_sql += "<? AND " + field + ">'0000-00-00'"
                            elif op == "isAfter":
                                cond_sql += ">?"
                            cp.append(sd)
                        if freeform and dp.get("part"):
                            go = True
                            for part in dp["part"].split(" "):
                                cond_sql += " AND SUBSTR(%s, 12, 100) LIKE ?" % field
                                cp.append("%" + part + "%")
                        if not go:
                            cond_sql += "=0"
                    else:
                        cond_sql += ">DATE('NOW', 'localtime', ?)"
                        cp.append("-" + str(c["value"]))
                else:
                    op = c["operator"]
                    if op in ("isLessThan", "isGreaterThan"):
                        cond_sql += "CAST(%s AS INT)" % field
                        op_append = (" AND (TYPEOF(%s) = 'integer' OR CAST(CAST(%s AS INT) AS STRING) = %s)"
                                     % (field, field, field))
                    else:
                        cond_sql += field
                    v = c["value"]
                    if op in ("contains", "doesNotContain"):
                        cond_sql += " LIKE ?"
                        lb = c.get("flags") and c["flags"].get("leftbound") and ctx.use_left_bound
                        cp.append((v + "%") if lb else ("%" + v + "%"))
                    elif op in ("is", "isNot"):
                        if v and isinstance(v, str) and re.match(r"^[1-9]+[0-9]*$", v):
                            cond_sql += " LIKE ?"
                            cp.append(v)
                        elif v is None:
                            cond_sql += " IS NULL"
                        else:
                            cond_sql += "=?"
                            cp.append(v)
                    elif op == "beginsWith":
                        cond_sql += " LIKE ?"
                        cp.append(v + "%")
                    elif op == "isLessThan":
                        cond_sql += "<?" + op_append
                        cp.append(int(v))
                    elif op == "isGreaterThan":
                        cond_sql += ">?" + op_append
                        cp.append(int(v))
                    elif op == "isBefore":
                        cond_sql += "<?"
                        cp.append(v)
                    elif op == "isAfter":
                        cond_sql += ">?"
                        cp.append(v)
            cond_sql += ")" * open_p
            base_sql, base_p = cond_sql, list(cp)
            if ipc or ip:
                cond_sql += (" UNION SELECT itemID FROM {i} WHERE itemID IN (SELECT sourceItemID FROM {a} WHERE "
                             "itemID IN ({s})) OR itemID IN (SELECT sourceItemID FROM {n} WHERE itemID IN ({s})) "
                             ).format(i=t("items"), a=t("itemAttachments"), n=t("itemNotes"), s=base_sql)
                cp += base_p + base_p
            if ipc or ic:
                cond_sql += (" UNION SELECT itemID FROM {a} WHERE sourceItemID IN ({s}) UNION SELECT itemID FROM {n} "
                             "WHERE sourceItemID IN ({s})").format(a=t("itemAttachments"), n=t("itemNotes"), s=base_sql)
                cp += base_p + base_p
            cond_sql = sel_sql + cond_sql + ")" * sel_open
            if name == "blockStart":
                in_qs, qs_sql, qs_params = True, "", []
                continue
            elif name == "blockEnd":
                in_qs = False
                qs_sql = qs_sql[:-4]
                if qs_set is None:
                    qs_set, qs_params_set = [], []
                qs_set.append(qs_sql)
                qs_params_set.append(qs_params)
            elif in_qs:
                qs_sql += cond_sql + " OR "
                qs_params += cp
            elif not c.get("required") and join_any:
                any_sql += cond_sql + " OR "
                any_params += cp
            else:
                sql += cond_sql + " AND "
                params += cp
        if any_sql:
            sql += "(" + any_sql[:-4] + ")"
            params += any_params
        else:
            sql = sql[:-5]
        if qs_set:
            sql = ("SELECT itemID FROM %s WHERE itemID IN (%s) AND ((" % (t("items"), sql)
                   + ") AND (".join(qs_set) + "))")
            for p in qs_params_set:
                params += p
    return sql, params


def _find_text(content, search_text, mode):
    """basis: chrome/content/zotero/xpcom/fulltext.js#findTextInString"""
    if mode and mode.startswith("regexp"):
        m = re.match(r"^/(.*)/([^/]*)", search_text)
        if m:
            search_text = m.group(1)
        flags = re.M | (0 if "regexpCS" in mode else re.I)
        try:
            return re.search(search_text, content, flags) is not None
        except re.error:
            return False
    return search_text.lower() in content.lower()


def run_conditions(ctx, conditions, library_id="__unset__"):
    """itemIDs matching `conditions` (main query, then fulltextContent
    filtering and post-search parent/child inclusion).

    basis: chrome/content/zotero/xpcom/search.js#search
    """
    t = ctx.t
    join_any = any(c["condition"] == "joinMode" and c.get("operator") == "any" for c in conditions)
    has_qs = any(c["condition"] == "blockStart" for c in conditions)
    flag = lambda n: any(c["condition"] == n and c.get("operator") == "true" for c in conditions)
    has_primary = any((condition_spec(c["condition"], ctx.field_names) or {}).get("table")
                      or c["condition"] in ("savedSearch", "tempTable") for c in conditions)
    sql, params = build_query(ctx, conditions, library_id)
    ids = ctx.ids(sql, params)
    for c in conditions:
        if c["condition"] != "fulltextContent":
            continue
        if c.get("mode") and str(c["mode"]).startswith("regexp"):
            scope = (ctx.ids("SELECT itemID FROM %s" % t("items")) if join_any else ids)
            if join_any:
                scope = [i for i in scope if i not in ids]
        else:
            sub, in_qs = [], False
            for x in conditions:
                if x["condition"] == "blockStart":
                    in_qs = True
                    continue
                if x["condition"] == "blockEnd":
                    in_qs = False
                    continue
                if x["condition"] == "fulltextContent" or in_qs or (join_any and not x.get("required")):
                    continue
                sub.append({"condition": x["condition"], "mode": False,
                            "operator": x.get("operator"), "value": x.get("value"), "required": None})
            for w in _fulltext.semantic_splitter(c["value"]):
                sub.append({"condition": "fulltextWord", "mode": False, "operator": c["operator"],
                            "value": w, "required": None})
            words = set(run_conditions(ctx, sub))
            scope = [i for i in ids if i in words] if (not join_any and not has_qs) else list(words)
        found = set()
        if c["value"]:
            for i in scope:
                text = ctx.item_text(i) if ctx.item_text else None
                if text is not None and _find_text(text, c["value"], c.get("mode")):
                    found.add(i)
        filtered = [i for i in scope if (i in found) == (c["operator"] == "contains")]
        if has_primary and (join_any or has_qs) and ids:
            ids += [i for i in filtered if i not in ids]
        else:
            ids = filtered
    has_post = any(c["condition"] == "fulltextContent" for c in conditions)
    if has_post and (flag("includeParentsAndChildren") or flag("includeParents") or flag("includeChildren")) and ids:
        q = ",".join("?" * len(ids))
        extra = []
        if flag("includeParentsAndChildren") or flag("includeParents"):
            extra += ctx.ids("SELECT sourceItemID FROM %s WHERE itemID IN (%s) AND sourceItemID IS NOT NULL "
                             "UNION SELECT sourceItemID FROM %s WHERE itemID IN (%s) AND sourceItemID IS NOT NULL"
                             % (t("itemAttachments"), q, t("itemNotes"), q), ids + ids)
        if flag("includeParentsAndChildren") or flag("includeChildren"):
            extra += ctx.ids("SELECT itemID FROM %s WHERE sourceItemID IN (%s) UNION SELECT itemID FROM %s "
                             "WHERE sourceItemID IN (%s)" % (t("itemAttachments"), q, t("itemNotes"), q), ids + ids)
        ids += [i for i in extra if i not in ids]
    return ids


def run_search(conn, conditions, library_id="__unset__", schema=None, use_left_bound=True,
               today=None, locale="en-US", item_text=None):
    """itemIDs of the items a search shows. `conditions` are dicts
    {'condition', 'mode', 'operator', 'value', 'required'} (see
    `load_conditions`); `library_id` limits to one library (None = personal,
    omitted = no limit, as for a search without libraryID); `use_left_bound`
    is pref search.useLeftBound; `item_text(itemID)` returns an
    attachment's text for fulltextContent conditions (cache file
    .zotero-ft-cache or the text file), or None.

    basis: chrome/content/zotero/xpcom/search.js#search, #_buildQuery
    """
    field_names = [r[0] for r in conn.execute(
        "SELECT fieldName FROM %s" % (("%s.fields" % schema) if schema else "fields")).fetchall()]
    ctx = _Ctx(conn, schema, field_names, use_left_bound, today or datetime.date.today(), locale, item_text)
    return run_conditions(ctx, conditions, library_id)
