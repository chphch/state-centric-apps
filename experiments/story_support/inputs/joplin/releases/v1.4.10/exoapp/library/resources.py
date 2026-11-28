"""Attachment (resource) logic and file effects of Joplin v1.4.10.

Values are in stored form. Standard library only.
"""

import mimetypes
import os
import re
import shutil
from typing import Dict, Iterable, List, Optional, Sequence

IMAGE_MAX_DIMENSION = 1920
FETCH_STATUS_IDLE, FETCH_STATUS_STARTED, FETCH_STATUS_DONE, FETCH_STATUS_ERROR = 0, 1, 2, 3

_IMAGE_MIMES = ["image/jpg", "image/jpeg", "image/png", "image/gif", "image/svg+xml", "image/webp"]


def mime_from_filename(name: str) -> Optional[str]:
    """Return the MIME type of a file name from its last extension, or None.

    Basis: packages/lib/mime-utils.js#fromFilename over the table
    packages/lib/mime-utils-types.js. This uses Python's mimetypes table, which
    agrees for common types; for rare extensions the app's table may differ.
    """
    if not name:
        return None
    parts = name.strip().split(".")
    if len(parts) <= 1:
        return None
    mime, _ = mimetypes.guess_type("x." + parts[-1].lower(), strict=False)
    return mime


def extension_from_mime(mime: str) -> Optional[str]:
    """Return the file extension the app gives a MIME type (first of 3 letters).

    Basis: packages/lib/mime-utils.js#toFileExtension. Uses Python's mimetypes
    table (see mime_from_filename).
    """
    exts = [e.lstrip(".") for e in mimetypes.guess_all_extensions((mime or "").lower(), strict=False)]
    if not exts:
        return None
    for e in exts:
        if len(e) == 3:
            return e
    return exts[0]


def safe_file_extension(ext: str, max_length: int = 20) -> str:
    """Basis: packages/lib/path-utils.ts#safeFileExtension (keep [a-zA-Z0-9], max 20)."""
    if not ext:
        return ""
    return re.sub(r"[^a-zA-Z0-9]", "", ext)[:max_length]


def resource_filename(resource: dict, encrypted_blob: bool = False) -> str:
    """Return the name of the attachment file in the resource directory.

    Basis: packages/lib/models/Resource.js#filename - `<id>.<file_extension>`, the
    extension falling back to the one of the MIME type, `<id>.crypted` for an
    encrypted blob, `<id>` when there is no extension.
    """
    ext = "crypted" if encrypted_blob else resource.get("file_extension")
    if not ext:
        ext = extension_from_mime(resource["mime"]) if resource.get("mime") else ""
    return resource["id"] + (f".{ext}" if ext else "")


def resource_full_path(resource: dict, resource_dir: str, encrypted_blob: bool = False) -> str:
    """Basis: packages/lib/models/Resource.js#fullPath (`<resourceDir>/<filename>`)."""
    return f"{resource_dir}/{resource_filename(resource, encrypted_blob)}"


def is_supported_image_mime(mime: str) -> bool:
    """Basis: packages/lib/models/Resource.js#isSupportedImageMimeType."""
    return (mime or "").lower() in _IMAGE_MIMES


def markdown_tag(resource: dict) -> str:
    """Return the Markdown link the app inserts for an attachment.

    Basis: packages/lib/models/Resource.js#markdownTag - `![title](:/id)` for
    supported images, `[title](:/id)` otherwise; '[' and ']' in the title are
    escaped (packages/lib/markdownUtils.ts#escapeTitleText).
    """
    alt = resource.get("alt") or resource.get("title") or ""
    alt = re.sub(r"(\[|\])", r"\\\1", alt)
    prefix = "!" if is_supported_image_mime(resource.get("mime") or "") else ""
    return f"{prefix}[{alt}](:/{resource['id']})"


def attach_to_body(body: str, resource: dict, position: Optional[int] = None) -> str:
    """Return a note body with an attachment link inserted.

    Basis: packages/lib/shim-init-node.js#attachFileToNoteBody - the link is put
    at `position` (default: the end), separated by blank lines.
    """
    if position is None:
        position = len(body) if body else 0
    parts = []
    if body and position:
        parts.append(body[:position])
    parts.append(markdown_tag(resource))
    if body:
        parts.append(body[position:])
    return "\n\n".join(parts)


def new_resource_from_path(file_path: str, resource_id: str, title: Optional[str] = None) -> dict:
    """Return the joplin.resources row the app makes for a file being attached.

    Basis: packages/lib/shim-init-node.js#createResourceFromPath: title = file
    base name (or the given title), mime from the file name, else from the image
    signature (png/jpg/gif/webp detected here from magic bytes), else
    application/octet-stream; file_extension = safe extension of the path (or
    the detected image type); size = size of the stored file. The app refuses a
    path that does not exist ("Cannot access %s").
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Cannot access {file_path}")
    base = re.split(r"[\\/]", file_path)[-1]
    ext = safe_file_extension(base.split(".")[-1] if "." in base else "")
    mime = mime_from_filename(file_path)
    if not mime:
        with open(file_path, "rb") as fh:
            head = fh.read(64)
        detected = _detect_image(head)
        if detected:
            ext, mime = detected
        else:
            mime = "application/octet-stream"
    return {
        "id": resource_id,
        "title": title if title is not None else base,
        "mime": mime,
        "filename": "",
        "file_extension": ext,
        "size": os.path.getsize(file_path),
    }


def _detect_image(head: bytes):
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def copy_into_resource_dir(source_path: str, resource: dict, resource_dir: str) -> str:
    """Copy a file into the resource directory as the attachment blob.

    Basis: packages/lib/shim-init-node.js#createResourceFromPath (fs.copy with
    overwrite) and packages/lib/models/Resource.js#updateResourceBlobContent.
    JPEG/PNG images larger than 1920 px are resized by the app first; that image
    processing is out of scope and the file is copied unchanged here.
    """
    target = resource_full_path(resource, resource_dir)
    shutil.copyfile(source_path, target)
    return target


def remove_resource_file(resource: dict, resource_dir: str) -> None:
    """Delete the attachment blob of a resource being deleted.

    Basis: packages/lib/models/Resource.js#batchDelete (fsDriver.remove of
    fullPath before the row is deleted).
    """
    path = resource_full_path(resource, resource_dir)
    if os.path.exists(path):
        os.remove(path)


def friendly_safe_filename(resource: dict) -> str:
    """Return the file name an attachment gets when exported or edited externally.

    Basis: packages/lib/models/Resource.js#friendlySafeFilename and
    packages/lib/path-utils.ts#friendlySafeFilename (blacklisted characters
    replaced by '_', 50 characters, reserved Windows names replaced).
    """
    ext = resource.get("file_extension") or (extension_from_mime(resource["mime"]) if resource.get("mime") else "")
    safe_ext = safe_file_extension(ext).lower() if ext else ""
    title = resource.get("title") or resource["id"]
    if safe_ext and title.split(".")[-1].lower() == safe_ext and "." in title:
        title = title.rsplit(".", 1)[0]
    black = set('/<>:\'"\\|?*#' + "".join(chr(i) for i in range(32)))
    out = "".join("_" if c in black else c for c in title)
    if len(out) <= 4 and out.upper() in {".", "..", "CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}:
        out = "___"
    out = out.rstrip(" .").lstrip(" ")
    if not out:
        out = "Untitled"
    out = out[:50]
    return out + (f".{safe_ext}" if safe_ext else "")


def local_state(resource_id: str, states: Sequence[dict]) -> dict:
    """Return the local state of a resource; a missing row reads as downloaded.

    Basis: packages/lib/models/ResourceLocalState.js#byResourceId returns the
    table's default row (fetch_status 2 = done, fetch_error '') when no row
    exists.
    """
    for s in states:
        if s.get("resource_id") == resource_id:
            return s
    return {"resource_id": resource_id, "fetch_status": FETCH_STATUS_DONE, "fetch_error": ""}


def ready_status(resource: Optional[dict], states: Sequence[dict]) -> str:
    """Basis: packages/lib/models/Resource.js#readyStatus ('notFound', 'notDownloaded', 'encrypted', 'ok')."""
    if not resource:
        return "notFound"
    if local_state(resource["id"], states)["fetch_status"] != FETCH_STATUS_DONE:
        return "notDownloaded"
    if resource.get("encryption_blob_encrypted"):
        return "encrypted"
    return "ok"
