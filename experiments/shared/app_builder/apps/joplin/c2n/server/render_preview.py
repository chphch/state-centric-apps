"""`render_preview` · server: follows joplin.resource_previews (the state spec's App code; delivery at least once).

A pending row: the attachment resource_id's file is its own resources/<id>.<extension of the MIME type>, the path
`resource_path` gives. The row fails with `Not an image: <mime>` when the resource's mime is not image/jpg, image/jpeg,
image/png or image/gif, and with `Cannot access <path>` when the file is missing. Otherwise the image (_jpc_image, the
standard library's codecs; a GIF is its first frame) is scaled to the largest size that fits inside width × height,
keeping its proportions and making it smaller or larger as needed (a NULL side sets no limit; both NULL keep the
size), and written to previews/<row id>.<extension of the MIME type> beside the resources; file_path holds that path
and the state is `done`. No other row changes and the attachment's file stays as it is.

Choices where the entry is silent: a resource that is not a row of joplin.resources fails with `Cannot access` its
would-be path (the row names no file). A limit: the codecs write PNG and JPEG only, so a GIF's preview is written as a
PNG (previews/<row id>.png); the entry asks for the same format. A file whose bytes are not the image its mime says
fails with `Cannot read the image: ...`.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from _common import Permanent, failed as _failed, resources_dir
from _joplin_items import resource_file_name
from _jpc_image import ImageError, decode, encode, resize

PENDING = "t.state = 'pending'"
IMAGES = ("image/jpg", "image/jpeg", "image/png", "image/gif")


def previews_dir() -> Path:
    out = resources_dir().parent / "previews"
    out.mkdir(parents=True, exist_ok=True)
    return out


def fit(width: int, height: int, max_w: Any, max_h: Any) -> tuple[int, int]:
    """The largest size inside max_w × max_h (None: no limit) with the image's proportions."""
    if max_w is None and max_h is None:
        return width, height
    scales = []
    if max_w is not None:
        scales.append(int(max_w) / width)
    if max_h is not None:
        scales.append(int(max_h) / height)
    s = min(scales)
    if s <= 0:
        raise Permanent(f"The size {max_w}x{max_h} is not a size")
    return max(1, round(width * s)), max(1, round(height * s))


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    rid = str(row["resource_id"])
    rows = db.query(f"SELECT mime FROM {db.base}.resources WHERE id = %s", [rid])
    mime = rows[0]["mime"] if rows else None
    path = resources_dir() / resource_file_name(rid, mime)
    if rows and mime not in IMAGES:
        raise Permanent(f"Not an image: {mime}")
    try:
        data = path.read_bytes() if rows else None
    except OSError:
        data = None
    if data is None:
        raise Permanent(f"Cannot access {path}")
    try:
        img = decode(data)
        img = resize(img, *fit(img.width, img.height, row.get("width"), row.get("height")))
    except (ImageError, ValueError, ZeroDivisionError) as e:
        raise Permanent(f"Cannot read the image: {e}") from e
    fmt = "jpg" if mime in ("image/jpg", "image/jpeg") else "png"
    out = previews_dir() / f"{row['id']}.{fmt}"
    os.makedirs(out.parent, exist_ok=True)
    out.write_bytes(encode(img, fmt))
    return {"columns": {"state": "done", "file_path": str(out), "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
