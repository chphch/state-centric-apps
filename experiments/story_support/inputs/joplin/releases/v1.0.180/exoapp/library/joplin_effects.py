"""Effects of Joplin v1.0.180 on the device: alarms and notifications, the
external editor, profile files, random tokens and start flags.
Standard library only.
"""

from __future__ import annotations

import os
import platform
import secrets
import shlex
import subprocess
import webbrowser

from joplin_items import note_needs_alarm, serialize_for_edit, unserialize_for_edit

__all__ = ["alarm_actions", "alarm_notification", "show_notification", "random_hex_string",
           "open_or_create_file", "external_edit_path", "open_in_external_editor",
           "note_from_external_edit", "write_external_edit", "read_start_flags"]


def alarm_actions(note: dict | None, alarm: dict | None, now: int, is_deleted: bool = False) -> dict:
    """What to do with joplin.alarms after a note write or delete (notes.C6):
    ``{"delete_alarm_id": id or None, "insert": {"note_id", "trigger_time"} or None,
    "keep_alarm_id": id or None}``. An existing alarm is deleted (and its
    notification cancelled) when the note is deleted, no longer needs an
    alarm, or its trigger_time differs from todo_due; a needed alarm is
    inserted when none remains; an alarm already right is kept (the desktop
    re-schedules its in-memory notification if missing).

    Basis: ReactNativeClient/lib/services/AlarmService.js#updateNoteNotification;
    ReactNativeClient/lib/models/Note.js#needAlarm.
    """
    out = {"delete_alarm_id": None, "insert": None, "keep_alarm_id": None}
    if not note and not is_deleted:
        return out
    needs = bool(note) and note_needs_alarm(note.get("is_todo"), note.get("todo_completed"), note.get("todo_due") or 0,
                                            note.get("is_conflict"), now)
    clear = False
    if is_deleted or not needs or (alarm and alarm.get("trigger_time") != (note or {}).get("todo_due")):
        clear = bool(alarm)
    if not clear and alarm:
        out["keep_alarm_id"] = alarm["id"]
        return out
    if clear:
        out["delete_alarm_id"] = alarm["id"]
    if is_deleted or not needs:
        return out
    out["insert"] = {"note_id": note["id"], "trigger_time": note["todo_due"]}
    return out


def alarm_notification(alarm_id: int, note: dict) -> dict:
    """Notification of an alarm: id, date (ms), title (first 128 characters),
    body (first 512 characters, only when the body is not empty).

    Basis: ReactNativeClient/lib/models/Alarm.js#makeNotification.
    """
    out = {"id": alarm_id, "date": note.get("todo_due"), "title": (note.get("title") or "")[:128]}
    if note.get("body"):
        out["body"] = note["body"][:512]
    return out


def show_notification(title: str, body: str, app_id: str = "net.cozic.joplin-desktop") -> None:
    """Show a desktop notification now (the message is ``-`` when the body is
    empty, as on the desktop app). Uses osascript on macOS, notify-send on
    Linux and a PowerShell toast on Windows.

    Basis: ReactNativeClient/lib/services/AlarmServiceDriverNode.js#scheduleNotification.
    """
    message = body or "-"
    system = platform.system()
    try:
        if system == "Darwin":
            script = 'display notification %s with title %s' % (_applescript_str(message), _applescript_str(title))
            subprocess.run(["osascript", "-e", script], check=False)
        elif system == "Windows":
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                  "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                  "$x = $t.GetElementsByTagName('text'); $x.Item(0).AppendChild($t.CreateTextNode(%s)) > $null; $x.Item(1).AppendChild($t.CreateTextNode(%s)) > $null;"
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier(%s).Show([Windows.UI.Notifications.ToastNotification]::new($t))"
                  % (_ps_str(title), _ps_str(message), _ps_str(app_id)))
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
        else:
            subprocess.run(["notify-send", "--app-name=" + app_id, title, message], check=False)
    except FileNotFoundError:
        pass


def _applescript_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ps_str(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def random_hex_string(byte_count: int) -> str:
    """``byte_count`` random bytes as lowercase hex (2 characters per byte);
    ``api.token`` uses 64 bytes.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#randomHexString;
    ReactNativeClient/lib/BaseApplication.js#start.
    """
    return secrets.token_bytes(byte_count).hex()


def open_or_create_file(path: str, default_contents: str) -> None:
    """Create the file with ``default_contents`` when missing, then open it
    with the system's default application (custom CSS buttons).

    Basis: ReactNativeClient/lib/models/Setting.js#metadata (style.customCss.*);
    ReactNativeClient/lib/shim-init-node.js#openOrCreateFile.
    """
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(default_contents)
    _open_with_system(path)


def _open_with_system(path: str) -> None:
    system = platform.system()
    if system == "Darwin":
        subprocess.Popen(["open", path])
    elif system == "Windows":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        try:
            subprocess.Popen(["xdg-open", path])
        except FileNotFoundError:
            webbrowser.open("file://" + path)


def external_edit_path(profile_dir: str, note_id: str) -> str:
    """``<profile>/edit-<note id>.md``.

    Basis: ReactNativeClient/lib/services/ExternalEditWatcher.js#noteIdToFilePath_.
    """
    return "%s/edit-%s.md" % (profile_dir, note_id)


def write_external_edit(path: str, title: str, body: str, resource_dir_name: str, resource_file_names: dict) -> None:
    """Write the note to its external-edit file (also done again whenever the
    note is saved in the app while watched).

    Basis: ReactNativeClient/lib/services/ExternalEditWatcher.js#writeNoteToFile_;
    ExternalEditWatcher.js#updateNoteFile.
    """
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(serialize_for_edit(title, body, resource_dir_name, resource_file_names))


def open_in_external_editor(path: str, editor_command: str = "") -> None:
    """Open the file with setting ``editor`` (command and arguments, the file
    appended; a macOS ``.app`` is launched with ``open -n <app> --args``), or
    with the system default when the setting is empty.

    Basis: ReactNativeClient/lib/services/ExternalEditWatcher.js#openAndWatch;
    ExternalEditWatcher.js#textEditorCommand; ExternalEditWatcher.js#spawnCommand.
    """
    if not editor_command:
        _open_with_system(path)
        return
    parts = shlex.split(editor_command)
    if not parts:
        raise ValueError("Invalid editor command: %s" % editor_command)
    exe, args = parts[0], parts[1:] + [path]
    if platform.system() == "Darwin" and exe.endswith(".app"):
        args = ["-n", exe, "--args"] + args
        exe = "open"
    subprocess.Popen([exe] + args, start_new_session=True)


def note_from_external_edit(path: str, resource_dir_name: str) -> dict:
    """Title and body read back from an external-edit file after a change
    (the caller keeps id and parent_id and saves as a user update).

    Basis: ReactNativeClient/lib/services/ExternalEditWatcher.js#watch;
    ReactNativeClient/lib/models/Note.js#unserializeForEdit.
    """
    with open(path, "r", encoding="utf-8", newline="") as f:
        content = f.read()
    return unserialize_for_edit(content, resource_dir_name)


def read_start_flags(path: str) -> list:
    """Start flags written in ``<profile>/flags.txt`` (split like a command line).

    Basis: ReactNativeClient/lib/BaseApplication.js#readFlagsFromFile.
    """
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        content = f.read().strip()
    if not content:
        return []
    return shlex.split(content)
