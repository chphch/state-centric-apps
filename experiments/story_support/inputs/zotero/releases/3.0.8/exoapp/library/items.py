"""Item logic of Zotero 3.0.8 that the state schema cannot express as plain rules.

Arguments are rows in their stored form (dicts keyed by the app's column names) taken from
zotero.itemTypeFields, zotero.baseFieldMappings, zotero.itemTypeCreatorTypes, zotero.itemData /
itemDataValues, zotero.itemCreators / creators / creatorData.

Standard library only.
"""
import re as _re

try:
    from . import dates as _dates
    from . import text as _text
except ImportError:  # loaded as plain modules from out/library
    import dates as _dates
    import text as _text

NOTE_TYPE_ID = 1
ATTACHMENT_TYPE_ID = 14
BOOK_TYPE_ID = 2
BOOK_SECTION_TYPE_ID = 3
TITLE_ID, BOOK_TITLE_ID, SHORT_TITLE_ID = 110, 115, 116
CONTRIBUTOR_TYPE_ID, EDITOR_TYPE_ID = 2, 3


def stored_field_value(value):
    """Form of a field value in itemDataValues.value: an INTEGER when the text matches
    ^[1-9]+[0-9]*$ and is below 2^53, otherwise TEXT. Identical values share one row.

    basis: xpcom/db.js#getSQLDataType; data/item.js#save (ItemData)
    """
    s = str(value)
    if _re.match(r"^[1-9]+[0-9]*$", s) and int(s) < 9007199254740992:
        return int(s)
    return s


def base_field_ids(base_field_mappings):
    """Field ids that are base fields (appear as baseFieldID). basis: data/itemFields.js#isBaseField"""
    return {r["baseFieldID"] for r in base_field_mappings}


def field_for_type_and_base(item_type_id, base_field_id, item_type_fields, base_field_mappings):
    """Type-specific field for a base field ('publisher' in audioRecording -> 'label'), the base
    field itself when it is valid for the type, else None.

    basis: data/itemFields.js#_loadBaseTypeFields, #getFieldIDFromTypeAndBase
    """
    for r in base_field_mappings:
        if r["itemTypeID"] == item_type_id and r["baseFieldID"] == base_field_id:
            return r["fieldID"]
    if base_field_id in base_field_ids(base_field_mappings) and base_field_id in item_type_fields.get(item_type_id, ()):
        return base_field_id
    return None


def base_for_type_and_field(item_type_id, field_id, base_field_mappings):
    """Base field of a type-specific field, the field itself if it is a base field, else None.

    basis: data/itemFields.js#getBaseIDFromTypeAndField
    """
    if field_id in base_field_ids(base_field_mappings):
        return field_id
    for r in base_field_mappings:
        if r["itemTypeID"] == item_type_id and r["fieldID"] == field_id:
            return r["baseFieldID"]
    return None


def is_field_of_base(field_id, base_field_id, base_field_mappings):
    """basis: data/itemFields.js#isFieldOfBase"""
    return field_id == base_field_id or any(
        r["baseFieldID"] == base_field_id and r["fieldID"] == field_id for r in base_field_mappings)


def primary_creator_type(item_type_id, item_type_creator_types):
    """basis: data/cachedTypes.js#CreatorTypes.getPrimaryIDForType (itemTypeCreatorTypes.primaryField=1)"""
    for r in item_type_creator_types:
        if r["itemTypeID"] == item_type_id and r["primaryField"]:
            return r["creatorTypeID"]
    return None


def creator_type_for_item(requested_type_id, item_type_id, item_type_creator_types):
    """Creator type the app stores: the requested one (default author=1) if valid for the item
    type, otherwise the item type's primary creator type.

    basis: data/item.js#setCreator
    """
    t = requested_type_id or 1
    valid = {r["creatorTypeID"] for r in item_type_creator_types if r["itemTypeID"] == item_type_id}
    if t in valid:
        return t
    return primary_creator_type(item_type_id, item_type_creator_types)


def change_item_type(old_type_id, new_type_id, fields, creators, item_type_fields,
                     base_field_mappings, item_type_creator_types):
    """New field values and creators after the user changes an item's type.

    `fields`: {fieldID: stored value} of the item (non-empty values only).
    `creators`: list of {'orderIndex', 'creatorID', 'creatorTypeID'} ordered by orderIndex.
    `item_type_fields`: {itemTypeID: set(fieldID)}.
    Returns (new_fields, new_creators, removed_field_ids).

    * fields valid for both types are kept; others are moved to the new type's field of the same
      base field when there is one, and removed otherwise;
    * bookSection -> book: bookTitle becomes title when there is no title (shortTitle removed);
      book -> bookSection: title becomes bookTitle and title and shortTitle are removed;
    * a creator whose type is not valid for the new type gets the new type's primary type if it had
      the old type's primary type, else contributor (2); all creators are removed when the new type
      has no creator types.

    basis: data/item.js#setType, #getFieldsNotInType; bindings/itembox.xml#changeTypeTo
    """
    if old_type_id == new_type_id:
        return dict(fields), [dict(c) for c in creators], []
    new_valid = item_type_fields.get(new_type_id, set())
    obsolete = [f for f, v in fields.items() if v and f not in new_valid]
    copied = []
    removed = []
    if obsolete:
        if old_type_id == BOOK_SECTION_TYPE_ID and new_type_id == BOOK_TYPE_ID:
            if fields.get(BOOK_TITLE_ID) and not fields.get(TITLE_ID):
                copied.append((TITLE_ID, fields[BOOK_TITLE_ID]))
                if fields.get(SHORT_TITLE_ID):
                    removed.append(SHORT_TITLE_ID)
        for old_field in obsolete:
            base = base_for_type_and_field(old_type_id, old_field, base_field_mappings)
            if base:
                nf = field_for_type_and_base(new_type_id, base, item_type_fields, base_field_mappings)
                if nf:
                    copied.append((nf, fields[old_field]))
            removed.append(old_field)
    if old_type_id == BOOK_TYPE_ID and new_type_id == BOOK_SECTION_TYPE_ID:
        if fields.get(TITLE_ID):
            copied.append((BOOK_TITLE_ID, fields[TITLE_ID]))
            removed.append(TITLE_ID)
        if fields.get(SHORT_TITLE_ID):
            removed.append(SHORT_TITLE_ID)
    for f, v in fields.items():
        if v and f not in obsolete and f not in removed:
            copied.append((f, v))
    new_fields = {}
    for f, v in copied:
        if f in new_valid:
            new_fields[f] = v
    valid_ct = {r["creatorTypeID"] for r in item_type_creator_types if r["itemTypeID"] == new_type_id}
    new_creators = []
    if valid_ct:
        old_primary = primary_creator_type(old_type_id, item_type_creator_types)
        new_primary = primary_creator_type(new_type_id, item_type_creator_types)
        for c in creators:
            c = dict(c)
            if c["creatorTypeID"] not in valid_ct:
                target = new_primary if (old_primary == c["creatorTypeID"] and new_primary) else CONTRIBUTOR_TYPE_ID
                c["creatorTypeID"] = target
            new_creators.append(c)
    gone = sorted(set(fields) - set(new_fields))
    return new_fields, new_creators, gone


def first_creator(item_type_id, creators, item_type_creator_types, word_and="and"):
    """The firstCreator shown and sorted in the item list.

    `creators`: list of {'orderIndex', 'creatorTypeID', 'lastName'} of the item.
    Tries creators of the type's primary creator types, then editors (3), then contributors (2):
    1 -> 'Last', 2 -> 'Last1 and Last2' (localized 'and'), more -> 'Last1 et al.'; '' when none
    (the app returns NULL).

    basis: data/items.js#getFirstCreatorSQL
    """
    prim = {r["creatorTypeID"] for r in item_type_creator_types
            if r["itemTypeID"] == item_type_id and r["primaryField"]}
    for match in (lambda c: c["creatorTypeID"] in prim,
                  lambda c: c["creatorTypeID"] == EDITOR_TYPE_ID,
                  lambda c: c["creatorTypeID"] == CONTRIBUTOR_TYPE_ID):
        cs = sorted((c for c in creators if match(c)), key=lambda c: c["orderIndex"])
        if not cs:
            continue
        if len(cs) == 1:
            return cs[0]["lastName"]
        if len(cs) == 2:
            return cs[0]["lastName"] + " " + word_and + " " + cs[1]["lastName"]
        return cs[0]["lastName"] + " et al."
    return None


def file_base_name_from_item(format_string, first_creator_value, date_value, title_value):
    """Base name for renaming an attachment file from its parent item.

    Markers: %c firstCreator, %y year from the multipart date (stored value), %t title; '{…}' blocks
    vanish when their field is empty; '%t{50}' truncates. Result passed through valid_file_name.
    Default format is pref attachmentRenameFormatString '{%c - }{%y - }{%t{50}}'.

    basis: xpcom/attachments.js#getFileBaseNameFromItem
    """
    s = format_string
    year = ""
    if date_value:
        year = _dates.multipart_to_sql(date_value)[:4]
        if year == "0000":
            year = ""
    for marker, value in (("%c", first_creator_value or ""), ("%y", year), ("%t", title_value or "")):
        value = "" if value is None else str(value)
        rx = _re.compile(r"\{?([^%{}]*)" + marker + r"(\{[0-9]+\})?([^%{}]*)\}?")
        if not value:
            if rx.search(s):
                s = rx.sub("", s, count=1)
                continue

        def rep(m, value=value):
            max_chars = _re.sub(r"[^0-9]+", "", m.group(2)) if m.group(2) else ""
            return m.group(1) + (value[: int(max_chars)] if max_chars else value) + m.group(3)

        s = rx.sub(rep, s, count=1)
    return _text.valid_file_name(s)


def best_attachments(parent_url, attachments):
    """Order of a regular item's attachments for 'View PDF/Snapshot': PDFs first, then those whose
    url equals the parent's url, then oldest dateAdded; link mode 3 (links) and trashed ones excluded.

    `attachments`: dicts with itemID, linkMode, mimeType, url, dateAdded, deleted.
    basis: data/item.js#getBestAttachments
    """
    rows = [a for a in attachments if a["linkMode"] != 3 and not a.get("deleted")]
    rows.sort(key=lambda a: (0 if a.get("mimeType") == "application/pdf" else 1,
                             0 if (a.get("url") == parent_url and parent_url is not None) else 1,
                             a["dateAdded"]))
    return [a["itemID"] for a in rows]


def display_title(item_type_id, title, creators, date_str=None, reporter=None, court=None,
                  type_label="", include_author_and_date=False, word_and="and"):
    """Title shown in the item list (letters/interviews without a title get a bracketed label;
    cases append the reporter or build '[court, date, author]').

    `creators`: list of {'creatorTypeID', 'lastName'} in order. `type_label` is the localized item
    type name. Participant labels for letters/interviews use localized strings
    pane.items.<type>.oneParticipant… which this function renders in English.

    basis: data/item.js#getDisplayTitle
    """
    if not title and item_type_id in (8, 10):
        authors, participants = [], []
        for c in creators:
            if (item_type_id == 8 and c["creatorTypeID"] == 16) or (item_type_id == 10 and c["creatorTypeID"] == 7):
                participants.append(c["lastName"])
            elif (item_type_id == 8 and c["creatorTypeID"] == 1) or (item_type_id == 10 and c["creatorTypeID"] == 6):
                authors.append(c["lastName"])
        parts = []
        if include_author_and_date and authors:
            parts.append(", ".join(authors))
        if participants:
            prefix = "Letter to " if item_type_id == 8 else "Interview by "
            if len(participants) == 1:
                parts.append(prefix + participants[0])
            elif len(participants) == 2:
                parts.append(prefix + participants[0] + " and " + participants[1])
            elif len(participants) == 3:
                parts.append(prefix + participants[0] + ", " + participants[1] + ", and " + participants[2])
            else:
                parts.append(prefix + participants[0] + " et al.")
        else:
            parts.append(type_label)
        if include_author_and_date and date_str:
            parts.append(date_str)
        return "[" + "; ".join(parts) + "]"
    if item_type_id == 17:
        if title:
            return title + (" (" + reporter + ")" if reporter else "")
        parts = []
        if court:
            parts.append(court)
        if date_str:
            parts.append(_dates.multipart_to_sql(date_str))
        if creators and creators[0]["creatorTypeID"] == 1:
            parts.append(creators[0]["lastName"])
        return "[" + ", ".join(parts) + "]"
    return title
