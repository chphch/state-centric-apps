"""make_exercise_thumbnails · server (the state spec's App code): follows wger.exercises_exerciseimage; for an image
with a file and neither thumbnails nor a thumbnail error, it writes back thumbnail_small (scaled down to fit within
100 × 100 pixels) and thumbnail_medium (within 400 × 400), keeping its proportions and format and never enlarging it;
a file it cannot read as a picture gets the reason in thumbnail_error instead. Pillow (casablanca's Python has it)
does the scaling, as wger_c3's make_ingredient_thumbnail; nothing leaves the server."""
from __future__ import annotations

import io

from exoapp.server_worker import Permanent

PENDING = ("image IS NOT NULL AND thumbnail_small IS NULL AND thumbnail_medium IS NULL "
           "AND thumbnail_error IS NULL")
BOXES = {"thumbnail_small": (100, 100), "thumbnail_medium": (400, 400)}


def scaled(data: bytes, box: tuple[int, int]) -> bytes:
    from PIL import Image  # noqa: PLC0415
    with Image.open(io.BytesIO(data)) as im:
        kind = im.format or "PNG"
        if im.width <= box[0] and im.height <= box[1]:
            return data  # already small: the image as it is
        im.load()
        small = im.copy()
    small.thumbnail(box)  # keeps the proportions and never enlarges
    if kind == "JPEG" and small.mode not in ("RGB", "L", "CMYK"):
        small = small.convert("RGB")
    out = io.BytesIO()
    small.save(out, format=kind)
    return out.getvalue()


def run(row: dict) -> dict:
    try:
        from PIL import UnidentifiedImageError  # noqa: PLC0415
    except ImportError as e:  # the server's Python lacks Pillow: retrying cannot help
        raise Permanent(f"no image library on the server: {e}") from e
    data = bytes(row["image"])
    try:
        return {**{col: scaled(data, box) for col, box in BOXES.items()}, "thumbnail_error": None}
    except (UnidentifiedImageError, OSError, ValueError) as e:
        raise Permanent(f"the file is not a picture this server can read ({type(e).__name__})") from e


def failed(reason: str, row: dict) -> dict:
    return {"thumbnail_small": None, "thumbnail_medium": None, "thumbnail_error": reason[:500]}
