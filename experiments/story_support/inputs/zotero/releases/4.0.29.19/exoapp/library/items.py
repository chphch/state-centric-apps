"""Item logic of Zotero 4.0.29.19 over stored rows.

Standard library only. System data (type fields, base-field mappings,
creator types) is passed in as read from the stored system tables
zotero.itemTypeFields, zotero.baseFieldMappings, zotero.itemTypeCreatorTypes.
"""

import re

try:
    from . import dates
except ImportError:  # pragma: no cover - flat import
    import dates

TYPE_NOTE, TYPE_BOOK, TYPE_BOOK_SECTION, TYPE_ATTACHMENT = 1, 2, 3, 14
FIELD_TITLE, FIELD_BOOK_TITLE, FIELD_SHORT_TITLE = 110, 115, 116
CREATOR_CONTRIBUTOR, CREATOR_EDITOR = 2, 3
#: fieldIDs whose stored value is a multipart date (date and its type fields, filingDate).
MULTIPART_FIELD_IDS = (14, 52, 96, 100, 121)


def _join(names, and_word, et_al):
    if not names:
        return None
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return "%s %s %s" % (names[0], and_word, names[1])
    return "%s %s" % (names[0], et_al)


def first_creator(creators, primary_type_ids, and_word="and", et_al="et al."):
    """Creator column text of an item: last names of creators whose type is
    primary for the item type (itemTypeCreatorTypes.primaryField=1), else of
    editors (3), else of contributors (2): "A", "A and B" or "A et al.";
    '' when none. `creators` are dicts {'lastName', 'creatorTypeID',
    'orderIndex'}; `primary_type_ids` the item type's primary creatorTypeIDs.
    `and_word`/`et_al` are the locale strings general.and / general.etAl.

    basis: chrome/content/zotero/xpcom/data/items.js#getFirstCreatorSQL
    """
    ordered = sorted(creators, key=lambda c: c["orderIndex"])
    for test in (lambda c: c["creatorTypeID"] in primary_type_ids,
                 lambda c: c["creatorTypeID"] == CREATOR_EDITOR,
                 lambda c: c["creatorTypeID"] == CREATOR_CONTRIBUTOR):
        joined = _join([c["lastName"] for c in ordered if test(c)], and_word, et_al)
        if joined is not None:
            return joined
    return ""


def sort_title(title):
    """Title used to sort notes and items: a leading [, ' or " (and a
    matching trailing one) is dropped.

    basis: chrome/content/zotero/xpcom/data/items.js#getSortTitle
    """
    if not title:
        return ""
    if isinstance(title, (int, float)):
        return str(title)
    return re.sub(r"^[\['\"](.*)['\"\]]?$", r"\1", title)


def type_field_for_base(item_type_id, field_id, type_fields, base_mappings):
    """The field an item of `item_type_id` stores a value written to
    `field_id` in: the type's own field for that base field (e.g. 'publisher'
    → 'label' for audioRecording), else `field_id` itself.
    `type_fields` maps itemTypeID → set of fieldIDs; `base_mappings` is a
    list of (itemTypeID, baseFieldID, fieldID).

    basis: chrome/content/zotero/xpcom/data/item.js#setField;
    chrome/content/zotero/xpcom/data/itemFields.js#getFieldIDFromTypeAndBase, #_loadBaseTypeFields
    """
    for t, base, f in base_mappings:
        if t == item_type_id and base == field_id:
            return f
    return field_id


def _base_of(item_type_id, field_id, base_mappings):
    bases = {b for _, b, _ in base_mappings}
    if field_id in bases:
        return field_id
    for t, b, f in base_mappings:
        if t == item_type_id and f == field_id:
            return b
    return None


def _field_of_base(item_type_id, base_id, type_fields, base_mappings):
    for t, b, f in base_mappings:
        if t == item_type_id and b == base_id:
            return f
    bases = {b for _, b, _ in base_mappings}
    if base_id in bases and base_id in type_fields.get(item_type_id, ()):
        return base_id
    return None


def change_item_type_fields(fields, old_type, new_type, type_fields, base_mappings,
                            today=None, locale="en-US"):
    """itemData of an item after its type changes (fieldID → stored value).

    Fields with a value that the new type lacks are dropped, but their value
    moves to the new type's field for the same base field; bookSection→book
    moves bookTitle to title when there is no title and drops shortTitle;
    book→bookSection moves title to bookTitle and drops shortTitle. Moved
    date values are re-stored as multipart from their user part.

    basis: chrome/content/zotero/xpcom/data/item.js#setType, #getFieldsNotInType
    """
    data = {f: v for f, v in fields.items() if v}
    valid = type_fields.get(new_type, set())
    shown = lambda f: dates.multipart_to_str(data[f]) if f in MULTIPART_FIELD_IDS else data[f]
    copied = []
    obsolete = [f for f in data if f not in valid]
    if obsolete:
        if old_type == TYPE_BOOK_SECTION and new_type == TYPE_BOOK:
            if data.get(FIELD_BOOK_TITLE) and not data.get(FIELD_TITLE):
                copied.append((FIELD_TITLE, data[FIELD_BOOK_TITLE]))
                data.pop(FIELD_SHORT_TITLE, None)
        for f in obsolete:
            if f not in data:
                continue
            base = _base_of(old_type, f, base_mappings)
            if base:
                nf = _field_of_base(new_type, base, type_fields, base_mappings)
                if nf:
                    copied.append((nf, shown(f)))
            data.pop(f)
    if old_type == TYPE_BOOK and new_type == TYPE_BOOK_SECTION:
        if data.get(FIELD_TITLE):
            copied.append((FIELD_BOOK_TITLE, data.pop(FIELD_TITLE)))
        data.pop(FIELD_SHORT_TITLE, None)
    for f in list(data):
        copied.append((f, shown(f)))
    out = {}
    for f, v in copied:
        if f in MULTIPART_FIELD_IDS and v and not dates.is_multipart(v):
            v = dates.str_to_multipart(v, today=today, locale=locale)
        out[f] = v
    return out


def change_item_type_creators(creators, old_type, new_type, allowed, primary):
    """itemCreators of an item after its type changes: [] when the new type
    has no creator types; otherwise each creator whose type is not allowed for
    the new type gets the new type's primary type if it had the old type's
    primary type (the choice then sticks for later creators, as in the app),
    else contributor (2) — and setCreator turns a still-invalid type into the
    new primary type. `creators` are dicts with 'creatorTypeID' in order;
    `allowed` maps itemTypeID → set of creatorTypeIDs; `primary` maps
    itemTypeID → primary creatorTypeID.

    basis: chrome/content/zotero/xpcom/data/item.js#setType (creators), #setCreator, #removeCreator
    """
    ok = allowed.get(new_type, set())
    if not ok:
        return []
    out, new_primary = [], None
    for c in creators:
        c = dict(c)
        if c["creatorTypeID"] not in ok:
            if primary.get(old_type) == c["creatorTypeID"]:
                new_primary = primary.get(new_type)
            target = new_primary or CREATOR_CONTRIBUTOR
            if target not in ok:
                target = primary.get(new_type)
            c["creatorTypeID"] = target
        out.append(c)
    return out


def valid_creator_type(creator_type_id, item_type_id, allowed, primary):
    """Creator type actually stored by setCreator: 1 (author) when none is
    given, the item type's primary type when the given one is not valid for
    the item type.

    basis: chrome/content/zotero/xpcom/data/item.js#setCreator
    """
    ct = creator_type_id or 1
    if ct not in allowed.get(item_type_id, set()):
        ct = primary.get(item_type_id)
    return ct


def library_uri(library_id, user_id=None, local_user_key=None, group_id=None):
    """Base URI of a library as used in relations: personal library
    http://zotero.org/users/<userID> (or users/local/<localUserKey> before
    the first sync), group http://zotero.org/groups/<groupID>.

    basis: chrome/content/zotero/xpcom/uri.js#getCurrentUserURI, #getLibraryURI, #getLibraryPath
    """
    if library_id:
        return "http://zotero.org/groups/%s" % group_id
    if user_id:
        return "http://zotero.org/users/%s" % user_id
    return "http://zotero.org/users/local/%s" % local_user_key


def item_uri(library_id, key, user_id=None, local_user_key=None, group_id=None):
    """URI of an item (subject/object of zotero.relations).

    basis: chrome/content/zotero/xpcom/uri.js#getItemURI
    """
    return library_uri(library_id, user_id, local_user_key, group_id) + "/items/" + key


def collection_uri(library_id, key, user_id=None, local_user_key=None, group_id=None):
    """URI of a collection.

    basis: chrome/content/zotero/xpcom/uri.js#getCollectionURI
    """
    return library_uri(library_id, user_id, local_user_key, group_id) + "/collections/" + key


def relation_library_id(library_id, account_library_id, local_user_key):
    """relations.libraryID written by Relations.add: the given library, else
    settings account/libraryID, else "local/<localUserKey>".

    basis: chrome/content/zotero/xpcom/data/relations.js#add
    """
    if library_id:
        return library_id
    if account_library_id:
        return int(account_library_id)
    return "local/" + local_user_key


def file_base_name_from_item(first_creator_text, date_value, title, format_string):
    """File name (without extension) for "Rename File from Parent Metadata":
    pref attachmentRenameFormatString with %c the parent's firstCreator,
    %y the year of its date (multipart SQL part, '' for 0000) and %t its
    title (base-mapped); '{…}' around a marker is dropped when the value is
    empty, '{N}' after a marker cuts the value to N characters; the result
    goes through text.get_valid_file_name. The caller appends the old file's
    extension, renames the file (`files.rename_attachment_file`) and sets
    the attachment title to the new name.

    basis: chrome/content/zotero/xpcom/attachments.js#getFileBaseNameFromItem;
    chrome/content/zotero/zoteroPane.js#renameSelectedAttachmentsFromParents
    """
    try:
        from . import text as _text
    except ImportError:  # pragma: no cover
        import text as _text
    year = ""
    if date_value:
        year = dates.multipart_to_sql(date_value)[:4]
        if year == "0000":
            year = ""
    s = format_string
    for marker, value in (("%c", "" + (first_creator_text or "")), ("%y", year), ("%t", "" + (title or ""))):
        rx = re.compile(r"\{?([^%{}]*)" + marker + r"(\{[0-9]+\})?([^%{}]*)\}?")
        if not value and rx.search(s):
            s = rx.sub("", s, count=1)
            continue

        def f(m, value=value):
            n = re.sub(r"[^0-9]+", "", m.group(2)) if m.group(2) else ""
            return m.group(1) + (value[:int(n)] if n else value) + m.group(3)
        s = rx.sub(f, s, count=1)
    return _text.get_valid_file_name(s)


def ordered_child_notes(notes, chronological):
    """Child note ids in display order: by items.dateAdded when pref
    sortNotesChronologically, else by sort_title(title) (case-insensitive
    approximation of the locale collation). `notes` are dicts
    {'itemID', 'title', 'dateAdded'}.

    basis: chrome/content/zotero/xpcom/data/item.js#getNotes
    """
    if chronological:
        return [n["itemID"] for n in sorted(notes, key=lambda n: n["dateAdded"])]
    return [n["itemID"] for n in sorted(notes, key=lambda n: sort_title(n["title"]).lower())]
