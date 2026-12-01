"""PDF page counting with the standard library only (a helper of `pdf_page_count` and `process_image`, not a body).

A simple parser: it reads the file's objects (`<n> <g> obj … endobj`, a later definition of the same number replacing
an earlier one, as an incremental update does), also the objects packed in object streams (`/Type /ObjStm`, Flate), and
counts the objects whose `/Type` is `/Page`; a `/Type /Pages` node is a page tree node and is not counted."""
from __future__ import annotations

import re
import zlib

_OBJ = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b(.*?)endobj", re.S)
_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\n?endstream", re.S)
_PAGE = re.compile(rb"/Type\s*/Page(?![A-Za-z])")


class PdfError(Exception):
    """The data is not a readable PDF."""


def _objects(data: bytes) -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    for m in _OBJ.finditer(data):
        objs[int(m.group(1))] = m.group(3)
    for body in list(objs.values()):
        if not re.search(rb"/Type\s*/ObjStm", body):
            continue
        s = _STREAM.search(body)
        n, first = re.search(rb"/N\s+(\d+)", body), re.search(rb"/First\s+(\d+)", body)
        if not (s and n and first):
            continue
        try:
            text = zlib.decompress(s.group(1)) if b"/FlateDecode" in body else s.group(1)
        except zlib.error:
            continue
        nums = text[:int(first.group(1))].split()
        offs = [(int(nums[i]), int(nums[i + 1])) for i in range(0, min(len(nums), 2 * int(n.group(1))) - 1, 2)]
        for k, (num, off) in enumerate(offs):
            end = offs[k + 1][1] if k + 1 < len(offs) else len(text) - int(first.group(1))
            objs.setdefault(num, text[int(first.group(1)) + off:int(first.group(1)) + end])
    return objs


def page_numbers(data: bytes) -> int:
    """How many pages the PDF has; PdfError when it is not a PDF or has no page."""
    if b"%PDF-" not in data[:1024]:
        raise PdfError("no PDF header")
    count = sum(1 for body in _objects(data).values() if _PAGE.search(body))
    if count == 0:
        raise PdfError("no page")
    return count
