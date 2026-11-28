"""Image files for the API's uploads, made here so a case needs no file of its own: `jpeg(label)` is a valid 16x16
JPEG (a colour gradient, made once with macOS's sips and kept below without its metadata segments) with `label` in a
comment segment after its JFIF header. Immich keys an asset by its file's checksum and answers a second upload of the
same bytes as a duplicate, so each label gives a file of its own; the same label gives the same bytes every time.
"""
from __future__ import annotations

import base64

BASE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAASABIAAD/wAARCAAQABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlq"
    "c3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYk"
    "NOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6"
    "wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9sAQwACAgICAgIDAgIDBAMDAwQFBAQEBAUHBQUFBQUHCAcHBwcHBwgICAgICAgICgoK"
    "CgoKCwsLCwsNDQ0NDQ0NDQ0N/9sAQwECAgIDAwMGAwMGDQkHCQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0NDQ0N"
    "/90ABAAB/9oADAMBAAIRAxEAPwD41074U9P3P6V3enfCnp+5/SvvLTvhT0/c/pXdad8Ken7n9Kz+jb4w/wAL3+x6GcePW/7z8T//2Q==")


def _ascii(value: str) -> bytes:
    return value.encode("ascii", "replace") + b"\x00"


def _ifd(entries: list[tuple[int, int, bytes]], start: int, next_ifd: int = 0) -> bytes:
    """One TIFF image file directory (little-endian) at offset `start`: (tag, type, value) entries, each value inline
    when it fits in four bytes and after the directory otherwise; type 2 is ASCII and 4 is LONG."""
    entries = sorted(entries)
    data_at = start + 2 + 12 * len(entries) + 4
    head, data = len(entries).to_bytes(2, "little"), b""
    for tag, kind, value in entries:
        count = len(value) if kind == 2 else 1
        if len(value) <= 4:
            field = value.ljust(4, b"\x00")
        else:
            field = (data_at + len(data)).to_bytes(4, "little")
            data += value + (b"\x00" if len(value) % 2 else b"")
        head += tag.to_bytes(2, "little") + kind.to_bytes(2, "little") + count.to_bytes(4, "little") + field
    return head + next_ifd.to_bytes(4, "little") + data


def exif_segment(make: str, model: str, taken: str) -> bytes:
    """An APP1 Exif segment with the camera's Make and Model in IFD0 and DateTimeOriginal ("YYYY:MM:DD HH:MM:SS",
    the camera's local time) in the Exif IFD, the fields a photo library reads first."""
    ifd0_entries = [(0x010F, 2, _ascii(make)), (0x0110, 2, _ascii(model)), (0x8769, 4, b"\x00\x00\x00\x00")]
    ifd0 = _ifd(ifd0_entries, 8)
    exif_at = 8 + len(ifd0)
    ifd0 = _ifd([e if e[0] != 0x8769 else (0x8769, 4, exif_at.to_bytes(4, "little")) for e in ifd0_entries], 8)
    tiff = b"II*\x00" + (8).to_bytes(4, "little") + ifd0 + _ifd([(0x9003, 2, _ascii(taken))], exif_at)
    body = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + (len(body) + 2).to_bytes(2, "big") + body


def jpeg(label: str, exif: dict[str, str] | None = None) -> bytes:
    """The base JPEG with `label` in a comment segment (FF FE) right after its JFIF header (APP0), and with `exif`
    ({"make", "model", "taken"}) an Exif segment after that."""
    if BASE[:4] != b"\xff\xd8\xff\xe0":
        raise ValueError("media.py: the base image does not start with SOI and APP0")
    app0_end = 4 + int.from_bytes(BASE[4:6], "big")
    text = label.encode("utf-8")[:65000]
    comment = b"\xff\xfe" + (len(text) + 2).to_bytes(2, "big") + text
    extra = exif_segment(exif.get("make", ""), exif.get("model", ""), exif.get("taken", "")) if exif else b""
    return BASE[:app0_end] + comment + extra + BASE[app0_end:]
