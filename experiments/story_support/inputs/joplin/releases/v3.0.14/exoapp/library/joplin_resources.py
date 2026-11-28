"""Attachment (resource) helpers of Joplin v3.0.14.

Resources are rows of joplin.resources; their content is the row of
joplin.resource_files with the same resource id (a file in the profile's
`resources/` directory in the app).
"""

import mimetypes
import os
import re
import struct

IMAGE_MAX_DIMENSION = 1920

_SUPPORTED_IMAGE_MIMES = ["image/jpg", "image/jpeg", "image/png", "image/gif",
                          "image/svg+xml", "image/webp", "image/avif"]

# Types the app's table (packages/lib/mime-utils-types.js) maps differently
# from Python's `mimetypes`, or that Python may not know.
_MIME_OVERRIDES = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
    "svg": "image/svg+xml", "webp": "image/webp", "avif": "image/avif",
    "md": "text/markdown", "markdown": "text/markdown", "pdf": "application/pdf",
    "txt": "text/plain", "html": "text/html", "htm": "text/html",
    "mp3": "audio/mpeg", "mp4": "video/mp4", "m4a": "audio/mp4", "wav": "audio/wav",
    "ogg": "audio/ogg", "webm": "video/webm", "zip": "application/zip",
    "json": "application/json", "csv": "text/csv",
}
_EXT_OVERRIDES = {
    "image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/gif": "gif",
    "image/svg+xml": "svg", "image/webp": "webp", "image/avif": "avif",
    "text/markdown": "md", "application/pdf": "pdf", "text/plain": "txt",
    "text/html": "htm", "audio/mpeg": "mp3", "video/mp4": "mp4",
    "application/octet-stream": "bin",
}


def file_extension(path: str) -> str:
    """Text after the last '.' of `path`, or "" when there is none.

    Basis: packages/utils/path.ts#fileExtension.
    """
    if not path:
        raise ValueError("Path is empty")
    parts = path.split(".")
    return parts[-1] if len(parts) > 1 else ""


def safe_file_extension(ext: str, max_length: int = 20) -> str:
    """Keep only ASCII letters and digits of an extension, at most 20 characters.

    Basis: packages/utils/path.ts#safeFileExtension.
    """
    if not ext:
        return ""
    return re.sub(r"[^a-zA-Z0-9]", "", ext)[:max_length]


def mime_from_extension(ext: str):
    """MIME type for a file extension (case-insensitive), or None.

    The app looks the extension up in its own table
    (packages/lib/mime-utils-types.js, about 770 types); this uses Python's
    `mimetypes` with overrides for the common types, so rare extensions can map
    differently.

    Basis: packages/lib/mime-utils.ts#fromFileExtension.
    """
    ext = (ext or "").lower()
    if not ext:
        return None
    if ext in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[ext]
    t, _ = mimetypes.guess_type("x." + ext, strict=False)
    return t


def mime_from_filename(name: str):
    """MIME type from the extension of a file name, or None.

    Basis: packages/lib/mime-utils.ts#fromFilename.
    """
    if not name:
        return None
    parts = name.strip().split(".")
    if len(parts) <= 1:
        return None
    return mime_from_extension(parts[-1])


def extension_from_mime(mime: str):
    """File extension for a MIME type (the app prefers a 3-letter one), or None.

    Basis: packages/lib/mime-utils.ts#toFileExtension (table approximated as in
    mime_from_extension).
    """
    mime = (mime or "").lower()
    if mime in _EXT_OVERRIDES:
        return _EXT_OVERRIDES[mime]
    exts = mimetypes.guess_all_extensions(mime, strict=False)
    exts = [e.lstrip(".") for e in exts]
    for e in exts:
        if len(e) == 3:
            return e
    return exts[0] if exts else None


def resource_filename(resource_id: str, file_extension_value: str, mime: str) -> str:
    """Name of the attachment file: `<id>.<file_extension>`, or the extension
    from the MIME type when file_extension is empty, or just `<id>`.

    Basis: packages/lib/models/utils/resourceUtils.ts#resourceFilename.
    """
    ext = file_extension_value
    if not ext:
        ext = extension_from_mime(mime) if mime else ""
    return resource_id + (f".{ext}" if ext else "")


def is_supported_image_mime(mime: str) -> bool:
    """True for the image types shown inline (jpg, jpeg, png, gif, svg+xml, webp, avif).

    Basis: packages/lib/models/utils/resourceUtils.ts#isSupportedImageMimeType.
    """
    return (mime or "").lower() in _SUPPORTED_IMAGE_MIMES


def _escape_title_text(text: str) -> str:
    return re.sub(r"(\[|\])", r"\\\1", text)


def _htmlentities(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def markup_tag(resource_id: str, title: str, mime: str, markup_language: int = 1) -> str:
    """Text inserted in a note body to show an attachment.

    Markdown (markup_language 1): `![title](:/id)` for supported images,
    `[title](:/id)` otherwise (`[` and `]` in the title escaped). HTML (2):
    `<img src=":/id" alt="title"/>` or `<a href=":/id" alt="title">title</a>`.

    Basis: packages/lib/models/Resource.ts#markupTag;
    packages/lib/markdownUtils.ts#escapeTitleText. `htmlentities` from
    @joplin/utils/html is approximated by escaping & < > " '.
    """
    alt = title or ""
    if is_supported_image_mime(mime):
        if markup_language == 1:
            return f"![{_escape_title_text(alt)}](:/{resource_id})"
        alt_html = f'alt="{_htmlentities(alt)}"' if alt else ""
        return f'<img src=":/{resource_id}" {alt_html}/>'
    if markup_language == 1:
        return f"[{_escape_title_text(alt)}](:/{resource_id})"
    alt_html = f'alt="{_htmlentities(alt)}"' if alt else ""
    return f'<a href=":/{resource_id}" {alt_html}>{_htmlentities(alt if alt else resource_id)}</a>'


def attach_to_body(body: str, tag: str, position: int = None) -> str:
    """Insert an attachment tag in a note body at `position` (default: end),
    separated by blank lines.

    Basis: packages/lib/shim-init-node.ts#attachFileToNoteBody (the pieces are
    joined with "\\n\\n").
    """
    if position is None:
        position = len(body) if body else 0
    parts = []
    if body and position:
        parts.append(body[:position])
    parts.append(tag)
    if body:
        parts.append(body[position:])
    return "\n\n".join(parts)


def image_dimensions(content: bytes):
    """(width, height) of a PNG or JPEG image, or None for other content.

    Needed for the large-image check of attachments.
    Basis: packages/lib/shim-init-node.ts#handleResizeImage_ (reads
    image.width / image.height).
    """
    if content[:8] == b"\x89PNG\r\n\x1a\n" and len(content) >= 24:
        w, h = struct.unpack(">II", content[16:24])
        return w, h
    if content[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(content):
            if content[i] != 0xFF:
                i += 1
                continue
            marker = content[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", content[i + 5:i + 9])
                return w, h
            seg_len = struct.unpack(">H", content[i + 2:i + 4])[0]
            i += 2 + seg_len
    return None


def resize_decision(mime: str, width: int, height: int, image_resizing: str, user_answer: str = None) -> str:
    """Decide what the desktop app stores for an attached image.

    Only image/jpeg, image/jpg and image/png larger than 1920 px on a side are
    concerned; `image_resizing` is the setting imageResizing: "alwaysAsk" →
    the user's answer ("yes" → "resize", "no" → "original", "cancel" →
    "cancel": nothing is attached), "alwaysResize" → "resize", "neverResize"
    → "original". Resizing keeps the aspect ratio with the longer side 1920 px.
    The Data API passes "never" (always "original").

    Basis: packages/lib/shim-init-node.ts#createResourceFromPath,
    #handleResizeImage_; Resource.IMAGE_MAX_DIMENSION.
    """
    if mime not in ("image/jpeg", "image/jpg", "image/png") or image_resizing in ("never", "neverResize"):
        return "original"
    if width <= IMAGE_MAX_DIMENSION and height <= IMAGE_MAX_DIMENSION:
        return "original"
    if image_resizing == "alwaysAsk":
        return {"yes": "resize", "no": "original", "cancel": "cancel"}[user_answer]
    if image_resizing == "alwaysResize":
        return "resize"
    return "original"


def resized_dimensions(width: int, height: int):
    """New (width, height) of a resized image: the longer side becomes 1920.

    Basis: packages/lib/shim-init-node.ts#handleResizeImage_ (saveResizedImage).
    """
    if width > height:
        return IMAGE_MAX_DIMENSION, height * IMAGE_MAX_DIMENSION / width
    return width * IMAGE_MAX_DIMENSION / height, IMAGE_MAX_DIMENSION


def new_resource_from_file(path: str, content: bytes):
    """Columns of a resource made from a file (desktop/CLI attach and Data API).

    mime from the file name, else a detected image type (PNG, JPEG, GIF,
    WebP), else application/octet-stream; file_extension = the safe extension
    of the path (or the detected image's); title = the file's base name;
    size = content length.

    Basis: packages/lib/shim-init-node.ts#createResourceFromPath (mime-utils
    fromFilename, image-type detection, safeFileExtension, basename).
    """
    mime = mime_from_filename(path)
    ext = safe_file_extension(file_extension(path) if path else "")
    if not mime:
        detected = None
        if content[:8] == b"\x89PNG\r\n\x1a\n":
            detected = ("png", "image/png")
        elif content[:3] == b"\xff\xd8\xff":
            detected = ("jpg", "image/jpeg")
        elif content[:6] in (b"GIF87a", b"GIF89a"):
            detected = ("gif", "image/gif")
        elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            detected = ("webp", "image/webp")
        if detected:
            ext, mime = detected
        else:
            mime = "application/octet-stream"
    return {
        "mime": mime,
        "title": os.path.basename(path),
        "file_extension": ext,
        "size": len(content),
    }


def new_resource_from_file_mobile(path: str, content: bytes):
    """Columns of a resource attached from the mobile app: mime from the
    extension, else image/jpeg; file_extension = the raw extension; title =
    base name; size = content length; no resizing.

    Basis: packages/app-mobile/utils/shim-init-react.js#createResourceFromPath.
    """
    ext = file_extension(path)
    return {
        "mime": mime_from_extension(ext) or "image/jpeg",
        "title": os.path.basename(path),
        "file_extension": ext,
        "size": len(content),
    }
