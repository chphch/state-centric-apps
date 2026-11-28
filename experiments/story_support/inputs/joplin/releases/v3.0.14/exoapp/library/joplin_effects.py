"""Effects outside the state that Joplin v3.0.14 performs.

Each function does, with the Python standard library, the outside effect the
app's code does. They take values in their stored form.
"""

import json
import os
import platform
import shutil
import subprocess
import time
import urllib.request

GEOLOCATION_CACHE_MS = 10 * 60 * 1000
_geolocation_cache = {"timestamp": 0, "coords": None}


def _fetch_json(url: str, timeout: float = 10.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - fixed service URLs
        if r.status != 200:
            raise RuntimeError(f"Could not get geolocation: {r.read().decode('utf-8', 'replace')}")
        return json.loads(r.read().decode("utf-8"))


def current_position(now_ms: int = None):
    """Return the device position as {"latitude", "longitude", "altitude"}
    (altitude 0), or None when no service answers.

    The desktop app asks IP geolocation services in turn: https://ipwho.is/
    (fields latitude, longitude), then http://www.geoplugin.net/json.gp
    (geoplugin_latitude, geoplugin_longitude). A position younger than 10
    minutes is reused. Used only when the setting trackLocation is on.

    Basis: packages/lib/geolocation-node.ts#currentPosition;
    packages/lib/models/Note.ts#updateGeolocation (10-minute cache). The mobile
    app uses the device location service instead
    (packages/app-mobile/utils/geolocation-react.js), which Python cannot reach.
    """
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    if _geolocation_cache["coords"] and _geolocation_cache["timestamp"] + GEOLOCATION_CACHE_MS > now:
        return dict(_geolocation_cache["coords"])
    services = [
        ("https://ipwho.is/", "latitude", "longitude"),
        ("http://www.geoplugin.net/json.gp", "geoplugin_latitude", "geoplugin_longitude"),
    ]
    for url, lat_key, lon_key in services:
        try:
            r = _fetch_json(url)
            if lat_key not in r or lon_key not in r:
                raise ValueError(f"Invalid geolocation response: {json.dumps(r)}")
            coords = {"latitude": float(r[lat_key]), "longitude": float(r[lon_key]), "altitude": 0}
            _geolocation_cache["timestamp"] = now
            _geolocation_cache["coords"] = coords
            return dict(coords)
        except Exception:  # the app logs and tries the next service
            continue
    return None


def format_coordinate(value, places: int) -> str:
    """Text form the app gives latitude/longitude (8 decimals) and altitude
    (4 decimals) when reading a note.

    Basis: packages/lib/models/Note.ts#filter (`Number(x).toFixed(n)`).
    """
    return f"{float(value or 0):.{places}f}"


def show_notification(title: str, body: str = None, app_id: str = "net.cozic.joplin-desktop") -> bool:
    """Show a desktop notification for a reminder.

    The app shows `title` and `body` ("-" when there is no body) with the OS
    notifier (Electron Notification on macOS, node-notifier elsewhere). Here:
    macOS `osascript`, Linux `notify-send`, Windows a PowerShell toast is not
    available in the standard library so the notification is printed.
    Returns True when an OS notifier was called.

    Basis: packages/lib/services/AlarmServiceDriverNode.ts#displayDefaultNotification,
    #displayMacNotification.
    """
    message = body if body else "-"
    system = platform.system()
    try:
        if system == "Darwin":
            script = 'display notification {} with title {}'.format(
                json.dumps(message), json.dumps(title))
            subprocess.run(["osascript", "-e", script], check=False)
            return True
        if system == "Linux" and shutil.which("notify-send"):
            subprocess.run(["notify-send", "--app-name", app_id, title, message], check=False)
            return True
    except OSError:
        pass
    print(f"[{app_id}] {title}: {message}")
    return False


def read_source_file(path: str) -> bytes:
    """Read the file the user attaches; the app refuses a missing file with
    "Cannot access <path>".

    Basis: packages/lib/shim-init-node.ts#createResourceFromPath
    (`fs.pathExists`, then copy into the resources directory).
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"Cannot access {path}")
    with open(path, "rb") as f:
        return f.read()


def write_resource_file(resource_dir: str, filename: str, content: bytes) -> str:
    """Write an attachment's content to `<resource_dir>/<filename>` (the place
    the app keeps joplin.resource_files rows) and return the path.

    Basis: packages/lib/models/Resource.ts#fullPath;
    packages/lib/shim-init-node.ts#createResourceFromPath (`fs.copy`, overwrite).
    """
    os.makedirs(resource_dir, exist_ok=True)
    path = os.path.join(resource_dir, filename)
    with open(path, "wb") as f:
        f.write(content)
    return path


def remove_resource_file(resource_dir: str, filename: str) -> None:
    """Delete an attachment's file; a missing file is not an error.

    Basis: packages/lib/models/Resource.ts#batchDelete (`fsDriver().remove(path)`).
    """
    try:
        os.remove(os.path.join(resource_dir, filename))
    except FileNotFoundError:
        pass
