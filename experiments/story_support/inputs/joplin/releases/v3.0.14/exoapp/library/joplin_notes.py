"""Note logic of Joplin v3.0.14 that the state schema cannot express.

Notes are dicts with the stored columns of joplin.notes (times in epoch ms,
booleans as 0/1, `order` a number).
"""

import functools
import re
import unicodedata
from urllib.parse import unquote

from joplin_items import unique_title

_MD_LINK_RE = re.compile(r"!?\[([^\]]+?)\]\(.+?\)")
_EMPTY_MD_LINK_RE = re.compile(r"!?\[\]\((.+?)\)")
_TITLE_FILTER_RE = re.compile(r"^[# \n\t*`-]*")

_MARKDOWN_LINK_RE = re.compile(r"\]\((.*?)\)")
_RESOURCE_URL_RE = re.compile(r'^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s".*?")$')
_HTML_RES_RES = [
    re.compile(r"<img[\s\S]*?src=[\"']:/([a-zA-Z0-9]{32})[\"'][\s\S]*?>", re.IGNORECASE),
    re.compile(r"<a[\s\S]*?href=[\"']:/([a-zA-Z0-9]{32})[\"'][\s\S]*?>", re.IGNORECASE),
]

HOUR_MS = 60 * 60 * 1000


def _utf16_prefix(text: str, units: int) -> str:
    """First `units` UTF-16 code units of `text` (JavaScript substring)."""
    out = []
    count = 0
    for ch in text:
        size = 2 if ord(ch) > 0xFFFF else 1
        if count + size > units:
            break
        out.append(ch)
        count += size
    return "".join(out)


def title_from_body(body: str) -> str:
    """Return the automatic title of a note from its body.

    First line of the trimmed body, trimmed, without leading `#`, space, tab,
    `*`, backquote and `-` characters, with Markdown links replaced by their
    text (or their URL when the text is empty), cut to 80 UTF-16 code units.

    Basis: packages/lib/markdownUtils.ts#titleFromBody via
    packages/lib/models/Note.ts#defaultTitle; used by
    packages/app-desktop/gui/NoteEditor/NoteEditor.tsx#onFieldChange and
    packages/lib/components/shared/note-screen-shared.ts#saveNoteButton_press.
    """
    if not body:
        return ""
    lines = body.strip().split("\n")
    title = lines[0].strip()
    title = _TITLE_FILTER_RE.sub("", title, count=1)
    title = _MD_LINK_RE.sub(r"\1", title)
    title = _EMPTY_MD_LINK_RE.sub(r"\1", title)
    return _utf16_prefix(title, 80)


def linked_item_ids(body: str):
    """Return the ids of items linked from a note body, unique, in order of
    first appearance: Markdown links `](:/<id>)` or `](joplin://<id>)`
    (optionally with `#hash` and a quoted title), then HTML `<img src=":/id">`
    and `<a href=":/id">`. Bodies of 32 characters or fewer give none.

    The caller keeps the ids that name a row of joplin.resources to get the
    note's resources.

    Basis: packages/lib/models/Note.ts#linkedItemIds, #linkedResourceIds;
    packages/lib/urlUtils.ts#extractResourceUrls, #parseResourceUrl.
    """
    if not body or len(body) <= 32:
        return []
    found = []
    for m in _MARKDOWN_LINK_RE.finditer(body):
        url_match = _RESOURCE_URL_RE.match(m.group(1))
        if url_match:
            found.append(url_match.group(2))
    for regex in _HTML_RES_RES:
        for m in regex.finditer(body):
            found.append(m.group(1))
    out = []
    for item_id in found:
        if item_id not in out:
            out.append(item_id)
    return out


def linked_resource_ids(body: str, resource_ids):
    """Return the ids of the resources a note body links to.

    `resource_ids` is the set of ids of the rows of joplin.resources.

    Basis: packages/lib/models/Note.ts#linkedResourceIds (linked items whose
    type is resource); packages/lib/services/ResourceService.ts#setAssociatedResources.
    """
    existing = set(resource_ids)
    return [i for i in linked_item_ids(body) if i in existing]


def need_alarm(is_todo: int, todo_completed: int, todo_due: int, is_conflict: int, now: int) -> bool:
    """True when a note must have an alarm: an uncompleted to-do, not a
    conflict, whose due time is now or later.

    Basis: packages/lib/models/Note.ts#needAlarm
    (`is_todo && !todo_completed && todo_due >= now && !is_conflict`).
    """
    return bool(is_todo) and not todo_completed and todo_due >= now and not is_conflict


def notification_text(title: str, body: str):
    """Return (title, body) of a reminder notification: the note title cut to
    128 characters and the body cut to 512 characters (None when the body is
    empty).

    Basis: packages/lib/models/Alarm.ts#makeNotification (`substr(0, 128)`,
    `substr(0, 512)`; JavaScript counts UTF-16 code units).
    """
    t = _utf16_prefix(title or "", 128)
    b = _utf16_prefix(body, 512) if body else None
    return t, b


def _cmp(a, b):
    if a == b:
        return 0
    return -1 if a < b else 1


def sort_notes(notes, orders, uncompleted_todos_on_top: bool):
    """Sort notes the way the note list does.

    `orders` is a list of {"by": column, "dir": "ASC"|"DESC"}. Uncompleted
    to-dos come first when `uncompleted_todos_on_top`. Strings compare
    lowercased (titles with a locale collator in the app; Python uses
    `str.casefold` after NFKD normalisation as an approximation). Ties are
    broken by user_updated_time, user_created_time, lowercased title and id,
    all ascending.

    Basis: packages/lib/models/Note.ts#sortNotes.
    """

    def on_top(n):
        return uncompleted_todos_on_top and n.get("is_todo") and not n.get("todo_completed")

    def collate(s):
        return unicodedata.normalize("NFKD", s or "").casefold()

    def compare(a, b):
        if on_top(a) and not on_top(b):
            return -1
        if not on_top(a) and on_top(b):
            return 1
        r = 0
        for order in orders:
            ap = a.get(order["by"])
            bp = b.get(order["by"])
            if isinstance(ap, str):
                ap = ap.lower()
            if isinstance(bp, str):
                bp = bp.lower()
            if order["by"] == "title":
                r = -1 * _cmp(collate(ap), collate(bp))
            else:
                r = 0
                if ap < bp:
                    r = 1
                if ap > bp:
                    r = -1
            if order["dir"] == "ASC":
                r = -r
            if r != 0:
                return r
        r = _cmp(a.get("user_updated_time"), b.get("user_updated_time"))
        if r:
            return r
        r = _cmp(a.get("user_created_time"), b.get("user_created_time"))
        if r:
            return r
        r = _cmp((a.get("title") or "").lower(), (b.get("title") or "").lower())
        if r:
            return r
        return _cmp(a.get("id"), b.get("id"))

    return sorted(notes, key=functools.cmp_to_key(compare))


CUSTOM_ORDER = [{"by": "order", "dir": "DESC"}, {"by": "user_created_time", "dir": "DESC"}]


def insert_notes_order(folder_id: str, folder_notes, note_ids, index: int, uncompleted_todos_on_top: bool, now: int):
    """Compute the `order` writes of a drag-and-drop in custom order.

    `folder_notes`: the notes with `parent_id` = target folder and
    `is_conflict` = 0 (trashed notes included, completed to-dos left out when
    the setting showCompletedTodos is off), each with id, order,
    user_created_time, user_updated_time, is_todo, todo_completed, title.
    `note_ids`: the dropped notes in order; `index`: the drop position in the
    sorted list.

    Returns the list of writes in the order the app makes them; each is a dict
    {"id", "order"} plus "parent_id" for the dropped notes. Every write also
    sets updated_time = now and keeps user_updated_time. An empty list means
    nothing is written (dropping a note on its own position).

    Basis: packages/lib/models/Note.ts#insertNotesAt, #updateNoteOrder_,
    #customOrderByColumns.
    """
    writes = []
    if not note_ids:
        return writes
    notes = sort_notes([dict(n) for n in folder_notes], CUSTOM_ORDER, uncompleted_todos_on_top)

    for i, n in enumerate(notes):
        if n["id"] == note_ids[0] and index == i:
            return writes

    has_set_order = False
    previous_order = 0
    for i, n in enumerate(notes):
        if not n.get("order"):
            new_order = previous_order / 2 if previous_order else n["user_created_time"]
            n["order"] = new_order
            writes.append({"id": n["id"], "order": new_order})
            has_set_order = True
        previous_order = n["order"]
    if has_set_order:
        notes = sort_notes(notes, CUSTOM_ORDER, uncompleted_todos_on_top)

    relevant_count = len(notes)
    first_idx = 0
    last_idx = len(notes) - 1
    if uncompleted_todos_on_top:
        def uncompleted(n):
            return not (n.get("todo_completed") or not n.get("is_todo"))
        target = next((n for n in notes if n["id"] == note_ids[0]), None)
        if target is not None:
            target_uncompleted = uncompleted(target)
            cond = (lambda n: uncompleted(n)) if target_uncompleted else (lambda n: not uncompleted(n))
            flags = [cond(n) for n in notes]
            relevant_count = sum(1 for f in flags if f)
            first_idx = flags.index(True) if True in flags else -1
            last_idx = (len(flags) - 1 - flags[::-1].index(True)) if True in flags else -1

    default_interval = HOUR_MS
    k = len(note_ids)
    if not relevant_count:
        new_order = now
        interval = default_interval
    elif index > last_idx:
        interval = notes[last_idx]["order"] / (k + 1)
        new_order = notes[last_idx]["order"] - interval
    elif index <= first_idx:
        first_order = notes[first_idx]["order"]
        if first_order >= now:
            interval = default_interval
            new_order = first_order + default_interval
        else:
            interval = (now - first_order) / (k + 1)
            new_order = first_order + interval * k
    else:
        before = notes[index - 1]
        after = notes[index]
        if before["order"] == after["order"]:
            prev = before["order"]
            for i in range(index, -1, -1):
                n = notes[i]
                if n["order"] <= prev:
                    o = prev + default_interval
                    n["order"] = o
                    writes.append({"id": n["id"], "order": o})
                    prev = o
                else:
                    prev = n["order"]
            before = notes[index - 1]
            after = notes[index]
        interval = (before["order"] - after["order"]) / (k + 1)
        new_order = after["order"] + interval * k

    for note_id in note_ids:
        writes.append({"id": note_id, "order": new_order, "parent_id": folder_id})
        new_order -= interval
    return writes


def mobile_duplicate_title(original_title: str, existing_titles, now: int = None) -> str:
    """Title of a note duplicated from the mobile app: the original title, made
    unique among all note titles (so normally `<title> (1)`).

    Basis: packages/lib/models/Note.ts#duplicateMultipleNotes (`ensureUniqueTitle`
    → `uniqueTitle = originalNote.title` → #findUniqueItemTitle);
    packages/app-mobile/components/ScreenHeader/index.tsx.
    """
    return unique_title(original_title, existing_titles, now)


def notes_referencing_text(notes, text: str):
    """Return the ids of notes whose title or body contains `text`.

    Stands in for the full-text search the app runs on a resource id before
    deleting an orphan resource (SearchEngine.search(resourceId)); a note that
    still mentions the id keeps the resource.

    Basis: packages/lib/services/ResourceService.ts#deleteOrphanResources.
    """
    return [n["id"] for n in notes if text in (n.get("title") or "") or text in (n.get("body") or "")]


def url_decode(s: str) -> str:
    """Decode %-escapes like the app's urlDecode (used for link hashes).

    Basis: packages/lib/string-utils.ts#urlDecode via urlUtils.parseResourceUrl.
    """
    return unquote(s)
