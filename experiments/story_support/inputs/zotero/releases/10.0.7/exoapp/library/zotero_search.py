"""Saved-search conditions of Zotero 10.0.7: which condition/operator pairs exist.

Standard library only.
"""

STRING_OPS = ("is", "isNot", "contains", "doesNotContain")
DATE_OPS = ("is", "isNot", "isBefore", "isAfter", "isInTheLast")
COUNT_OPS = ("is", "isNot", "isLessThan", "isGreaterThan")
FLAG_OPS = ("true", "false")
CREATOR_OPS = ("is", "isNot", "contains", "doesNotContain", "isEmpty", "isNotEmpty")

# (name, operators, aliases, noLoad) in the app's order; aliases of 'field'
# come from the field names and are filled in by _conditions()
CONDITIONS = [
    ("deleted", FLAG_OPS, (), False),
    ("includeDeleted", FLAG_OPS, (), False),
    ("noChildren", FLAG_OPS, (), False),
    ("unfiled", FLAG_OPS, (), False),
    ("retracted", FLAG_OPS, (), False),
    ("publications", FLAG_OPS, (), False),
    ("feed", FLAG_OPS, (), False),
    ("includeParentsAndChildren", FLAG_OPS, (), False),
    ("includeParents", FLAG_OPS, (), False),
    ("includeChildren", FLAG_OPS, (), False),
    ("recursive", FLAG_OPS, (), False),
    ("joinMode", ("any", "all"), (), False),
    ("quicksearch-titleCreatorYear", STRING_OPS, (), True),
    ("quicksearch-titleCreatorYearNote", STRING_OPS, (), True),
    ("quicksearch-fields", STRING_OPS, (), True),
    ("quicksearch-everything", STRING_OPS, (), True),
    ("quicksearch", STRING_OPS, (), True),
    ("groupStart", ("true",), (), False),
    ("groupEnd", ("true",), (), False),
    ("resultLevel", ("item", "attachment", "note", "annotation"), (), False),
    ("collectionID", ("is", "isNot"), (), True),
    ("savedSearchID", ("is", "isNot"), (), True),
    ("collection", ("is", "isNot"), (), False),
    ("savedSearch", ("is", "isNot"), (), False),
    ("dateAdded", DATE_OPS, (), False),
    ("dateModified", DATE_OPS, (), False),
    ("lastRead", DATE_OPS, (), False),
    ("itemTypeID", ("is", "isNot"), (), False),
    ("itemType", ("is", "isNot"), (), False),
    ("fileTypeID", ("is", "isNot"), (), False),
    ("attachmentStorageType", ("is", "isNot"), (), False),
    ("tagID", ("is", "isNot"), (), False),
    ("tag", STRING_OPS, (), False),
    ("numTags", COUNT_OPS, (), False),
    ("numNotes", COUNT_OPS, (), False),
    ("numAttachments", COUNT_OPS, (), False),
    ("numAnnotations", COUNT_OPS, (), False),
    ("note", ("contains", "doesNotContain"), (), False),
    ("creator", CREATOR_OPS, (), False),
    ("lastName", STRING_OPS, (), False),
    ("author", CREATOR_OPS, (), False),
    ("editor", CREATOR_OPS, (), False),
    ("bookAuthor", CREATOR_OPS, (), False),
    ("field", ("is", "isNot", "contains", "doesNotContain", "beginsWith", "isEmpty", "isNotEmpty"),
     "FIELD_ALIASES", False),
    ("anyField", ("is", "isNot", "contains", "doesNotContain", "beginsWith"), (), False),
    ("titleCreatorYear", ("is", "isNot", "contains", "doesNotContain", "beginsWith"), (), False),
    ("datefield", ("is", "isNot", "isBefore", "isAfter", "isInTheLast", "isEmpty", "isNotEmpty"),
     ("accessDate", "date", "dateDue", "accepted"), False),
    ("year", STRING_OPS, (), False),
    ("numberfield", ("is", "isNot", "contains", "doesNotContain", "isLessThan", "isGreaterThan",
                     "isEmpty", "isNotEmpty"),
     ("pages", "numPages", "numberOfVolumes", "section", "seriesNumber", "issue"), False),
    ("libraryID", ("is", "isNot"), (), True),
    ("key", ("is", "isNot", "beginsWith"), (), True),
    ("itemID", ("is", "isNot"), (), True),
    ("annotationText", ("contains", "doesNotContain"), (), False),
    ("annotationComment", ("contains", "doesNotContain"), (), False),
    ("annotationType", ("is", "isNot"), (), False),
    ("annotationColor", ("is", "isNot"), (), False),
    ("annotationAuthor", ("is", "isNot"), (), False),
    ("fulltextContent", ("contains", "doesNotContain"), (), False),
    ("tempTable", ("is",), (), False),
]

_FIELD_ALIAS_EXCLUDED = {"accessDate", "date", "pages", "section", "seriesNumber", "issue"}


def _conditions(field_names, has_nsf_reviewer=False):
    table = {}
    for name, ops, aliases, no_load in CONDITIONS:
        entry = {"name": name, "operators": set(ops), "noLoad": no_load}
        table[name] = entry
        if aliases == "FIELD_ALIASES":
            aliases = [f for f in field_names if f not in _FIELD_ALIAS_EXCLUDED]
        for alias in aliases:
            if alias in ("dateDue", "accepted") and not has_nsf_reviewer:
                continue
            table[alias] = entry
        table[name] = entry
    return table


def parse_condition(condition: str):
    """Split `name/mode` into (name, mode or False).

    Basis: `chrome/content/zotero/xpcom/data/searchConditions.js#parseCondition`.
    """
    pos = condition.find("/")
    if pos != -1:
        return condition[:pos], condition[pos + 1:]
    return condition, False


def condition_allows(condition: str, operator, field_names, has_nsf_reviewer: bool = False) -> bool:
    """True when the app accepts `operator` for `condition` (`name` or `name/mode`).

    `field_names` are the zotero.fieldsCombined `fieldName` values; every field
    name except accessDate, date, pages, section, seriesNumber, issue is an
    alias of `field`; date fields alias `datefield`, number fields
    `numberfield` (a name aliased twice takes the later condition);
    `dateDue`/`accepted` only when the custom `nsfReviewer` type exists. An
    unknown condition is refused (the app throws "Invalid condition").

    Basis: `chrome/content/zotero/xpcom/data/searchConditions.js#init`,
    `#hasOperator`; `chrome/content/zotero/xpcom/data/search.js#addCondition`.
    """
    name, _mode = parse_condition(condition)
    table = _conditions(field_names, has_nsf_reviewer)
    entry = table.get(name)
    if entry is None:
        return False
    if not operator and not entry["operators"]:
        return True
    return operator in entry["operators"]


def is_loadable(condition: str, field_names, has_nsf_reviewer: bool = False) -> bool:
    """False for stored conditions the app skips when loading a saved search.

    Basis: `chrome/content/zotero/xpcom/data/searches.js#_loadConditions`
    ("Invalid saved search condition … -- skipping"); `childNote` is loadable
    (read as `note`).
    """
    name, _mode = parse_condition(condition)
    if name == "childNote":
        return True
    entry = _conditions(field_names, has_nsf_reviewer).get(name)
    return entry is not None and not entry["noLoad"]
