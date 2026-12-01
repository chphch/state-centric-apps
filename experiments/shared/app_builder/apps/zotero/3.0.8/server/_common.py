"""What Zotero's server-side bodies share (a helper, not a body: ../../../../../exoapp/server_worker.py load_bodies).

Files. The app keeps an attachment's file in `<profile>/zotero/storage/<key or itemID>/`, and some of its writes copy, rename or
remove them. The port's server works on the same folder the mirror pushes (zotero_env.py: the profile's `zotero/storage`),
named by the environment variable ZOTERO_PORT_STORAGE, else `storage/` in the deployment's server folder (EXOAPP_RUN_DIR); a name
a row gives is taken inside that folder only (inside(): a name that would leave it is treated as a file that does not exist),
so no row can make a body read, write or remove anything else on the machine. `orphaned-files/` is the folder's sibling.
"""
from __future__ import annotations

import mimetypes
import os
import re
import shutil
from pathlib import Path
from typing import Any


def storage() -> Path:
    given = os.environ.get("ZOTERO_PORT_STORAGE")
    return Path(given) if given else Path(os.environ.get("EXOAPP_RUN_DIR", ".")) / "storage"


def orphaned() -> Path:
    return storage().parent / "orphaned-files"


def inside(folder: Path, name: str) -> Path | None:
    """folder/name when it stays inside folder, else None."""
    target = (folder / name).resolve()
    root = folder.resolve()
    return target if target == root or root in target.parents else None


def valid_file_name(name: str) -> str:
    """xpcom/file.js#getValidFileName: characters a file name cannot have are dropped, newlines and tabs and thin spaces
    become spaces, the invisible ones are dropped, and a blank name is `_`."""
    name = re.sub(r'[/\\?%*:|"<>]', "", name)
    name = re.sub(r"[\n\t]", " ", name)
    name = re.sub("[ - ]", " ", name)
    name = re.sub("[​-‎]", "", name)
    name = re.sub("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff￾￿]", "", name)
    return name or "_"


# xpcom/mime.js#_snifferEntries: (the file's first bytes, the type, the only offset it counts at)
SNIFF = [(b"%PDF-", "application/pdf", None), (b"%!PS-Adobe-", "application/postscript", 0),
         (b"%! PS-Adobe-", "application/postscript", 0), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "application/msword", 0),
         (b"From", "text/plain", 0), (b">From", "text/plain", 0), (b"#!", "text/plain", 0),
         (b"<?xml", "text/xml", 0), (b"<!DOCTYPE html", "text/html", 0), (b"<html", "text/html", 0),
         (b"\xff\xd8\xff", "image/jpeg", 0), (b"GIF8", "image/gif", 0), (b"\x89PNG", "image/png", 0),
         (b"JFIF", "image/jpeg", None), (b"FLV", "video/x-flv", 0)]


def mime_of(path: Path) -> str:
    """The type from the file's first bytes, else from its extension (xpcom/mime.js#getMIMETypeFromFile)."""
    try:
        with open(path, "rb") as f:
            sample = f.read(1000)
    except OSError:
        sample = b""
    for magic, kind, at in SNIFF:
        if (at == 0 and sample.startswith(magic)) or (at is None and magic in sample):
            return kind
    return mimetypes.guess_type(path.name)[0] or ""


def move_orphaned(directory: Path) -> None:
    """xpcom/attachments.js#_moveOrphanedDirectory: an empty directory (or one with only hidden files) is removed; any
    other is moved into orphaned-files/ under its own name, with a number after it when that name is taken."""
    if not directory.exists():
        return
    if all(p.name.startswith(".") for p in directory.iterdir()):
        shutil.rmtree(directory, ignore_errors=True)
        return
    orphaned().mkdir(parents=True, exist_ok=True)
    target = orphaned() / directory.name
    n = 0
    while target.exists():
        n += 1
        target = orphaned() / f"{directory.name}-{n}"
    shutil.move(str(directory), str(target))


def done(also: list[tuple[str, list[Any]]] | None = None, **columns: Any) -> dict[str, Any]:
    return {"columns": {"state": "done", "error": None, **columns}, "also": list(also or [])}
