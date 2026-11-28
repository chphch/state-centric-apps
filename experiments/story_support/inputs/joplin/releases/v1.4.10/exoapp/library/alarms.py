"""Alarm and notification logic of Joplin v1.4.10, and the OS notification effect.

Values are in stored form (epoch ms). Standard library only.
"""

import platform
import shutil
import subprocess
from typing import Optional

from notes import needs_alarm  # same directory


def alarm_actions(note: Optional[dict], alarm: Optional[dict], now_ms: int, is_deleted: bool) -> dict:
    """Decide what AlarmService does after a note's alarm fields change.

    Basis: packages/lib/services/AlarmService.ts#updateNoteNotification:
    - the note is deleted, no longer needs an alarm (notes.needs_alarm), or its
      alarm's trigger_time differs from todo_due -> the alarm row is deleted and
      its notification cleared;
    - then, when the note needs an alarm and has none left -> a row
      (note_id, trigger_time = todo_due) is added and a notification scheduled;
    - an alarm already at the right time only re-schedules the in-memory
      notification when it is not set (desktop driver is not persistent).
    Returns {"delete_alarm": bool, "create_alarm": bool, "schedule_existing": bool}.
    """
    if note is None and not is_deleted:
        return {"delete_alarm": False, "create_alarm": False, "schedule_existing": False}
    need = (not is_deleted) and note is not None and needs_alarm(note, now_ms)
    clear = bool(alarm) and (is_deleted or not need or alarm["trigger_time"] != note.get("todo_due"))
    if alarm and not clear:
        return {"delete_alarm": False, "create_alarm": False, "schedule_existing": True}
    return {"delete_alarm": clear, "create_alarm": need, "schedule_existing": False}


def make_notification(alarm: dict, note: dict) -> dict:
    """Return the notification shown for an alarm.

    Basis: packages/lib/models/Alarm.ts#makeNotification - id = alarm id, date =
    note.todo_due, title = first 128 characters of the title, body = first 512
    characters of the body when the body is not empty.
    """
    out = {"id": alarm["id"], "note_id": alarm["note_id"], "date": note.get("todo_due"),
           "title": (note.get("title") or "")[:128]}
    if note.get("body"):
        out["body"] = note["body"][:512]
    return out


def show_notification(app_id: str, title: str, message: Optional[str]) -> None:
    """Show a desktop notification now (the alarm firing).

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#scheduleNotification
    calls node-notifier with appID, title and message (message '-' when there is
    no body, needed on Windows 7). node-notifier uses the platform notifier;
    this calls osascript on macOS and notify-send on Linux.
    """
    message = message or "-"
    system = platform.system()
    if system == "Darwin" and shutil.which("osascript"):
        script = 'display notification {} with title {}'.format(_applescript_str(message), _applescript_str(title))
        subprocess.run(["osascript", "-e", script], check=False)
    elif shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", app_id, title, message], check=False)


def _applescript_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def next_wakeup(notification_date_ms: int, now_ms: int) -> Optional[int]:
    """Return when the desktop driver's timer next runs for a notification.

    Basis: AlarmServiceDriverNode.ts#scheduleNotification - nothing when the date
    is past; timers longer than one hour are re-armed every hour until the
    remaining interval is under one hour, then fire at the date.
    """
    interval = notification_date_ms - now_ms
    if interval < 0:
        return None
    max_interval = 60 * 60 * 1000
    return now_ms + max_interval if interval >= max_interval else notification_date_ms
