"""Item, collection and items-list logic of Zotero 1.0.0 over the stored tables.

Functions take an sqlite3 connection holding the zotero.* tables with the
app's own table and column names (items, itemData, itemDataValues, creators,
itemCreators, itemNotes, itemNoteTitles, itemAttachments, collections,
collectionItems, tags, itemTags, fulltextWords, fulltextItemWords and the
reference tables itemTypes, fields, itemTypeFields, baseFieldMappings,
creatorTypes, itemTypeCreatorTypes).  Standard library only.  Paths in the
docstrings are relative to the app folder (app/).
"""

import functools
import random

from zotero_text import multipart_to_str, sort_title

NOTE_TYPE_ID = 1
ATTACHMENT_TYPE_ID = 14
LETTER_TYPE_ID = 8
INTERVIEW_TYPE_ID = 10
LINK_MODE_IMPORTED_URL = 1

ITEM_TYPE_LABELS_EN = {
    'note': 'Note', 'attachment': 'Attachment', 'book': 'Book',
    'bookSection': 'Book Section', 'journalArticle': 'Journal Article',
    'magazineArticle': 'Magazine Article', 'newspaperArticle': 'Newspaper Article',
    'thesis': 'Thesis', 'letter': 'Letter', 'manuscript': 'Manuscript',
    'interview': 'Interview', 'film': 'Film', 'artwork': 'Artwork',
    'webpage': 'Web Page', 'report': 'Report', 'bill': 'Bill', 'case': 'Case',
    'hearing': 'Hearing', 'patent': 'Patent', 'statute': 'Statute',
    'email': 'E-mail', 'map': 'Map', 'blogPost': 'Blog Post',
    'instantMessage': 'Instant Message', 'forumPost': 'Forum Post',
    'audioRecording': 'Audio Recording', 'presentation': 'Presentation',
    'videoRecording': 'Video Recording', 'tvBroadcast': 'TV Broadcast',
    'radioBroadcast': 'Radio Broadcast', 'podcast': 'Podcast',
    'computerProgram': 'Computer Program', 'conferencePaper': 'Conference Paper',
    'document': 'Document', 'encyclopediaArticle': 'Encyclopedia Article',
    'dictionaryEntry': 'Dictionary Entry',
}
"""en-US labels (chrome/locale/en-US/zotero/zotero.properties itemTypes.*)."""

PARTICIPANT_STRINGS_EN = {
    'letter': ('Letter to %S', 'Letter to %S and %S', 'Letter to %S, %S, and %S',
               'Letter to %S et al.'),
    'interview': ('Interview by %S', 'Interview by %S and %S',
                  'Interview by %S, %S, and %S', 'Interview by %S et al.'),
}
"""en-US pane.items.<type>.<one|two|three|many>Participant(s) strings."""


# ---------------------------------------------------------------------------
# ids
# ---------------------------------------------------------------------------

def random_id(conn, table, column, max_value=16383, rng=random):
    """A random id not yet used in table.column.

    basis: chrome/content/zotero/xpcom/zotero.js#getRandomID -- ceil(random *
    (max-1)), three tries, then the range is multiplied by 128 before each
    further try.  items, creators, tags, collections and savedSearches use the
    default 16383; itemDataValues uses 2097152.
    """
    top = max_value - 1
    tries = 3
    while True:
        if not tries:
            top = top * 128
        rnd = max(1, int(-(-rng.random() * top // 1)))   # ceil
        exists = conn.execute(
            'SELECT COUNT(*) FROM %s WHERE %s=?' % (table, column), (rnd,)
        ).fetchone()[0]
        tries -= 1
        if not exists:
            return rnd


# ---------------------------------------------------------------------------
# fields
# ---------------------------------------------------------------------------

def _item_type(conn, item_id):
    row = conn.execute('SELECT itemTypeID FROM items WHERE itemID=?',
                       (item_id,)).fetchone()
    return row[0] if row else None


def _field_id(conn, field):
    if isinstance(field, int):
        return field
    row = conn.execute('SELECT fieldID FROM fields WHERE fieldName=?',
                       (field,)).fetchone()
    return row[0] if row else None


def _is_base_field(conn, field_id):
    return conn.execute('SELECT COUNT(*) FROM baseFieldMappings WHERE baseFieldID=?',
                        (field_id,)).fetchone()[0] > 0


def _valid_for_type(conn, field_id, item_type_id):
    return conn.execute('SELECT COUNT(*) FROM itemTypeFields WHERE itemTypeID=? '
                        'AND fieldID=?', (item_type_id, field_id)).fetchone()[0] > 0


def field_id_from_type_and_base(conn, item_type_id, base_field_id):
    """Field of a type that stands for a base field, or None.

    basis: chrome/content/zotero/xpcom/data_access.js#getFieldIDFromTypeAndBase
    and #_loadBaseTypeFields (the mapped field, else the base field itself when
    it is a base field valid for the type).
    """
    row = conn.execute('SELECT fieldID FROM baseFieldMappings WHERE itemTypeID=? '
                       'AND baseFieldID=?', (item_type_id, base_field_id)).fetchone()
    if row:
        return row[0]
    if _is_base_field(conn, base_field_id) and _valid_for_type(conn, base_field_id, item_type_id):
        return base_field_id
    return None


def base_id_from_type_and_field(conn, item_type_id, field_id):
    """Base field of a type's field (the field itself when it is a base field).

    basis: chrome/content/zotero/xpcom/data_access.js#getBaseIDFromTypeAndField
    """
    if _is_base_field(conn, field_id):
        return field_id
    row = conn.execute('SELECT baseFieldID FROM baseFieldMappings WHERE itemTypeID=? '
                       'AND fieldID=?', (item_type_id, field_id)).fetchone()
    return row[0] if row else None


def get_field(conn, item_id, field, unformatted=False, include_base_mapped=False):
    """Item.getField over the stored tables ('' when missing).

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.getField
    -- primary fields from items; notes answer only 'title' (their note
    title); base-mapped lookup when asked; date fields shown without the
    multipart prefix unless unformatted.
    """
    if field in ('itemID', 'itemTypeID', 'dateAdded', 'dateModified'):
        row = conn.execute('SELECT %s FROM items WHERE itemID=?' % field,
                           (item_id,)).fetchone()
        return row[0] if row and row[0] else ''
    if field == 'firstCreator':
        return first_creator(conn, item_id)
    item_type = _item_type(conn, item_id)
    if item_type is None:
        return ''
    if item_type == NOTE_TYPE_ID:
        name = field if not isinstance(field, int) else conn.execute(
            'SELECT fieldName FROM fields WHERE fieldID=?', (field,)).fetchone()[0]
        if name == 'title':
            row = conn.execute('SELECT title FROM itemNoteTitles WHERE itemID=?',
                               (item_id,)).fetchone()
            return row[0] if row and row[0] else ''
        return ''
    fid = None
    base = _field_id(conn, field)
    if include_base_mapped and base is not None:
        fid = field_id_from_type_and_base(conn, item_type, base)
    if not fid:
        fid = base
    if fid is None or not _valid_for_type(conn, fid, item_type):
        return ''
    row = conn.execute('SELECT value FROM itemData NATURAL JOIN itemDataValues '
                       'WHERE itemID=? AND fieldID=?', (item_id, fid)).fetchone()
    value = row[0] if row and row[0] not in (None, '') else ''
    value = '' if value == '' else str(value)
    if not unformatted and is_field_of_base(conn, fid, 14):
        value = multipart_to_str(value)
    return value


def is_field_of_base(conn, field_id, base_field_id):
    """basis: chrome/content/zotero/xpcom/data_access.js#isFieldOfBase"""
    if field_id == base_field_id:
        return True
    return conn.execute('SELECT COUNT(*) FROM baseFieldMappings WHERE baseFieldID=? '
                        'AND fieldID=?', (base_field_id, field_id)).fetchone()[0] > 0


# ---------------------------------------------------------------------------
# creators and titles
# ---------------------------------------------------------------------------

def _creator_names(conn, item_id, where, params):
    return [r[0] for r in conn.execute(
        'SELECT lastName FROM itemCreators IC NATURAL JOIN creators ' + where +
        ' ORDER BY orderIndex', params)]


def first_creator(conn, item_id, and_word='and'):
    """The firstCreator column.

    basis: chrome/content/zotero/xpcom/data_access.js#getFirstCreatorSQL --
    creators of the type's primary role, else editors (3), else contributors
    (2): one → last name, two → "A and B" (localized general.and), more →
    "A et al."; '' when none.
    """
    item_type = _item_type(conn, item_id)
    groups = [
        ('WHERE itemID=? AND creatorTypeID IN (SELECT creatorTypeID FROM '
         'itemTypeCreatorTypes WHERE itemTypeID=? AND primaryField=1)',
         (item_id, item_type)),
        ('WHERE itemID=? AND creatorTypeID IN (3)', (item_id,)),
        ('WHERE itemID=? AND creatorTypeID IN (2)', (item_id,)),
    ]
    for where, params in groups:
        names = _creator_names(conn, item_id, where, params)
        if not names:
            continue
        if len(names) == 1:
            return names[0] if names[0] is not None else ''
        if len(names) == 2:
            return '%s %s %s' % (names[0], and_word, names[1])
        return '%s et al.' % names[0]
    return ''


def display_title(conn, item_id, include_author_and_date=False):
    """Title shown in the items list (en-US placeholder strings).

    basis: chrome/content/zotero/xpcom/data_access.js#getDisplayTitle -- an
    untitled letter (8) or interview (10) shows "[Letter to X]" /
    "[Interview by X]" from its recipients/interviewers, else "[Letter]"; with
    include_author_and_date the author names and the date are added.
    """
    title = get_field(conn, item_id, 'title', False, True)
    item_type = _item_type(conn, item_id)
    if title or item_type not in (LETTER_TYPE_ID, INTERVIEW_TYPE_ID):
        return title
    type_name = 'letter' if item_type == LETTER_TYPE_ID else 'interview'
    part_role, author_role = (16, 1) if item_type == LETTER_TYPE_ID else (7, 6)
    rows = conn.execute('SELECT lastName, creatorTypeID FROM itemCreators '
                        'NATURAL JOIN creators WHERE itemID=? ORDER BY orderIndex',
                        (item_id,)).fetchall()
    participants = [r[0] for r in rows if r[1] == part_role]
    authors = [r[0] for r in rows if r[1] == author_role]
    parts = []
    if include_author_and_date and authors:
        parts.append(', '.join(authors))
    if participants:
        fmt = PARTICIPANT_STRINGS_EN[type_name][min(len(participants), 4) - 1]
        for name in participants:
            if '%S' not in fmt:
                break
            fmt = fmt.replace('%S', name, 1)
        parts.append(fmt)
    else:
        parts.append(ITEM_TYPE_LABELS_EN[type_name])
    if include_author_and_date:
        d = get_field(conn, item_id, 'date')
        if d:
            parts.append(d)
    return '[' + '; '.join(parts) + ']'


# ---------------------------------------------------------------------------
# type change
# ---------------------------------------------------------------------------

def _fields_not_in_type(conn, item_id, new_type_id):
    old_type = _item_type(conn, item_id)
    return [r[0] for r in conn.execute(
        'SELECT fieldID FROM itemTypeFields WHERE itemTypeID=? AND fieldID IN '
        '(SELECT fieldID FROM itemData WHERE itemID=?) AND fieldID NOT IN '
        '(SELECT fieldID FROM itemTypeFields WHERE itemTypeID=?)',
        (old_type, item_id, new_type_id))]


def type_change_plan(conn, item_id, new_type_id):
    """What changing an item's type does to its fields and creators.

    Returns {'moves': [(old_fieldID, new_fieldID), …], 'deletes': [fieldID, …],
    'creator_resets': [orderIndex, …]} — moved values go to the new field,
    deleted fields lose their itemData row, reset creators get creatorTypeID 2.

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.setType
    """
    old_type = _item_type(conn, item_id)
    moves, deletes = [], []
    if new_type_id != old_type:
        for fid in _fields_not_in_type(conn, item_id, new_type_id):
            base = base_id_from_type_and_field(conn, old_type, fid)
            new_fid = field_id_from_type_and_base(conn, new_type_id, base) if base else None
            if new_fid:
                moves.append((fid, new_fid))
            else:
                deletes.append(fid)
    resets = [r[0] for r in conn.execute(
        'SELECT orderIndex FROM itemCreators WHERE itemID=? AND creatorTypeID NOT IN '
        '(SELECT creatorTypeID FROM itemTypeCreatorTypes WHERE itemTypeID=?) '
        'ORDER BY orderIndex', (item_id, new_type_id))] if new_type_id != old_type else []
    return {'moves': moves, 'deletes': deletes, 'creator_resets': resets}


def fields_lost_on_type_change(conn, item_id, new_type_id):
    """Fields the item pane warns about before a type change (fields that
    cannot be carried over through a base field).

    basis: chrome/content/zotero/xpcom/data_access.js#getFieldsNotInType with
    allowBaseConversion; chrome/content/zotero/itemPane.js#changeTypeTo
    """
    old_type = _item_type(conn, item_id)
    sql = ('SELECT fieldID FROM itemTypeFields WHERE itemTypeID=?1 AND '
           'fieldID IN (SELECT fieldID FROM itemData WHERE itemID=?2) AND '
           'fieldID NOT IN (SELECT fieldID FROM itemTypeFields WHERE itemTypeID=?3)'
           ' AND fieldID NOT IN (SELECT fieldID FROM baseFieldMappings '
           'WHERE itemTypeID=?1 AND baseFieldID IN '
           '(SELECT fieldID FROM itemTypeFields WHERE itemTypeID=?3)) AND '
           'fieldID NOT IN (SELECT baseFieldID FROM baseFieldMappings '
           'WHERE itemTypeID=?3) AND '
           'fieldID NOT IN (SELECT fieldID FROM baseFieldMappings '
           'WHERE itemTypeID=?1 AND baseFieldID IN '
           '(SELECT baseFieldID FROM baseFieldMappings WHERE itemTypeID=?3))')
    return [r[0] for r in conn.execute(sql, (old_type, item_id, new_type_id))]


# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------

def next_collection_order_index(conn, collection_id):
    """orderIndex of an item added to a collection.

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Collection.prototype.addItem
    (IFNULL(MAX(orderIndex)+1, 0))
    """
    return conn.execute('SELECT IFNULL(MAX(orderIndex)+1, 0) FROM collectionItems '
                        'WHERE collectionID=?', (collection_id,)).fetchone()[0]


def collection_descendants(conn, collection_id):
    """IDs of all subcollections at any depth, parents before children.

    basis: chrome/content/zotero/xpcom/data_access.js#getDescendents;
    #hasDescendent; #erase
    """
    out = []
    stack = [collection_id]
    seen = {collection_id}
    while stack:
        cid = stack.pop(0)
        for (child,) in conn.execute('SELECT collectionID FROM collections '
                                     'WHERE parentCollectionID=?', (cid,)):
            if child in seen:
                continue
            seen.add(child)
            out.append(child)
            stack.append(child)
    return out


# ---------------------------------------------------------------------------
# children, snapshots, purge
# ---------------------------------------------------------------------------

def num_children(conn, item_id):
    """Notes plus attachments whose parent is the item (0 for notes and
    attachments).  basis: data_access.js#numChildren, #Zotero.Items._load"""
    if _item_type(conn, item_id) in (NOTE_TYPE_ID, ATTACHMENT_TYPE_ID):
        return 0
    n = conn.execute('SELECT COUNT(*) FROM itemNotes WHERE sourceItemID=?',
                     (item_id,)).fetchone()[0]
    a = conn.execute('SELECT COUNT(*) FROM itemAttachments WHERE sourceItemID=?',
                     (item_id,)).fetchone()[0]
    return n + a


def best_snapshot(conn, item_id):
    """The newest stored snapshot child whose url equals the item's url, or None.

    basis: chrome/content/zotero/xpcom/data_access.js#getBestSnapshot
    """
    url = get_field(conn, item_id, 'url')
    if not url:
        return None
    row = conn.execute(
        'SELECT IA.itemID FROM itemAttachments IA NATURAL JOIN items I '
        'LEFT JOIN itemData ID ON (IA.itemID=ID.itemID AND fieldID=1) '
        'NATURAL JOIN itemDataValues WHERE sourceItemID=? AND linkMode=? AND value=? '
        'ORDER BY dateAdded DESC LIMIT 1',
        (item_id, LINK_MODE_IMPORTED_URL, url)).fetchone()
    return row[0] if row else None


def purge_unused(conn):
    """Clean-up after deleting items from the items list.

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Items.purge
    (Creators.purge, Tags.purge, Fulltext.purgeUnusedWords; itemDataValues
    are not purged).
    """
    conn.execute('DELETE FROM creators WHERE creatorID NOT IN '
                 '(SELECT creatorID FROM itemCreators)')
    conn.execute('DELETE FROM tags WHERE tagID NOT IN (SELECT tagID FROM itemTags)')
    conn.execute('DELETE FROM fulltextWords WHERE wordID NOT IN '
                 '(SELECT wordID FROM fulltextItemWords)')


# ---------------------------------------------------------------------------
# items-list sort
# ---------------------------------------------------------------------------

def _collate_cmp(a, b):
    """nsICollation.compareString(1, a, b): case-insensitive compare
    (approximated with casefold)."""
    a, b = (a or '').casefold(), (b or '').casefold()
    return (a > b) - (a < b)


def sort_items(conn, item_ids, column='title', direction='descending', and_word='and'):
    """Order of rows in the items list.

    `column` is the sorted column's name (title, firstCreator, type, date,
    year, publisher, language, callNumber, repository, rights, dateAdded,
    dateModified, numChildren); `direction` is its sortDirection attribute,
    where 'descending' (also used when none is set) means A→Z.

    basis: chrome/content/zotero/xpcom/itemTreeView.js#sort, #getSortField,
    #getSortDirection -- ties broken by firstCreator, then the multipart date,
    then dateModified; empty values sort last in A→Z except for title;
    letters/interviews sort by their display title; titles use sort_title.
    """
    if column == 'year':
        column = 'date'
    cache = {}

    def field(item_id):
        if item_id in cache:
            return cache[item_id]
        if column == 'title':
            if _item_type(conn, item_id) in (LETTER_TYPE_ID, INTERVIEW_TYPE_ID):
                v = display_title(conn, item_id)
            else:
                v = get_field(conn, item_id, 'title', False, True)
            v = sort_title(v)
        elif column == 'firstCreator':
            v = first_creator(conn, item_id, and_word)
        else:
            v = get_field(conn, item_id, column, column == 'date', True)
        cache[item_id] = v
        return v

    def type_label(item_id):
        name = conn.execute('SELECT typeName FROM itemTypes WHERE itemTypeID=?',
                            (_item_type(conn, item_id),)).fetchone()
        name = name[0] if name else ''
        return ITEM_TYPE_LABELS_EN.get(name, name)

    def row_sort(a, b):
        if column == 'type':
            ta, tb = type_label(a), type_label(b)
            cmp = -1 if ta > tb else (1 if ta < tb else 0)
            if cmp:
                return cmp
        elif column == 'numChildren':
            cmp = num_children(conn, b) - num_children(conn, a)
            if cmp:
                return cmp
        else:
            fa, fb = field(a), field(b)
            if column != 'title':
                cmp = -1 if (fa == '' and fb != '') else (1 if (fa != '' and fb == '') else 0)
                if cmp:
                    return cmp
            cmp = _collate_cmp(fb, fa)
            if cmp:
                return cmp
        if column != 'firstCreator':
            fa, fb = first_creator(conn, a, and_word), first_creator(conn, b, and_word)
            cmp = -1 if (fa == '' and fb != '') else (1 if (fa != '' and fb == '') else 0)
            if cmp:
                return cmp
            cmp = _collate_cmp(fb, fa)
            if cmp:
                return cmp
        if column != 'date':
            fa = get_field(conn, a, 'date', True, True)
            fb = get_field(conn, b, 'date', True, True)
            cmp = -1 if (fa == '' and fb != '') else (1 if (fa != '' and fb == '') else 0)
            if cmp:
                return cmp
            cmp = -1 if fa > fb else (1 if fa < fb else 0)
            if cmp:
                return cmp
        fa = get_field(conn, a, 'dateModified')
        fb = get_field(conn, b, 'dateModified')
        return -1 if fa > fb else (1 if fa < fb else 0)

    if direction == 'ascending':
        key = functools.cmp_to_key(row_sort)
    else:
        key = functools.cmp_to_key(lambda a, b: -row_sort(a, b))
    return sorted(item_ids, key=key)
