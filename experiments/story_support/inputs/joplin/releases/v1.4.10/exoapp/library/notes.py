"""Note logic of Joplin v1.4.10 that the state schema cannot express.

All values are in their stored form: times are epoch milliseconds (int), flags
are 0/1 ints, ids are 32-hex strings. Standard library only.
"""

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

ALL_NOTES_FILTER_ID = "c3176726992c11e9ac940492261af972"
CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"

# --------------------------------------------------------------------------
# Titles
# --------------------------------------------------------------------------

_MD_LINK = re.compile(r"!?\[([^\]]+?)\]\(.+?\)")
_EMPTY_MD_LINK = re.compile(r"!?\[\]\((.+?)\)")
_TITLE_FILTER = re.compile(r"^[# \n\t*`-]*")


def title_from_body(body: str) -> str:
    """Return the automatic title of a note from its body.

    Basis: packages/lib/markdownUtils.ts#titleFromBody (Note.defaultTitle). The
    first line of the trimmed body, without leading '#', space, tab, '*', '`', '-',
    with Markdown links replaced by their text (or by their URL when the text is
    empty), cut to 80 characters. Used by the desktop editor while a new note's
    title has not been typed (packages/app-desktop/gui/NoteEditor/NoteEditor.tsx
    #onFieldChange) and by the mobile save when the note has no title
    (packages/lib/components/shared/note-screen-shared.js#saveNoteButton_press).
    """
    if not body:
        return ""
    lines = body.strip().split("\n")
    title = lines[0].strip()
    title = _TITLE_FILTER.sub("", title, count=1)
    title = _MD_LINK.sub(r"\1", title)
    title = _EMPTY_MD_LINK.sub(r"\1", title)
    return title[:80]


def find_unique_title(title: str, existing_titles: Iterable[str], now_ms: int) -> str:
    """Return the first free title among "T", "T (1)", "T (2)", ...

    Basis: packages/lib/models/BaseItem.js#findUniqueItemTitle as called by
    Note.duplicate (packages/lib/models/Note.js#duplicate) with no parent, so the
    search is over the titles of all notes. From the 100th try the candidate is
    "T (<now ms>)"; at 1000 tries the app throws "Cannot find unique title".
    """
    taken = set(existing_titles)
    counter = 1
    candidate = title
    while True:
        if candidate not in taken:
            return candidate
        candidate = f"{title} ({counter})"
        counter += 1
        if counter >= 100:
            candidate = f"{title} ({now_ms})"
        if counter >= 1000:
            raise ValueError("Cannot find unique title")


# --------------------------------------------------------------------------
# Links to resources and other items
# --------------------------------------------------------------------------

_RESOURCE_URL = re.compile(r"^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s\".*?\")$")
_MD_LINKS = re.compile(r"\]\((.*?)\)")
_HTML_IMG = re.compile(r"<img[\s\S]*?src=[\"']:/([a-zA-Z0-9]{32})[\"'][\s\S]*?>", re.I)
_HTML_A = re.compile(r"<a[\s\S]*?href=[\"']:/([a-zA-Z0-9]{32})[\"'][\s\S]*?>", re.I)


def linked_item_ids(body: str) -> List[str]:
    """Return the ids of the items a note body links to, each once, in order.

    Basis: packages/lib/models/Note.js#linkedItemIds and
    packages/lib/urlUtils.js#extractResourceUrls: bodies of 32 characters or less
    have no links; Markdown links `](:/<id>)` or `](joplin://<id>)` (optionally
    with #hash and "title"), then HTML `<img src=":/<id>">` and `<a href=":/<id>">`.
    """
    if not body or len(body) <= 32:
        return []
    ids: List[str] = []
    for m in _MD_LINKS.finditer(body):
        r = _RESOURCE_URL.match(m.group(1))
        if r:
            ids.append(r.group(2))
    for rx in (_HTML_IMG, _HTML_A):
        for m in rx.finditer(body):
            ids.append(m.group(1))
    out: List[str] = []
    for i in ids:
        if i not in out:
            out.append(i)
    return out


def linked_resource_ids(body: str, resource_ids: Iterable[str]) -> List[str]:
    """Return the linked ids that are rows of joplin.resources.

    Basis: packages/lib/models/Note.js#linkedResourceIds -> linkedItemIdsByType
    loads every linked id from the item tables and keeps those whose type is a
    resource, so links to missing resources or to notes are dropped.
    """
    existing = set(resource_ids)
    return [i for i in linked_item_ids(body) if i in existing]


# --------------------------------------------------------------------------
# To-dos and alarms
# --------------------------------------------------------------------------

def needs_alarm(note: dict, now_ms: int) -> bool:
    """Tell whether a note must have an alarm.

    Basis: packages/lib/models/Note.js#needAlarm - an uncompleted to-do, not a
    conflict, whose todo_due is now or later.
    """
    return bool(note.get("is_todo")) and not note.get("todo_completed") \
        and (note.get("todo_due") or 0) >= now_ms and not note.get("is_conflict")


def change_note_type(note: dict, new_type: str) -> dict:
    """Return the note turned into a note ('note') or a to-do ('todo').

    Basis: packages/lib/models/Note.js#changeNoteType - unchanged when already of
    that type, else is_todo flips and todo_due and todo_completed become 0.
    """
    new_is_todo = 1 if new_type == "todo" else 0
    if int(note.get("is_todo") or 0) == new_is_todo:
        return note
    out = dict(note)
    out["is_todo"] = new_is_todo
    out["todo_due"] = 0
    out["todo_completed"] = 0
    return out


def toggle_todo_completed(note: dict, now_ms: int) -> dict:
    """Return the to-do with todo_completed toggled between 0 and now.

    Basis: packages/lib/models/Note.js#toggleTodoCompleted.
    """
    out = dict(note)
    out["todo_completed"] = 0 if out.get("todo_completed") else now_ms
    return out


# --------------------------------------------------------------------------
# Note list
# --------------------------------------------------------------------------

def notes_order(settings: Dict[str, object]) -> List[dict]:
    """Return the sort keys of the note list from the settings.

    Basis: packages/lib/reducer.ts#StateUtils.notesOrder - field `order` sorts by
    order DESC then user_created_time DESC; any other field sorts by that field,
    DESC when `notes.sortOrder.reverse` is true, else ASC.
    """
    field = settings.get("notes.sortOrder.field", "user_updated_time")
    if field == "order":
        return [{"by": "order", "dir": "DESC"}, {"by": "user_created_time", "dir": "DESC"}]
    return [{"by": field, "dir": "DESC" if settings.get("notes.sortOrder.reverse", True) else "ASC"}]


def _cmp(a, b) -> int:
    if a == b:
        return 0
    return -1 if a < b else 1


def sort_notes(notes: Sequence[dict], orders: Sequence[dict], uncompleted_todos_on_top: bool) -> List[dict]:
    """Sort notes as the note list does after a single note changes.

    Basis: packages/lib/models/Note.js#sortNotes (called from the NOTE_UPDATE_ONE
    reducer, packages/lib/reducer.ts). Uncompleted to-dos first when the setting
    is on; then each order key (strings compared lowercased); then ties broken by
    user_updated_time, user_created_time, lowercased title and id, ascending.
    """
    import functools

    def on_top(n):
        return uncompleted_todos_on_top and n.get("is_todo") and not n.get("todo_completed")

    def identical(a, b):
        for k in ("user_updated_time", "user_created_time"):
            r = _cmp(a.get(k), b.get(k))
            if r:
                return r
        r = _cmp((a.get("title") or "").lower(), (b.get("title") or "").lower())
        if r:
            return r
        return _cmp(a.get("id"), b.get("id"))

    def compare(a, b):
        if on_top(a) and not on_top(b):
            return -1
        if not on_top(a) and on_top(b):
            return 1
        for o in orders:
            ap, bp = a.get(o["by"]), b.get(o["by"])
            if isinstance(ap, str):
                ap = ap.lower()
            if isinstance(bp, str):
                bp = bp.lower()
            r = 0
            if ap < bp:
                r = 1
            if ap > bp:
                r = -1
            if o["dir"] == "ASC":
                r = -r
            if r:
                return r
        return identical(a, b)

    return sorted(notes, key=functools.cmp_to_key(compare))


def note_list(notes: Sequence[dict], parent_type: str, parent_id: Optional[str],
              settings: Dict[str, object], note_tags: Sequence[dict] = ()) -> List[str]:
    """Return the ids shown in the note list for a folder, tag or smart filter.

    Basis: packages/lib/BaseApplication.ts#refreshNotes -> Note.previews
    (packages/lib/models/Note.js#previews) and Tag.notes. `notes` are the rows of
    joplin.notes in rowid order. Conflict folder: notes with is_conflict 1; other
    parents: is_conflict 0 and parent_id = folder (the all-notes smart filter
    takes every note). Tag: notes with a note_tags row for the tag. Completed
    to-dos (todo_completed > 0) are left out when `showCompletedTodos` is false.
    With `uncompletedTodosOnTop` the uncompleted to-dos come first, each part
    sorted by the SQL ORDER BY of notes_order (ties keep rowid order). Search
    parents are filled by the search engine (out of scope) and return [].
    """
    if not parent_id or parent_type == "Search":
        return []
    rows = list(notes)
    if parent_type == "Tag":
        ids = {nt["note_id"] for nt in note_tags if nt.get("tag_id") == parent_id}
        rows = [n for n in rows if n["id"] in ids and not n.get("is_conflict")]
    elif parent_id == CONFLICT_FOLDER_ID:
        rows = [n for n in rows if n.get("is_conflict")]
    else:
        rows = [n for n in rows if not n.get("is_conflict")]
        if parent_id != ALL_NOTES_FILTER_ID:
            rows = [n for n in rows if n.get("parent_id") == parent_id]
    if not settings.get("showCompletedTodos", True):
        rows = [n for n in rows if (n.get("todo_completed") or 0) <= 0]
    orders = notes_order(settings)

    def sql_sort(items):
        out = list(items)
        for o in reversed(orders):
            out.sort(key=lambda n: n.get(o["by"]), reverse=(o["dir"] == "DESC"))
        return out

    if settings.get("uncompletedTodosOnTop", True):
        top = [n for n in rows if n.get("is_todo") and not (n.get("todo_completed") or 0) > 0]
        rest = [n for n in rows if not n.get("is_todo") or (n.get("todo_completed") or 0) > 0]
        rows = sql_sort(top) + sql_sort(rest)
    else:
        rows = sql_sort(rows)
    return [n["id"] for n in rows]


def insert_notes_at(folder_notes: Sequence[dict], note_ids: Sequence[str], index: int,
                    now_ms: int) -> List[Tuple[str, float]]:
    """Return the (note id, new order) writes of a drag-and-drop in custom order.

    Basis: packages/lib/models/Note.js#insertNotesAt. `folder_notes` are the
    non-conflict notes of the target folder (id, order, user_created_time).
    Writes are in the order the app makes them: first notes whose order is 0 get
    order = user_created_time; then, when the two neighbours share an order,
    neighbours are spread by one hour; finally each moved note gets its order
    (the app also sets its parent_id to the folder). Empty when nothing moves.
    """
    if not note_ids:
        return []
    hour = 60 * 60 * 1000
    writes: List[Tuple[str, float]] = []

    def sort_custom(ns):
        return sorted(ns, key=lambda n: (-(n.get("order") or 0), -(n.get("user_created_time") or 0)))

    notes = sort_custom([dict(n) for n in folder_notes])
    for i, n in enumerate(notes):
        if n["id"] == note_ids[0] and index == i:
            return []
    changed = False
    for n in notes:
        if not n.get("order"):
            n["order"] = n.get("user_created_time") or 0
            writes.append((n["id"], n["order"]))
            changed = True
    if changed:
        notes = sort_custom(notes)

    if not notes:
        new_order = now_ms
        interval = hour
    elif index >= len(notes):
        interval = notes[-1]["order"] / (len(note_ids) + 1)
        new_order = notes[-1]["order"] - interval
    elif index == 0:
        first = notes[0]["order"]
        if first >= now_ms:
            interval = hour
            new_order = first + hour
        else:
            interval = (now_ms - first) / (len(note_ids) + 1)
            new_order = first + interval * len(note_ids)
    else:
        before, after = notes[index - 1], notes[index]
        if before["order"] == after["order"]:
            previous = before["order"]
            for i in range(index, -1, -1):
                n = notes[i]
                if n["order"] <= previous:
                    o = previous + hour
                    n["order"] = o
                    writes.append((n["id"], o))
                    previous = o
                else:
                    previous = n["order"]
            before, after = notes[index - 1], notes[index]
        interval = (before["order"] - after["order"]) / (len(note_ids) + 1)
        new_order = after["order"] + interval * len(note_ids)

    for nid in note_ids:
        writes.append((nid, new_order))
        new_order -= interval
    return writes


# --------------------------------------------------------------------------
# Stored shape helpers
# --------------------------------------------------------------------------

def format_coordinate(value, places: int) -> str:
    """Return a latitude/longitude (8 places) or altitude (4 places) as stored.

    Basis: packages/lib/models/Note.js#filter - Number(value or 0).toFixed(places);
    the result string is what the app saves into the NUMERIC column.
    """
    try:
        number = float(value) if value else 0.0
    except (TypeError, ValueError):
        return "NaN"
    return f"{number:.{places}f}"


def new_note_defaults(app_name: str, app_id: str, now_ms: int) -> dict:
    """Return the columns the app fills on a new note when the write leaves them out.

    Basis: packages/lib/models/Note.js#save - source = setting constant appName
    ('joplin-desktop' on desktop, 'joplin' on mobile), source_application =
    appId ('net.cozic.joplin-desktop', 'net.cozic.joplin-mobile'), order = now.
    """
    return {"source": app_name, "source_application": app_id, "order": now_ms}


def geolocation_url(latitude, longitude) -> str:
    """Return the map URL the app opens for a note location.

    Basis: packages/lib/models/Note.js#geoLocationUrlFromLatLong.
    """
    return f"https://www.openstreetmap.org/?lat={latitude}&lon={longitude}&zoom=20"


# --------------------------------------------------------------------------
# External editing file format
# --------------------------------------------------------------------------

def _escape_link_url(url: str) -> str:
    return url.replace("(", "%28").replace(")", "%29").replace(" ", "%20")


def serialize_for_edit(note: dict, resources: Dict[str, dict], resource_dir_name: str,
                       resource_filename) -> str:
    """Return the text written to `edit-<id>.md` for an external editor.

    Basis: packages/lib/models/Note.js#serializeForEdit -> BaseItem.serialize
    with keys title and body (title, a blank line, the body when not empty), then
    replaceResourceInternalToExternalLinks: every `:/<id>` of a linked resource
    becomes `<resourceDirName>/<file name>` (case-insensitive, link-escaped).
    `resource_filename(resource)` must be resources.resource_filename.
    """
    parts = []
    title = note.get("title")
    if isinstance(title, str):
        parts.append(title)
    if note.get("body"):
        parts.append(note["body"])
    text = "\n\n".join(parts)
    for rid in linked_resource_ids(text, resources.keys()):
        path = f"{resource_dir_name}/{resource_filename(resources[rid])}"
        text = re.sub(":/" + re.escape(rid), lambda _m: _escape_link_url(path), text, flags=re.I)
    return text


def unserialize_for_edit(content: str, resource_dir_name: str) -> dict:
    """Return {title, body} read back from an externally edited file.

    Basis: packages/lib/models/Note.js#unserializeForEdit -> BaseItem.unserialize
    (title is the first line, the second line is dropped, the rest is the body;
    literal "\\n" and "\\r" sequences become newline characters) then
    replaceResourceExternalToInternalLinks: `<resourceDirName>/<name>` paths
    (optionally with ?t=<n>) become `:/<name without extension>`, and
    `(joplin://<id>)` becomes `(:/<id>)`.
    """
    lines = (content + "\n\ntype_: 1").split("\n")
    state = "props"
    body: List[str] = []
    for line in reversed(lines):
        if state == "props":
            if line.strip() == "":
                state = "body"
            continue
        body.insert(0, line)
    title = body[0] if body else ""
    rest = body[2:] if len(body) > 2 else []
    text_body = "\n".join(rest)

    def unescape(s: str) -> str:
        return s.replace("\\n", "\n").replace("\\r", "\r")

    title = unescape(title or "")
    text_body = unescape(text_body)
    base = re.escape(resource_dir_name + "/")
    for rx in (base + r"[a-zA-Z0-9.]+\?t=[0-9]+", base + r"[a-zA-Z0-9.]+"):
        def repl(m):
            name = m.group(0).split("/")[-1].split("?")[0]
            stem = name.rsplit(".", 1)[0] if "." in name else name
            return ":/" + stem
        text_body = re.sub(rx, repl, text_body, flags=re.I)
    text_body = re.sub(r"\(joplin://([a-zA-Z0-9]{32})\)", r"(:/\1)", text_body)
    return {"title": title, "body": text_body}
