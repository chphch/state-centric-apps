"""Custom note order (`notes.order`) of Joplin v3.7.22.

`notes.order` is a number; larger shows first in "custom order". New notes
get the creation time in epoch ms. Dragging notes recomputes it here.
"""

import functools

DEFAULT_INTERVAL_BETWEEN_NOTES = 60 * 60 * 1000
"""Basis: lib/models/Note.ts#defaultIntevalBetweenNotes (1 hour in ms)."""


def _field_comp(f1, f2) -> int:
    if f1 == f2:
        return 0
    return -1 if f1 < f2 else 1


def sort_notes(notes: list, orders: list, uncompleted_todos_on_top: bool) -> list:
    """Notes sorted as the note list shows them.

    `orders` is a list of {"by": column, "dir": "ASC"|"DESC"}. Uncompleted
    to-dos first when `uncompleted_todos_on_top`. Strings compare lowercased;
    for `title` the app uses an Intl collator — here a case-folded comparison
    stands in for it. Ties fall back to user_updated_time, user_created_time,
    lowercased title, id (all ascending) so the order is stable.

    Basis: lib/models/Note.ts#sortNotes (must match Note.previews ordering).
    """
    def on_top(n):
        return uncompleted_todos_on_top and n.get("is_todo") and not n.get("todo_completed")

    def identical(a, b):
        r = _field_comp(a.get("user_updated_time"), b.get("user_updated_time"))
        if r:
            return r
        r = _field_comp(a.get("user_created_time"), b.get("user_created_time"))
        if r:
            return r
        r = _field_comp((a.get("title") or "").lower(), (b.get("title") or "").lower())
        if r:
            return r
        return _field_comp(a.get("id"), b.get("id"))

    def cmp(a, b):
        if on_top(a) and not on_top(b):
            return -1
        if not on_top(a) and on_top(b):
            return 1
        for order in orders:
            ap = a.get(order["by"])
            bp = b.get(order["by"])
            if isinstance(ap, str):
                ap = ap.lower()
            if isinstance(bp, str):
                bp = bp.lower()
            r = 0
            if order["by"] == "title":
                ap_c, bp_c = (ap or "").casefold(), (bp or "").casefold()
                r = -1 * _field_comp(ap_c, bp_c)
            else:
                if ap < bp:
                    r = 1
                if ap > bp:
                    r = -1
            if order["dir"] == "ASC":
                r = -r
            if r != 0:
                return r
        return identical(a, b)

    return sorted(notes, key=functools.cmp_to_key(cmp))


CUSTOM_ORDER_COLUMNS = [{"by": "order", "dir": "DESC"}, {"by": "user_created_time", "dir": "DESC"}]
"""Basis: lib/models/Note.ts#customOrderByColumns"""


def next_order_value(orders_in_folder: list, reverse: bool) -> float:
    """`order` for a note created in a notebook when the list sorts by custom order.

    `orders_in_folder` are the `order` values of every note whose parent is
    the notebook (deleted and conflict notes included, as in the app's query).
    With `notes.sortOrder.reverse` on: max + 1 h; off: min − 1 h; an empty
    notebook counts as 0.

    Basis: lib/models/Note.ts#getNextOrderValue; app-desktop/gui/WindowCommandsAndDialogs/commands/newNote.ts.
    """
    if reverse:
        base = max(orders_in_folder) if orders_in_folder else 0
        return float(base or 0) + DEFAULT_INTERVAL_BETWEEN_NOTES
    base = min(orders_in_folder) if orders_in_folder else 0
    return float(base or 0) - DEFAULT_INTERVAL_BETWEEN_NOTES


def insert_notes_at(folder_notes: list, note_ids: list, index: int, uncompleted_todos_on_top: bool, now_ms: int) -> dict:
    """New `order` values after dropping `note_ids` at position `index` of a notebook's list.

    `folder_notes`: the notebook's notes as the app selects them — not
    conflict, not deleted, (only uncompleted when completed to-dos are
    hidden) — each a dict with id, order, user_created_time,
    user_updated_time, is_todo, todo_completed, title.

    Returns {note_id: new_order}. Every id in `note_ids` is in the result
    (those notes also move to the notebook: the caller sets parent_id).
    Other notes appear when the app had to renumber them: notes with order 0
    get previous/2 (or their user_created_time when first), and equal
    neighbours at the drop point are spread by 1 h. User timestamps are not
    changed; updated_time is set to now by the caller. Returns {} when the
    first dropped note is already at `index`.

    Basis: lib/models/Note.ts#insertNotesAt, #updateNoteOrder_.
    """
    if not note_ids:
        return {}
    changes = {}
    notes = [dict(n) for n in folder_notes]

    def resort(ns):
        return sort_notes(ns, CUSTOM_ORDER_COLUMNS, uncompleted_todos_on_top)

    notes = resort(notes)
    for i, n in enumerate(notes):
        if n["id"] == note_ids[0] and index == i:
            return {}

    has_set_order = False
    previous_order = 0
    for i, n in enumerate(notes):
        if not n.get("order"):
            new_order = previous_order / 2 if previous_order else n["user_created_time"]
            n["order"] = new_order
            changes[n["id"]] = new_order
            has_set_order = True
        previous_order = n["order"]
    if has_set_order:
        notes = resort(notes)

    relevant_count = len(notes)
    first_relevant = 0
    last_relevant = len(notes) - 1
    if uncompleted_todos_on_top:
        def uncompleted(n):
            return not (n.get("todo_completed") or not n.get("is_todo"))
        target = next((n for n in notes if n["id"] == note_ids[0]), None)
        if target is not None:
            target_uncompleted = uncompleted(target)
            cond = (lambda n: uncompleted(n)) if target_uncompleted else (lambda n: not uncompleted(n))
            flags = [cond(n) for n in notes]
            relevant_count = sum(1 for f in flags if f)
            first_relevant = flags.index(True) if True in flags else -1
            last_relevant = (len(flags) - 1 - flags[::-1].index(True)) if True in flags else -1

    if not relevant_count:
        new_order = now_ms
        interval = DEFAULT_INTERVAL_BETWEEN_NOTES
    elif index > last_relevant:
        interval = notes[last_relevant]["order"] / (len(note_ids) + 1)
        new_order = notes[last_relevant]["order"] - interval
    elif index <= first_relevant:
        first_order = notes[first_relevant]["order"]
        if first_order >= now_ms:
            interval = DEFAULT_INTERVAL_BETWEEN_NOTES
            new_order = first_order + DEFAULT_INTERVAL_BETWEEN_NOTES
        else:
            interval = (now_ms - first_order) / (len(note_ids) + 1)
            new_order = first_order + interval * len(note_ids)
    else:
        before = notes[index - 1]
        after = notes[index]
        if before["order"] == after["order"]:
            prev = before["order"]
            for i in range(index, -1, -1):
                n = notes[i]
                if n["order"] <= prev:
                    o = prev + DEFAULT_INTERVAL_BETWEEN_NOTES
                    n["order"] = o
                    changes[n["id"]] = o
                    prev = o
                else:
                    prev = n["order"]
            before = notes[index - 1]
            after = notes[index]
        interval = (before["order"] - after["order"]) / (len(note_ids) + 1)
        new_order = after["order"] + interval * len(note_ids)

    for note_id in note_ids:
        changes[note_id] = new_order
        new_order -= interval
    return changes
