"""Note logic of Joplin v3.0.14 that the state schema cannot express.

All values are in their stored form (rows of joplin.notes as dicts with the
column names of the table; times are epoch milliseconds as int; booleans are
0/1 ints).
"""

import re
import unicodedata

from ids import CONFLICT_FOLDER_ID, TRASH_FOLDER_ID, ALL_NOTES_FILTER_ID

# ---------------------------------------------------------------------------
# Title and links
# ---------------------------------------------------------------------------

_MD_LINK_RE = re.compile(r'!?\[([^\]]+?)\]\(.+?\)')
_EMPTY_MD_LINK_RE = re.compile(r'!?\[\]\((.+?)\)')
_TITLE_FILTER_RE = re.compile(r'^[# \n\t*`-]*')


def title_from_body(body: str) -> str:
    """Title the app derives from a note body.

    First line of the trimmed body, trimmed, without leading ``#``, spaces,
    tabs, ``*``, backticks and ``-``; Markdown links ``[text](url)`` become
    ``text`` and empty links ``[](url)`` become ``url``; cut to 80 characters.
    Used when a new (provisional) note is saved without a title on mobile.

    Basis: packages/lib/markdownUtils.ts#titleFromBody;
    packages/lib/models/Note.ts#defaultTitleFromBody;
    packages/lib/components/shared/note-screen-shared.ts#saveNoteButton_press.
    JavaScript cuts by UTF-16 units; this cuts by code points (differs only for
    characters outside the Basic Multilingual Plane).
    """
    if not body:
        return ''
    lines = body.strip().split('\n')
    title = lines[0].strip()
    title = _TITLE_FILTER_RE.sub('', title, count=1)
    title = _MD_LINK_RE.sub(r'\1', title)
    title = _EMPTY_MD_LINK_RE.sub(r'\1', title)
    return title[:80]


_RESOURCE_URL_RE = re.compile(r'^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s".*?")$')
_MD_LINKS_RE = re.compile(r'\]\((.*?)\)')
_HTML_LINK_RES = [
    re.compile(r'<img[\s\S]*?src=["\']:/([a-zA-Z0-9]{32})["\'][\s\S]*?>', re.IGNORECASE),
    re.compile(r'<a[\s\S]*?href=["\']:/([a-zA-Z0-9]{32})["\'][\s\S]*?>', re.IGNORECASE),
]


def extract_resource_urls(text: str) -> list:
    """Item links in a note body, as ``[{'itemId': id, 'hash': anchor}]``.

    Markdown links ``](:/<id>)`` or ``](joplin://<id>)`` with an optional
    ``#anchor`` and optional ``"title"``, then HTML ``<img src=":/<id>">`` and
    ``<a href=":/<id>">``. Duplicates are kept, in that order.

    Basis: packages/lib/urlUtils.ts#extractResourceUrls, #parseResourceUrl.
    """
    from urllib.parse import unquote

    output = []
    for m in _MD_LINKS_RE.finditer(text or ''):
        r = _RESOURCE_URL_RE.match(m.group(1))
        if r:
            h = r.group(3).strip()
            if h:
                h = unquote(h[1:])
            output.append({'itemId': r.group(2), 'hash': h})
    for rx in _HTML_LINK_RES:
        for m in rx.finditer(text or ''):
            output.append({'itemId': m.group(1), 'hash': ''})
    return output


def linked_item_ids(body: str) -> list:
    """Ids of the items (notes or resources) a note body links to, unique, in
    first-seen order; empty for a body of 32 characters or fewer.

    Basis: packages/lib/models/Note.ts#linkedItemIds. The caller keeps the ids
    that are rows of joplin.resources to get the note's attachments
    (Note.linkedResourceIds), which is what the note/resource index uses
    (packages/lib/services/ResourceService.ts#setAssociatedResources).
    """
    if not body or len(body) <= 32:
        return []
    seen = []
    for link in extract_resource_urls(body):
        if link['itemId'] not in seen:
            seen.append(link['itemId'])
    return seen


# ---------------------------------------------------------------------------
# To-dos and alarms
# ---------------------------------------------------------------------------

def note_needs_alarm(note: dict, now_ms: int) -> bool:
    """True when the app keeps an alarm for the note.

    ``is_todo`` set, ``todo_completed`` 0, ``todo_due >= now`` and not a
    conflict copy. ``deleted_time`` is not looked at (see questions file, 1).

    Basis: packages/lib/models/Note.ts#needAlarm.
    """
    return bool(note.get('is_todo')) and not note.get('todo_completed') \
        and (note.get('todo_due') or 0) >= now_ms and not note.get('is_conflict')


def due_notes(notes: list, now_ms: int) -> list:
    """Notes whose alarm the app (re)schedules at start: to-dos, not completed,
    not conflicts, due strictly after now. Trashed notes are not excluded.

    Basis: packages/lib/models/Note.ts#dueNotes;
    packages/lib/services/AlarmService.ts#updateAllNotifications.
    """
    return [n for n in notes
            if not n.get('is_conflict') and n.get('is_todo') == 1
            and n.get('todo_completed') == 0 and (n.get('todo_due') or 0) > now_ms]


def make_notification(alarm_id: int, note: dict) -> dict:
    """The notification the app shows for an alarm.

    ``{'id': alarm id, 'noteId', 'date': todo_due (epoch ms), 'title': first 128
    characters of the title, 'body': first 512 characters of the body}``;
    ``body`` is left out when the note body is empty.

    Basis: packages/lib/models/Alarm.ts#makeNotification.
    """
    out = {
        'id': alarm_id,
        'noteId': note['id'],
        'date': note.get('todo_due') or 0,
        'title': (note.get('title') or '')[:128],
    }
    if note.get('body'):
        out['body'] = note['body'][:512]
    return out


def change_note_type(note: dict, new_type: str) -> dict:
    """Switch a note between ``'note'`` and ``'todo'``.

    Unchanged when already of that type; otherwise ``is_todo`` becomes 1/0 and
    ``todo_due`` and ``todo_completed`` are reset to 0.

    Basis: packages/lib/models/Note.ts#changeNoteType, #toggleIsTodo
    (desktop command toggleNoteType, mobile note screen).
    """
    new_is_todo = 1 if new_type == 'todo' else 0
    if int(note.get('is_todo') or 0) == new_is_todo:
        return note
    out = dict(note)
    out['is_todo'] = new_is_todo
    out['todo_due'] = 0
    out['todo_completed'] = 0
    return out


def toggle_todo_completed(todo_completed: int, now_ms: int) -> int:
    """New ``todo_completed``: 0 when it was set, else the current time.

    Basis: packages/lib/models/Note.ts#toggleTodoCompleted;
    packages/app-desktop/gui/NoteListItem/NoteListItem.tsx (checkbox writes
    ``Date.now()`` or 0).
    """
    return 0 if todo_completed else now_ms


def format_coordinates(latitude, longitude, altitude) -> tuple:
    """Stored form of a note location: latitude and longitude with 8 decimals,
    altitude with 4 decimals, 0 for empty values (as text, like JS toFixed).

    Basis: packages/lib/models/Note.ts#filter.
    """
    def fix(v, places):
        return f"{float(v or 0):.{places}f}"
    return fix(latitude, 8), fix(longitude, 8), fix(altitude, 4)


# ---------------------------------------------------------------------------
# Trash display and note lists
# ---------------------------------------------------------------------------

def display_parent_id(item: dict, original_parent) -> str:
    """Folder under which a note or folder is shown.

    Not deleted: its ``parent_id``. Deleted and its parent folder missing or
    not deleted: the Trash folder id. Deleted inside a deleted folder: its
    ``parent_id`` (it is shown inside that folder, within the trash).

    ``original_parent`` is the joplin.folders row with id = item.parent_id, or
    None.

    Basis: packages/lib/services/trash/index.ts#getDisplayParentId.
    """
    if not item.get('deleted_time'):
        return item.get('parent_id', '')
    if not original_parent or not original_parent.get('deleted_time'):
        return TRASH_FOLDER_ID
    return item.get('parent_id', '')


def notes_in_list(notes: list, folders: list, parent_id: str,
                  show_completed_todos: bool = True, item_types=None) -> list:
    """Rows of the note list for a folder, the Trash, the Conflicts folder or
    "All notes", before sorting.

    - Conflicts: ``is_conflict = 1`` and ``deleted_time = 0``; completed to-dos shown.
    - Trash or a deleted folder: ``deleted_time > 0`` whose display parent
      (``display_parent_id``) is the listed folder; completed to-dos shown.
    - Otherwise ``is_conflict = 0`` and ``deleted_time = 0`` and, unless
      listing All notes, ``parent_id`` = the folder.
    - ``show_completed_todos`` false hides rows with ``todo_completed > 0``.
    - ``item_types`` (``['note']`` or ``['todo']``) keeps only that kind.

    Basis: packages/lib/models/Note.ts#previews (without the SQL ordering;
    use ``sort_notes`` for that).
    """
    by_id = {f['id']: f for f in folders}
    parent = by_id.get(parent_id)
    within_trash = parent_id == TRASH_FOLDER_ID or bool(parent and parent.get('deleted_time'))
    if parent_id == CONFLICT_FOLDER_ID or within_trash:
        show_completed_todos = True

    out = []
    for n in notes:
        if parent_id == CONFLICT_FOLDER_ID:
            if not (n.get('is_conflict') == 1 and not n.get('deleted_time')):
                continue
        elif within_trash:
            if not (n.get('deleted_time') or 0) > 0:
                continue
        else:
            if n.get('is_conflict') or n.get('deleted_time'):
                continue
            if parent_id and parent_id != ALL_NOTES_FILTER_ID and n.get('parent_id') != parent_id:
                continue
        if not show_completed_todos and (n.get('todo_completed') or 0) > 0:
            continue
        if item_types:
            if 'note' not in item_types and not n.get('is_todo'):
                continue
            if 'note' in item_types and 'todo' not in item_types and n.get('is_todo'):
                continue
        if within_trash:
            if display_parent_id(n, by_id.get(n.get('parent_id'))) != parent_id:
                continue
        out.append(n)
    return out


def _collator_key(s: str):
    """Approximation of ``Intl.Collator(locale, {numeric: true, sensitivity:
    'accent'})``: case-insensitive, accent-sensitive, digit runs compared as
    numbers. Basis: packages/lib/models/utils/getCollator.ts."""
    s = unicodedata.normalize('NFC', (s or '')).casefold()
    parts = re.split(r'(\d+)', s)
    return [(0, int(p), '') if p.isdigit() else (1, 0, p) for p in parts if p != '']


def _cmp(a, b) -> int:
    if a == b:
        return 0
    if a is None or b is None:
        return 1  # JavaScript: neither a < b nor a == b
    return -1 if a < b else 1


def sort_notes(notes: list, orders: list, uncompleted_todos_on_top: bool) -> list:
    """Sort note rows like the note list.

    ``orders`` is a list of ``{'by': column, 'dir': 'ASC'|'DESC'}``. With
    ``uncompleted_todos_on_top``, to-dos with ``todo_completed`` 0 come first.
    Each order compares lower-cased values (titles with the natural collator),
    descending unless ``dir`` is ASC. Ties are broken by user_updated_time,
    user_created_time, lower-cased title, then id, ascending.

    Default orders: ``notes.sortOrder.field`` with ``notes.sortOrder.reverse``
    (DESC when true); "custom order" is ``[{by: order, DESC},
    {by: user_created_time, DESC}]``.

    Basis: packages/lib/models/Note.ts#sortNotes, #customOrderByColumns;
    packages/lib/reducer.ts#stateUtils.notesOrder.
    """
    import functools

    def on_top(n):
        return bool(uncompleted_todos_on_top and n.get('is_todo') and not n.get('todo_completed'))

    def identical(a, b):
        r = _cmp(a.get('user_updated_time'), b.get('user_updated_time'))
        if r:
            return r
        r = _cmp(a.get('user_created_time'), b.get('user_created_time'))
        if r:
            return r
        r = _cmp((a.get('title') or '').lower(), (b.get('title') or '').lower())
        if r:
            return r
        return _cmp(a.get('id'), b.get('id'))

    def compare(a, b):
        if on_top(a) and not on_top(b):
            return -1
        if not on_top(a) and on_top(b):
            return 1
        for o in orders:
            ap, bp = a.get(o['by']), b.get(o['by'])
            if isinstance(ap, str):
                ap = ap.lower()
            if isinstance(bp, str):
                bp = bp.lower()
            r = 0
            if o['by'] == 'title':
                ka, kb = _collator_key(ap), _collator_key(bp)
                r = -1 * _cmp(ka, kb)
            elif ap is not None and bp is not None:
                # JavaScript comparisons with undefined are false: r stays 0.
                if ap < bp:
                    r = 1
                if ap > bp:
                    r = -1
            if o.get('dir') == 'ASC':
                r = -r
            if r != 0:
                return r
        return identical(a, b)

    return sorted(notes, key=functools.cmp_to_key(compare))


CUSTOM_ORDER = [{'by': 'order', 'dir': 'DESC'}, {'by': 'user_created_time', 'dir': 'DESC'}]


def insert_notes_order(folder_notes: list, note_ids: list, index: int,
                       uncompleted_todos_on_top: bool, show_completed_todos: bool,
                       now_ms: int) -> list:
    """New ``order`` values when notes are dropped at ``index`` of a folder list
    sorted in custom order.

    ``folder_notes``: rows of joplin.notes with ``parent_id`` = the folder and
    ``is_conflict`` = 0 (trashed rows included, as in the app's query), with
    id, order, user_created_time, user_updated_time, is_todo, todo_completed,
    title. Returns ``[(note_id, new_order)]`` in write order; the first part
    gives an order to rows whose order is 0 (half the previous order, or
    their user_created_time), and to neighbours when two adjacent rows have the
    same order; the last ``len(note_ids)`` entries are the dropped notes (which
    also move to the folder). Every write keeps user_updated_time and sets
    updated_time to now. Returns [] when the first dropped note is already
    at ``index``.

    Basis: packages/lib/models/Note.ts#insertNotesAt, #updateNoteOrder_.
    """
    if not note_ids:
        return []
    rows = {n['id']: dict(n) for n in folder_notes}
    writes = []

    def sorted_notes():
        ns = [r for r in rows.values() if show_completed_todos or not r.get('todo_completed')]
        return sort_notes(ns, CUSTOM_ORDER, uncompleted_todos_on_top)

    def set_order(nid, o):
        if nid in rows:
            rows[nid]['order'] = o
        writes.append((nid, o))

    notes = sorted_notes()
    for i, n in enumerate(notes):
        if n['id'] == note_ids[0] and index == i:
            return []

    has_set = False
    previous = 0
    for i, n in enumerate(notes):
        if not n.get('order'):
            new_order = previous / 2 if previous else n.get('user_created_time')
            set_order(n['id'], new_order)
            notes[i] = rows[n['id']]
            has_set = True
        previous = notes[i].get('order')
    if has_set:
        notes = sorted_notes()

    relevant = len(notes)
    first_rel = 0
    last_rel = len(notes) - 1
    if uncompleted_todos_on_top:
        def unc(n):
            return not (n.get('todo_completed') or not n.get('is_todo'))
        target = next((n for n in notes if n['id'] == note_ids[0]), None)
        if target is not None:
            tu = unc(target)
            cond = (lambda n: unc(n)) if tu else (lambda n: not unc(n))
            flags = [cond(n) for n in notes]
            relevant = sum(flags)
            first_rel = flags.index(True) if True in flags else -1
            last_rel = (len(flags) - 1 - flags[::-1].index(True)) if True in flags else -1

    default_interval = 60 * 60 * 1000
    if not relevant:
        new_order = now_ms
        interval = default_interval
    elif index > last_rel:
        interval = notes[last_rel]['order'] / (len(note_ids) + 1)
        new_order = notes[last_rel]['order'] - interval
    elif index <= first_rel:
        first = notes[first_rel]['order']
        if first >= now_ms:
            interval = default_interval
            new_order = first + default_interval
        else:
            interval = (now_ms - first) / (len(note_ids) + 1)
            new_order = first + interval * len(note_ids)
    else:
        before = notes[index - 1]
        after = notes[index]
        if before['order'] == after['order']:
            prev = before['order']
            for i in range(index, -1, -1):
                n = notes[i]
                if n['order'] <= prev:
                    o = prev + default_interval
                    set_order(n['id'], o)
                    notes[i] = dict(n, order=o)
                    prev = o
                else:
                    prev = n['order']
            before = notes[index - 1]
            after = notes[index]
        interval = (before['order'] - after['order']) / (len(note_ids) + 1)
        new_order = after['order'] + interval * len(note_ids)

    for nid in note_ids:
        writes.append((nid, new_order))
        new_order -= interval
    return writes


def find_unique_title(title: str, existing_titles, now_ms: int) -> str:
    """Title not used by any note: ``title``, then ``title (1)``, ``title (2)``…;
    from the 100th try the suffix is the current time in ms; fails after 1000.

    Basis: packages/lib/models/BaseItem.ts#findUniqueItemTitle (used by
    Note.duplicate with ``uniqueTitle``, desktop duplicateNote command).
    """
    existing = set(existing_titles)
    counter = 1
    candidate = title
    while True:
        if candidate not in existing:
            return candidate
        candidate = f'{title} ({counter})'
        counter += 1
        if counter >= 100:
            candidate = f'{title} ({now_ms})'
        if counter >= 1000:
            raise ValueError('Cannot find unique title')
