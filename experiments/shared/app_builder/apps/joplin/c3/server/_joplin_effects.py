"""Effects outside the app of Joplin v0.10.65: position, external editor,
attachment files, opening links.

Basis paths are in the app repository; `lib/` is `ReactNativeClient/lib/`.
"""

import json
import os
import shutil
import struct
import subprocess
import urllib.request
import uuid
import webbrowser

from _joplin_items import now_ms

IMAGE_MAX_DIMENSION = 1920  # Basis: lib/models/resource.js (IMAGE_MAX_DIMENSION)
GEOLOCATION_CACHE_MS = 1000 * 60 * 10  # Basis: lib/models/note.js#updateGeolocation

#: Position the mobile dev build always returns. Basis: lib/geolocation-react.js#currentPosition_testResponse
_DEV_POSITION = {"longitude": -3.4596633911132812, "altitude": 0, "latitude": 48.73219093634444}


def _get_json(url, timeout=120):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def current_position(app_type, env):
    """A new position {timestamp, coords: {latitude, longitude, altitude}}.

    Basis: lib/geolocation-node.js#currentPosition (CLI: public IP from
    https://api.ipify.org/?format=json, then https://freegeoip.net/json/<ip>,
    altitude 0; questions Q17) and lib/geolocation-react.js#currentPosition
    (mobile: the fixed test position in dev; the device GPS with high
    accuracy and a 10 s timeout otherwise, which Python cannot reach:
    NotImplementedError). Errors propagate; the caller writes nothing then.
    """
    if app_type == "cli":
        ip = _get_json("https://api.ipify.org/?format=json")["ip"]
        r = _get_json("https://freegeoip.net/json/" + ip)
        return {"timestamp": now_ms(), "coords": {"longitude": r["longitude"], "altitude": 0, "latitude": r["latitude"]}}
    if env == "dev":
        return {"timestamp": now_ms(), "coords": dict(_DEV_POSITION)}
    raise NotImplementedError("device geolocation (navigator.geolocation) is not available outside the mobile app")


def position_for_new_note(cache, app_type, env, track_location=True, geolocation_enabled=True):
    """Position to write on a new note, and the new joplin.geolocation_cache row.

    Basis: lib/models/note.js#updateGeolocation — nothing when setting
    `trackLocation` is 0 or the CLI ran with --update-geolocation-disabled; a
    cached position younger than 10 minutes is reused; a failed fetch gives
    no position. Returns (coords or None, cache). The caller then reloads the
    note and, if it still exists, saves latitude/longitude/altitude (stamped).
    """
    if not track_location or not geolocation_enabled:
        return None, cache
    if cache and cache.get("obtained_at", 0) + GEOLOCATION_CACHE_MS > now_ms():
        return {k: cache[k] for k in ("latitude", "longitude", "altitude")}, cache
    try:
        pos = current_position(app_type, env)
    except Exception:
        return None, cache
    c = pos["coords"]
    new_cache = {"latitude": c["latitude"], "longitude": c["longitude"], "altitude": c.get("altitude") or 0,
                 "obtained_at": pos["timestamp"], "updating": 0}
    return {k: new_cache[k] for k in ("latitude", "longitude", "altitude")}, new_cache


def resolve_editor(setting_editor, env_editor):
    """Editor command of CLI `edit`. Basis: CliClient/app/command-edit.js#action (textEditorPath)."""
    if setting_editor:
        return setting_editor
    if env_editor:
        return env_editor
    raise RuntimeError("No text editor is defined. Please set it using `config editor <editor-path>`")


def edit_with_external_editor(editor, temp_dir, content):
    """Let the user edit text in an external editor; returns the saved text.

    Basis: CliClient/app/command-edit.js#action — the editor setting is split
    on spaces (program, then arguments), the text is written to
    `<tempDir>/<uuid>.md`, the program runs with the file as last argument and
    the terminal attached, the file is read back and removed.
    """
    parts = editor.split(" ")
    path = os.path.join(temp_dir, uuid.uuid4().hex + ".md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    try:
        subprocess.run([parts[0]] + parts[1:] + [path])
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def image_dimensions(path):
    """(width, height) of a PNG, GIF or JPEG file, or None.

    Basis: lib/components/screens/note.js#imageDimensions (Image.getSize).
    """
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", head[6:10])
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                b = f.read(1)
                while b and b != b"\xff":
                    b = f.read(1)
                while b == b"\xff":
                    b = f.read(1)
                if not b:
                    return None
                marker = b[0]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                seg_len = struct.unpack(">H", f.read(2))[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    f.read(1)
                    h, w = struct.unpack(">HH", f.read(4))
                    return w, h
                f.seek(seg_len - 2, 1)
    return None


def _resize_with_tool(source, target, box, quality=None):
    """Resize to fit in box×box without enlargement with an external tool."""
    if shutil.which("magick") or shutil.which("convert"):
        exe = shutil.which("magick") or shutil.which("convert")
        cmd = [exe, source, "-resize", "%dx%d>" % (box, box)]
        if quality:
            cmd += ["-quality", str(quality)]
        subprocess.run(cmd + [target], check=True)
        return True
    if shutil.which("sips"):
        shutil.copyfile(source, target)
        subprocess.run(["sips", "-Z", str(box), target], check=True, stdout=subprocess.DEVNULL)
        return True
    return False


def store_attachment(source_path, target_path, mime, app_type):
    """Write an attached file into the resource directory (joplin.resource_files).

    Basis: CliClient/app/command-attach.js#action, #resizeImage_ (CLI:
    image/jpeg, image/jpg and image/png re-encoded by sharp to fit in
    1920×1920 without enlargement; other files copied, overwriting) and
    lib/components/screens/note.js#attachFile_onPress (mobile: jpeg/png
    re-encoded at 1920×1920 when either side is larger, else at their size,
    JPEG quality 85; other files copied). The Python standard library has no
    image codec: images are resized with ImageMagick or sips when present;
    otherwise an image that already fits is copied unchanged and a larger one
    raises (questions Q8).
    """
    if mime in ("image/jpeg", "image/jpg", "image/png"):
        quality = 85 if app_type == "mobile" else None
        if _resize_with_tool(source_path, target_path, IMAGE_MAX_DIMENSION, quality):
            return
        dims = image_dimensions(source_path)
        if dims and dims[0] <= IMAGE_MAX_DIMENSION and dims[1] <= IMAGE_MAX_DIMENSION:
            shutil.copyfile(source_path, target_path)
            return
        raise RuntimeError("Cannot resize image %s: no image tool available" % source_path)
    shutil.copyfile(source_path, target_path)


def open_url(url):
    """Open a link or the map URL in the system browser.

    Basis: lib/components/note-body-viewer.js (Linking.openURL);
    lib/components/screens/note.js#showOnMap_onPress.
    """
    webbrowser.open(url)
