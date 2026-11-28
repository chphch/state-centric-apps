"""Files Zotero 6.0.0 keeps outside the database: attachment storage directories,
full-text and reader caches, annotation images, and JSON files in the profile.
These are effects outside the state tables (the file system) and the path logic
that the attachment `path` column depends on.

Standard library only.
"""

import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import webbrowser

LINK_MODE_IMPORTED_FILE = 0
LINK_MODE_IMPORTED_URL = 1
LINK_MODE_LINKED_FILE = 2
LINK_MODE_LINKED_URL = 3
LINK_MODE_EMBEDDED_IMAGE = 4
BASE_PATH_PLACEHOLDER = "attachments:"
PDF_STATE_FILE = ".zotero-pdf-state"
SYNC_STATE_TO_UPLOAD = 0
SYNC_STATE_TO_DOWNLOAD = 1
SYNC_STATE_IN_SYNC = 2

_EMBEDDED_IMAGE_EXT = {
    "image/apng": "apng", "image/avif": "avif", "image/gif": "gif", "image/jpeg": "jpg",
    "image/png": "png", "image/svg+xml": "svg", "image/webp": "webp", "image/bmp": "bmp",
}


def storage_directory(data_dir, key):
    """`<data dir>/storage/<KEY>`; the key must match ^[A-Z0-9]{8}$.
    Basis: chrome/content/zotero/xpcom/attachments.js#getStorageDirectoryByLibraryAndKey."""
    if not isinstance(key, str) or not re.match(r"^[A-Z0-9]{8}$", key):
        raise ValueError("key must be an 8-character string")
    return os.path.join(data_dir, "storage", key)


def valid_file_name(name, skip_xml=False):
    """Make a string usable as a file name.

    Removes / \\ ? * : | " < >; tabs/newlines → space; thin spaces → space;
    zero-width spaces removed; unless skip_xml, XML-invalid characters removed
    and NFC applied; a leading dot removed; empty, '.' or '..' → '_'.
    Basis: chrome/content/zotero/xpcom/file.js#getValidFileName.
    """
    name = re.sub(r'[/\\?*:|"<>]', "", name)
    name = re.sub(r"[\r\n\t]+", " ", name)
    name = re.sub("[ - ]", " ", name)
    name = re.sub("[​-‎]", "", name)
    if not skip_xml:
        name = re.sub("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff￾￿]", "", name)
        name = unicodedata.normalize("NFC", name)
    name = re.sub(r"^\.", "", name)
    if not name or name in (".", ".."):
        name = "_"
    return name


def unique_path(path):
    """`path`, or `name-1.ext`, `name-2.ext`, … when it exists (copy to unique).
    Basis: chrome/content/zotero/xpcom/file.js#copyToUnique (Mozilla
    nsIFile.createUnique, which also shortens over-long names; not reproduced)."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists("%s-%d%s" % (base, n, ext)):
        n += 1
    return "%s-%d%s" % (base, n, ext)


def base_relative_path(path, base_attachment_path):
    """`attachments:<relative path>` with `/` separators when `path` is inside the
    base directory, else `path` unchanged.
    Basis: chrome/content/zotero/xpcom/attachments.js#getBaseDirectoryRelativePath."""
    if not path or path.startswith(BASE_PATH_PLACEHOLDER) or not base_attachment_path:
        return path
    base = os.path.normpath(base_attachment_path)
    p = os.path.normpath(path)
    try:
        inside = os.path.commonpath([base, p]) == base and p != base
    except ValueError:
        inside = False
    if not inside:
        return path
    base = base.replace("\\", "/")
    p = p.replace("\\", "/")
    if not base.endswith("/"):
        base += "/"
    return BASE_PATH_PLACEHOLDER + p[len(base):]


def resolve_relative_path(path, base_attachment_path):
    """Absolute path for `attachments:<relative>`, or None when not relative or no base.
    Basis: chrome/content/zotero/xpcom/attachments.js#resolveRelativePath, #fixPathSlashes."""
    if not path.startswith(BASE_PATH_PLACEHOLDER) or not base_attachment_path:
        return None
    rel = path[len(BASE_PATH_PLACEHOLDER):]
    joined = os.path.join(os.path.normpath(base_attachment_path), rel)
    if os.sep == "\\":
        return joined.replace("/", "\\")
    return joined.replace("\\", "/")


def attachment_file_path(data_dir, key, link_mode, path, base_attachment_path=""):
    """Absolute file path of an attachment, or None (link, no path, invalid path).

    Stored files: `storage:<name>` in its storage directory (names starting
    `.zotero` are ignored); linked files: `attachments:` paths resolved against the
    base directory, other paths as stored.
    Basis: chrome/content/zotero/xpcom/data/item.js#getFilePath.
    """
    if link_mode == LINK_MODE_LINKED_URL or not path:
        return None
    if link_mode in (LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL, LINK_MODE_EMBEDDED_IMAGE):
        if "storage:" not in path:
            return None
        name = path[8:]
        if name.startswith(".zotero"):
            return None
        return os.path.join(os.path.normpath(storage_directory(data_dir, key)), name)
    if path.startswith(BASE_PATH_PLACEHOLDER):
        return resolve_relative_path(path, base_attachment_path)
    return path


def file_base_name_from_item(format_string, first_creator, date_value, title):
    """File base name from the rename template (pref attachmentRenameFormatString).

    `%c` first creator, `%y` year (first 4 characters of the stored date, `0000`
    = none), `%t` title; `{n}` after a marker truncates to n characters; a `{…}`
    block whose value is empty is dropped. HTML tags are removed and the result is
    made a valid file name.
    Basis: chrome/content/zotero/xpcom/attachments.js#getFileBaseNameFromItem
    (Zotero.Utilities.cleanTags is absent; tags are stripped with a regexp, questions Q8).
    """
    year = ""
    if date_value:
        year = date_value[:4]
        if year == "0000":
            year = ""
    values = {"%c": first_creator or "", "%y": year, "%t": title or ""}
    s = format_string
    for marker in ("%c", "%y", "%t"):
        value = values[marker]
        pattern = re.compile(r"\{?([^%{}]*)" + re.escape(marker) + r"(\{[0-9]+\})?([^%{}]*)\}?")
        if not value:
            if pattern.search(s):
                s = pattern.sub("", s, count=1)
                continue

        def repl(m, value=value):
            max_chars = re.sub(r"[^0-9]+", "", m.group(2)) if m.group(2) else ""
            v = value[: int(max_chars)] if max_chars else value
            return m.group(1) + v + m.group(3)

        s = pattern.sub(repl, s, count=1)
    s = re.sub(r"<[^>]*>", "", s)
    return valid_file_name(s)


def guess_content_type(path):
    """MIME type of a file: PDF and HTML sniffed from the first bytes, otherwise
    by extension; `application/octet-stream` when unknown.
    Basis: chrome/content/zotero/xpcom/mime.js#getMIMETypeFromFile (approximation,
    questions Q9); chrome/content/zotero/xpcom/attachments.js#importFromFile."""
    try:
        with open(path, "rb") as f:
            head = f.read(1024)
    except OSError:
        head = b""
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    low = head.lstrip().lower()
    if low.startswith(b"<!doctype html") or low.startswith(b"<html"):
        return "text/html"
    guess, _ = mimetypes.guess_type(path)
    return guess or "application/octet-stream"


def import_file(data_dir, key, source_path, file_base_name=None, move=False):
    """Copy (or move) a file into a new storage directory and return the stored
    `path` value `storage:<name>`.

    The directory is recreated empty; the name is the valid source name, or
    `file_base_name` + the source extension; an existing name gets a unique suffix.
    Windows shortcuts (.lnk) are refused.
    Basis: chrome/content/zotero/xpcom/attachments.js#importFromFile, #createDirectoryForItem.
    """
    leaf = os.path.basename(source_path)
    if leaf.endswith(".lnk"):
        raise ValueError("Cannot add Windows shortcut")
    if file_base_name:
        ext = os.path.splitext(leaf)[1]
        new_name = file_base_name + ext
    else:
        new_name = valid_file_name(leaf)
    dest_dir = storage_directory(data_dir, key)
    shutil.rmtree(dest_dir, ignore_errors=True)
    os.makedirs(dest_dir, exist_ok=True)
    dest = unique_path(os.path.join(dest_dir, new_name))
    if move:
        shutil.move(source_path, dest)
    else:
        shutil.copy2(source_path, dest)
    return "storage:" + os.path.basename(dest)


def import_embedded_image(data_dir, key, data, content_type):
    """Write a note's embedded image as `image.<ext>` in a new storage directory and
    return `storage:image.<ext>`; unsupported types raise ValueError.
    Basis: chrome/content/zotero/xpcom/attachments.js#importEmbeddedImage."""
    ext = _EMBEDDED_IMAGE_EXT.get(content_type)
    if not ext:
        raise ValueError("Unsupported embedded image content type '%s'" % content_type)
    dest_dir = storage_directory(data_dir, key)
    shutil.rmtree(dest_dir, ignore_errors=True)
    os.makedirs(dest_dir, exist_ok=True)
    name = "image." + ext
    with open(os.path.join(dest_dir, name), "wb") as f:
        f.write(data)
    return "storage:" + name


def rename_attachment_file(file_path, new_name, overwrite=False, unique=False):
    """Rename an attachment file in place; returns the new name, or -1 when the
    target exists (no overwrite/unique), or -2 on error.

    The new name is made valid; the file's modification time is set to now first
    (so the file syncs). The caller then sets `path` and, for stored files,
    storageHash NULL and syncState 0.
    Basis: chrome/content/zotero/xpcom/data/item.js#renameAttachmentFile, #relinkAttachmentFile.
    """
    new_name = valid_file_name(new_name)
    directory = os.path.dirname(file_path)
    if os.path.basename(file_path) == new_name:
        return new_name
    dest = os.path.join(directory, new_name)
    if os.path.exists(dest) and not overwrite:
        if not unique:
            return -1
        dest = unique_path(dest)
    try:
        os.utime(file_path, None)
        os.replace(file_path, dest)
    except OSError:
        return -2
    return os.path.basename(dest)


def copy_storage_directory(data_dir, from_key, to_key):
    """Copy an attachment's storage directory to another attachment (copy to another
    library, note image copies). Basis: chrome/content/zotero/xpcom/attachments.js#copyAttachmentToLibrary,
    #copyEmbeddedImage."""
    src = storage_directory(data_dir, from_key)
    dst = storage_directory(data_dir, to_key)
    shutil.rmtree(dst, ignore_errors=True)
    if os.path.isdir(src):
        shutil.copytree(src, dst)
    else:
        os.makedirs(dst, exist_ok=True)


def move_storage_directory(data_dir, from_key, to_key):
    """Move an attachment's storage directory (move to another library).
    Basis: chrome/content/zotero/xpcom/attachments.js#moveAttachmentToLibrary."""
    src = storage_directory(data_dir, from_key)
    dst = storage_directory(data_dir, to_key)
    if os.path.isdir(src):
        shutil.rmtree(dst, ignore_errors=True)
        shutil.move(src, dst)


def remove_storage_directory(data_dir, key):
    """Delete an attachment's storage directory and everything in it (file, full-text
    cache, reader state). Basis: chrome/content/zotero/xpcom/data/item.js#_eraseData;
    chrome/content/zotero/xpcom/data/library.js#_eraseData."""
    shutil.rmtree(storage_directory(data_dir, key), ignore_errors=True)


def delete_attachment_file(file_path):
    """Delete only the attachment's file; the caller sets syncState 1.
    Basis: chrome/content/zotero/xpcom/data/item.js#deleteAttachmentFile."""
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
        return True
    except OSError:
        return False


def file_md5(path):
    """MD5 hex of a file. Basis: chrome/content/zotero/xpcom/data/item.js#attachmentHash."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def file_mod_time_ms(path):
    """File modification time in ms, at least 1.
    Basis: chrome/content/zotero/xpcom/data/item.js#attachmentModificationTime."""
    t = int(os.stat(path).st_mtime * 1000)
    return t if t >= 1 else 1


def file_sync_state(path, stored_mtime, stored_hash, current_state):
    """New syncState for a stored file before file sync, or None for no change.

    No path → 2 (in sync); missing file → 1 (to download); already 0 → no change;
    same mtime (equal, equal to the second, or exactly one hour apart) → no
    change; different mtime but same MD5 → no change (the file's time is reset to
    stored_mtime); else 0 (to upload).
    Basis: chrome/content/zotero/xpcom/storage/storageLocal.js#_checkForUpdatedFile,
    #checkFileModTime.
    """
    if not path:
        return SYNC_STATE_IN_SYNC
    if not os.path.exists(path):
        return SYNC_STATE_TO_DOWNLOAD
    if current_state == SYNC_STATE_TO_UPLOAD:
        return None
    fmtime = max(int(os.stat(path).st_mtime * 1000), 0)
    if stored_mtime is not None:
        if (fmtime == stored_mtime or fmtime // 1000 == stored_mtime // 1000
                or abs(fmtime // 1000 - stored_mtime // 1000) == 3600):
            return None
    if stored_hash and stored_hash == file_md5(path):
        if stored_mtime is not None:
            os.utime(path, (stored_mtime / 1000, stored_mtime / 1000))
        return None
    return SYNC_STATE_TO_UPLOAD


def launch_file(path, fallback_launcher=""):
    """Open a file with the system handler, else with the fallback launcher
    (pref fallbackLauncher.unix/.windows). This is an effect outside the app.
    Basis: chrome/content/zotero/xpcom/zotero.js#launchFile, #launchFileWithApplication."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: attribute exists on Windows
            return
        if sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", path])
            return
        subprocess.Popen(["xdg-open", path])
    except OSError:
        if fallback_launcher and os.path.exists(fallback_launcher):
            subprocess.Popen([fallback_launcher, path])
        else:
            raise


def launch_url(url):
    """Open a URL in the system browser; `javascript:`, `data:`, `chrome:`,
    `resource:` are refused; scheme-less host URLs get `http://`.
    Basis: chrome/content/zotero/xpcom/zotero.js#launchURL."""
    m = re.match(r"^([a-z][a-z0-9+.-]+):", url, re.I)
    if m:
        if m.group(1).lower() in ("javascript", "data", "chrome", "resource"):
            raise ValueError("Invalid scheme '%s'" % m.group(1))
    elif re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
        url = "http://" + url
    else:
        raise ValueError("Invalid URL '%s'" % url)
    webbrowser.open(url)


def read_pdf_state(data_dir, key):
    """The PDF reader state saved for an attachment, or None.
    Basis: chrome/content/zotero/xpcom/reader.js#_getState."""
    p = os.path.join(storage_directory(data_dir, key), PDF_STATE_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_pdf_state(data_dir, key, state):
    """Write the reader state atomically, creating the storage directory if needed.
    Basis: chrome/content/zotero/xpcom/reader.js#_setState."""
    d = storage_directory(data_dir, key)
    os.makedirs(d, exist_ok=True)
    write_json_file(os.path.join(d, PDF_STATE_FILE), state)


def reader_open_state(file_state, last_page_index):
    """State the reader opens with: the file state, but a different integer
    `lastPageIndex_*` setting replaces pageIndex and drops top/left; only the page
    when there is no file state; None when neither.
    Basis: chrome/content/zotero/xpcom/reader.js#_getState."""
    if file_state:
        state = dict(file_state)
        if isinstance(last_page_index, int) and state.get("pageIndex") != last_page_index:
            state["pageIndex"] = last_page_index
            state.pop("top", None)
            state.pop("left", None)
        return state
    if isinstance(last_page_index, int):
        return {"pageIndex": last_page_index}
    return None


def annotation_image_path(data_dir, library_type, key, group_id=None):
    """`<data dir>/cache/library/<KEY>.png` or `cache/groups/<groupID>/<KEY>.png`.
    Basis: chrome/content/zotero/xpcom/annotations.js#getCacheImagePath, #_getLibraryCacheDirectory."""
    if library_type == "user":
        return os.path.join(data_dir, "cache", "library", key + ".png")
    if library_type == "group":
        return os.path.join(data_dir, "cache", "groups", str(group_id), key + ".png")
    raise ValueError("Unexpected library type '%s'" % library_type)


def save_annotation_image(path, png):
    """Write an annotation's PNG. Basis: chrome/content/zotero/xpcom/annotations.js#saveCacheImage."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def remove_annotation_image(path):
    """Delete an annotation's PNG if present. Basis: chrome/content/zotero/xpcom/annotations.js#removeCacheImage."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def read_json_file(path):
    """Read a JSON file (session.json, treePrefs.json), or None when absent or invalid.
    Basis: chrome/content/zotero/xpcom/session.js#init; chrome/content/zotero/itemTree.jsx."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json_file(path, value):
    """Write a JSON file atomically (temporary file then rename).
    Basis: chrome/content/zotero/xpcom/session.js#save; chrome/content/zotero/xpcom/reader.js#_setState
    (OS.File.writeAtomic)."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(tmp, path)
