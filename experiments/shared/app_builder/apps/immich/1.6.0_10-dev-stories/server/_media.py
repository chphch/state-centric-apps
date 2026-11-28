"""Image and video work the extension's bodies share (a helper, not a body): it runs on casablanca, where the server
and its worker run, with Pillow and ffmpeg there (the release's app image has neither), on bytes the bodies read from
and write to the server's disk through the app container (_release.read_file, write_file).

    open_image(data) -> Image          a photo's pixels, turned as its EXIF orientation says; AttemptFailed when
                                       Pillow cannot read the format (RAW files, HEIC)
    video_frame(data) -> Image         a video's first frame (ffmpeg)
    image_of(data, asset_type) -> Image
    jpeg(img, long_side) / webp(img, short_side) -> bytes
    size_of(data) -> (width, height)   the size in pixels of an image file the bodies made (immich.asset_files keeps it)
    edited(img, edits) -> Image        the asset_edits applied in order (crop, rotate clockwise, mirror)
    crop_face(img, face, side) -> bytes   a face's box, scaled from the image it was measured on, as a JPEG
    probe(data) -> {"width", "height"}  a video's size (ffprobe)
    hls(data, heights) -> files        H.264 renditions as single-file HLS streams and a master playlist, each
                                       rendition with its width (ffmpeg's scale=-2:<height> of the original's size)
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

FFMPEG, FFPROBE = shutil.which("ffmpeg") or "ffmpeg", shutil.which("ffprobe") or "ffprobe"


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


def video_frame(data: bytes):
    with tempfile.TemporaryDirectory(prefix="imc3-") as d:
        src, out = Path(d) / "in", Path(d) / "frame.png"
        src.write_bytes(data)
        done = subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(src), "-frames:v", "1", str(out)],
                              capture_output=True, text=True, timeout=300, check=False)
        if done.returncode != 0 or not out.exists():
            raise _release.AttemptFailed(f"no frame could be read from the video: {done.stderr.strip()[:300]}")
        return open_image(out.read_bytes())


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


def size_of(data: bytes) -> tuple[int, int]:
    """(width, height) in pixels of an image file, as it was written (no EXIF turn: the bodies write none)."""
    Image, _ = _pil()
    with Image.open(io.BytesIO(data)) as img:
        return int(img.width), int(img.height)


def scaled_width(width: int, height: int, to_height: int) -> int:
    """The width ffmpeg's scale=-2:<to_height> gives a frame of width x height: the aspect kept (rounded), then down to
    an even number (libavfilter's scale_eval)."""
    return max(2, round(width * to_height / height) // 2 * 2)


def edited(img, edits: list[dict[str, Any]]):
    """`edits` in position order, each {"action", "parameters"}: crop {x, y, width, height} in pixels of the image as
    it stands when the crop comes, rotate {angle} clockwise, mirror {axis}: horizontal flips left and right,
    vertical top and bottom."""
    Image, ImageOps = _pil()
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


def crop_face(img, face: dict[str, Any], side: int = 250) -> bytes:
    """The face's box, measured on an image of imageWidth by imageHeight, scaled to `img`, with a margin of a tenth of
    its size, as a JPEG at most `side` pixels on its long side."""
    sx = img.width / max(1, int(face.get("imageWidth") or img.width))
    sy = img.height / max(1, int(face.get("imageHeight") or img.height))
    x1, y1 = int(face["boundingBoxX1"]) * sx, int(face["boundingBoxY1"]) * sy
    x2, y2 = int(face["boundingBoxX2"]) * sx, int(face["boundingBoxY2"]) * sy
    mx, my = (x2 - x1) / 10, (y2 - y1) / 10
    box = (max(0, round(x1 - mx)), max(0, round(y1 - my)), min(img.width, round(x2 + mx)),
           min(img.height, round(y2 + my)))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise _release.AttemptFailed(f"the face's box {box} is empty on the {img.width}x{img.height} image")
    return jpeg(img.crop(box), side)


def probe(data: bytes) -> dict[str, int]:
    with tempfile.TemporaryDirectory(prefix="imc3-") as d:
        src = Path(d) / "in"
        src.write_bytes(data)
        done = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height", "-of", "json", str(src)], capture_output=True, text=True,
                              timeout=120, check=False)
        streams = (json.loads(done.stdout or "{}").get("streams") or []) if done.returncode == 0 else []
        if not streams:
            raise _release.AttemptFailed(f"the file has no video stream: {done.stderr.strip()[:300]}")
        return {"width": int(streams[0]["width"]), "height": int(streams[0]["height"])}


def hls(data: bytes, heights: list[int]) -> dict[str, Any]:
    """One H.264 (and AAC) rendition per height, each a single-file fMP4 HLS stream (<height>.mp4 and <height>.m3u8),
    and master.m3u8 listing them: {"renditions": {height: {"m3u8": bytes, "files": {name: bytes}, "width": int}},
    "master": bytes}."""
    out: dict[str, Any] = {"renditions": {}}
    lines = ["#EXTM3U", "#EXT-X-VERSION:7"]
    source = probe(data)
    with tempfile.TemporaryDirectory(prefix="imc3-") as d:
        src = Path(d) / "in"
        src.write_bytes(data)
        for h in heights:
            playlist = Path(d) / f"{h}.m3u8"
            done = subprocess.run(
                [FFMPEG, "-v", "error", "-y", "-i", str(src), "-vf", f"scale=-2:{h}", "-c:v", "libx264", "-preset",
                 "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-f", "hls", "-hls_time", "4",
                 "-hls_playlist_type", "vod", "-hls_segment_type", "fmp4", "-hls_flags", "single_file",
                 "-hls_fmp4_init_filename", f"{h}.mp4", str(playlist)],
                capture_output=True, text=True, timeout=1800, check=False, cwd=d)
            media = sorted(Path(d).glob(f"{h}*.m4s")) or sorted(p for p in Path(d).glob(f"{h}*.mp4"))
            if done.returncode != 0 or not playlist.exists() or not media:
                raise _release.AttemptFailed(f"ffmpeg could not make the {h}p rendition: {done.stderr.strip()[:300]}")
            width = scaled_width(source["width"], source["height"], h)
            out["renditions"][h] = {"m3u8": playlist.read_bytes(), "files": {p.name: p.read_bytes() for p in media},
                                    "width": width}
            lines += [f"#EXT-X-STREAM-INF:BANDWIDTH={h * 4000},RESOLUTION={width}x{h}", f"{h}.m3u8"]
    out["master"] = ("\n".join(lines) + "\n").encode()
    return out
