"""What Zotero 1.0.0's server-side body shares (a helper, not a body: ../../../../../exoapp/server_worker.py load_bodies).

Files. The app keeps an attachment's file in `<profile>/zotero/storage/<itemID>/`. The port's server works on the same folder the
mirror pushes (zotero_env.py), named by ZOTERO_PORT_STORAGE, else `storage/` in the deployment's server folder (EXOAPP_RUN_DIR);
a name a row gives is taken inside that folder only, so no row can make the body remove anything else on the machine.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def storage() -> Path:
    given = os.environ.get("ZOTERO_PORT_STORAGE")
    return Path(given) if given else Path(os.environ.get("EXOAPP_RUN_DIR", ".")) / "storage"


def inside(folder: Path, name: str) -> Path | None:
    target = (folder / name).resolve()
    root = folder.resolve()
    return target if target == root or root in target.parents else None


def done() -> dict[str, Any]:
    return {"columns": {"status": "done", "error": None}, "also": []}
