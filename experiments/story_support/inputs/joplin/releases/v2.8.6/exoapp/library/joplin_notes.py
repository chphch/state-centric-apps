"""Note computations of Joplin v2.8.6: reminders, custom order, type switch,
to-do completion and the default notebook.

Standard library only. Notes and folders are dicts with the stored column
names of joplin.notes / joplin.folders (times in epoch ms, flags 0/1).
"""

DEFAULT_INTERVAL_BETWEEN_NOTES = 60 * 60 * 1000  # one hour, in ms


def need_alarm(note: dict, now_ms: int) -> bool:
    """True when a note should have a reminder: an uncompleted, non-conflict
    to-do whose ``todo_due`` is now or later.

    Basis: packages/lib/models/Note.ts#needAlarm
    (``is_todo && !todo_completed && todo_due >= now && !is_conflict``), used by
    packages/lib/services/AlarmService.ts#updateNoteNotification.
    """
    return bool(note.get('is_todo')) and not note.get('todo_completed') \
        and (note.get('todo_due') or 0) >= now_ms and not note.get('is_conflict')


def _custom_order_key(note: dict):
    # ORDER BY `order` DESC, user_created_time DESC
    return (-(note.get('order') or 0), -(note.get('user_created_time') or 0))


def insert_notes_at(folder_notes: list, note_ids: list, index: int, now_ms: int) -> dict:
    """Compute the ``order`` values written when notes are dropped at position
    ``index`` of a notebook's custom-ordered list.

    ``folder_notes``: the notebook's non-conflict notes (``id``, ``order``,
    ``user_created_time``); ``note_ids``: the dropped notes, in drop order.
    Returns ``{note_id: new_order}`` for every note whose ``order`` changes:
    notes with ``order`` 0 first get their ``user_created_time``; when the two
    neighbours of the drop position have the same order, the notes from the
    drop position up to the top are spread one hour apart; the dropped notes
    then get evenly spaced values between the neighbours (or below the last
    note, or above the first note up to now, or from now when the notebook is
    empty). Returns {} when the first dropped note is already at ``index``.
    The writes keep ``user_updated_time`` and set the dropped notes'
    ``parent_id`` to the notebook.

    Basis: packages/lib/models/Note.ts#insertNotesAt, #updateNoteOrder_,
    #customOrderByColumns.
    """
    if not note_ids:
        return {}
    notes = [dict(n) for n in folder_notes]
    notes.sort(key=_custom_order_key)

    for i, note in enumerate(notes):
        if note['id'] == note_ids[0] and index == i:
            return {}

    updates = {}

    has_set_order = False
    for note in notes:
        if not note.get('order'):
            note['order'] = note.get('user_created_time')
            updates[note['id']] = note['order']
            has_set_order = True
    if has_set_order:
        notes.sort(key=_custom_order_key)

    count = len(note_ids)
    if not notes:
        new_order = now_ms
        interval = DEFAULT_INTERVAL_BETWEEN_NOTES
    elif index >= len(notes):
        interval = notes[-1]['order'] / (count + 1)
        new_order = notes[-1]['order'] - interval
    elif index == 0:
        first_order = notes[0]['order']
        if first_order >= now_ms:
            interval = DEFAULT_INTERVAL_BETWEEN_NOTES
            new_order = first_order + DEFAULT_INTERVAL_BETWEEN_NOTES
        else:
            interval = (now_ms - first_order) / (count + 1)
            new_order = first_order + interval * count
    else:
        before = notes[index - 1]
        after = notes[index]
        if before['order'] == after['order']:
            previous_order = before['order']
            for i in range(index, -1, -1):
                n = notes[i]
                if n['order'] <= previous_order:
                    o = previous_order + DEFAULT_INTERVAL_BETWEEN_NOTES
                    n['order'] = o
                    updates[n['id']] = o
                    previous_order = o
                else:
                    previous_order = n['order']
            before = notes[index - 1]
            after = notes[index]
        interval = (before['order'] - after['order']) / (count + 1)
        new_order = after['order'] + interval * count

    for note_id in note_ids:
        updates[note_id] = new_order
        new_order -= interval

    return updates


def change_note_type(note: dict, note_type: str) -> dict:
    """Return the note switched to ``'todo'`` or ``'note'``.

    When the type changes, ``is_todo`` is set and ``todo_due`` and
    ``todo_completed`` are reset to 0; an unchanged type returns the note as is.

    Basis: packages/lib/models/Note.ts#changeNoteType, #toggleIsTodo.
    """
    if 'is_todo' not in note:
        raise ValueError('Missing "is_todo" property')
    new_is_todo = 1 if note_type == 'todo' else 0
    if int(note['is_todo'] or 0) == new_is_todo:
        return note
    out = dict(note)
    out['is_todo'] = new_is_todo
    out['todo_due'] = 0
    out['todo_completed'] = 0
    return out


def toggle_todo_completed(note: dict, now_ms: int) -> dict:
    """Return the note with ``todo_completed`` toggled: now when it was 0, else 0.

    Basis: packages/lib/models/Note.ts#toggleTodoCompleted.
    """
    if 'todo_completed' not in note:
        raise ValueError('Missing "todo_completed" property')
    out = dict(note)
    out['todo_completed'] = 0 if note['todo_completed'] else now_ms
    return out


def default_folder(folders: list):
    """Return the most recently created notebook (largest ``created_time``), or None.

    Basis: packages/lib/models/Folder.ts#defaultFolder
    (``ORDER BY created_time DESC LIMIT 1``), used for API notes without a
    notebook (packages/lib/services/rest/routes/notes.ts#requestNoteToNote) and to
    repair ``activeFolderId`` at start (packages/lib/BaseApplication.ts#start).
    """
    best = None
    for f in folders:
        if best is None or (f.get('created_time') or 0) > (best.get('created_time') or 0):
            best = f
    return best
