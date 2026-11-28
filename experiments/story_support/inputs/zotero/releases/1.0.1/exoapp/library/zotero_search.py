"""Saved-search condition checks of Zotero 1.0.1 (zotero.savedSearchConditions).

Basis: chrome/content/zotero/xpcom/search.js#Zotero.SearchConditions (_init, hasOperator,
parseCondition, parseSearchString), #Zotero.Search.prototype.addCondition, #updateCondition,
#save. Standard library only.
"""

import re

_TRUE_FALSE = {"true", "false"}

# name -> allowed operators (None: the condition takes no operator)
_CONDITIONS = {
    "noChildren": _TRUE_FALSE,
    "includeParentsAndChildren": _TRUE_FALSE,
    "includeParents": _TRUE_FALSE,
    "includeChildren": _TRUE_FALSE,
    "recursive": _TRUE_FALSE,
    "joinMode": {"any", "all"},
    "savedSearchID": {"is", "isNot"},
    "quicksearch": {"is", "isNot", "contains", "doesNotContain"},
    "blockStart": None,
    "blockEnd": None,
    "collectionID": {"is", "isNot"},
    "dateAdded": {"is", "isNot", "isBefore", "isAfter", "isInTheLast"},
    "dateModified": {"is", "isNot", "isBefore", "isAfter", "isInTheLast"},
    "itemTypeID": {"is", "isNot"},
    "fileTypeID": {"is", "isNot"},
    "tagID": {"is", "isNot"},
    "tag": {"is", "isNot", "contains", "doesNotContain"},
    "note": {"contains", "doesNotContain"},
    "childNote": {"contains", "doesNotContain"},
    "creator": {"is", "isNot", "contains", "doesNotContain"},
    "field": {"is", "isNot", "contains", "doesNotContain"},
    "datefield": {"is", "isNot", "isBefore", "isAfter", "isInTheLast"},
    "numberfield": {"is", "isNot", "contains", "doesNotContain", "isLessThan", "isGreaterThan"},
    "annotation": {"contains", "doesNotContain"},
    "fulltextWord": {"contains", "doesNotContain"},
    "fulltextContent": {"contains", "doesNotContain"},
}

# fields.fieldName values that are aliases of 'datefield' / 'numberfield'; every other
# fields.fieldName is an alias of 'field' (search.js#_init, aliases query)
_DATE_ALIASES = {"accessDate", "date"}
_NUMBER_ALIASES = {"pages", "section", "seriesNumber", "issue"}


def parse_condition(condition):
    """'condition[/mode]' → (condition, mode or False). Basis: SearchConditions.parseCondition."""
    pos = condition.find("/")
    if pos != -1:
        return condition[:pos], condition[pos + 1:]
    return condition, False


def condition_operators(condition, field_names):
    """Allowed operators of a stored condition name, None when it takes none, or raises
    ValueError for an unknown condition (hasOperator throws "Invalid condition").

    `field_names`: the fieldName values of zotero.fields (they are aliases of field/datefield/
    numberfield). Later aliases overwrite earlier names in the JS index, so a field named like
    a condition keeps the field's operators.
    """
    name, _mode = parse_condition(condition)
    if name in field_names:
        if name in _DATE_ALIASES:
            return _CONDITIONS["datefield"]
        if name in _NUMBER_ALIASES:
            return _CONDITIONS["numberfield"]
        return _CONDITIONS["field"]
    if name in _CONDITIONS:
        return _CONDITIONS[name]
    raise ValueError("Invalid condition '%s' in hasOperator()" % name)


def has_operator(condition, operator, field_names):
    """SearchConditions.hasOperator: what Search.addCondition/updateCondition require before
    keeping a condition (they throw otherwise). A condition without operators accepts only an
    empty operator."""
    ops = condition_operators(condition, field_names)
    if not operator and ops is None:
        return True
    return bool(ops) and operator in ops


def stored_condition_row(saved_search_id, search_condition_id, condition, mode, operator,
                         value, required):
    """The savedSearchConditions row Search.save() writes for one condition:
    condition '<name>/<mode>' when there is a mode; operator, value NULL when empty; required 1
    when true else NULL. Basis: search.js#Zotero.Search.prototype.save."""
    return {
        "savedSearchID": saved_search_id,
        "searchConditionID": search_condition_id,
        "condition": condition + "/" + mode if mode else condition,
        "operator": operator if operator else None,
        "value": value if value else None,
        "required": 1 if required else None,
    }


def parse_search_string(s):
    """SearchConditions.parseSearchString: words and "double-quoted phrases" of a quicksearch.

    Returns a list of {'text', 'inQuotes'}. The split keeps quoted phrases (JS split with a
    capturing group) and strips unpaired quotes at word edges.
    """
    pieces = re.split(r"""\s*("[^"]*")\s*|"\s|\s"|^"|"$|'\s|\s'|^'|'$|\s""", s, flags=re.M)
    out = []
    for p in pieces:
        if not p:
            continue
        if p[0] == '"' and p[-1] == '"' and len(p) >= 2:
            out.append({"text": p[1:-1], "inQuotes": True})
        else:
            out.append({"text": p, "inQuotes": False})
    return out
