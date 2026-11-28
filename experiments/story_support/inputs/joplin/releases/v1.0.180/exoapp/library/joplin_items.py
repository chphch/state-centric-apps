"""Note, notebook and tag logic of Joplin v1.0.180 over stored rows.

Rows are plain dicts whose keys are the stored column names of the joplin
state schema (``joplin.notes``, ``joplin.folders`` ...) and whose values are in
their stored form (epoch milliseconds as int, flags as 0/1, text as str).

Every function names, in its docstring, the code of the app it follows
(paths are inside the app repository at v1.0.180).
Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import time as _time
import uuid as _uuid

__all__ = [
    "CONFLICT_FOLDER_ID", "TYPE_NOTE", "TYPE_FOLDER", "TYPE_SETTING", "TYPE_RESOURCE",
    "TYPE_TAG", "TYPE_NOTE_TAG", "TYPE_SEARCH", "TYPE_ALARM", "TYPE_MASTER_KEY",
    "TYPE_ITEM_CHANGE", "TYPE_NOTE_RESOURCE", "TYPE_RESOURCE_LOCAL_STATE",
    "TYPE_REVISION", "TYPE_MIGRATION", "ITEM_FIELDS", "TABLE_BY_TYPE",
    "new_id", "now_ms", "default_title_from_body", "display_title",
    "parse_resource_url", "extract_resource_urls", "linked_item_ids",
    "note_needs_alarm", "change_note_type", "toggle_todo_completed", "sort_notes",
    "note_list", "find_unique_title", "can_nest_under", "folder_note_counts",
    "order_folders_by_last_modified", "normalize_tag_title", "strip_left_slashes",
    "escape_link_text", "note_markdown_tag", "toggle_checkbox", "geolocation_url",
    "must_handle_conflict", "filter_item", "serialize_item", "unserialize_item",
    "serialize_for_edit", "unserialize_for_edit", "format_ms", "render_template",
    "system_path", "is_system_path", "path_to_id",
]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# ReactNativeClient/lib/BaseModel.js#typeEnum_
TYPE_NOTE = 1
TYPE_FOLDER = 2
TYPE_SETTING = 3
TYPE_RESOURCE = 4
TYPE_TAG = 5
TYPE_NOTE_TAG = 6
TYPE_SEARCH = 7
TYPE_ALARM = 8
TYPE_MASTER_KEY = 9
TYPE_ITEM_CHANGE = 10
TYPE_NOTE_RESOURCE = 11
TYPE_RESOURCE_LOCAL_STATE = 12
TYPE_REVISION = 13
TYPE_MIGRATION = 14

# ReactNativeClient/lib/models/Folder.js#conflictFolderId
CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"

TABLE_BY_TYPE = {
    TYPE_NOTE: "notes",
    TYPE_FOLDER: "folders",
    TYPE_RESOURCE: "resources",
    TYPE_TAG: "tags",
    TYPE_NOTE_TAG: "note_tags",
    TYPE_MASTER_KEY: "master_keys",
    TYPE_REVISION: "revisions",
}

# Column order of each synced table as built by
# ReactNativeClient/lib/joplin-database.js#upgradeDatabase (v1 ... v27); the
# serialized form lists properties in this order (BaseItem.serialize uses
# table_fields, which follows PRAGMA table_info).
_N, _T, _I = "numeric", "text", "int"
ITEM_FIELDS = {
    TYPE_NOTE: [
        ("id", _T), ("parent_id", _T), ("title", _T), ("body", _T),
        ("created_time", _I), ("updated_time", _I), ("is_conflict", _I),
        ("latitude", _N), ("longitude", _N), ("altitude", _N), ("author", _T),
        ("source_url", _T), ("is_todo", _I), ("todo_due", _I), ("todo_completed", _I),
        ("source", _T), ("source_application", _T), ("application_data", _T),
        ("order", _I), ("user_created_time", _I), ("user_updated_time", _I),
        ("encryption_cipher_text", _T), ("encryption_applied", _I),
        ("markup_language", _I), ("is_shared", _I),
    ],
    TYPE_FOLDER: [
        ("id", _T), ("title", _T), ("created_time", _I), ("updated_time", _I),
        ("user_created_time", _I), ("user_updated_time", _I),
        ("encryption_cipher_text", _T), ("encryption_applied", _I),
        ("parent_id", _T), ("is_shared", _I),
    ],
    TYPE_RESOURCE: [
        ("id", _T), ("title", _T), ("mime", _T), ("filename", _T),
        ("created_time", _I), ("updated_time", _I), ("user_created_time", _I),
        ("user_updated_time", _I), ("file_extension", _T),
        ("encryption_cipher_text", _T), ("encryption_applied", _I),
        ("encryption_blob_encrypted", _I), ("size", _I), ("is_shared", _I),
    ],
    TYPE_TAG: [
        ("id", _T), ("title", _T), ("created_time", _I), ("updated_time", _I),
        ("user_created_time", _I), ("user_updated_time", _I),
        ("encryption_cipher_text", _T), ("encryption_applied", _I), ("is_shared", _I),
    ],
    TYPE_NOTE_TAG: [
        ("id", _T), ("note_id", _T), ("tag_id", _T), ("created_time", _I),
        ("updated_time", _I), ("user_created_time", _I), ("user_updated_time", _I),
        ("encryption_cipher_text", _T), ("encryption_applied", _I), ("is_shared", _I),
    ],
    TYPE_MASTER_KEY: [
        ("id", _T), ("created_time", _I), ("updated_time", _I),
        ("source_application", _T), ("encryption_method", _I), ("checksum", _T),
        ("content", _T),
    ],
    TYPE_REVISION: [
        ("id", _T), ("parent_id", _T), ("item_type", _I), ("item_id", _T),
        ("item_updated_time", _I), ("title_diff", _T), ("body_diff", _T),
        ("metadata_diff", _T), ("encryption_cipher_text", _T),
        ("encryption_applied", _I), ("updated_time", _I), ("created_time", _I),
    ],
}

_TIME_FIELDS_SERIALIZE = ("created_time", "updated_time", "sync_time", "user_updated_time", "user_created_time")
_TIME_FIELDS_UNSERIALIZE = ("created_time", "updated_time", "user_created_time", "user_updated_time")


# ---------------------------------------------------------------------------
# Ids and time
# ---------------------------------------------------------------------------

def new_id() -> str:
    """A new item id: a uuid v4 without dashes (32 lowercase hex characters).

    Basis: ReactNativeClient/lib/uuid.js#create.
    """
    return _uuid.uuid4().hex


def now_ms() -> int:
    """Current time in epoch milliseconds.

    Basis: ReactNativeClient/lib/time-utils.js#unixMs (Date.now()).
    """
    return int(_time.time() * 1000)


# ---------------------------------------------------------------------------
# Titles and display
# ---------------------------------------------------------------------------

def default_title_from_body(body: str, untitled: str = "Untitled") -> str:
    """Title given to a new note created without one.

    Takes the first line of the trimmed body, removes leading ``#``, space,
    newline, tab, ``*``, backquote and ``-`` characters, keeps 80 characters
    and trims. Returns ``untitled`` (the localized "Untitled") for an empty
    body.

    Basis: ReactNativeClient/lib/models/Note.js#defaultTitleFromBody.
    """
    if body:
        lines = body.strip().split("\n")
        output = lines[0].strip()
        while output and output[0] in ("#", " ", "\n", "\t", "*", "`", "-"):
            output = output[1:]
        return output[:80].strip()
    return untitled


def display_title(title: str, encryption_applied: int, untitled: str = "Untitled", encrypted: str = "Encrypted") -> str:
    """Title shown for a note, notebook or tag.

    Basis: ReactNativeClient/lib/models/BaseItem.js#displayTitle.
    """
    if encryption_applied:
        return "\U0001F511 " + encrypted
    return title if title else untitled


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------

_RESOURCE_URL_RE = re.compile(r'^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s".*?")$')
_MD_LINK_RE = re.compile(r"\]\((.*?)\)")
_HTML_LINK_RES = [
    re.compile(r"""<img[\s\S]*?src=["']:/([a-zA-Z0-9]{32})["'][\s\S]*?>""", re.I),
    re.compile(r"""<a[\s\S]*?href=["']:/([a-zA-Z0-9]{32})["'][\s\S]*?>""", re.I),
]


def parse_resource_url(url: str):
    """Parse ``:/<id>`` or ``joplin://<id>`` (with optional ``#hash`` and title).

    Returns ``{"itemId": id, "hash": decoded hash}`` or None.

    Basis: ReactNativeClient/lib/urlUtils.js#parseResourceUrl.
    """
    m = _RESOURCE_URL_RE.match(url)
    if not m:
        return None
    from urllib.parse import unquote
    h = m.group(3).strip()
    if h:
        h = unquote(h[1:])
    return {"itemId": m.group(2), "hash": h}


def extract_resource_urls(text: str) -> list:
    """All item links in a note body: Markdown ``](...)`` links, then
    ``<img src=":/id">`` and ``<a href=":/id">`` tags.

    Basis: ReactNativeClient/lib/urlUtils.js#extractResourceUrls.
    """
    output = []
    for m in _MD_LINK_RE.finditer(text or ""):
        info = parse_resource_url(m.group(1))
        if info:
            output.append(info)
    for rx in _HTML_LINK_RES:
        for m in rx.finditer(text or ""):
            output.append({"itemId": m.group(1), "hash": ""})
    return output


def linked_item_ids(body: str) -> list:
    """Unique ids of the notes and resources a body links to (bodies of 32
    characters or fewer have none).

    Basis: ReactNativeClient/lib/models/Note.js#linkedItemIds.
    """
    if not body or len(body) <= 32:
        return []
    seen, out = set(), []
    for link in extract_resource_urls(body):
        if link["itemId"] not in seen:
            seen.add(link["itemId"])
            out.append(link["itemId"])
    return out


def escape_link_text(text: str) -> str:
    """Replace ``[``, ``]``, ``(`` and ``)`` by ``_`` in link text.

    Basis: ReactNativeClient/lib/markdownUtils.js#escapeLinkText.
    """
    return re.sub(r"(\[|\]|\(|\))", "_", text or "")


def note_markdown_tag(note_id: str, title: str) -> str:
    """Markdown link to a note, ``[title](:/id)`` (desktop "Copy Markdown link").

    Basis: ReactNativeClient/lib/models/BaseItem.js#markdownTag.
    """
    return "[" + escape_link_text(title or "") + "](:/" + note_id + ")"


def geolocation_url(latitude, longitude) -> str:
    """OpenStreetMap URL of a location.

    Basis: ReactNativeClient/lib/models/Note.js#geoLocationUrlFromLatLong.
    """
    return "https://www.openstreetmap.org/?lat=%s&lon=%s&zoom=20" % (latitude, longitude)


# ---------------------------------------------------------------------------
# To-dos and alarms
# ---------------------------------------------------------------------------

def note_needs_alarm(is_todo: int, todo_completed: int, todo_due: int, is_conflict: int, now: int) -> bool:
    """True when a note must have an alarm: an uncompleted, non-conflict
    to-do whose todo_due is now or later.

    Basis: ReactNativeClient/lib/models/Note.js#needAlarm.
    """
    return bool(is_todo) and not todo_completed and (todo_due or 0) >= now and not is_conflict


def change_note_type(note: dict, note_type: str) -> dict:
    """Switch a note to ``"todo"`` or ``"note"``: flips is_todo and clears
    todo_due and todo_completed; returns the same dict when unchanged.

    Basis: ReactNativeClient/lib/models/Note.js#changeNoteType.
    """
    if "is_todo" not in note:
        raise ValueError('Missing "is_todo" property')
    new_is_todo = 1 if note_type == "todo" else 0
    if int(note["is_todo"] or 0) == new_is_todo:
        return note
    out = dict(note)
    out["is_todo"] = new_is_todo
    out["todo_due"] = 0
    out["todo_completed"] = 0
    return out


def toggle_todo_completed(todo_completed: int, now: int) -> int:
    """New todo_completed after ticking/unticking: now when it was 0, else 0.

    Basis: ReactNativeClient/lib/models/Note.js#toggleTodoCompleted.
    """
    return 0 if todo_completed else now


# ---------------------------------------------------------------------------
# Note lists
# ---------------------------------------------------------------------------

def _cmp(a, b) -> int:
    if a == b:
        return 0
    return -1 if a < b else 1


def _lower(v):
    return v.lower() if isinstance(v, str) else v


def sort_notes(notes: list, orders: list, uncompleted_todos_on_top: bool) -> list:
    """Sort notes already loaded, as the note list does.

    ``orders`` is a list of ``{"by": column, "dir": "ASC"|"DESC"}``. Uncompleted
    to-dos first when asked; strings compare lowercased; ties are broken by
    user_updated_time, user_created_time, lowercased title and id, ascending.

    Basis: ReactNativeClient/lib/models/Note.js#sortNotes.
    """
    import functools

    def on_top(n):
        return uncompleted_todos_on_top and n.get("is_todo") and not n.get("todo_completed")

    def identical(a, b):
        for key in ("user_updated_time", "user_created_time"):
            r = _cmp(a.get(key), b.get(key))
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
        r = 0
        for order in orders:
            ap, bp = _lower(a.get(order["by"])), _lower(b.get(order["by"]))
            if ap < bp:
                r = 1
            if ap > bp:
                r = -1
            if order.get("dir") == "ASC":
                r = -r
            if r != 0:
                return r
        return identical(a, b)

    return sorted(notes, key=functools.cmp_to_key(compare))


def _nocase(v):
    # SQLite COLLATE NOCASE folds ASCII letters only.
    if isinstance(v, str):
        return v.translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))
    return v


def note_list(notes: list, parent_id, order_field: str, order_reverse: bool,
              uncompleted_todos_on_top: bool, show_completed_todos: bool) -> list:
    """The notes the list shows for a notebook (or all notebooks when
    ``parent_id`` is None/""), in display order.

    The Conflicts pseudo-notebook lists every note with is_conflict 1; other
    notebooks list their notes with is_conflict 0. Completed to-dos are left
    out when ``show_completed_todos`` is false. Uncompleted to-dos come first
    when ``uncompleted_todos_on_top``. Order: ``order_field`` compared with
    SQLite NOCASE collation, descending when ``order_reverse``; SQL leaves ties
    unordered, here they keep sort_notes' tie-break for determinism.

    Basis: ReactNativeClient/lib/models/Note.js#previews;
    ReactNativeClient/lib/BaseApplication.js#refreshNotes;
    ReactNativeClient/lib/reducer.js#stateUtils.notesOrder.
    """
    import functools
    if parent_id == CONFLICT_FOLDER_ID:
        rows = [n for n in notes if n.get("is_conflict") == 1]
    else:
        rows = [n for n in notes if not n.get("is_conflict")]
        if parent_id:
            rows = [n for n in rows if n.get("parent_id") == parent_id]
    if not show_completed_todos:
        rows = [n for n in rows if (n.get("todo_completed") or 0) <= 0]

    def tie(a, b):
        for key in ("user_updated_time", "user_created_time"):
            r = _cmp(a.get(key), b.get(key))
            if r:
                return r
        r = _cmp((a.get("title") or "").lower(), (b.get("title") or "").lower())
        return r or _cmp(a.get("id"), b.get("id"))

    def compare(a, b):
        r = _cmp(_nocase(a.get(order_field)), _nocase(b.get(order_field)))
        if order_reverse:
            r = -r
        return r or tie(a, b)

    key = functools.cmp_to_key(compare)
    if uncompleted_todos_on_top:
        top = [n for n in rows if n.get("is_todo") == 1 and (n.get("todo_completed") or 0) <= 0]
        rest = [n for n in rows if not (n.get("is_todo") == 1 and (n.get("todo_completed") or 0) <= 0)]
        return sorted(top, key=key) + sorted(rest, key=key)
    return sorted(rows, key=key)


def find_unique_title(title: str, existing_titles: set, now: int | None = None) -> str:
    """A title not used by any existing row: ``title``, ``title (1)``,
    ``title (2)`` ... (from the 100th try the counter is replaced by the
    current time in ms; fails after 1000 tries). Comparison is exact.

    Basis: ReactNativeClient/lib/models/BaseItem.js#findUniqueItemTitle.
    """
    counter = 1
    title_to_try = title
    while True:
        if title_to_try not in existing_titles:
            return title_to_try
        title_to_try = "%s (%d)" % (title, counter)
        counter += 1
        if counter >= 100:
            title_to_try = "%s (%d)" % (title, now if now is not None else now_ms())
        if counter >= 1000:
            raise ValueError("Cannot find unique title")


# ---------------------------------------------------------------------------
# Notebooks
# ---------------------------------------------------------------------------

def can_nest_under(folder_id: str, target_folder_id: str, parent_by_id: dict) -> bool:
    """Whether notebook ``folder_id`` may be moved under ``target_folder_id``
    (``""`` = top level). ``parent_by_id`` maps every notebook id to its
    parent_id. Refuses the notebook itself, the Conflicts pseudo-notebook on
    either side, a target inside the notebook, and (where the app would
    crash) a target that does not exist.

    Basis: ReactNativeClient/lib/models/Folder.js#canNestUnder.
    """
    if folder_id == target_folder_id:
        return False
    if folder_id == CONFLICT_FOLDER_ID or target_folder_id == CONFLICT_FOLDER_ID:
        return False
    if not target_folder_id:
        return True
    seen = set()
    while True:
        if target_folder_id not in parent_by_id:
            return False
        parent = parent_by_id[target_folder_id]
        if not parent:
            break
        if parent == folder_id:
            return False
        if target_folder_id in seen:
            return False
        seen.add(target_folder_id)
        target_folder_id = parent
    return True


def folder_note_counts(folders: list, notes: list, include_completed_todos: bool) -> dict:
    """Note count per notebook, each notebook counting its descendants' notes
    too; conflict notes count in their notebook; completed to-dos are left out
    when ``include_completed_todos`` is false.

    Basis: ReactNativeClient/lib/models/Folder.js#addNoteCounts.
    """
    by_id = {f["id"]: f for f in folders}
    counts = {f["id"]: 0 for f in folders}
    direct = {}
    for n in notes:
        if not include_completed_todos and not (n.get("is_todo") == 0 or n.get("todo_completed") == 0):
            continue
        pid = n.get("parent_id")
        if pid in by_id:
            direct[pid] = direct.get(pid, 0) + 1
    for fid, c in direct.items():
        parent_id = fid
        guard = 0
        while parent_id:
            f = by_id.get(parent_id)
            if not f:
                break
            counts[parent_id] += c
            parent_id = f.get("parent_id")
            guard += 1
            if guard > len(folders):
                break
    return counts


def order_folders_by_last_modified(folders: list, notes: list, direction: str = "DESC") -> list:
    """Notebooks ordered by the newest user_updated_time of the notes they
    (or their sub-notebooks) contain; notebooks without notes use their own
    user_updated_time.

    Basis: ReactNativeClient/lib/models/Folder.js#orderByLastModified.
    """
    import functools
    direction = direction.upper()
    folder_time = {}
    for n in notes:
        pid = n.get("parent_id")
        if pid == "" or pid is None:
            continue
        t = n.get("user_updated_time") or 0
        if pid not in folder_time or t > folder_time[pid]:
            folder_time[pid] = t
    by_id = {f["id"]: f for f in folders}

    def parent_of(fid):
        f = by_id.get(fid)
        if not f or not f.get("parent_id"):
            return None
        return by_id.get(f["parent_id"])

    def apply_to_parent(fid, depth=0):
        p = parent_of(fid)
        if not p or depth > len(folders):
            return
        if folder_time.get(p["id"]) and folder_time[p["id"]] >= folder_time.get(fid, 0):
            pass
        else:
            folder_time[p["id"]] = folder_time.get(fid)
        apply_to_parent(p["id"], depth + 1)

    for fid in list(folder_time.keys()):
        apply_to_parent(fid)

    mod = 1 if direction == "DESC" else -1

    def compare(a, b):
        at = folder_time.get(a["id"]) or a.get("user_updated_time")
        bt = folder_time.get(b["id"]) or b.get("user_updated_time")
        if at < bt:
            return 1 * mod
        if at > bt:
            return -1 * mod
        return 0

    return sorted(folders, key=functools.cmp_to_key(compare))


def strip_left_slashes(title: str) -> str:
    """Notebook title as stored by a user write: leading ``/`` and ``\\`` removed.

    Basis: ReactNativeClient/lib/models/Folder.js#save (stripLeftSlashes).
    """
    while title and title[0] in ("/", "\\"):
        title = title[1:]
    return title


def normalize_tag_title(title: str) -> str:
    """Tag title as stored by a user write: trimmed and lowercased.

    Basis: ReactNativeClient/lib/models/Tag.js#save; Tag.js#setNoteTagsByTitles.
    """
    return title.strip().lower()


# ---------------------------------------------------------------------------
# Editor helpers
# ---------------------------------------------------------------------------

def toggle_checkbox(ipc_message: str, body: str) -> str:
    """Tick or untick the Markdown checkbox ``- [ ]`` / ``- [x]`` on the line
    whose index ends ``ipc_message`` (``checkboxclick:...:<line>``).

    Basis: ReactNativeClient/lib/components/shared/note-screen-shared.js#toggleCheckbox.
    """
    lines = body.split("\n")
    p = ipc_message.split(":")
    try:
        index = int(p[-1])
    except ValueError:
        return body
    if index >= len(lines):
        return "\n".join(lines)
    line = lines[index]
    trimmed = line.strip()
    no_cross = trimmed.find("- [ ] ")
    cross = trimmed.find("- [x] ")
    if cross < 0:
        cross = trimmed.find("- [X] ")
    if no_cross < 0 and cross < 0:
        return "\n".join(lines)
    if no_cross >= 0 and cross >= 0:
        is_cross = cross < no_cross
    else:
        is_cross = cross >= 0
    if not is_cross:
        line = line.replace("- [ ] ", "- [x] ", 1)
    else:
        line = re.sub(r"- \[x\] ", "- [ ] ", line, count=1, flags=re.I)
    lines[index] = line
    return "\n".join(lines)


def must_handle_conflict(local: dict, remote: dict) -> bool:
    """Whether a sync conflict on a note must keep a conflict copy: always for
    encrypted notes, else only when the title or body differ.

    Basis: ReactNativeClient/lib/models/Note.js#mustHandleConflict.
    """
    if local.get("id") != remote.get("id"):
        raise ValueError("Cannot handle conflict for two different notes")
    if local.get("encryption_cipher_text") or remote.get("encryption_cipher_text"):
        return True
    if local.get("title") != remote.get("title"):
        return True
    if local.get("body") != remote.get("body"):
        return True
    return False


# ---------------------------------------------------------------------------
# Serialization (sync and RAW/JEX export format)
# ---------------------------------------------------------------------------

def system_path(item_or_id, extension: str = "md") -> str:
    """Remote/export file name of an item: ``<id>.md``.

    Basis: ReactNativeClient/lib/models/BaseItem.js#systemPath.
    """
    item_id = item_or_id if isinstance(item_or_id, str) else item_or_id["id"]
    return "%s.%s" % (item_id, extension)


def is_system_path(path: str) -> bool:
    """True for ``<32 chars>.md`` file names.

    Basis: ReactNativeClient/lib/models/BaseItem.js#isSystemPath.
    """
    if not path:
        return False
    p = path.split("/")[-1].split(".")
    return len(p) == 2 and len(p[0]) == 32 and p[1] == "md"


def path_to_id(path: str) -> str:
    """Item id from a file path (last ``-``-separated part of the name).

    Basis: ReactNativeClient/lib/models/BaseItem.js#pathToId.
    """
    name = path.split("/")[-1].split(".")[0]
    if not name:
        return name
    return name.split("-")[-1]


def _js_number_str(v) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if v != v:
            return "NaN"
        if v.is_integer():
            return str(int(v))
        return repr(v)
    return str(v)


def filter_item(item: dict) -> dict:
    """Normalise a row as the app does before saving or serializing: booleans
    to 0/1, integer columns parsed as integers, and for notes latitude and
    longitude as text with 8 decimals and altitude with 4.

    Basis: ReactNativeClient/lib/BaseModel.js#filter; ReactNativeClient/lib/models/Note.js#filter.
    """
    out = dict(item)
    fields = dict(ITEM_FIELDS.get(out.get("type_"), []))
    for k, v in list(out.items()):
        if v is True:
            out[k] = 1
        elif v is False:
            out[k] = 0
        elif fields.get(k) == _I:
            try:
                out[k] = int(str(v).strip().split(".")[0]) if not isinstance(v, int) else v
            except (ValueError, TypeError):
                out[k] = float("nan")
    if out.get("type_") == TYPE_NOTE:
        for key, digits in (("longitude", 8), ("latitude", 8), ("altitude", 4)):
            if key in out:
                v = out[key]
                try:
                    num = float(v) if v else 0.0
                    out[key] = ("%." + str(digits) + "f") % num
                except (ValueError, TypeError):
                    out[key] = "NaN"
    return out


def _iso_from_ms(ms: int) -> str:
    sec, milli = divmod(int(ms), 1000)
    d = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc) + _dt.timedelta(seconds=sec)
    return d.strftime("%Y-%m-%dT%H:%M:%S") + ".%03dZ" % milli


def _ms_from_iso(s: str) -> int:
    s = s.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3})\d*)?(Z|[+-]\d{2}:?\d{2})?$", s)
    if not m:
        raise ValueError("Invalid date: %s" % s)
    y, mo, d, h, mi, se, frac, tz = m.groups()
    milli = int((frac or "0").ljust(3, "0"))
    dt = _dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), tzinfo=_dt.timezone.utc)
    epoch = int((dt - _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)).total_seconds()) * 1000 + milli
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        hh, mm = int(tz[1:3]), int(tz[-2:])
        epoch -= sign * (hh * 60 + mm) * 60000
    return epoch


def _serialize_format(name: str, value) -> str:
    if name in _TIME_FIELDS_SERIALIZE:
        if not value:
            return ""
        return _iso_from_ms(value)
    if name in ("title_diff", "body_diff"):
        if not value:
            return ""
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if value is None:
        return ""
    return _js_number_str(value)


def serialize_item(item: dict, shown_keys: list | None = None) -> str:
    """Text form of an item (sync files and RAW/JEX export): title line, blank
    line, body (notes), blank line, then one ``name: value`` line per column
    in table order and ``type_: <n>``. Times are ISO 8601 UTC with
    milliseconds; revision diffs are JSON strings. ``item`` must carry
    ``type_``.

    Basis: ReactNativeClient/lib/models/BaseItem.js#serialize; BaseItem.js#serialize_format.
    """
    item_type = item.get("type_")
    if shown_keys is None:
        shown_keys = [n for n, _ in ITEM_FIELDS[item_type]] + ["type_"]
    item = filter_item(item)
    title = item["title"] if ("title" in item and "title" in shown_keys) else None
    body = item["body"] if ("body" in item and "body" in shown_keys) else None
    props = []
    for key in shown_keys:
        if key in ("title", "body"):
            continue
        props.append("%s: %s" % (key, _serialize_format(key, item.get(key))))
    temp = []
    if isinstance(title, str):
        temp.append(title)
    if body:
        temp.append(body)
    if props:
        temp.append("\n".join(props))
    return "\n\n".join(temp)


def _number(v: str):
    s = v.strip()
    if s == "":
        return 0
    try:
        return int(s)
    except ValueError:
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return float("nan")


def unserialize_item(content: str) -> dict:
    """Parse the text form back into a row dict (with ``type_``); unknown
    properties are dropped, times become epoch ms, numbers become numbers.

    Basis: ReactNativeClient/lib/models/BaseItem.js#unserialize; BaseItem.js#unserialize_format.
    """
    lines = content.split("\n")
    output = {}
    state = "readingProps"
    body = []
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if state == "readingProps":
            line = line.strip()
            if line == "":
                state = "readingBody"
                continue
            p = line.find(":")
            if p < 0:
                raise ValueError("Invalid property format: %s: %s" % (line, content))
            output[line[:p].strip()] = line[p + 1:].strip()
        else:
            body.insert(0, line)
    if "type_" not in output or output["type_"] == "":
        raise ValueError("Missing required property: type_: %s" % content)
    item_type = int(output["type_"])
    output["type_"] = item_type
    if body:
        title = body[:2]
        body = body[2:]
        output["title"] = title[0]
    if item_type == TYPE_NOTE:
        output["body"] = "\n".join(body)
    if item_type not in ITEM_FIELDS:
        raise ValueError("Unknown type: %s" % item_type)
    kinds = dict(ITEM_FIELDS[item_type])
    result = {"type_": item_type}
    for name, value in output.items():
        if name == "type_":
            continue
        if name not in kinds:
            continue
        if name.endswith("_"):
            result[name] = value
        elif name in _TIME_FIELDS_UNSERIALIZE:
            result[name] = _ms_from_iso(value) if value else 0
        elif name in ("title_diff", "body_diff"):
            result[name] = json.loads(value) if value else ""
        elif kinds[name] == _T:
            result[name] = value
        else:
            result[name] = _number(value)
    return result


def serialize_for_edit(title: str, body: str, resource_dir_name: str, resource_file_names: dict) -> str:
    """Text written to ``edit-<id>.md`` for the external editor: title, blank
    line, body, with every ``:/<resource id>`` of an existing resource
    replaced by ``<resource dir name>/<file name>``. ``resource_file_names``
    maps resource ids linked from the body to their joplin.resource_files
    names.

    Basis: ReactNativeClient/lib/models/Note.js#serializeForEdit;
    Note.js#replaceResourceInternalToExternalLinks.
    """
    temp = [title or ""]
    if body:
        temp.append(body)
    text = "\n\n".join(temp)
    for rid in linked_item_ids(text):
        if rid in resource_file_names:
            text = re.sub(re.escape(":/" + rid), lambda _m: "%s/%s" % (resource_dir_name, resource_file_names[rid]), text, flags=re.I)
    return text


def unserialize_for_edit(content: str, resource_dir_name: str) -> dict:
    """Title and body read back from an external editor file; links
    ``<resource dir name>/<id>.<ext>`` become ``:/<id>`` again.

    Basis: ReactNativeClient/lib/models/Note.js#unserializeForEdit;
    Note.js#replaceResourceExternalToInternalLinks.
    """
    item = unserialize_item(content + "\n\ntype_: %d" % TYPE_NOTE)
    title = item.get("title") or ""
    body = item.get("body") or ""
    rx = re.compile(re.escape(resource_dir_name + "/") + r"[a-zA-Z0-9.]+", re.I)

    def repl(m):
        name = m.group(0).split("/")[-1]
        rid = name.rsplit(".", 1)[0] if "." in name else name
        return ":/" + rid

    body = rx.sub(repl, body)
    return {"title": title, "body": body}


# ---------------------------------------------------------------------------
# Dates and templates
# ---------------------------------------------------------------------------

_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"]
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_TOKEN_RE = re.compile(r"\[[^\]]*\]|YYYY|YY|MMMM|MMM|MM|Mo|M|DDDD|DDD|Do|DD|D|dddd|ddd|dd|d|HH|H|hh|h|kk|k|mm|m|ss|s|SSS|SS|S|A|a|ZZ|Z|X|x|Q|E|e|ww|w|WW|W")


def format_ms(ms: int, fmt: str) -> str:
    """Format epoch ms in local time with a moment.js format string (English
    names; tokens YYYY YY MMMM MMM MM M Do DD D DDDD dddd ddd dd d HH H hh h
    kk k mm m ss s SSS A a Z ZZ X x Q E e W w and ``[literal]``).

    Basis: ReactNativeClient/lib/time-utils.js#formatMsToLocal (moment(ms).format(format)).
    """
    d = _dt.datetime.fromtimestamp(ms / 1000.0).astimezone()
    off = d.utcoffset() or _dt.timedelta(0)
    off_min = int(off.total_seconds() // 60)
    sign = "+" if off_min >= 0 else "-"
    off_min = abs(off_min)

    def ordinal(n):
        if 10 <= n % 100 <= 20:
            return "%dth" % n
        return "%d%s" % (n, {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))

    h12 = d.hour % 12 or 12
    iso_week = d.isocalendar()[1]
    week = int(d.strftime("%U")) + 1
    values = {
        "YYYY": "%04d" % d.year, "YY": "%02d" % (d.year % 100),
        "MMMM": _MONTHS[d.month - 1], "MMM": _MONTHS[d.month - 1][:3],
        "MM": "%02d" % d.month, "Mo": ordinal(d.month), "M": str(d.month),
        "DDDD": "%03d" % d.timetuple().tm_yday, "DDD": str(d.timetuple().tm_yday),
        "Do": ordinal(d.day), "DD": "%02d" % d.day, "D": str(d.day),
        "dddd": _DAYS[d.weekday()], "ddd": _DAYS[d.weekday()][:3], "dd": _DAYS[d.weekday()][:2],
        "d": str((d.weekday() + 1) % 7), "e": str((d.weekday() + 1) % 7), "E": str(d.weekday() + 1),
        "HH": "%02d" % d.hour, "H": str(d.hour), "hh": "%02d" % h12, "h": str(h12),
        "kk": "%02d" % (d.hour or 24), "k": str(d.hour or 24),
        "mm": "%02d" % d.minute, "m": str(d.minute), "ss": "%02d" % d.second, "s": str(d.second),
        "SSS": "%03d" % (ms % 1000), "SS": "%02d" % ((ms % 1000) // 10), "S": str((ms % 1000) // 100),
        "A": "AM" if d.hour < 12 else "PM", "a": "am" if d.hour < 12 else "pm",
        "Z": "%s%02d:%02d" % (sign, off_min // 60, off_min % 60),
        "ZZ": "%s%02d%02d" % (sign, off_min // 60, off_min % 60),
        "X": str(int(ms // 1000)), "x": str(int(ms)), "Q": str((d.month - 1) // 3 + 1),
        "W": str(iso_week), "WW": "%02d" % iso_week, "w": str(week), "ww": "%02d" % week,
    }

    def repl(m):
        tok = m.group(0)
        if tok.startswith("["):
            return tok[1:-1]
        return values[tok]

    return _TOKEN_RE.sub(repl, fmt)


_MUSTACHE_RE = re.compile(r"\{\{(\{)?\s*([#^/!&]?)\s*([^}]*?)\s*\}?\}\}", re.S)


def render_template(template: str, date_format: str, time_format: str, now: int) -> str:
    """Render a note template (Mustache without HTML escaping) with the
    variables ``date``, ``time``, ``datetime`` and the section
    ``{{#custom_datetime}}<moment format>{{/custom_datetime}}``; unknown
    variables render empty and unknown sections are dropped.

    Basis: ReactNativeClient/lib/TemplateUtils.js#render.
    """
    view = {
        "date": format_ms(now, date_format),
        "time": format_ms(now, time_format),
        "datetime": format_ms(now, date_format + " " + time_format),
    }

    def render(text: str) -> str:
        out = []
        pos = 0
        while True:
            m = _MUSTACHE_RE.search(text, pos)
            if not m:
                out.append(text[pos:])
                break
            out.append(text[pos:m.start()])
            kind, name = m.group(2), m.group(3).strip()
            pos = m.end()
            if kind == "!":
                continue
            if kind in ("#", "^"):
                close = re.compile(r"\{\{\s*/\s*" + re.escape(name) + r"\s*\}\}")
                depth, scan, end_m = 1, pos, None
                opener = re.compile(r"\{\{\s*[#^]\s*" + re.escape(name) + r"\s*\}\}")
                while True:
                    c = close.search(text, scan)
                    if not c:
                        break
                    o = opener.search(text, scan, c.start())
                    if o:
                        depth += 1
                        scan = o.end()
                        continue
                    depth -= 1
                    if depth == 0:
                        end_m = c
                        break
                    scan = c.end()
                if end_m is None:
                    continue
                inner = text[pos:end_m.start()]
                pos = end_m.end()
                if name == "custom_datetime":
                    if kind == "#":
                        out.append(render(format_ms(now, inner)))
                    continue
                truthy = bool(view.get(name))
                if (kind == "#" and truthy) or (kind == "^" and not truthy):
                    out.append(render(inner))
                continue
            if kind == "/":
                continue
            out.append(str(view.get(name, "")))
        return "".join(out)

    return render(template)
