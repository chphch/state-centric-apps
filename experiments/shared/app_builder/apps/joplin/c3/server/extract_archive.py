"""`extract_archive` · server: follows joplin.archive_extractions (the state spec's App code).

A pending row: the ZIP file at archive_path (a path on the device, _common.device) or the file of the attachment
resource_id (resources/<id>.<extension of the MIME type>, as `resource_path` gives it) is opened; dest_dir (on the
device) is made; each entry is written under it keeping its folders, a file of the same name replaced. An entry whose
path would leave dest_dir (an absolute path, or `..` climbing out of it) is skipped and named in error, one line per
entry, the row staying `done`. files lists the paths written, relative to dest_dir, in the archive's order. A file that
is missing or is not a readable ZIP archive makes the row `failed` with `Not a readable ZIP archive: <path>`.
"""
from __future__ import annotations

import json
import os
import posixpath
import zipfile
from typing import Any

from _common import Permanent, device, failed as _failed, resources_dir
from _jpc_files import locate
from _joplin_items import resource_file_name

PENDING = "t.state = 'pending'"


def _inside(name: str) -> str | None:
    """The entry's path relative to dest_dir, or None when it would leave dest_dir."""
    p = name.replace("\\", "/")
    if p.startswith("/") or (len(p) > 1 and p[1] == ":"):
        return None
    norm = posixpath.normpath(p)
    if norm == ".." or norm.startswith("../"):
        return None
    return "" if norm == "." else norm


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    if row.get("archive_path") is not None:
        label = str(row["archive_path"])
        source = locate(label)
    else:
        rows = db.query(f"SELECT mime FROM {db.base}.resources WHERE id = %s", [row["resource_id"]])
        label = str(row["resource_id"])
        if not rows:
            raise Permanent(f"Cannot find resource {label}")
        source = resources_dir() / resource_file_name(label, rows[0]["mime"])
    dest = str(device(row["dest_dir"]))
    try:
        archive = zipfile.ZipFile(source)
    except (OSError, zipfile.BadZipFile) as e:
        raise Permanent(f"Not a readable ZIP archive: {label}") from e
    written, skipped = [], []
    with archive:
        infos = archive.infolist()
        os.makedirs(dest, exist_ok=True)
        for info in infos:
            rel = _inside(info.filename)
            if rel is None:
                skipped.append(f"Skipped {info.filename}: its path leaves {row['dest_dir']}")
                continue
            if rel == "":
                continue
            target = os.path.join(dest, *rel.split("/"))
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            try:
                with archive.open(info) as src, open(target, "wb") as out:
                    while chunk := src.read(1 << 20):
                        out.write(chunk)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as e:
                raise Permanent(f"Not a readable ZIP archive: {label}") from e
            written.append(rel)
    return {"columns": {"state": "done", "files": json.dumps(written), "error": "\n".join(skipped) or None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
