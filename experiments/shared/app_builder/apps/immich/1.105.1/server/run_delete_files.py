"""`run_delete_files` · server: follows immich.jobs, the `delete-files` jobs (Immich v1.105.1,
server/src/services/storage.service.ts#handleDeleteFiles): each listed file is removed, an empty entry skipped and a
file that cannot be removed left, as the app logs it and goes on. The files are the port's, inside its media folder
(_common.on_disk); a path outside it is one that cannot be removed. No row changes but the job's own.
"""
from __future__ import annotations

from typing import Any

from _common import data, done, failed, on_disk, pending  # noqa: F401 - failed is this body's failure outcome

PENDING = pending("delete-files")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    for path in data(row).get("files") or []:
        target = on_disk(path)
        if target is None:
            continue
        try:
            target.unlink()
        except OSError:
            pass  # the app's storageRepository.unlink failing: logged there, skipped here
    return done()
