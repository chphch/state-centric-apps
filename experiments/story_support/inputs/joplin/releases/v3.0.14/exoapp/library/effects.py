"""Effects of Joplin v3.0.14 outside its state: OS notifications, attachment
files, the OS keychain, the settings file and the geolocation lookup.

Standard library only. Each function says which app code it stands for.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

# ---------------------------------------------------------------------------
# Alarm notifications (desktop / CLI driver)
# ---------------------------------------------------------------------------

_timers = {}          # alarm id -> {'notification': dict, 'timer': threading.Timer}
_MAX_INTERVAL_MS = 60 * 60 * 1000


def show_notification(title: str, body: str = '') -> None:
    """Show an OS notification now with ``title`` and ``body`` ('-' when empty).

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#displayDefaultNotification,
    #displayMacNotification (node-notifier / Electron Notification).
    """
    message = body or '-'
    try:
        if sys.platform == 'darwin':
            script = 'display notification {} with title {}'.format(json.dumps(message), json.dumps(title))
            subprocess.run(['osascript', '-e', script], check=False)
        elif sys.platform.startswith('linux'):
            subprocess.run(['notify-send', title, message], check=False)
        else:
            print(f'[notification] {title}: {message}')
    except FileNotFoundError:
        print(f'[notification] {title}: {message}')


def schedule_notification(notification: dict, on_trigger=None) -> None:
    """Arm a timer that shows ``notification`` at ``notification['date']``
    (epoch ms): nothing for a past date; intervals of an hour or more are
    re-armed every hour; when it fires the notification is shown, forgotten,
    and ``on_trigger(note_id)`` is called (the app emits NoteAlarmTrigger).

    ``notification`` is the dict from notes.make_notification.

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#scheduleNotification.
    """
    interval = notification['date'] - int(time.time() * 1000)
    if interval < 0:
        return
    nid = notification['id']
    old = _timers.get(nid)
    if old:
        old['timer'].cancel()

    if interval >= _MAX_INTERVAL_MS:
        def rearm():
            if nid not in _timers:
                return
            schedule_notification(_timers[nid]['notification'], on_trigger)
        t = threading.Timer(_MAX_INTERVAL_MS / 1000, rearm)
    else:
        def fire():
            show_notification(notification['title'], notification.get('body', ''))
            clear_notification(nid)
            if on_trigger:
                on_trigger(notification['noteId'])
        t = threading.Timer(interval / 1000, fire)
    t.daemon = True
    _timers[nid] = {'notification': dict(notification), 'timer': t}
    t.start()


def clear_notification(alarm_id: int) -> None:
    """Cancel the timer of an alarm, if any.

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#clearNotification.
    """
    entry = _timers.pop(alarm_id, None)
    if entry:
        entry['timer'].cancel()


def notification_is_set(alarm_id: int) -> bool:
    """Whether a timer is armed for the alarm (the desktop driver's notifications
    are not persistent, so the app re-arms them at start).

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#notificationIsSet,
    #hasPersistentNotifications; AlarmService.ts#updateNoteNotification.
    """
    return alarm_id in _timers


# ---------------------------------------------------------------------------
# Attachment files
# ---------------------------------------------------------------------------

def store_resource_file(source_path: str, target_path: str) -> int:
    """Copy a file into the resource folder (overwriting) and return its size
    in bytes, which the app stores in ``resources.size``.

    Basis: packages/lib/shim-init-node.ts#createResourceFromPath
    (``fs.copy(filePath, targetPath, { overwrite: true })``, ``stat().size``).
    Image resizing to 1920 px is not done here (questions file, 15).
    """
    if not os.path.exists(source_path):
        raise FileNotFoundError(f'Cannot access {source_path}')
    os.makedirs(os.path.dirname(target_path) or '.', exist_ok=True)
    shutil.copyfile(source_path, target_path)
    return os.stat(target_path).st_size


def write_resource_bytes(target_path: str, content: bytes) -> int:
    """Write attachment bytes to their file and return the size.

    Basis: packages/lib/models/Resource.ts#updateResourceBlobContent (copy of
    the new blob over the old file).
    """
    os.makedirs(os.path.dirname(target_path) or '.', exist_ok=True)
    with open(target_path, 'wb') as f:
        f.write(content)
    return len(content)


def remove_resource_file(path: str) -> None:
    """Delete an attachment file; no error when it is missing.

    Basis: packages/lib/models/Resource.ts#batchDelete (``fsDriver().remove(path)``).
    """
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def copy_resource_file(source_path: str, target_path: str) -> None:
    """Copy an attachment file when the source exists (duplicate resource).

    Basis: packages/lib/models/Resource.ts#duplicateResource.
    """
    if os.path.exists(source_path):
        shutil.copyfile(source_path, target_path)


# ---------------------------------------------------------------------------
# Settings file and keychain
# ---------------------------------------------------------------------------

SETTINGS_SCHEMA_URL = 'https://joplinapp.org/schema/settings.json'


def read_settings_file(path: str) -> dict:
    """Values of ``settings.json`` ({} when missing). Invalid JSON: the file is
    renamed ``<path>-<ms>-invalid.bak`` and {} is returned. ``$id`` and
    ``$schema`` are dropped.

    Basis: packages/lib/models/settings/FileHandler.ts#load.
    """
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf8') as f:
        text = f.read()
    try:
        values = json.loads(text)
    except ValueError:
        os.replace(path, f'{path}-{int(time.time() * 1000)}-invalid.bak')
        return {}
    values.pop('$id', None)
    values.pop('$schema', None)
    return values


def write_settings_file(path: str, values: dict, previous: dict = None) -> None:
    """Write ``settings.json``: ``$schema`` first, then the values, tab-indented,
    trailing newline; keys present in the previous file but not in ``values``
    are kept (settings of plugins not loaded); a value of None removes a key.

    Basis: packages/lib/models/settings/FileHandler.ts#save;
    packages/lib/models/Setting.ts#saveAll (keys not set are passed as
    undefined, which JSON.stringify drops).
    """
    merged = dict(values)
    for k, v in (previous or {}).items():
        if k not in merged:
            merged[k] = v
    merged = {k: v for k, v in merged.items() if v is not None}
    text = json.dumps({'$schema': SETTINGS_SCHEMA_URL, **merged}, indent='\t', ensure_ascii=False) + '\n'
    with open(path, 'w', encoding='utf8') as f:
        f.write(text)


def _keychain_ids(app_id: str, client_id: str, key: str):
    """keytar service ``<appId>.setting.<key>`` and account ``<clientId>@joplin``."""
    return f'{app_id}.setting.{key}', f'{client_id}@joplin'


def keychain_get(app_id: str, client_id: str, key: str):
    """Read the secret of setting ``key`` from the OS keychain (None when absent).

    Basis: packages/lib/services/keychain/KeychainServiceDriver.node.ts#password
    (keytar service ``${appId}.setting.<key>``, account ``${clientId}@joplin``);
    packages/lib/models/Setting.ts#load for secure keys.
    """
    service, account = _keychain_ids(app_id, client_id, key)
    try:
        if sys.platform == 'darwin':
            r = subprocess.run(['security', 'find-generic-password', '-s', service,
                                '-a', account, '-w'], capture_output=True, text=True)
            return r.stdout.rstrip('\n') if r.returncode == 0 else None
        if sys.platform.startswith('linux'):
            r = subprocess.run(['secret-tool', 'lookup', 'service', service, 'account', account],
                               capture_output=True, text=True)
            return r.stdout if r.returncode == 0 and r.stdout else None
    except FileNotFoundError:
        return None
    return None


def keychain_set(app_id: str, client_id: str, key: str, value: str) -> bool:
    """Write the secret of setting ``key``; False when the keychain is not
    available (the app then stores the value in the ``settings`` table).

    Basis: KeychainServiceDriver.node.ts#setPassword; packages/lib/models/Setting.ts#saveAll.
    """
    service, account = _keychain_ids(app_id, client_id, key)
    try:
        if sys.platform == 'darwin':
            r = subprocess.run(['security', 'add-generic-password', '-U', '-s', service,
                                '-a', account, '-w', value], capture_output=True)
            return r.returncode == 0
        if sys.platform.startswith('linux'):
            r = subprocess.run(['secret-tool', 'store', '--label', service, 'service', service,
                                'account', account], input=value, text=True, capture_output=True)
            return r.returncode == 0
    except FileNotFoundError:
        return False
    return False


def keychain_delete(app_id: str, client_id: str, key: str) -> None:
    """Remove the secret of setting ``key`` from the keychain.

    Basis: KeychainServiceDriver.node.ts#deletePassword;
    packages/lib/models/Setting.ts#deleteKeychainPasswords.
    """
    service, account = _keychain_ids(app_id, client_id, key)
    try:
        if sys.platform == 'darwin':
            subprocess.run(['security', 'delete-generic-password', '-s', service, '-a', account],
                           capture_output=True)
        elif sys.platform.startswith('linux'):
            subprocess.run(['secret-tool', 'clear', 'service', service, 'account', account],
                           capture_output=True)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
# Geolocation
# ---------------------------------------------------------------------------

def current_position(timeout_s: float = 10.0) -> dict:
    """Device position from IP geolocation: ``https://ipwho.is/`` first, then
    ``http://www.geoplugin.net/json.gp``; altitude is 0. Returns
    ``{'timestamp': ms, 'coords': {'latitude', 'longitude', 'altitude'}}`` or
    raises when both fail.

    Basis: packages/lib/geolocation-node.ts#currentPosition (desktop/CLI; used by
    packages/lib/models/Note.ts#updateGeolocation, which caches it 10 minutes).
    """
    def fetch(url):
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            return json.loads(r.read().decode('utf8'))

    try:
        r = fetch('https://ipwho.is/')
        if 'latitude' in r and 'longitude' in r:
            return {'timestamp': int(time.time() * 1000),
                    'coords': {'latitude': r['latitude'], 'longitude': r['longitude'], 'altitude': 0}}
    except Exception:
        pass
    r = fetch('http://www.geoplugin.net/json.gp')
    if 'geoplugin_latitude' not in r or 'geoplugin_longitude' not in r:
        raise RuntimeError('Could not get geolocation from any of the services')
    return {'timestamp': int(time.time() * 1000),
            'coords': {'latitude': float(r['geoplugin_latitude']),
                       'longitude': float(r['geoplugin_longitude']), 'altitude': 0}}
