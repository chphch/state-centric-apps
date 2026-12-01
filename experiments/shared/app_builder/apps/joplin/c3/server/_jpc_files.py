"""Where a file a row names is (a helper of `pdf_page_count`, `process_image` and `extract_archive`, not a body)."""
from __future__ import annotations

from pathlib import Path

from _common import device


def locate(path: str) -> Path:
    """The file at a path on the device (_common.device); a path that `resource_path` gave names a file of the
    server's own resources/ directory, which lies outside the device's folder, and is read where it is."""
    inside = device(path)
    return inside if inside.exists() else Path(path)
