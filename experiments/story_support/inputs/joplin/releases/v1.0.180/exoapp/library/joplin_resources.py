"""Attachments (resources) of Joplin v1.0.180: file names, MIME types,
creating resources from files, the note/resource link index, orphan
detection, download selection and clipper image handling.

Rows are dicts with the stored columns of joplin.resources,
joplin.note_resources and joplin.resource_local_states. Standard library only.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
import uuid as _uuid

from joplin_items import escape_link_text, new_id, now_ms

__all__ = [
    "IMAGE_MIME_TYPES", "FETCH_STATUS_IDLE", "FETCH_STATUS_STARTED", "FETCH_STATUS_DONE",
    "FETCH_STATUS_ERROR", "load_mime_table", "mime_from_file_extension", "mime_from_filename",
    "mime_to_file_extension", "mime_from_data_url", "is_supported_image_mime", "basename",
    "filename", "file_extension", "safe_file_extension", "safe_filename",
    "friendly_safe_filename", "resource_filename", "resource_friendly_filename",
    "resource_markdown_tag", "create_resource_from_path", "attach_to_body",
    "set_associated_resources", "orphan_resource_ids", "resources_to_fetch",
    "download_image", "replace_image_urls_by_resources",
]

# ReactNativeClient/lib/models/Resource.js#FETCH_STATUS_*
FETCH_STATUS_IDLE = 0
FETCH_STATUS_STARTED = 1
FETCH_STATUS_DONE = 2
FETCH_STATUS_ERROR = 3

# ReactNativeClient/lib/models/Resource.js#isSupportedImageMimeType
IMAGE_MIME_TYPES = ["image/jpg", "image/jpeg", "image/png", "image/gif", "image/svg+xml", "image/webp"]


# ---------------------------------------------------------------------------
# MIME table
# ---------------------------------------------------------------------------

def load_mime_table(mime_utils_js_path: str) -> list:
    """Read the release's MIME table (``{ t: 'type', e: ['ext', ...] }`` entries)
    from ReactNativeClient/lib/mime-utils.js, in file order.

    Basis: ReactNativeClient/lib/mime-utils.js#mimeTypes.
    """
    with open(mime_utils_js_path, "r", encoding="utf-8") as f:
        src = f.read()
    table = []
    for m in re.finditer(r"\{\s*t:\s*'([^']*)'\s*,\s*e:\s*\[([^\]]*)\]\s*\}", src):
        exts = re.findall(r"'([^']*)'", m.group(2))
        table.append((m.group(1), exts))
    return table


def mime_from_file_extension(ext: str, table: list):
    """First MIME type of the table listing the (lowercased) extension, or None.

    Basis: ReactNativeClient/lib/mime-utils.js#fromFileExtension.
    """
    ext = (ext or "").lower()
    for t, exts in table:
        if ext in exts:
            return t
    return None


def mime_from_filename(name: str, table: list):
    """MIME type from a file name's last extension, or None.

    Basis: ReactNativeClient/lib/mime-utils.js#fromFilename.
    """
    if not name:
        return None
    parts = name.strip().split(".")
    if len(parts) <= 1:
        return None
    return mime_from_file_extension(parts[-1], table)


def mime_to_file_extension(mime: str, table: list):
    """The first 3-letter extension of a MIME type, else its first extension,
    else None.

    Basis: ReactNativeClient/lib/mime-utils.js#toFileExtension.
    """
    mime = (mime or "").lower()
    for t, exts in table:
        if t == mime:
            for e in exts:
                if len(e) == 3:
                    return e
            return exts[0] if exts else None
    return None


def mime_from_data_url(data_url: str) -> str:
    """MIME type of a ``data:`` URL (``text/plain`` when absent).

    Basis: ReactNativeClient/lib/mime-utils.js#fromDataUrl.
    """
    head = data_url[: data_url.find(",")] if "," in data_url else data_url[:-1]
    s = head.split(";")[0].split(":")
    if len(s) <= 1:
        return "text/plain"
    return s[1] if "/" in s[1] else "text/plain"


def is_supported_image_mime(mime: str) -> bool:
    """Whether a resource is embedded as an image.

    Basis: ReactNativeClient/lib/models/Resource.js#isSupportedImageMimeType.
    """
    return (mime or "").lower() in IMAGE_MIME_TYPES


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def basename(path: str) -> str:
    """Last part of a path split on ``/`` or ``\\``.

    Basis: ReactNativeClient/lib/path-utils.js#basename.
    """
    if not path:
        raise ValueError("Path is empty")
    return re.split(r"/|\\", path)[-1]


def filename(path: str, include_dir: bool = False) -> str:
    """Path without its last extension (base name only unless include_dir).

    Basis: ReactNativeClient/lib/path-utils.js#filename.
    """
    if not path:
        raise ValueError("Path is empty")
    output = path if include_dir else basename(path)
    if "." not in output:
        return output
    return ".".join(output.split(".")[:-1])


def file_extension(path: str) -> str:
    """Text after the last ``.`` of the path ("" when none).

    Basis: ReactNativeClient/lib/path-utils.js#fileExtension.
    """
    if not path:
        raise ValueError("Path is empty")
    parts = path.split(".")
    return parts[-1] if len(parts) > 1 else ""


def safe_file_extension(ext: str, max_length: int = 8) -> str:
    """Extension keeping only ``[a-zA-Z0-9]``, at most 8 characters.

    Basis: ReactNativeClient/lib/path-utils.js#safeFileExtension.
    """
    if not ext:
        return ""
    return re.sub(r"[^a-zA-Z0-9]", "", ext)[:max_length]


def safe_filename(name: str, max_length: int = 32, allow_spaces: bool = False) -> str:
    """File name with unsafe characters replaced by ``_``, cut to max_length.

    Basis: ReactNativeClient/lib/path-utils.js#safeFilename.
    """
    if not name:
        return ""
    rx = r"[^a-zA-Z0-9\-_\(\)\. ]" if allow_spaces else r"[^a-zA-Z0-9\-_\(\)\.]"
    return re.sub(rx, "_", name)[:max_length]


_FRIENDLY_BLACKLIST = "/<>:'\"\\|?*" + "".join(chr(i) for i in range(32))
_FRIENDLY_NAMES = [".", "..", "CON", "PRN", "AUX", "NUL"] + ["COM%d" % i for i in range(1, 10)] + ["LPT%d" % i for i in range(1, 10)]


def friendly_safe_filename(name: str, max_length: int = 255, untitled: str = "Untitled") -> str:
    """Readable file name for exports: forbidden characters become ``_``,
    reserved Windows names become ``___``, trailing spaces/dots and leading
    spaces are removed; "Untitled" when empty.

    Basis: ReactNativeClient/lib/path-utils.js#friendlySafeFilename.
    """
    if not name:
        return untitled
    out = "".join("_" if c in _FRIENDLY_BLACKLIST else c for c in name)
    if len(out) <= 4 and out.upper() in _FRIENDLY_NAMES:
        out = "___"
    out = out.rstrip(" .")
    out = out.lstrip(" ")
    if not out:
        return untitled
    return out[:max_length]


# ---------------------------------------------------------------------------
# Resource files and links
# ---------------------------------------------------------------------------

def resource_filename(resource: dict, table: list, encrypted_blob: bool = False) -> str:
    """Name of the resource's file in the resource directory:
    ``<id>.<file_extension>``, else ``<id>.<extension of mime>``, else
    ``<id>``; ``<id>.crypted`` for the encrypted file.

    Basis: ReactNativeClient/lib/models/Resource.js#filename.
    """
    ext = "crypted" if encrypted_blob else resource.get("file_extension")
    if not ext:
        ext = mime_to_file_extension(resource["mime"], table) if resource.get("mime") else ""
    return resource["id"] + ("." + ext if ext else "")


def resource_friendly_filename(resource: dict, table: list) -> str:
    """Download name of a resource (REST API ``/resources/:id/file``): safe
    title (or id) plus extension.

    Basis: ReactNativeClient/lib/models/Resource.js#friendlyFilename.
    """
    out = safe_filename(resource.get("title") or "") or resource["id"]
    ext = resource.get("file_extension") or (mime_to_file_extension(resource["mime"], table) if resource.get("mime") else "")
    return out + ("." + ext if ext else "")


def resource_markdown_tag(resource: dict) -> str:
    """Markdown inserted for an attachment: ``![alt](:/id)`` for images,
    ``[alt](:/id)`` otherwise (alt = title, link characters replaced).

    Basis: ReactNativeClient/lib/models/Resource.js#markdownTag.
    """
    alt = resource.get("alt") or resource.get("title") or ""
    prefix = "![" if is_supported_image_mime(resource.get("mime") or "") else "["
    return prefix + escape_link_text(alt) + "](:/" + resource["id"] + ")"


def create_resource_from_path(file_path: str, resource_dir: str, table: list,
                              default_props: dict | None = None, now: int | None = None) -> dict:
    """Create a resource row from a file and copy the file to
    ``<resource_dir>/<id>.<ext>``: mime from the file extension (else
    ``application/octet-stream``), title = base name, file_extension = safe
    extension, size = copied size; ``default_props`` override the fields
    (an ``id`` there is used as the id). Returns the row to insert
    (resources.C1). Large images are copied without scaling (out of scope).

    Basis: ReactNativeClient/lib/shim-init-node.js#createResourceFromPath.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError("Cannot access %s" % file_path)
    default_props = dict(default_props or {})
    now = now if now is not None else now_ms()
    resource = {
        "type_": 4,
        "id": default_props.get("id") or new_id(),
        "title": basename(file_path),
        "mime": mime_from_filename(file_path, table),
        "filename": "",
        "file_extension": safe_file_extension(file_extension(file_path)),
        "encryption_cipher_text": "",
        "encryption_applied": 0,
        "encryption_blob_encrypted": 0,
        "size": -1,
        "is_shared": 0,
    }
    if not resource["mime"]:
        resource["mime"] = "application/octet-stream"
    target = os.path.join(resource_dir, resource_filename(resource, table))
    shutil.copyfile(file_path, target)
    resource.update(default_props)
    resource["size"] = os.path.getsize(target)
    resource.setdefault("created_time", now)
    resource.setdefault("updated_time", now)
    resource.setdefault("user_created_time", resource["created_time"])
    resource.setdefault("user_updated_time", resource["updated_time"])
    return resource


def attach_to_body(body: str, link: str, position: int | None = None) -> str:
    """Body after inserting an attachment link at ``position`` (end when
    None), the parts joined by blank lines.

    Basis: ReactNativeClient/lib/shim-init-node.js#attachFileToNote.
    """
    if position is None:
        position = len(body) if body else 0
    parts = []
    if body and position:
        parts.append(body[:position])
    parts.append(link)
    if body:
        parts.append(body[position:])
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Link index and orphans
# ---------------------------------------------------------------------------

def set_associated_resources(existing_rows: list, note_id: str, resource_ids: list, now: int) -> dict:
    """Writes to joplin.note_resources for a note whose body links
    ``resource_ids``: ``{"update": [(row id, {"is_associated": 1, "last_seen_time": now})
    or (row id, {"is_associated": 0})], "insert": [{note_id, resource_id,
    is_associated: 1, last_seen_time: now}]}``. ``existing_rows`` are the
    note's current rows.

    Basis: ReactNativeClient/lib/models/NoteResource.js#setAssociatedResources.
    """
    remaining = list(resource_ids)
    updates, inserts = [], []
    for row in existing_rows:
        if row["resource_id"] in resource_ids:
            updates.append((row["id"], {"last_seen_time": now, "is_associated": 1}))
            if row["resource_id"] in remaining:
                remaining.remove(row["resource_id"])
        else:
            updates.append((row["id"], {"is_associated": 0}))
    for rid in remaining:
        inserts.append({"note_id": note_id, "resource_id": rid, "is_associated": 1, "last_seen_time": now})
    return {"update": updates, "insert": inserts}


def orphan_resource_ids(note_resource_rows: list, now: int, expiry_delay_ms: int) -> list:
    """Resources to delete as orphans: grouped by resource_id, the sum of
    is_associated is 0 or less and last_seen_time — read from the group's last
    row in id order, as SQLite's bare column — is non-zero and older than
    ``now - expiry_delay_ms``.

    Basis: ReactNativeClient/lib/models/NoteResource.js#orphanResources.
    """
    cut_off = now - expiry_delay_ms
    groups = {}
    for row in sorted(note_resource_rows, key=lambda r: r["id"]):
        g = groups.setdefault(row["resource_id"], {"sum": 0, "last": None})
        g["sum"] += row["is_associated"]
        g["last"] = row
    out = []
    for rid, g in groups.items():
        lst = g["last"]["last_seen_time"]
        if g["sum"] <= 0 and lst < cut_off and lst != 0:
            out.append(rid)
    return out


def resources_to_fetch(resources: list, local_states: dict, to_download_ids: set,
                       download_mode: str, limit: int | None = None) -> list:
    """Ids of resources whose file the fetcher should download next: not
    encrypted, local state fetch_status 0 (a resource without a state row is
    done), listed in joplin.resources_to_download unless the mode is
    ``always``; newest updated_time first.

    Basis: ReactNativeClient/lib/models/Resource.js#needToBeFetched.
    """
    rows = []
    for r in resources:
        if r.get("encryption_applied"):
            continue
        st = local_states.get(r["id"])
        if st is None or st.get("fetch_status") != FETCH_STATUS_IDLE:
            continue
        if download_mode != "always" and r["id"] not in to_download_ids:
            continue
        rows.append(r)
    rows.sort(key=lambda r: r.get("updated_time") or 0, reverse=True)
    if limit is not None:
        rows = rows[:limit]
    return [r["id"] for r in rows]


# ---------------------------------------------------------------------------
# Web clipper images
# ---------------------------------------------------------------------------

def download_image(url: str, temp_dir: str, table: list) -> str:
    """Download an image of a clipped page into ``temp_dir`` and return the
    path ("" on failure): ``data:`` URLs are decoded, ``file:`` URLs copied,
    others fetched; the name is ``<safe name>_<uuid><.ext>`` with the
    extension kept only when known, else guessed from Content-Type.

    Basis: ReactNativeClient/lib/services/rest/Api.js#downloadImage_;
    Api.js#tryToGuessImageExtFromMimeType_.
    """
    import hashlib
    import random
    import time
    is_data = url.lower().startswith("data:")
    if is_data:
        name = hashlib.md5(("%s_%s" % (random.random(), time.time())).encode()).hexdigest()
        ext = mime_to_file_extension(mime_from_data_url(url), table) or ""
    else:
        name = filename(url)
        ext = safe_file_extension(file_extension(url).lower())
    if not mime_from_file_extension(ext, table):
        ext = ""
    suffix = "." + ext if ext else ""
    path = os.path.join(temp_dir, "%s_%s%s" % (safe_filename(name), _uuid.uuid4().hex, suffix))
    try:
        if is_data:
            payload = url[url.find(",") + 1:]
            header = url[: url.find(",")]
            data = base64.b64decode(payload) if ";base64" in header else urllib.parse.unquote_to_bytes(payload)
            with open(path, "wb") as f:
                f.write(data)
        elif urllib.parse.urlparse(url).scheme.lower() == "file":
            shutil.copyfile(urllib.request.url2pathname(urllib.parse.urlparse(url).path), path)
        else:
            with urllib.request.urlopen(url, timeout=60) as resp, open(path, "wb") as f:
                shutil.copyfileobj(resp, f)
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
            if not ext and ctype:
                new_ext = mime_to_file_extension(ctype, table)
                if new_ext:
                    new_path = path + "." + new_ext
                    os.replace(path, new_path)
                    path = new_path
        return path
    except Exception:
        return ""


def replace_image_urls_by_resources(markup_language: int, body: str, urls: dict, image_sizes: dict) -> str:
    """Point the images of a clipped note at the resources created for them.
    ``urls`` maps an original URL to ``{"resource": row, "originalUrl": url}``;
    in Markdown, an image whose recorded size differs from its natural size
    becomes ``<img width=… height=… src=":/id"/>``. HTML notes have their
    ``<img src>`` replaced.

    Basis: ReactNativeClient/lib/services/rest/Api.js#replaceImageUrlsByResources_;
    ReactNativeClient/lib/htmlUtils.js#replaceImageUrls.
    """
    if markup_language == 2:
        def html_repl(m):
            before, src, after = m.group(1), m.group(2), m.group(3)
            info = urls.get(src)
            new_src = ":/" + info["resource"]["id"] if info and info.get("resource") else src
            return '<img%ssrc="%s"%s>' % (before, new_src, after)
        return re.sub(r"""<img([\s\S]*?)src=["']([\s\S]*?)["']([\s\S]*?)>""", html_repl, body, flags=re.I)

    indexes = {}

    def md_repl(m):
        before, image_url, after = m.group(1), m.group(2), m.group(3)
        info = urls.get(image_url)
        if not info or not info.get("resource"):
            return before + image_url + after
        original = info.get("originalUrl", image_url)
        indexes.setdefault(original, 0)
        resource_url = ":/" + info["resource"]["id"]
        sizes = image_sizes.get(original)
        if not sizes:
            return before + resource_url + after
        size = sizes[indexes[original]] if indexes[original] < len(sizes) else None
        indexes[original] += 1
        if size and (size.get("naturalWidth") != size.get("width") or size.get("naturalHeight") != size.get("height")):
            return '<img width="%s" height="%s" src="%s"/>' % (size.get("width"), size.get("height"), resource_url)
        return before + resource_url + after

    return re.sub(r"(!\[.*?\]\()([^\s\)]+)(.*?\))", md_repl, body)
