"""Image and video work the extension's bodies share (a helper, not a body): it runs on casablanca, where the server
and its worker run, with Pillow and ffmpeg there (the release's app image has neither), on bytes the bodies read from
and write to the server's disk through the app container (_release.read_file, write_file).

    open_image(data) -> Image          a photo's pixels, turned as its EXIF orientation says; AttemptFailed when
                                       Pillow cannot read the format (RAW files, HEIC)
    video_frame(data, at) -> Image     a video's frame at `at` seconds (the state spec: its first second), else, for a
                                       video shorter than that, its first frame (ffmpeg)
    image_of(data, asset_type) -> Image
    jpeg(img, long_side) / webp(img, short_side) -> bytes
    edited(img, edits) -> Image        the asset_edits applied in the order given (crop, rotate clockwise, mirror)
    face_square(img, face, side) -> bytes   a face's box, scaled from the image it was measured on, as a square JPEG
                                       of side x side pixels
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import _release

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FRAME_AT = 1.0  # seconds: the state spec's "a video's frame at its first second"


def _pil():
    try:
        from PIL import Image, ImageOps  # noqa: PLC0415 - casablanca's Anaconda has Pillow; the bodies load without it
    except ImportError as e:  # pragma: no cover - a server without Pillow
        raise RuntimeError("Pillow is not installed where the server runs") from e
    return Image, ImageOps


def open_image(data: bytes):
    Image, ImageOps = _pil()
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:  # noqa: BLE001 - any format Pillow cannot decode
        raise _release.AttemptFailed(f"the image cannot be decoded: {e}") from e
    img = ImageOps.exif_transpose(img)
    return img.convert("RGB")


def video_frame(data: bytes, at: float = FRAME_AT):
    with tempfile.TemporaryDirectory(prefix="imc2n-") as d:
        src, out = Path(d) / "in", Path(d) / "frame.png"
        src.write_bytes(data)
        err = ""
        for seek in ([str(at)] if at else []) + [None]:  # the frame at `at`, else (a shorter video) the first
            cmd = [FFMPEG, "-v", "error", "-y", *(["-ss", seek] if seek else []), "-i", str(src), "-frames:v", "1",
                   str(out)]
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
            if done.returncode == 0 and out.exists() and out.stat().st_size:
                return open_image(out.read_bytes())
            err = done.stderr.strip()
        raise _release.AttemptFailed(f"no frame could be read from the video: {err[:300]}")


def image_of(data: bytes, asset_type: str | None):
    return video_frame(data) if (asset_type or "").upper() == "VIDEO" else open_image(data)


def _scaled(img, factor: float):
    Image, _ = _pil()
    if factor >= 1:
        return img
    return img.resize((max(1, round(img.width * factor)), max(1, round(img.height * factor))), Image.LANCZOS)


def jpeg(img, long_side: int | None = None, quality: int = 80) -> bytes:
    if long_side:
        img = _scaled(img, long_side / max(img.width, img.height))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality)
    return out.getvalue()


def webp(img, short_side: int = 250, quality: int = 80) -> bytes:
    img = _scaled(img, short_side / min(img.width, img.height))
    out = io.BytesIO()
    img.save(out, "WEBP", quality=quality)
    return out.getvalue()


def edited(img, edits: list[dict[str, Any]]):
    """`edits` in the order given (the caller sorts them by sequence), each {"action", "parameters"}: crop {x, y,
    width, height} in pixels of the image as it stands when the crop comes, rotate {angle} clockwise, mirror {axis}:
    horizontal flips left and right, vertical top and bottom."""
    _, ImageOps = _pil()
    for e in edits:
        p = e.get("parameters") or {}
        if isinstance(p, str):
            p = json.loads(p)
        if e["action"] == "crop":
            x, y, w, h = int(p["x"]), int(p["y"]), int(p["width"]), int(p["height"])
            if x >= img.width or y >= img.height:
                raise _release.AttemptFailed(f"the crop {p} lies outside the {img.width}x{img.height} image")
            img = img.crop((x, y, min(img.width, x + w), min(img.height, y + h)))
        elif e["action"] == "rotate":
            img = img.rotate(-int(p["angle"]), expand=True)
        elif e["action"] == "mirror":
            img = ImageOps.mirror(img) if p.get("axis") == "horizontal" else ImageOps.flip(img)
        else:
            raise _release.AttemptFailed(f"an edit of unknown action {e['action']!r}")
    return img


def square_box(width: int, height: int, face: dict[str, Any], margin: float = 0.1) -> tuple[int, int, int, int]:
    """The square around a face's box, measured on an image of imageWidth by imageHeight and scaled to an image of
    width by height, with a margin of `margin` of its side, kept inside the image (it stays square while it fits)."""
    sx = width / max(1, int(face.get("imageWidth") or width))
    sy = height / max(1, int(face.get("imageHeight") or height))
    x1, y1 = int(face["boundingBoxX1"]) * sx, int(face["boundingBoxY1"]) * sy
    x2, y2 = int(face["boundingBoxX2"]) * sx, int(face["boundingBoxY2"]) * sy
    side = min(max(x2 - x1, y2 - y1) * (1 + 2 * margin), width, height)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    left = min(max(0.0, cx - side / 2), width - side)
    top = min(max(0.0, cy - side / 2), height - side)
    box = (round(left), round(top), round(left + side), round(top + side))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise _release.AttemptFailed(f"the face's box {box} is empty on the {width}x{height} image")
    return box


def face_square(img, face: dict[str, Any], side: int = 250) -> bytes:
    """The face cut from `img` (square_box) and scaled to side x side pixels, as a JPEG."""
    Image, ImageOps = _pil()
    cut = img.crop(square_box(img.width, img.height, face))
    out = io.BytesIO()
    ImageOps.fit(cut, (side, side), Image.LANCZOS).save(out, "JPEG", quality=80)
    return out.getvalue()
