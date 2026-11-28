"""To-do reminders (`alarms` rows) of Joplin v3.7.22."""

from note_text import utf16_substring


def need_alarm(is_todo: int, todo_completed: int, todo_due: int, is_conflict: int, now_ms: int) -> bool:
    """A note needs an alarm when it is an open to-do, due now or later, and not a conflict copy.

    Basis: lib/models/Note.ts#needAlarm.
    """
    return bool(is_todo) and not todo_completed and todo_due >= now_ms and not is_conflict


def alarm_action(note, alarm, now_ms: int, is_deleted: bool = False) -> str:
    """What AlarmService does for a note: 'keep', 'clear', 'create' or 'replace'.

    `note`: dict with is_todo, todo_completed, todo_due, is_conflict (None
    when the note no longer exists); `alarm`: the note's alarm row or None.
    An existing alarm is cleared when the note is deleted, no longer needs an
    alarm, or its trigger_time differs from todo_due; a needed alarm is
    (re)created with trigger_time = todo_due.

    Basis: lib/services/AlarmService.ts#updateNoteNotification.
    """
    if note is None and not is_deleted:
        return "keep"
    needs = (not is_deleted) and note is not None and need_alarm(note["is_todo"], note["todo_completed"], note["todo_due"], note["is_conflict"], now_ms)
    clear = False
    if is_deleted or not needs or (alarm and alarm["trigger_time"] != note["todo_due"]):
        clear = bool(alarm)
    if not clear and alarm:
        return "keep"
    if not needs:
        return "clear" if clear else "keep"
    return "replace" if clear else "create"


def make_notification(alarm_id: int, note_id: str, todo_due: int, title: str, body: str) -> dict:
    """Notification shown when an alarm fires: title cut to 128 and body to 512 UTF-16 units; no body when empty.

    Basis: lib/models/Alarm.ts#makeNotification.
    """
    n = {"id": alarm_id, "noteId": note_id, "date": todo_due, "title": utf16_substring(title or "", 0, 128)}
    if body:
        n["body"] = utf16_substring(body, 0, 512)
    return n
