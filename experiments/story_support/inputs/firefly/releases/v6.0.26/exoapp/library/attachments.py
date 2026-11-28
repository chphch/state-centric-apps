"""Attachment bodies of Firefly III v6.0.26 (files outside the database).

The body of attachment ``id`` lives in the upload disk as ``at-<id>.data``. New
uploads are written as the raw bytes; files from older releases are Laravel
``Crypt::encrypt`` payloads (AES-256-CBC, base64 JSON with iv/value/mac) that the
app decrypts on read, falling back to the raw bytes.

Standard library only; decryption of old files needs AES, which the standard
library does not provide, so ``read_attachment_body`` returns those files' raw bytes.
"""

import base64
import hashlib
import json
import os

# config/firefly.php#allowedMimes
ALLOWED_MIMES = [
    "text/plain", "image/jpeg", "image/svg+xml", "image/png", "image/heic", "image/heic-sequence",
    "application/pdf", "application/octet-stream", "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
    "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template", "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.presentationml.template",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
    "application/x-iwork-pages-sffpages", "application/vnd.sun.xml.writer", "application/vnd.sun.xml.writer.template",
    "application/vnd.sun.xml.writer.global", "application/vnd.stardivision.writer", "application/vnd.stardivision.writer-global",
    "application/vnd.sun.xml.calc", "application/vnd.sun.xml.calc.template", "application/vnd.stardivision.calc",
    "application/vnd.sun.xml.impress", "application/vnd.sun.xml.impress.template", "application/vnd.stardivision.impress",
    "application/vnd.sun.xml.draw", "application/vnd.sun.xml.draw.template", "application/vnd.stardivision.draw",
    "application/vnd.sun.xml.math", "application/vnd.stardivision.math", "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.text-template", "application/vnd.oasis.opendocument.text-web",
    "application/vnd.oasis.opendocument.text-master", "application/vnd.oasis.opendocument.graphics",
    "application/vnd.oasis.opendocument.graphics-template", "application/vnd.oasis.opendocument.presentation",
    "application/vnd.oasis.opendocument.presentation-template", "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.spreadsheet-template", "application/vnd.oasis.opendocument.chart",
    "application/vnd.oasis.opendocument.formula", "application/vnd.oasis.opendocument.database",
    "application/vnd.oasis.opendocument.image", "message/rfc822", "application/json",
]
MAX_UPLOAD_SIZE = 1073741824  # config/firefly.php#maxUploadSize


def attachment_path(upload_dir: str, attachment_id: int) -> str:
    """``<upload dir>/at-<id>.data``. Basis: ``app/Models/Attachment.php#fileName``; ``config/filesystems.php#disks.upload``."""
    return os.path.join(upload_dir, f"at-{int(attachment_id)}.data")


def allowed_mime(mime: str) -> bool:
    """Whether a MIME type may be uploaded. Basis: ``app/Helpers/Attachments/AttachmentHelper.php#validMime``."""
    return mime in ALLOWED_MIMES


def detect_mime(content: bytes) -> str:
    """MIME type from the file's bytes, standing in for PHP ``finfo`` (FILEINFO_MIME_TYPE).

    Recognises the magic numbers of PDF, PNG, JPEG, GIF, HEIC, ZIP-based office
    files (by their inner ``[Content_Types].xml``/``mimetype`` markers), OLE office
    files, SVG, JSON, e-mail and plain text; anything else is
    ``application/octet-stream``. libmagic knows more types than this.
    Basis: ``app/Helpers/Attachments/AttachmentHelper.php#saveAttachmentFromApi``.
    """
    head = content[:4096]
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return "image/gif"
    if head[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        return "image/heic"
    if head.startswith(b"PK\x03\x04"):
        if b"mimetypeapplication/vnd.oasis.opendocument.text" in head:
            return "application/vnd.oasis.opendocument.text"
        if b"mimetypeapplication/vnd.oasis.opendocument.spreadsheet" in head:
            return "application/vnd.oasis.opendocument.spreadsheet"
        if b"word/" in content:
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if b"xl/" in content:
            return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if b"ppt/" in content:
            return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        return "application/zip"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "application/msword"
    stripped = head.lstrip()
    if stripped.startswith(b"<svg") or (stripped.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream"
    t = text.lstrip()
    if t[:1] in ("{", "["):
        try:
            json.loads(text)
            return "application/json"
        except ValueError:
            pass
    if t.lower().startswith(("received:", "from:", "return-path:", "message-id:", "mime-version:")):
        return "message/rfc822"
    return "text/plain"


def store_attachment_body(upload_dir: str, attachment_id: int, content: bytes) -> dict:
    """Write the body (effect outside the database) and return the column values to store.

    Refuses (returns ``{}``) an empty body or a MIME type not allowed, as the API
    upload does. Returns ``{'md5', 'mime', 'size', 'uploaded': 1}``.
    Basis: ``app/Helpers/Attachments/AttachmentHelper.php#saveAttachmentFromApi``.
    """
    if not content:
        return {}
    mime = detect_mime(content)
    if not allowed_mime(mime):
        return {}
    os.makedirs(upload_dir, exist_ok=True)
    with open(attachment_path(upload_dir, attachment_id), "wb") as fh:
        fh.write(content)
    return {"md5": hashlib.md5(content).hexdigest(), "mime": mime, "size": len(content), "uploaded": 1}


def read_attachment_body(upload_dir: str, attachment_id: int, app_key: bytes = None) -> bytes:
    """Read the body; b'' when the file is missing.

    A Laravel-encrypted file (base64 JSON with ``iv``/``value``/``mac``) cannot be
    decrypted with the standard library; its raw bytes are returned, which is what
    the app returns when decryption fails. Basis: ``app/Repositories/Attachment/AttachmentRepository.php#getContent``.
    """
    path = attachment_path(upload_dir, attachment_id)
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        decoded = json.loads(base64.b64decode(data, validate=True))
        if isinstance(decoded, dict) and {"iv", "value", "mac"} <= set(decoded):
            return data  # encrypted legacy file: AES not available in the standard library
    except (ValueError, TypeError):
        pass
    return data


def delete_attachment_body(upload_dir: str, attachment_id: int) -> None:
    """Remove the body file when it exists (errors ignored). Basis: ``app/Repositories/Attachment/AttachmentRepository.php#destroy``."""
    try:
        os.remove(attachment_path(upload_dir, attachment_id))
    except OSError:
        pass


def web_upload_allowed(mime: str, size: int, md5: str, existing_md5s: list) -> bool:
    """Web-form upload check: allowed MIME, size ≤ 1 GiB, not already attached (same md5) to that object.

    Basis: ``app/Helpers/Attachments/AttachmentHelper.php#validateUpload``; ``#validMime``; ``#validSize``; ``#hasFile``.
    """
    return allowed_mime(mime) and int(size) <= MAX_UPLOAD_SIZE and md5 not in existing_md5s
