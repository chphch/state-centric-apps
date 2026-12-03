"""`delete_files` · server: follows immich.background_tasks. A waiting `delete-files` task deletes each file of its
data.paths from the server's disk; a file that is not there is only logged, as is a path outside the upload folder,
which is never deleted (_release.remove_file).
"""
from __future__ import annotations

import sys
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'delete-files'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    for path in _ext.data_of(row).get("paths") or []:
        if not isinstance(path, str) or not _release.remove_file(path):
            print(f"delete_files: not deleted, no such file in the upload folder: {path!r}", file=sys.stderr)
    return []


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
