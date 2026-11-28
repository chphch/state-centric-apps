"""Reminder notifications of Joplin v2.8.6.

Standard library only. ``alarm`` is a joplin.alarms row, ``note`` a
joplin.notes row (stored form).
"""

import shutil
import subprocess
import sys

from joplin_text import js_substring


def make_notification(alarm: dict, note: dict) -> dict:
    """Build the notification of an alarm.

    Returns ``{id, noteId, date, title[, body]}``: ``id`` the alarm id,
    ``date`` the note's ``todo_due`` (epoch ms), ``title`` the first 128
    UTF-16 units of the note title, ``body`` the first 512 of the note body
    (absent when the body is empty).

    Basis: packages/lib/models/Alarm.ts#makeNotification; the entry of
    joplin.scheduled_notifications (packages/lib/services/AlarmServiceDriverNode.ts#scheduleNotification).
    """
    out = {
        'id': alarm['id'],
        'noteId': alarm['note_id'],
        'date': note.get('todo_due') or 0,
        'title': js_substring(note.get('title') or '', 0, 128),
    }
    if note.get('body'):
        out['body'] = js_substring(note['body'], 0, 512)
    return out


def _applescript_string(s: str) -> str:
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def show_notification(notification: dict, app_name: str = 'Joplin') -> bool:
    """Show a system notification for a reminder (effect outside the app).

    Title is the notification title; message is its body, or ``-`` when there
    is none (the app never sends an empty message). Returns True when the
    platform's notifier accepted it.

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#displayDefaultNotification
    (node-notifier with ``appID``, message ``-`` when empty) and
    #displayMacNotification (web Notification on macOS); the mobile drivers
    hand the same title/body to the OS scheduler
    (packages/app-mobile/services/AlarmServiceDriver.*).
    Here: ``osascript`` on macOS, ``notify-send`` on Linux, a PowerShell
    balloon on Windows; other platforms print to stderr.
    """
    title = notification.get('title') or ''
    message = notification.get('body') or '-'
    try:
        if sys.platform == 'darwin' and shutil.which('osascript'):
            script = 'display notification %s with title %s' % (
                _applescript_string(message), _applescript_string(title))
            return subprocess.run(['osascript', '-e', script], check=False).returncode == 0
        if sys.platform.startswith('linux') and shutil.which('notify-send'):
            return subprocess.run(['notify-send', '--app-name', app_name, title, message], check=False).returncode == 0
        if sys.platform.startswith('win') and shutil.which('powershell'):
            def ps_quote(s):
                return "'" + s.replace("'", "''") + "'"
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$n=New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
                "$n.ShowBalloonTip(10000,%s,%s,'Info');Start-Sleep -s 10;$n.Dispose()"
            ) % (ps_quote(title), ps_quote(message))
            return subprocess.run(['powershell', '-NoProfile', '-Command', ps], check=False).returncode == 0
    except OSError:
        pass
    print('[%s] %s: %s' % (app_name, title, message), file=sys.stderr)
    return False
