"""What Immich v1.6.0_10-dev's server-side bodies share (a helper, not a body: ../../../../../exoapp/server_worker.py
load_bodies): the server's disk and the release's own code, both reached through the release's app container, and
the tries Bull makes of a job.

The disk. An asset's original and thumbnail are files on the server's disk, outside the app state (step 1's answer 6):
the app keeps them in the upload volume its container mounts at /usr/src/app/upload, under paths relative to
/usr/src/app (assets.originalPath and resizePath). A port over the app's database keeps the app's files too, so the
port's server works on that volume: in a twin run (../../../../runtime_tester.py) the port's side of a case finds the
files that the app's side of the same case has just stored. The volume is root's on casablanca, so the bodies reach it
through the release's app container (`docker exec`, as the adapter reaches the release's Redis). That container runs
while the port is deployed (deploy.py starts the release's environment) and during a twin run.

The code. Each body runs, with the release's node 16 and node modules in that container, the lines of
server/src/modules/background-task/background-task.processor.ts that read the disk or ask the network: the same exifr
(7.1.3) parses the same file, the same axios (0.26) asks the ML service from the app's network, and the same fs
unlinks the files. The body then writes the rows the app's job writes (its outcome's `also`), so the values are the
app's by construction. A script prints its result as JSON and exits with FAILED when the job's code throws, printing
the error's message, which is what Bull keeps as the job's failedReason; any other exit is this helper's own failure
(the container is not running), which the worker retries and finally records with failed().

The tries. Bull runs a job up to 3 times (background-task.module.ts: attempts 3, no backoff, so a failed job runs
again at once), counting the failed runs in attemptsMade and keeping the last one's error as failedReason. `tries`
makes the task's tries the same way and returns the outcome: status completed or failed, attemptsMade the runs made
(the column's text: how many times the function has run it), failedReason the last failed run's error or NULL.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
APPS = HERE.parents[1]  # apps/immich, where immich_env.py is
if str(APPS) not in sys.path:
    sys.path.insert(0, str(APPS))
import immich_env  # noqa: E402

RELEASE = immich_env.release("1.6.0_10-dev")
CONTAINER = f"{RELEASE.key}-app"
WORKDIR = "/usr/src/app"  # the app's working directory: the paths in its rows are relative to it
ATTEMPTS = 3  # background-task.module.ts: defaultJobOptions.attempts
FAILED = 3  # a script's exit when the job's code threw (any other non-zero exit is the helper's own failure)
TIMEOUT = 120  # seconds for one script


class AttemptFailed(Exception):
    """One run of a task failed as the app's job fails: the message is the error Bull keeps as failedReason."""


def node(script: str, *args: Any, timeout: float = TIMEOUT) -> Any:
    """Run `script` with node in the release's app container, from the app's working directory, with each of `args`
    as a JSON text in process.argv (from argv[1]); its stdout read as JSON. AttemptFailed when the script exits with
    FAILED; RuntimeError when the container cannot run it."""
    command = ["docker", "exec", "-w", WORKDIR, CONTAINER, "node", "-e", script,
               *(json.dumps(a) for a in args)]
    run = command if immich_env.ON_HOST else [
        "ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "-o", "ControlMaster=auto",
        "-o", "ControlPath=~/.ssh/cm-%r@%h:%p", "-o", "ControlPersist=10m", immich_env.HOST, shlex.join(command)]
    done = subprocess.run(run, capture_output=True, text=True, timeout=timeout, check=False)
    if done.returncode == FAILED:
        raise AttemptFailed(done.stderr.strip() or "the job failed")
    if done.returncode != 0:
        raise RuntimeError(f"{CONTAINER}: node exited {done.returncode}: {(done.stderr or done.stdout).strip()[:500]}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def tries(row: dict[str, Any], db: Any, attempt: Callable[[dict[str, Any], Any], list[Any]]) -> dict[str, Any]:
    """The task's runs, as Bull makes them: `attempt(row, db)` returns the job's writes, as (sql, params) pairs, or
    raises AttemptFailed. The outcome, with those writes when a run succeeded."""
    reason = None
    for n in range(1, ATTEMPTS + 1):
        try:
            also = attempt(row, db)
        except AttemptFailed as e:
            reason = str(e)
            continue
        return {"columns": {"status": "completed", "attemptsMade": n, "failedReason": reason}, "also": also}
    return {"columns": {"status": "failed", "attemptsMade": ATTEMPTS, "failedReason": reason}, "also": []}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    """The outcome when the worker's own tries of a body failed (the container could not run its script)."""
    return {"status": "failed", "attemptsMade": ATTEMPTS, "failedReason": reason}


def asset_exists(db: Any, asset_id: Any) -> bool:
    return bool(db.query(f"SELECT 1 FROM {db.rel('assets')} WHERE id::text = %s", [str(asset_id)]))


# the errors PostgreSQL gives the app's writes of a task's rows when the asset is gone (the foreign keys of exif and
# smart_info, ON DELETE CASCADE, so the asset's rows went with it)
EXIF_FOREIGN_KEY = 'insert or update on table "exif" violates foreign key constraint "FK_c0117fdbc50b917ef9067740c44"'
SMART_INFO_FOREIGN_KEY = ('insert or update on table "smart_info" violates foreign key constraint '
                          '"FK_5e3753aadd956110bf3ec0244ac"')

# tagImage and detectObject (background-task.processor.ts): POST the thumbnail's path to the ML service, and keep the
# answer's list when it is 201 and not empty (`[...res.data]`); axios throws for no answer and for a status outside 2xx
ML_SCRIPT = r"""
const axios = require('axios');
axios.post(JSON.parse(process.argv[1]), { thumbnailPath: JSON.parse(process.argv[2]) })
  .then((res) => {
    const list = res.status == 201 && res.data.length > 0 ? [...res.data] : null;
    process.stdout.write(JSON.stringify({ list }));
  })
  .catch((e) => { process.stderr.write(String((e && e.message) || e)); process.exit(3); });
"""


def ml_attempt(row: dict[str, Any], db: Any, url: str, column: str) -> list[Any]:
    """One run of tagImage (column tags) or detectObject (objects): the list the ML service gives the thumbnail, as
    the app's upsert stores it in the asset's immich.smart_info row (TypeORM's upsert on assetId sets only the
    columns it is given, so the other list stays as it is); no write when the answer is not 201 or is empty."""
    got = node(ML_SCRIPT, url, row["resizePath"])
    if got.get("list") is None:
        return []
    if not asset_exists(db, row["assetId"]):
        raise AttemptFailed(SMART_INFO_FOREIGN_KEY)
    return [(f'INSERT INTO {db.rel("smart_info")} ("assetId", "{column}") VALUES (%s, %s) ON CONFLICT ("assetId") '
             f'DO UPDATE SET "assetId" = EXCLUDED."assetId", "{column}" = EXCLUDED."{column}"',
             [str(row["assetId"]), [str(x) for x in got["list"]]])]
