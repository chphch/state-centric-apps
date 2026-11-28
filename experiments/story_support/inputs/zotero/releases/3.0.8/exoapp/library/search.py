"""Search evaluation of Zotero 3.0.8 (saved searches, quick search, the item list of a source).

`db` is a snapshot of the state in stored form: a dict mapping the app's table names to lists of
row dicts with the app's column names — items, itemData, itemDataValues, itemNotes,
itemAttachments, tags, itemTags, creators, creatorData, itemCreators, collections,
collectionItems, savedSearches, savedSearchConditions, deletedItems, annotations,
fulltextWords, fulltextItemWords, itemTypes, baseFieldMappings, fileTypeMimeTypes, fields.

A condition is a dict {'condition', 'mode', 'operator', 'value', 'required'} as kept by
zotero.savedSearchConditions (condition 'name[/mode]' may be passed unsplit).

Standard library only.
"""
import datetime as _dt
import re as _re

try:
    from . import dates as _dates
    from . import fulltext as _fulltext
    from . import keys as _keys
except ImportError:
    import dates as _dates
    import fulltext as _fulltext
    import keys as _keys

# Condition definitions — name: (operators, table, special, noLoad, template)
# basis: xpcom/search.js#SearchConditions._init
STD_OPS = ("is", "isNot", "beginsWith", "contains", "doesNotContain", "isLessThan", "isGreaterThan",
           "isBefore", "isAfter", "isInTheLast")
CONDITIONS = {
    "deleted": {"operators": ("true", "false")},
    "noChildren": {"operators": ("true", "false")},
    "unfiled": {"operators": ("true", "false")},
    "includeParentsAndChildren": {"operators": ("true", "false")},
    "includeParents": {"operators": ("true", "false")},
    "includeChildren": {"operators": ("true", "false")},
    "recursive": {"operators": ("true", "false")},
    "joinMode": {"operators": ("any", "all")},
    "quicksearch-titleCreatorYear": {"operators": ("is", "isNot", "contains", "doesNotContain"), "noLoad": True},
    "quicksearch-fields": {"operators": ("is", "isNot", "contains", "doesNotContain"), "noLoad": True},
    "quicksearch-everything": {"operators": ("is", "isNot", "contains", "doesNotContain"), "noLoad": True},
    "quicksearch": {"operators": ("is", "isNot", "contains", "doesNotContain"), "noLoad": True},
    "blockStart": {"operators": None, "noLoad": True},
    "blockEnd": {"operators": None, "noLoad": True},
    "collectionID": {"operators": ("is", "isNot"), "noLoad": True},
    "savedSearchID": {"operators": ("is", "isNot"), "noLoad": True},
    "collection": {"operators": ("is", "isNot"), "table": "collectionItems"},
    "savedSearch": {"operators": ("is", "isNot")},
    "dateAdded": {"operators": ("is", "isNot", "isBefore", "isAfter", "isInTheLast"), "table": "items"},
    "dateModified": {"operators": ("is", "isNot", "isBefore", "isAfter", "isInTheLast"), "table": "items"},
    "itemTypeID": {"operators": ("is", "isNot"), "table": "items"},
    "itemType": {"operators": ("is", "isNot"), "table": "items"},
    "fileTypeID": {"operators": ("is", "isNot"), "table": "itemAttachments"},
    "tagID": {"operators": ("is", "isNot"), "table": "itemTags"},
    "tag": {"operators": ("is", "isNot", "contains", "doesNotContain"), "table": "itemTags"},
    "note": {"operators": ("contains", "doesNotContain"), "table": "itemNotes"},
    "childNote": {"operators": ("contains", "doesNotContain"), "table": "items"},
    "creator": {"operators": ("is", "isNot", "contains", "doesNotContain"), "table": "itemCreators"},
    "lastName": {"operators": ("is", "isNot", "contains", "doesNotContain"), "table": "itemCreators"},
    "field": {"operators": ("is", "isNot", "contains", "doesNotContain"), "table": "itemData", "template": True},
    "datefield": {"operators": ("is", "isNot", "isBefore", "isAfter", "isInTheLast"), "table": "itemData",
                  "template": True},
    "year": {"operators": ("is", "isNot", "contains", "doesNotContain"), "table": "itemData"},
    "numberfield": {"operators": ("is", "isNot", "contains", "doesNotContain", "isLessThan", "isGreaterThan"),
                    "table": "itemData", "template": True},
    "libraryID": {"operators": ("is", "isNot"), "table": "items", "noLoad": True},
    "annotation": {"operators": ("contains", "doesNotContain"), "table": "annotations"},
    "fulltextWord": {"operators": ("contains", "doesNotContain"), "table": "fulltextItemWords", "leftbound": True},
    "fulltextContent": {"operators": ("contains", "doesNotContain")},
    "tempTable": {"operators": ("is",)},
}
DATEFIELD_ALIASES = ("accessDate", "date")  # dateDue/accepted only exist with the NSF item type
NUMBERFIELD_ALIASES = ("pages", "section", "seriesNumber", "issue")


def parse_condition(condition):
    """'field/mode' -> ('field', 'mode'); no '/' -> (condition, None). basis: search.js#parseCondition"""
    pos = condition.find("/")
    if pos != -1:
        return condition[:pos], condition[pos + 1:]
    return condition, None


def resolve_condition(name, field_names):
    """Condition definition for a name, resolving field-name aliases of field/datefield/numberfield.

    `field_names`: names of all fields (zotero.fields.fieldName). basis: search.js#SearchConditions._init
    """
    if name in CONDITIONS:
        return name, CONDITIONS[name]
    if name in DATEFIELD_ALIASES:
        return "datefield", CONDITIONS["datefield"]
    if name in NUMBERFIELD_ALIASES:
        return "numberfield", CONDITIONS["numberfield"]
    if name in field_names and name not in ("accessDate", "date", "pages", "section", "seriesNumber", "issue"):
        return "field", CONDITIONS["field"]
    return None, None


def has_operator(condition, operator, field_names):
    """Whether the app accepts this condition/operator pair when adding a condition.

    basis: xpcom/search.js#SearchConditions.hasOperator, #Search.addCondition
    """
    name, _mode = parse_condition(condition)
    base, data = resolve_condition(name, field_names)
    if data is None:
        raise ValueError("Invalid condition '%s'" % name)
    if not operator and data.get("operators") is None:
        return True
    return bool(data.get("operators")) and operator in data["operators"]


def parse_search_string(s):
    """Quick-search words and "quoted phrases". basis: xpcom/search.js#parseSearchString"""
    parts = _re.split(r"""\s*("[^"]*")\s*|"\s|\s"|^"|"$|'\s|\s'|^'|'$|\s""", s, flags=_re.M)
    out = []
    for p in parts:
        if not p:
            continue
        if p[0] == '"' and p[-1] == '"' and len(p) >= 2:
            out.append({"text": p[1:-1], "inQuotes": True})
        else:
            out.append({"text": p, "inQuotes": False})
    return out


def expand_quicksearch(condition, operator, value):
    """Conditions the app adds for a quick search (modes titleCreatorYear, fields, everything).

    basis: xpcom/search.js#Search.addCondition (quicksearch branch)
    """
    out = []
    for part in parse_search_string(value):
        out.append({"condition": "blockStart"})
        if condition == "quicksearch-titleCreatorYear":
            out.append({"condition": "title", "operator": operator, "value": part["text"], "required": False})
            out.append({"condition": "year", "operator": operator, "value": part["text"], "required": False})
        else:
            out.append({"condition": "field", "operator": operator, "value": part["text"], "required": False})
            out.append({"condition": "tag", "operator": operator, "value": part["text"], "required": False})
            out.append({"condition": "note", "operator": operator, "value": part["text"], "required": False})
        out.append({"condition": "creator", "operator": operator, "value": part["text"], "required": False})
        if condition == "quicksearch-everything":
            out.append({"condition": "annotation", "operator": operator, "value": part["text"], "required": False})
            if part["inQuotes"]:
                out.append({"condition": "fulltextContent", "operator": operator, "value": part["text"],
                            "required": False})
            else:
                for w in _fulltext.semantic_split(part["text"]):
                    out.append({"condition": "fulltextWord", "operator": operator, "value": w, "required": False})
        out.append({"condition": "blockEnd"})
    if condition == "quicksearch-titleCreatorYear":
        out.append({"condition": "noChildren", "operator": "true"})
    return out


# ---------------------------------------------------------------- SQL-ish helpers

def _like(value, pattern):
    """SQLite LIKE: % and _ wildcards, ASCII case-insensitive."""
    if value is None or pattern is None:
        return False
    rx = "".join(".*" if c == "%" else "." if c == "_" else _re.escape(c) for c in str(pattern))
    return _re.match("^" + rx + "$", str(value), _re.S | _re.I) is not None


def _ascii_fold(s):
    """SQLite NOCASE: only ASCII A-Z are folded."""
    return "".join(chr(ord(ch) + 32) if "A" <= ch <= "Z" else ch for ch in s)


def _cast_int(v):
    if isinstance(v, int):
        return v
    m = _re.match(r"^\s*([+-]?[0-9]+)", str(v or ""))
    return int(m.group(1)) if m else 0


def _compare(value, op, cond_value, leftbound=False, use_leftbound=True):
    if op in ("contains", "doesNotContain"):
        pat = (str(cond_value) + "%") if (leftbound and use_leftbound) else ("%" + str(cond_value) + "%")
        return _like(value, pat)
    if op in ("is", "isNot"):
        if isinstance(cond_value, str) and cond_value and _re.match(r"^[1-9]+[0-9]*$", cond_value):
            return _like(value, cond_value)
        if cond_value is None:
            return value is None
        return value == cond_value or (value is not None and str(value) == str(cond_value)
                                       and not isinstance(value, int))
    if op == "beginsWith":
        return _like(value, str(cond_value) + "%")
    if op in ("isLessThan", "isGreaterThan"):
        numeric = isinstance(value, int) or str(_cast_int(value)) == str(value)
        if not numeric:
            return False
        return _cast_int(value) < int(cond_value) if op == "isLessThan" else _cast_int(value) > int(cond_value)
    if op == "isBefore":
        return value is not None and str(value) < str(cond_value)
    if op == "isAfter":
        return value is not None and str(value) > str(cond_value)
    return False


def _local_date(sql_utc, utc_offset_minutes):
    try:
        d = _dt.datetime.strptime(str(sql_utc)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            d = _dt.datetime.strptime(str(sql_utc)[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return (d + _dt.timedelta(minutes=utc_offset_minutes)).strftime("%Y-%m-%d")


def _in_the_last(local_date, value, today):
    m = _re.match(r"^\s*([0-9]+)\s+(day|days|month|months|year|years)\s*$", str(value), _re.I)
    if not m or local_date is None:
        return False
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit.startswith("day"):
        start = today - _dt.timedelta(days=n)
    elif unit.startswith("month"):
        y, mo = divmod((today.year * 12 + today.month - 1) - n, 12)
        start = today.replace(year=y, month=mo + 1, day=min(today.day, 28))
    else:
        start = today.replace(year=today.year - n)
    return local_date > start.isoformat()


def _date_match(raw, op, cond_value, as_local, utc_offset_minutes, today, locale):
    """Date conditions on dateAdded/dateModified/date fields when the value is not an SQL datetime.

    basis: xpcom/search.js#_buildQuery (Special handling for date fields)
    """
    if as_local:
        sub = _local_date(raw, utc_offset_minutes)
    else:
        sub = None if raw is None else str(raw)[:10]
    if op == "isInTheLast":
        return _in_the_last(sub, cond_value, today)
    alt = {"is": "__", "isNot": "__", "isBefore": "00", "isAfter": "__"}[op]
    use_freeform = op in ("is", "isNot")
    parts = _dates.str_to_date(cond_value, locale, today)
    sqldate = ("%04d" % int(parts["year"]) if parts.get("year") and str(parts["year"]).isdigit()
               else (str(parts["year"]).rjust(4, "0") if parts.get("year") else "____"))
    sqldate += "-" + ("%02d" % (parts["month"] + 1) if parts.get("month") is not None else alt)
    sqldate += "-" + ("%02d" % parts["day"] if parts.get("day") else alt)
    go = False
    ok = True
    if sqldate != "____-__-__":
        go = True
        if op in ("is", "isNot"):
            ok = _like(sub, sqldate)
        elif op == "isBefore":
            ok = sub is not None and sub < sqldate and raw is not None and str(raw) > "0000-00-00"
        elif op == "isAfter":
            ok = sub is not None and sub > sqldate
    if use_freeform and parts.get("part"):
        go = True
        for p in parts["part"].split(" "):
            ok = ok and _like(None if raw is None else str(raw)[11:111], "%" + p + "%")
    if not go:
        return False
    return ok


# ---------------------------------------------------------------- evaluation

class _Index(object):
    def __init__(self, db):
        self.db = db
        self.items = {r["itemID"]: r for r in db.get("items", [])}
        self.values = {r["valueID"]: r["value"] for r in db.get("itemDataValues", [])}
        self.field_names = {r["fieldID"]: r["fieldName"] for r in db.get("fields", [])}
        self.field_ids = {v: k for k, v in self.field_names.items()}
        self.parent = {}
        for t in ("itemNotes", "itemAttachments"):
            for r in db.get(t, []):
                if r.get("sourceItemID") is not None:
                    self.parent[r["itemID"]] = r["sourceItemID"]
        self.deleted = {r["itemID"] for r in db.get("deletedItems", [])}

    def children_of(self, ids):
        return {c for c, p in self.parent.items() if p in ids}

    def parents_of(self, ids):
        return {self.parent[i] for i in ids if i in self.parent}


def _collection_descendants(db, cid):
    out, stack = [], [cid]
    kids = {}
    for c in db.get("collections", []):
        kids.setdefault(c.get("parentCollectionID"), []).append(c["collectionID"])
    while stack:
        cur = stack.pop()
        for k in kids.get(cur, []):
            out.append(k)
            stack.append(k)
    return out


def _cond_positive(ix, c, name, alias, ctx):
    """Item ids matched by the inner SELECT of one condition (before NOT for isNot/doesNotContain)."""
    db = ix.db
    op, val = c.get("operator"), c.get("value")
    # addCondition shortcuts: collectionID / savedSearchID become collection / savedSearch with a library-key value
    if name in ("collectionID", "savedSearchID"):
        table, idcol = ("collections", "collectionID") if name == "collectionID" else ("savedSearches", "savedSearchID")
        row = next((r for r in db.get(table, []) if str(r[idcol]) == str(val)), None)
        if not row:
            return None
        val = _keys.library_key_hash(row.get("libraryID"), row["key"])
        c = dict(c, value=val)
        name = "collection" if name == "collectionID" else "savedSearch"
    if name == "collection":
        lkh = _keys.parse_library_key_hash(val) if val else None
        col = None
        if lkh:
            for r in db.get("collections", []):
                if (r.get("libraryID") or None) == lkh["libraryID"] and r["key"] == lkh["key"]:
                    col = r
        if not col:
            return None  # condition skipped by the app
        cids = {col["collectionID"]}
        if ctx["recursive"]:
            cids.update(_collection_descendants(db, col["collectionID"]))
        return {r["itemID"] for r in db.get("collectionItems", []) if r["collectionID"] in cids}
    if name == "savedSearch":
        lkh = _keys.parse_library_key_hash(val) if val else None
        s = None
        if lkh:
            for r in db.get("savedSearches", []):
                if (r.get("libraryID") or None) == lkh["libraryID"] and r["key"] == lkh["key"]:
                    s = r
        if not s:
            return None
        conds = [dict(r) for r in db.get("savedSearchConditions", []) if r["savedSearchID"] == s["savedSearchID"]]
        conds.sort(key=lambda r: r["searchConditionID"])
        sub = run_search(db, conds, **ctx["opts"])
        return set(sub)
    if name == "tempTable":
        return set(ctx["opts"].get("temp_tables", {}).get(val, ()))
    if name in ("dateAdded", "dateModified"):
        out = set()
        for i, r in ix.items.items():
            raw = r.get(name)
            if not _dates.is_sql_datetime(val):
                if _date_match(raw, op, val, True, ctx["utc_offset"], ctx["today"], ctx["locale"]):
                    out.add(i)
            elif _compare(raw, op, val):
                out.add(i)
        return out
    if name in ("itemType", "itemTypeID", "libraryID"):
        out = set()
        names = {r["itemTypeID"]: r["typeName"] for r in db.get("itemTypes", [])}
        for i, r in ix.items.items():
            if name == "itemType":
                if any(_compare(tn, op, val) for tid, tn in names.items() if tid == r["itemTypeID"]):
                    out.add(i)
            elif name == "itemTypeID":
                if _compare(r["itemTypeID"], op, val):
                    out.add(i)
            else:
                if _compare(r.get("libraryID"), op, val):
                    out.add(i)
        return out
    if name == "fileTypeID":
        pats = [r["mimeType"] for r in db.get("fileTypeMimeTypes", []) if str(r["fileTypeID"]) == str(val)]
        if not pats:
            raise ValueError("Invalid fileTypeID '%s'" % val)
        return {r["itemID"] for r in db.get("itemAttachments", [])
                if any(_like(r.get("mimeType"), p + "%") for p in pats)}
    if name in ("tag", "tagID"):
        if name == "tagID":
            tids = {r["tagID"] for r in db.get("tags", []) if _compare(r["tagID"], op, val)}
        else:
            tids = set()
            for r in db.get("tags", []):
                nm = r["name"]
                # tags.name is COLLATE NOCASE: '=' folds ASCII A-Z only
                if op in ("is", "isNot") and isinstance(val, str) and isinstance(nm, str) \
                        and not _re.match(r"^[1-9]+[0-9]*$", val):
                    if _ascii_fold(nm) == _ascii_fold(val):
                        tids.add(r["tagID"])
                elif _compare(nm, op, val):
                    tids.add(r["tagID"])
        return {r["itemID"] for r in db.get("itemTags", []) if r["tagID"] in tids}
    if name == "note":
        return {r["itemID"] for r in db.get("itemNotes", []) if _compare(r.get("note"), op, val)}
    if name == "childNote":
        return {r["sourceItemID"] for r in db.get("itemNotes", [])
                if r.get("sourceItemID") is not None and _compare(r.get("note"), op, val)}
    if name in ("creator", "lastName"):
        data = {r["creatorDataID"]: r for r in db.get("creatorData", [])}
        cids = set()
        for r in db.get("creators", []):
            d = data.get(r["creatorDataID"], {})
            v = ((d.get("firstName") or "") + " " + (d.get("lastName") or "")).strip() if name == "creator" \
                else d.get("lastName")
            if _compare(v, op, val):
                cids.add(r["creatorID"])
        return {r["itemID"] for r in db.get("itemCreators", []) if r["creatorID"] in cids}
    if name in ("field", "datefield", "numberfield", "year"):
        if name == "year":
            fids = {14}
        elif alias:
            fid = ix.field_ids.get(alias)
            typed = [r["fieldID"] for r in db.get("baseFieldMappings", []) if r["baseFieldID"] == fid]
            fids = {fid} | set(typed)
        else:
            fids = None
        out = set()
        for r in db.get("itemData", []):
            if fids is not None and r["fieldID"] not in fids:
                continue
            v = ix.values.get(r["valueID"])
            if name == "year":
                v = None if v is None else str(v)[:4]
                if _compare(v, op, val):
                    out.add(r["itemID"])
            elif name == "datefield" and not _dates.is_sql_datetime(val):
                if _date_match(v, op, val, alias == "accessDate", ctx["utc_offset"], ctx["today"], ctx["locale"]):
                    out.add(r["itemID"])
            elif _compare(v, op, val):
                out.add(r["itemID"])
        return out
    if name == "annotation":
        return {r["itemID"] for r in db.get("annotations", []) if _compare(r.get("text"), op, val)}
    if name == "fulltextWord":
        wids = {r["wordID"] for r in db.get("fulltextWords", [])
                if _compare(r["word"], op, val, leftbound=True, use_leftbound=ctx["use_leftbound"])}
        return {r["itemID"] for r in db.get("fulltextItemWords", []) if r["wordID"] in wids}
    raise ValueError("Unhandled condition " + name)


def _prepare(conditions, field_names):
    out = []
    for c in conditions:
        c = dict(c)
        name, mode = parse_condition(c["condition"])
        if c.get("mode") is None:
            c["mode"] = mode
        c["condition"] = name
        if name.startswith("quicksearch"):
            out.extend(_prepare(expand_quicksearch(name, c.get("operator"), c.get("value") or ""), field_names))
            continue
        out.append(c)
    return out


def main_ids(db, conditions, utc_offset_minutes=0, today=None, locale="en-US", use_leftbound=True,
             temp_tables=None):
    """Item ids selected by the SQL part of a search (no Attachment Content post-filter).

    basis: xpcom/search.js#_buildQuery
    """
    today = today or _dt.date.today()
    ix = _Index(db)
    field_names = set(ix.field_names.values())
    conds = _prepare(conditions, field_names)
    flags = {"deleted": False, "noChildren": False, "unfiled": False, "includeParentsAndChildren": False,
             "includeParents": False, "includeChildren": False, "recursive": False}
    join_any = False
    for c in conds:
        if c["condition"] in flags:
            flags[c["condition"]] = c.get("operator") == "true"
        elif c["condition"] == "joinMode":
            join_any = (c.get("operator") or "").upper() == "ANY"
    trashed = ix.deleted | {i for i, p in ix.parent.items() if p in ix.deleted}
    base = {i for i in ix.items if (i in trashed) == flags["deleted"]}
    if flags["noChildren"]:
        base -= set(ix.parent)
    if flags["unfiled"]:
        filed = {r["itemID"] for r in db.get("collectionItems", [])}
        base = {i for i in base if i not in filed and i not in ix.parent}
    opts = {"utc_offset_minutes": utc_offset_minutes, "today": today, "locale": locale,
            "use_leftbound": use_leftbound, "temp_tables": temp_tables or {}}
    ctx = {"recursive": flags["recursive"], "utc_offset": utc_offset_minutes, "today": today,
           "locale": locale, "use_leftbound": use_leftbound, "opts": opts}
    all_ids = set(ix.items)
    and_sets, any_sets, qs_blocks = [], [], []
    in_qs, qs_cur = False, None
    has_primary = False
    for c in conds:
        nm = c["condition"]
        if nm == "blockStart":
            in_qs, qs_cur = True, []
            continue
        if nm == "blockEnd":
            in_qs = False
            qs_blocks.append(set().union(*qs_cur) if qs_cur else set())
            continue
        if nm in flags or nm in ("joinMode", "fulltextContent"):
            continue
        cname, data = resolve_condition(nm, field_names)
        if data is None:
            continue
        alias = nm if cname != nm else None
        has_primary = True
        pos = _cond_positive(ix, c, cname, alias, ctx)
        if pos is None:
            continue
        if flags["includeParentsAndChildren"] or flags["includeParents"]:
            pos = pos | ix.parents_of(pos)
        if flags["includeParentsAndChildren"] or flags["includeChildren"]:
            pos = pos | ix.children_of(pos)
        negate = c.get("operator") in ("isNot", "doesNotContain") and cname not in ("savedSearch",)
        if cname == "savedSearch" and c.get("operator") == "isNot":
            negate = True
        matched = (all_ids - pos) if negate else pos
        if in_qs:
            qs_cur.append(matched)
        elif join_any and not c.get("required"):
            any_sets.append(matched)
        else:
            and_sets.append(matched)
    result = set(base)
    if has_primary:
        for s in and_sets:
            result &= s
        if any_sets:
            result &= set().union(*any_sets)
        for s in qs_blocks:
            result &= s
    return result


def run_search(db, conditions, scope=None, scope_include_children=False, item_text=None,
               utc_offset_minutes=0, today=None, locale="en-US", use_leftbound=True, temp_tables=None):
    """Item ids a search returns, as Zotero.Search.search() does.

    `scope`: optional list of conditions of an inner search whose results bound this one
    (`scope_include_children` adds their child notes/attachments) — the item list of a source is
    run_search(db, outer, scope=inner, …) with the inner conditions of
    collectionTreeView.js#ItemGroup.getSearchObject.
    `item_text(itemID)` -> (content, is_html) or None gives an attachment's text for
    'fulltextContent' (Attachment Content) conditions.

    basis: xpcom/search.js#Search.search, #_buildQuery; xpcom/collectionTreeView.js#ItemGroup.getSearchObject
    """
    opts = dict(utc_offset_minutes=utc_offset_minutes, today=today, locale=locale,
                use_leftbound=use_leftbound, temp_tables=temp_tables)
    ix = _Index(db)
    field_names = set(ix.field_names.values())
    conds = _prepare(conditions, field_names)
    ids = main_ids(db, conds, **opts)
    if scope is not None:
        scope_ids = set(run_search(db, scope, item_text=item_text, **opts))
        if scope_include_children:
            scope_ids |= ix.children_of(scope_ids)
        ids &= scope_ids
    join_any = any(c["condition"] == "joinMode" and c.get("operator") == "any" for c in conds)
    has_qs = any(c["condition"] == "blockStart" for c in conds)
    has_primary = any(resolve_condition(c["condition"], field_names)[1] is not None
                      and (CONDITIONS.get(resolve_condition(c["condition"], field_names)[0], {}).get("table")
                           or c["condition"] in ("savedSearch", "tempTable"))
                      for c in conds)
    for c in conds:
        if c["condition"] != "fulltextContent":
            continue
        mode = c.get("mode")
        if mode and mode.startswith("regexp"):
            scope_ids = (set(ix.items) - ids) if join_any else set(ids)
        else:
            sub = []
            in_qs = False
            for o in conds:
                if o["condition"] == "blockStart":
                    in_qs = True
                    continue
                if o["condition"] == "blockEnd":
                    in_qs = False
                    continue
                if o["condition"] == "fulltextContent" or in_qs:
                    continue
                if join_any and not o.get("required"):
                    continue
                sub.append(o)
            for w in _fulltext.semantic_split(c.get("value") or ""):
                sub.append({"condition": "fulltextWord", "operator": c.get("operator"), "value": w})
            word_ids = main_ids(db, sub, **opts)
            if not join_any and not has_qs:
                scope_ids = set(ids) & word_ids if c.get("operator") == "contains" else set(ids) - word_ids
            else:
                scope_ids = word_ids
        found = set()
        if item_text and c.get("value"):
            for i in scope_ids:
                got = item_text(i)
                if got and _fulltext.find_text(got[0], c["value"], mode, got[1]):
                    found.add(i)
        filtered = {i for i in scope_ids if (i in found) == (c.get("operator") == "contains")}
        if has_primary and (join_any or has_qs):
            ids |= filtered
        else:
            ids = filtered
    flags = {c["condition"]: c.get("operator") == "true" for c in conds
             if c["condition"] in ("includeParentsAndChildren", "includeParents", "includeChildren")}
    if any(c["condition"] == "fulltextContent" for c in conds) and any(flags.values()):
        extra = set()
        if flags.get("includeParentsAndChildren") or flags.get("includeParents"):
            extra |= ix.parents_of(ids)
        if flags.get("includeParentsAndChildren") or flags.get("includeChildren"):
            extra |= ix.children_of(ids)
        ids |= {i for i in extra if i in ix.items}
    return sorted(ids)


def source_conditions(source, library_id=None, collection_id=None, collection_key=None,
                      recursive_collections=False, search_text="", quicksearch_mode="fields",
                      selected_tags=()):
    """(inner, outer, include_children) conditions for the item list of a source in the left pane.

    source: 'library' | 'group' | 'collection' | 'trash'.
    basis: xpcom/collectionTreeView.js#ItemGroup.getSearchObject
    """
    inner, include_children = [], False
    if source in ("library", "group"):
        inner = [{"condition": "libraryID", "operator": "is", "value": library_id},
                 {"condition": "noChildren", "operator": "true"}]
        include_children = True
    elif source == "collection":
        inner = [{"condition": "noChildren", "operator": "true"},
                 {"condition": "collection", "operator": "is",
                  "value": _keys.library_key_hash(library_id, collection_key)}]
        if recursive_collections:
            inner.append({"condition": "recursive", "operator": "true"})
        include_children = True
    elif source == "trash":
        inner = [{"condition": "libraryID", "operator": "is", "value": library_id},
                 {"condition": "deleted", "operator": "true"}]
    outer = []
    if source == "trash":
        outer.append({"condition": "deleted", "operator": "true"})
    if search_text:
        outer.append({"condition": "quicksearch-" + quicksearch_mode, "operator": "contains", "value": search_text})
    for t in selected_tags:
        outer.append({"condition": "tag", "operator": "is", "value": t})
    return inner, outer, include_children
