"""make_ingredient_thumbnail · server (the state spec's App code): follows wger.nutrition_image; for a picture with an
image and neither a thumbnail nor a thumbnail error, it writes back a copy scaled down to fit within 150 × 150 pixels,
keeping its proportions and never enlarged, in the picture's format; a file it cannot read as a picture gets the
reason in thumbnail_error instead. Pillow (casablanca's Python has it) does the scaling; nothing leaves the server."""
from __future__ import annotations

import io

from exoapp.server_worker import Permanent

PENDING = "image IS NOT NULL AND thumbnail IS NULL AND thumbnail_error IS NULL"
BOX = (150, 150)


def run(row: dict) -> dict:
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as e:  # the server's Python lacks Pillow: retrying cannot help
        raise Permanent(f"no image library on the server: {e}") from e
    data = bytes(row["image"])
    try:
        with Image.open(io.BytesIO(data)) as im:
            kind = im.format or "PNG"
            im.load()
            small = im.copy()
    except (UnidentifiedImageError, OSError, ValueError) as e:
        raise Permanent(f"the file is not a picture this server can read ({type(e).__name__})") from e
    small.thumbnail(BOX)  # keeps the proportions and never enlarges
    if kind == "JPEG" and small.mode not in ("RGB", "L", "CMYK"):
        small = small.convert("RGB")
    out = io.BytesIO()
    small.save(out, format=kind)
    return {"thumbnail": out.getvalue(), "thumbnail_error": None}


def failed(reason: str, row: dict) -> dict:
    return {"thumbnail": None, "thumbnail_error": reason[:500]}
