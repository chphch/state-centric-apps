"""`pdf_page_count` · server: follows joplin.pdf_page_counts (the state spec's App code).

A pending row: the file at file_path (a path on the device, _common.device; for an attachment the path `resource_path`
gives, which is under the server's resources/ directory and so is read as it stands when it exists there) is opened
and its pages counted by _jpc_pdf, the standard library's reading of the PDF's objects. The row is `done` with
page_count, or `failed` with `Not a readable PDF: <file_path>` when the file is missing or is not a readable PDF.
"""
from __future__ import annotations

from typing import Any

from _common import Permanent, failed as _failed
from _jpc_files import locate
from _jpc_pdf import PdfError, page_numbers

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    path = str(row["file_path"])
    unreadable = Permanent(f"Not a readable PDF: {path}")
    source = locate(path)
    try:
        data = source.read_bytes()
        count = page_numbers(data)
    except (OSError, PdfError, ValueError) as e:
        raise unreadable from e
    return {"columns": {"state": "done", "page_count": count, "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
