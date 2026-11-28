"""Item logic of Zotero 1.0.1 that the state schema's changes and rules need, over stored values.

Rows are passed as plain dicts/tuples with the column names of the schema (zotero.items,
zotero.itemData joined to zotero.itemDataValues, zotero.itemCreators joined to zotero.creators,
zotero.itemTypeFields, zotero.baseFieldMappings, zotero.itemTypeCreatorTypes).
Standard library only.
"""

import math
import random
import re

from zotero_dates import (is_multipart, multipart_to_sql, multipart_to_str,
                          str_to_multipart)

# Constant ids from system.sql
NOTE_TYPE_ID = 1
ATTACHMENT_TYPE_ID = 14
LETTER_TYPE_ID = 8
INTERVIEW_TYPE_ID = 10
CONTRIBUTOR_CREATOR_TYPE_ID = 2
AUTHOR_CREATOR_TYPE_ID = 1
EDITOR_CREATOR_TYPE_ID = 3
DATE_BASE_FIELD_ID = 14            # 'date'; its type fields: 52 issueDate, 96 dateDecided, 100 dateEnacted
ACCESS_DATE_FIELD_ID = 27
TITLE_FIELD_ID = 110
SHORT_TITLE_FIELD_ID = 116
NOTE_TITLE_MAX_LENGTH = 80          # Zotero.Notes.MAX_TITLE_LENGTH


def random_id(existing_ids, max_value=16383, rng=random):
    """A new primary key the way Zotero.getRandomID picks it.

    Draws ceil(random * (max-1)) — i.e. 1 … max-1 — and retries while the id exists; after three
    failed draws the range is multiplied by 128 once (the JS test `!tries` is true only when the
    counter is exactly 0; it then goes negative).
    Used with max 16383 for items, collections, creators, tags, savedSearches, and with
    max 2097152 for itemDataValues.valueID.
    Basis: chrome/content/zotero/xpcom/zotero.js#getRandomID.
    """
    top = max_value - 1
    tries = 3
    while True:
        if tries == 0:
            top = top * 128
        rnd = math.ceil(rng.random() * top)
        tries -= 1
        if rnd not in existing_ids:
            return rnd


def note_to_title(text, max_length=NOTE_TITLE_MAX_LENGTH):
    """itemNoteTitles.title for a note text: the first line of its first 80 characters.

    Basis: xpcom/data_access.js#Zotero.Notes.noteToTitle (JS counts UTF-16 code units; this
    counts code points, which differs only for characters outside the BMP).
    """
    t = (text or "")[:max_length]
    ln = t.find("\n")
    if -1 < ln < max_length:
        t = t[:ln]
    return t


def is_date_field(field_id, base_field_mappings):
    """True for fields whose base field is `date` (14, and the type fields mapped to it).

    Basis: data_access.js#Zotero.ItemFields.isFieldOfBase(fieldID, 'date').
    `base_field_mappings` is an iterable of (itemTypeID, baseFieldID, fieldID).
    """
    if field_id == DATE_BASE_FIELD_ID:
        return True
    return any(b == DATE_BASE_FIELD_ID and f == field_id for _, b, f in base_field_mappings)


def stored_field_value(field_id, value, base_field_mappings, **date_kw):
    """The value Item.setField keeps for a field, before save().

    Date fields not already multipart become multipart (str_to_multipart); other values are
    kept as given. accessDate validity is checked separately (zotero_dates.access_date_accepts).
    Basis: data_access.js#Zotero.Item.prototype.setField.
    """
    if is_date_field(field_id, base_field_mappings) and not is_multipart(value):
        return str_to_multipart(value, **date_kw)
    return value


def stored_value_type(value, is_new_item):
    """How Item.save() binds an itemDataValues.value: 'integer' or 'text'.

    New items always bind text (fields.fieldFormatID is NULL, so ItemFields.isInteger is false).
    Updates bind values matching ^[1-9]+[0-9]*$ as integers (32- or 64-bit) when below
    9223372036800000000, else text. 'CURRENT_TIMESTAMP' for accessDate is evaluated by SQLite
    as the UTC datetime text.
    Basis: data_access.js#Zotero.Item.prototype.save (both branches).
    """
    if is_new_item:
        return "text"
    if re.match(r"^[1-9]+[0-9]*$", str(value)) and int(value) < 9223372036800000000:
        return "integer"
    return "text"


def base_field_of(item_type_id, field_id, base_field_mappings):
    """ItemFields.getBaseIDFromTypeAndField: the field itself if it is a base field, else the
    base field it maps to for this type, else None. Basis: data_access.js#Zotero.ItemFields."""
    base_ids = {b for _, b, _ in base_field_mappings}
    if field_id in base_ids:
        return field_id
    for t, b, f in base_field_mappings:
        if t == item_type_id and f == field_id:
            return b
    return None


def field_for_base(item_type_id, base_field_id, item_type_fields, base_field_mappings):
    """ItemFields.getFieldIDFromTypeAndBase: the type's own field for a base field, the base
    field itself when valid for the type, else None.
    `item_type_fields` is an iterable of (itemTypeID, fieldID)."""
    for t, b, f in base_field_mappings:
        if t == item_type_id and b == base_field_id:
            return f
    base_ids = {b for _, b, _ in base_field_mappings}
    if base_field_id in base_ids and (item_type_id, base_field_id) in set(item_type_fields):
        return base_field_id
    return None


def fields_lost_on_type_change(old_type_id, new_type_id, item_fields, item_type_fields,
                               base_field_mappings):
    """Field ids the item pane lists as deleted before a type change (the confirm dialog).

    Fields of the item, valid for the old type, not valid for the new one, excluding those that
    survive through base fields. Basis: data_access.js#getFieldsNotInType(itemTypeID, true),
    itemPane.js#changeTypeTo.
    """
    itf = set(item_type_fields)
    new_valid = {f for t, f in itf if t == new_type_id}
    # SELECT baseFieldID FROM baseFieldMappings WHERE itemTypeID=new
    new_bases = {b for t, b, _ in base_field_mappings if t == new_type_id}
    # type-specific fields of the old type whose base field is valid for the new type
    old_to_valid_base = {f for t, b, f in base_field_mappings
                         if t == old_type_id and b in new_valid}
    # type-specific fields of the old type whose base field has a type field in the new type
    old_to_new_base = {f for t, b, f in base_field_mappings
                       if t == old_type_id and b in new_bases}
    lost = []
    for f in item_fields:
        if (old_type_id, f) not in itf or f in new_valid:
            continue
        if f in old_to_valid_base or f in new_bases or f in old_to_new_base:
            continue
        lost.append(f)
    return lost


def change_item_type(old_type_id, new_type_id, item_fields, creators, item_type_fields,
                     base_field_mappings, item_type_creator_types, **date_kw):
    """The item's fields and creators after Item.setType(new) + save().

    `item_fields`: {fieldID: stored value}; `creators`: list of dicts with creatorTypeID (and
    other keys kept); `item_type_creator_types`: iterable of (itemTypeID, creatorTypeID).
    Returns (new_fields, new_creators).
    Fields not valid for the new type move to the new type's field for the same base field
    (e.g. publisher → label), otherwise they are dropped; date values are re-derived from their
    text (getField returns the text, setField re-runs str_to_multipart); creators whose type is
    not allowed for the new item type become contributor (2).
    Basis: data_access.js#Zotero.Item.prototype.setType, #getField, #setField.
    """
    if old_type_id == new_type_id:
        return dict(item_fields), [dict(c) for c in creators]
    itf = set(item_type_fields)
    new_valid = {f for t, f in itf if t == new_type_id}

    def readback(fid, v):
        return multipart_to_str(v) if is_date_field(fid, base_field_mappings) else v

    new_fields = {}
    for fid, v in item_fields.items():
        if not v:
            continue
        if (old_type_id, fid) in itf and fid not in new_valid:
            base = base_field_of(old_type_id, fid, base_field_mappings)
            if base:
                nf = field_for_base(new_type_id, base, itf, base_field_mappings)
                if nf:
                    new_fields[nf] = stored_field_value(nf, readback(fid, v),
                                                        base_field_mappings, **date_kw)
        elif fid in new_valid:
            new_fields[fid] = stored_field_value(fid, readback(fid, v),
                                                 base_field_mappings, **date_kw)
    allowed = {c for t, c in item_type_creator_types if t == new_type_id}
    new_creators = []
    for c in creators:
        c = dict(c)
        if c["creatorTypeID"] not in allowed:
            c["creatorTypeID"] = CONTRIBUTOR_CREATOR_TYPE_ID
        new_creators.append(c)
    return new_fields, new_creators


def first_creator(item_type_id, creators, item_type_creator_types, localized_and="and"):
    """The firstCreator column shown and sorted in the items list.

    `creators`: list of dicts with lastName, creatorTypeID, orderIndex for one item;
    `item_type_creator_types`: iterable of (itemTypeID, creatorTypeID, primaryField).
    First the creators of the type's primary creator type, then editors (3), then contributors
    (2): one → its last name; two → "A and B" (localized 'general.and'); more → "A et al.";
    none of any → None.
    Basis: data_access.js#Zotero.Items.getFirstCreatorSQL.
    """
    primary = {c for t, c, p in item_type_creator_types if t == item_type_id and p == 1}
    ordered = sorted(creators, key=lambda c: c["orderIndex"])
    for group in (
        [c for c in ordered if c["creatorTypeID"] in primary],
        [c for c in ordered if c["creatorTypeID"] == EDITOR_CREATOR_TYPE_ID],
        [c for c in ordered if c["creatorTypeID"] == CONTRIBUTOR_CREATOR_TYPE_ID],
    ):
        if len(group) == 1:
            return group[0]["lastName"]
        if len(group) == 2:
            return group[0]["lastName"] + " " + localized_and + " " + group[1]["lastName"]
        if len(group) > 2:
            return group[0]["lastName"] + " et al."
    return None


def sort_title(title):
    """Zotero.Items.getSortTitle: drops one leading [, ' or " (the greedy (.*) keeps any
    closing bracket). Basis: data_access.js#Zotero.Items.getSortTitle."""
    return re.sub(r"^[\[\'\"](.*)[\'\"\]]?$", r"\1", title or "", count=1)


_PARTICIPANT_STRINGS_EN = {
    LETTER_TYPE_ID: ("Letter", ["Letter to %s", "Letter to %s and %s",
                                "Letter to %s, %s, and %s", "Letter to %s et al."]),
    INTERVIEW_TYPE_ID: ("Interview", ["Interview by %s", "Interview by %s and %s",
                                      "Interview by %s, %s, and %s", "Interview by %s et al."]),
}


def display_title(item_type_id, title, creators, include_author_and_date=False, date_text="",
                  strings=None):
    """Item.getDisplayTitle: the title, or for untitled letters/interviews a bracketed
    placeholder such as "[Letter to Thoreau]".

    `creators`: dicts with lastName, creatorTypeID in order; `date_text` is the date field's text;
    `strings` overrides the en-US strings (pane.items.<type>.*Participants, itemTypes.<type>).
    Basis: data_access.js#Zotero.Item.prototype.getDisplayTitle.
    """
    if title or item_type_id not in (LETTER_TYPE_ID, INTERVIEW_TYPE_ID):
        return title
    type_label, forms = (strings or _PARTICIPANT_STRINGS_EN)[item_type_id]
    authors, participants = [], []
    for c in creators:
        ct = c["creatorTypeID"]
        if (item_type_id == LETTER_TYPE_ID and ct == 16) or \
                (item_type_id == INTERVIEW_TYPE_ID and ct == 7):
            participants.append(c["lastName"])
        elif (item_type_id == LETTER_TYPE_ID and ct == 1) or \
                (item_type_id == INTERVIEW_TYPE_ID and ct == 6):
            authors.append(c["lastName"])
    parts = []
    if include_author_and_date and authors:
        parts.append(", ".join(authors))
    if participants:
        n = len(participants)
        form = forms[min(n, 4) - 1]
        args = participants[:form.count("%s")]
        parts.append(form % tuple(args))
    else:
        parts.append(type_label)
    if include_author_and_date and date_text:
        parts.append(date_text)
    return "[" + "; ".join(parts) + "]"


def derived_short_title(title):
    """shortTitle that web translation adds when the translator gave none: the title up to the
    first ':' and then up to and including the first '?' (unless the '?' ends the title).
    Returns None when neither shortens the title.
    Basis: xpcom/translate.js#Zotero.Translate.prototype._itemDone ("create short title").
    """
    if not title:
        return None
    changed = False
    i = title.find(":")
    if i != -1:
        title = title[:i]
        changed = True
    i = title.find("?")
    if i != -1:
        i += 1
        if i != len(title):
            title = title[:i]
            changed = True
    return title if changed else None


CAPITALIZE_SKIP_WORDS = ["but", "or", "yet", "so", "for", "and", "nor", "a", "an", "the", "at",
                         "by", "from", "in", "into", "of", "on", "to", "with", "up", "down"]


def trim_internal(s):
    """Zotero.Utilities.trimInternal: collapse whitespace runs to one space and trim."""
    s = re.sub(r"[\xA0\r\n\s]+", " ", s)
    return s.strip()


def capitalize_title(title, force=False, capitalize_titles_pref=True):
    """Zotero.Utilities.capitalizeTitle: title case, used by the item pane's "Title Case"
    transform (force=True, on the lower-cased text) and by translators (pref capitalizeTitles).
    Basis: xpcom/utilities.js#capitalizeTitle, itemPane.js#textTransform.
    """
    if not capitalize_titles_pref and not force:
        return title
    title = trim_internal(title)
    if not title:
        return ""
    title = title.replace(" : ", ": ")
    words = title.split(" ")
    words[0] = words[0][:1].upper() + words[0][1:]
    if len(words) > 1:
        last = len(words) - 1
        words[last] = words[last][:1].upper() + words[last][1:]
        for i in range(1, last):
            if words[i].lower() not in CAPITALIZE_SKIP_WORDS or \
                    (words[i - 1] and words[i - 1][-1] == ":"):
                words[i] = words[i][:1].upper() + words[i][1:]
            else:
                words[i] = words[i].lower()
    return " ".join(words)


def attachment_file_base_name(first_creator_value, date_value, title, format_string):
    """File base name for a downloaded attachment (pref attachmentRenameFormatString,
    default '{%c - }{%y - }{%t{50}}').

    %c = firstCreator, %y = year of the date field (from its multipart head, '' for 0000),
    %t = title; '{n}' after a marker truncates; a {…} block whose marker has no value is
    removed. As in the code, the whole matched block — braces and literal text included — is
    replaced by the value alone, so the literal separators of a filled block are lost. Then
    / \\ ? * : | " < > . are removed.
    Basis: xpcom/attachments.js#getFileBaseNameFromItem.
    """
    year = ""
    if date_value:
        year = multipart_to_sql(date_value)[:4]
        if year == "0000":
            year = ""
    s = format_string
    for marker, value in (("%c", first_creator_value), ("%y", year), ("%t", title)):
        if not value:
            strip = re.compile(r"\{[^%]*" + marker + r"(\{[0-9]+\})?[^%]*\}")
            if strip.search(s):
                s = strip.sub("", s, count=1)
                continue
        value = value or ""

        def repl(m, value=value):
            chars = re.search(r"\{([0-9]+)\}", m.group(0))
            return value[:int(chars.group(1))] if chars else value

        s = re.sub(r"(\{[^%]*)?" + marker + r"(\{[0-9]+\})?([^%]*\})?", repl, s, count=1)
    return re.sub(r'[/\\?*:|"<>.]', "", s)


def switch_creator_mode(first_name, last_name, single_field):
    """Names a creator gets when the item pane switches its field mode.

    To single field (fieldMode 1): 'first last' becomes the lastName, firstName ''. To two
    fields (fieldMode 0): the last word becomes lastName and everything before it firstName
    (regexp (.*?)[ ]*([^ ]+[ ]*)$), unless the name is one word.
    Returns (firstName, lastName, fieldMode).
    Basis: itemPane.js#switchCreatorMode, #modifyCreator; data_access.js#setCreator.
    """
    first_name = first_name or ""
    last_name = last_name or ""
    if single_field:
        if first_name:
            last_name = first_name + " " + last_name
        return "", last_name, 1
    if last_name:
        m = re.match(r"^(.*?)[ ]*([^ ]+[ ]*)$", last_name)
        if m and m.group(2) and m.group(2) != last_name:
            return m.group(1), m.group(2), 0
    return first_name, last_name, 0


def translator_item_fields(item_type_id, data, field_ids_by_name, item_type_fields,
                           base_field_mappings, translation_type="web"):
    """Fields a translator's item object gives the new item: {fieldID: value}.

    Keys other than creators/seeAlso/note/notes/itemID/attachments/tags that name a field are
    kept when non-empty; a base field is turned into the type's own field (e.g. publisher →
    label); fields not valid for the type are dropped. For web translation, an item with a url
    and no accessDate gets accessDate 'CURRENT_TIMESTAMP'. Values then pass through
    stored_field_value at setField.
    Basis: xpcom/translate.js#Zotero.Translate.prototype._itemDone.
    """
    data = dict(data)
    if translation_type == "web" and data.get("url") and not data.get("accessDate"):
        data["accessDate"] = "CURRENT_TIMESTAMP"
    skip = {"creators", "seeAlso", "note", "notes", "itemID", "attachments", "tags",
            "itemType", "complete"}
    itf = set(item_type_fields)
    base_ids = {b for _, b, _ in base_field_mappings}
    out = {}
    for name, value in data.items():
        if not value or name in skip:
            continue
        fid = field_ids_by_name.get(name)
        if not fid:
            continue
        if fid in base_ids:
            fid = field_for_base(item_type_id, fid, itf, base_field_mappings)
        if fid and (item_type_id, fid) in itf:
            out[fid] = value
    return out


def translator_tag_type(translation_type, tag):
    """Tag type a translator's tag gets: import → 0 (or the tag object's type), web/search →
    automatic 1; tags are added from web translation only when pref automaticTags is on.
    Basis: xpcom/translate.js#_itemDone (tags), #_itemTagsAndSeeAlso."""
    if isinstance(tag, dict):
        if translation_type == "import":
            return tag.get("type") or 0
        return 1
    return 0 if translation_type == "import" else 1


def tag_add_plan(tag, tag_type, existing_types_for_text):
    """What Item.addTag(tag, type) does, given the tagTypes that rows with this text already
    have in zotero.tags (anywhere in the library).

    Returns 'ignore' (empty tag), 'skip' (automatic tag while a user tag with the same text
    exists), 'add_user_remove_automatic' (user tag while an automatic one exists: the automatic
    tag is removed from this item, then the user tag added) or 'add'.
    Raises ValueError for a type other than 0/1.
    Basis: data_access.js#Zotero.Item.prototype.addTag.
    """
    if not tag:
        return "ignore"
    tag_type = tag_type or 0
    if tag_type not in (0, 1):
        raise ValueError("Invalid tag type in Item.addTag()")
    existing = set(existing_types_for_text or [])
    if tag_type == 0 and 1 in existing:
        return "add_user_remove_automatic"
    if tag_type == 1 and 0 in existing:
        return "skip"
    return "add"
