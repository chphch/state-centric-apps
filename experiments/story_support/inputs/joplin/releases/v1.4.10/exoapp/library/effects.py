"""Effects outside the app state that Joplin v1.4.10 performs.

Each function does what the cited app code does through the platform.
Standard library only.
"""

import json
import os
import platform
import shlex
import shutil
import subprocess
import urllib.request
from typing import List, Optional


# --------------------------------------------------------------------------
# OS keychain (secure settings)
# --------------------------------------------------------------------------

def _service(app_id: str, setting_key: str) -> str:
    return f"{app_id}.setting.{setting_key}"


def keychain_set(app_id: str, client_id: str, setting_key: str, value: str) -> bool:
    """Store a secure setting in the OS keychain; return False when not possible.

    Basis: packages/lib/services/keychain/KeychainServiceDriver.node.ts#setPassword
    (keytar service `<appId>.setting.<key>`, account `<clientId>@joplin`), called
    by Setting.saveAll for sync.5.password, sync.6.password, sync.8.password and
    encryption.passwordCache. When it fails the app stores the row in the
    settings table instead. The mobile driver always returns False.
    """
    account = f"{client_id}@joplin"
    system = platform.system()
    try:
        if system == "Darwin" and shutil.which("security"):
            r = subprocess.run(["security", "add-generic-password", "-U", "-s", _service(app_id, setting_key),
                                "-a", account, "-w", value], capture_output=True)
            return r.returncode == 0
        if shutil.which("secret-tool"):
            r = subprocess.run(["secret-tool", "store", "--label", _service(app_id, setting_key),
                                "service", _service(app_id, setting_key), "account", account],
                               input=value.encode(), capture_output=True)
            return r.returncode == 0
    except OSError:
        return False
    return False


def keychain_get(app_id: str, client_id: str, setting_key: str) -> Optional[str]:
    """Read a secure setting from the OS keychain (None when absent).

    Basis: KeychainServiceDriver.node.ts#password, read by Setting.load only for
    secure keys that have no row in the settings table.
    """
    account = f"{client_id}@joplin"
    system = platform.system()
    try:
        if system == "Darwin" and shutil.which("security"):
            r = subprocess.run(["security", "find-generic-password", "-s", _service(app_id, setting_key),
                                "-a", account, "-w"], capture_output=True, text=True)
            return r.stdout.rstrip("\n") if r.returncode == 0 else None
        if shutil.which("secret-tool"):
            r = subprocess.run(["secret-tool", "lookup", "service", _service(app_id, setting_key), "account", account],
                               capture_output=True, text=True)
            return r.stdout if r.returncode == 0 and r.stdout else None
    except OSError:
        return None
    return None


def keychain_delete(app_id: str, client_id: str, setting_key: str) -> None:
    """Basis: KeychainServiceDriver.node.ts#deletePassword (used for the probe key
    zz_testingkeychain in KeychainService#detectIfKeychainSupported)."""
    account = f"{client_id}@joplin"
    try:
        if platform.system() == "Darwin" and shutil.which("security"):
            subprocess.run(["security", "delete-generic-password", "-s", _service(app_id, setting_key), "-a", account],
                           capture_output=True)
        elif shutil.which("secret-tool"):
            subprocess.run(["secret-tool", "clear", "service", _service(app_id, setting_key), "account", account],
                           capture_output=True)
    except OSError:
        pass


def detect_keychain_supported(app_id: str, client_id: str) -> int:
    """Return the value of setting `keychain.supported` (1 or 0).

    Basis: packages/lib/services/keychain/KeychainService.ts#detectIfKeychainSupported
    (only run while the setting is -1): write 'mytest' under zz_testingkeychain,
    read it back, delete it; 1 when the read value matches.
    """
    if not keychain_set(app_id, client_id, "zz_testingkeychain", "mytest"):
        return 0
    value = keychain_get(app_id, client_id, "zz_testingkeychain")
    keychain_delete(app_id, client_id, "zz_testingkeychain")
    return 1 if value == "mytest" else 0


# --------------------------------------------------------------------------
# Files of the profile directory
# --------------------------------------------------------------------------

def read_text_file(path: str) -> Optional[str]:
    """Read a UTF-8 file, None when it does not exist.

    Basis: packages/lib/TemplateUtils.js#loadTemplates, packages/lib/CssUtils.js
    #loadCustomCss, KeymapService#loadCustomKeymap read profile files this way.
    """
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write_text_file(path: str, content: str) -> None:
    """Basis: ExternalEditWatcher.js#writeNoteToFile_ and KeymapService#saveCustomKeymap (utf-8 write)."""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def open_or_create_file(path: str, default_contents: str) -> None:
    """Open a custom CSS file in the system editor, creating it first when missing.

    Basis: packages/lib/models/Setting.ts `style.customCss.*` onClick ->
    shim.openOrCreateFile (userstyle.css / userchrome.css in the profile dir).
    """
    if not os.path.exists(path):
        write_text_file(path, default_contents)
    open_external(path)


def load_templates(template_dir: str) -> List[dict]:
    """Return [{label, value}] for every *.md file of the templates directory.

    Basis: packages/lib/TemplateUtils.js#loadTemplates - files sorted by name
    (case-insensitive, accent-sensitive), only names ending with .md.
    """
    if not os.path.isdir(template_dir):
        return []
    names = sorted(os.listdir(template_dir), key=lambda n: n.lower())
    return [{"label": n, "value": read_text_file(os.path.join(template_dir, n))} for n in names if n.endswith(".md")]


def remove_edit_files(profile_dir: str) -> None:
    """Delete leftover external-editing files at start.

    Basis: packages/lib/BaseApplication.ts#start - removeAllThatStartWith(profileDir,
    'edit-'), and the temp directory is removed and recreated.
    """
    for name in os.listdir(profile_dir):
        if name.startswith("edit-"):
            try:
                os.remove(os.path.join(profile_dir, name))
            except OSError:
                pass


def remove_file(path: str) -> None:
    """Basis: ExternalEditWatcher.js#stopWatching (fsDriver.remove of edit-<id>.md)."""
    if os.path.exists(path):
        os.remove(path)


# --------------------------------------------------------------------------
# External programs
# --------------------------------------------------------------------------

def open_external(path_or_url: str) -> None:
    """Open a file or URL with the system default application.

    Basis: bridge().openExternal / openItem used by ExternalEditWatcher.js
    #openAndWatch (no editor command), ResourceEditWatcher#openAndWatch and the
    note properties links.
    """
    system = platform.system()
    if system == "Darwin":
        subprocess.Popen(["open", path_or_url])
    elif system == "Windows":
        os.startfile(path_or_url)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path_or_url])


def open_in_editor(editor_command: str, file_path: str) -> None:
    """Start the text editor of setting `editor` on a file, detached.

    Basis: packages/lib/services/ExternalEditWatcher.js#textEditorCommand and
    #spawnCommand: the command is split like a shell line (no escapes), the
    file is the last argument; a macOS `.app` path runs as
    `open -n <app> --args <args> <file>`. An empty setting opens the file with
    the default application.
    """
    if not editor_command:
        open_external(file_path)
        return
    lex = shlex.shlex(editor_command, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    parts = list(lex)
    path, args = parts[0], parts[1:] + [file_path]
    if platform.system() == "Darwin" and path.endswith(".app"):
        args = ["-n", path, "--args"] + args
        path = "open"
    subprocess.Popen([path] + args, start_new_session=True)


def current_position() -> dict:
    """Return {timestamp, coords: {latitude, longitude, altitude}} of the device.

    Basis: packages/lib/models/Note.js#updateGeolocation (only when setting
    `trackLocation` is on; result cached 10 minutes) with the node driver
    packages/lib/geolocation-node.js (https://freegeoip.app/json/, altitude 0).
    The mobile app uses the device location service instead.
    """
    import time
    with urllib.request.urlopen("https://freegeoip.app/json/") as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "latitude" not in data or "longitude" not in data:
        raise ValueError(f"Invalid geolocation response: {json.dumps(data)}")
    return {"timestamp": int(time.time() * 1000),
            "coords": {"longitude": data["longitude"], "altitude": 0, "latitude": data["latitude"]}}
