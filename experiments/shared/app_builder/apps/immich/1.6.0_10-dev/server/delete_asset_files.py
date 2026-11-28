"""`delete_asset_files` · server: follows immich.background_tasks (Immich v1.6.0_10-dev). A waiting
`delete-file-on-disk` task deletes the deleted asset's files from the server's disk, as the app's job does
(server/src/modules/background-task/background-task.processor.ts#deleteFileOnDisk), with the release's node in the
release's app container (_release.py), whose working directory the paths are relative to.

It deletes the original file and, when the asset had a thumbnail, the thumbnail; a file that is not there is only
logged, and the task completes. It does not copy the app's `fs.unlink(null)` for an asset with no thumbnail, which
throws and fails the app's job after the original is gone (step 1's answer 12). One safeguard the app lacks: a path
that leads outside the upload folder is not deleted (it is logged instead). The port's agent writes an asset's paths,
and assets.A2 bounds their form but not the deviceId inside them, which may hold `..`.
"""
from __future__ import annotations

from typing import Any

import _release

PENDING = "t.status = 'waiting' AND t.name = 'delete-file-on-disk'"

SCRIPT = r"""
const fs = require('fs');
const path = require('path');
const upload = path.resolve('upload') + path.sep;
for (const p of process.argv.slice(1).map((a) => JSON.parse(a))) {
  if (p === null) continue;
  if (!path.resolve(p).startsWith(upload)) {
    console.error('not deleted, outside the upload folder: ', p);
    continue;
  }
  try {
    fs.unlinkSync(p);
  } catch (err) {
    console.error('error deleting ', p);
  }
}
process.stdout.write('null');
"""


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    _release.node(SCRIPT, row["originalPath"], row["resizePath"])
    return []


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
