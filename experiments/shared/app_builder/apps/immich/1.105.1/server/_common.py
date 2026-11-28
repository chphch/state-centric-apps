"""What Immich v1.105.1's server-side bodies share (a helper, not a body: ../../../../../exoapp/server_worker.py
load_bodies). Each body is one `· server` function of the state spec and follows immich.jobs, the queue the port adds
for the app's BullMQ jobs (in Redis in the app): it takes the waiting jobs of its names whose queue is not paused,
does what the app's handler of that job does to the app's tables, and writes the job's outcome back to its row (status
`done`, or `failed` with the error; the app's BullMQ removes finished jobs instead, immich.jobs is the port's own table).

Writes go in the outcome's `also`, so they commit with the job's new status, as the app's owner role, where the access
checks do not apply and the state constraints do. Reads use db.query. Times are the app state's clock, exoapp.now(), so
a test that freezes it freezes these too.

Files. The app keeps the assets' files under its media folder, and some jobs read or write them (a sidecar, a library
scan, deleting files). The port's server keeps them under its own media folder, MEDIA (the environment variable
IMMICH_PORT_MEDIA, else media/ in the deployment's server folder, EXOAPP_RUN_DIR), and a path a row names is taken
inside that folder only: on_disk() maps the app's paths there, and a path that would leave it is treated as a file
that does not exist. So no row can make these bodies read, write or remove anything else on the machine.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

JOBS = "jobs"  # the queue table the port adds (immich.jobs), in the base schema with the app's own tables
APP_DIR = "/usr/src/app"  # the app's working directory in its image, which its relative paths start from
MEDIA_FOLDER = os.path.join(APP_DIR, "upload")  # the app's media folder, absolute
# The pending part every body shares: a waiting job whose queue is not paused (immich.job_queues). The base schema is
# app.json's deploy.base, public.
NOT_PAUSED = ('NOT EXISTS (SELECT 1 FROM public.job_queues q WHERE q.name = t."queueName" AND q."isPaused")')

# server/src/repositories/job.repository.ts#JOBS_TO_QUEUE, for the jobs these bodies add
JOBS_TO_QUEUE = {
    "asset-deletion": "backgroundTask", "asset-deletion-check": "backgroundTask", "user-delete-check": "backgroundTask",
    "user-deletion": "backgroundTask", "delete-files": "backgroundTask", "clean-old-audit-logs": "backgroundTask",
    "clean-old-session-tokens": "backgroundTask", "person-cleanup": "backgroundTask",
    "user-sync-usage": "backgroundTask",
    "queue-video-conversion": "videoConversion", "video-conversion": "videoConversion",
    "queue-generate-thumbnails": "thumbnailGeneration", "generate-preview": "thumbnailGeneration",
    "generate-thumbnail": "thumbnailGeneration", "generate-thumbhash": "thumbnailGeneration",
    "generate-person-thumbnail": "thumbnailGeneration",
    "queue-metadata-extraction": "metadataExtraction", "metadata-extraction": "metadataExtraction",
    "link-live-photos": "metadataExtraction",
    "storage-template-migration": "storageTemplateMigration",
    "storage-template-migration-single": "storageTemplateMigration",
    "queue-migration": "migration", "migrate-asset": "migration", "migrate-person": "migration",
    "queue-face-detection": "faceDetection", "face-detection": "faceDetection",
    "queue-facial-recognition": "facialRecognition", "facial-recognition": "facialRecognition",
    "queue-smart-search": "smartSearch", "smart-search": "smartSearch",
    "queue-sidecar": "sidecar", "sidecar-discovery": "sidecar", "sidecar-sync": "sidecar", "sidecar-write": "sidecar",
    "library-refresh-asset": "library", "library-refresh": "library", "library-delete": "library",
    "library-remove-offline": "library", "library-queue-all-refresh": "library", "library-queue-cleanup": "library",
    "notify-signup": "notifications", "notification-send-email": "notifications",
}

# The defaults of the settings these bodies read (server/src/config.ts#defaults), keyed as immich.system_config is
DEFAULTS = {
    "trash.enabled": True, "trash.days": 30, "user.deleteDelay": 7, "server.externalDomain": "",
    "notifications.smtp.enabled": False, "notifications.smtp.from": "", "notifications.smtp.replyTo": "",
    "notifications.smtp.transport.host": "", "notifications.smtp.transport.port": 587,
    "notifications.smtp.transport.username": "", "notifications.smtp.transport.password": "",
    "notifications.smtp.transport.ignoreCert": False,
}


def pending(*names: str) -> str:
    """A body's PENDING: a waiting job of these names whose queue runs."""
    quoted = ", ".join("'" + n.replace("'", "''") + "'" for n in names)
    return f"t.status = 'waiting' AND t.name IN ({quoted}) AND {NOT_PAUSED}"


def data(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("data")
    if isinstance(value, str):
        value = json.loads(value or "{}")
    return value or {}


def done(also: list[tuple[str, list[Any]]] | None = None) -> dict[str, Any]:
    return {"columns": {"status": "done", "error": None}, "also": list(also or [])}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"status": "failed", "error": reason[:2000]}


def queue(db: Any, name: str, job: dict[str, Any]) -> tuple[str, list[Any]]:
    """The write that adds a job, as the app's jobRepository.queue does: a new id, the job's queue, waiting, now."""
    return (f'INSERT INTO {db.base}.{JOBS} (id, name, "queueName", data, "ownerId", status, error, "createdAt") '
            "VALUES (%s, %s, %s, %s::jsonb, NULL, 'waiting', NULL, exoapp.now())",
            [str(uuid.uuid4()), name, JOBS_TO_QUEUE[name], json.dumps(job)])


def setting(db: Any, key: str) -> Any:
    """A setting as the app reads it: its row of immich.system_config (a JSON value), else its default."""
    rows = db.query(f"SELECT value FROM {db.base}.system_config WHERE key = %s", [key])
    if not rows or rows[0]["value"] is None:
        return DEFAULTS[key]
    try:
        return json.loads(rows[0]["value"])
    except (TypeError, ValueError):
        return rows[0]["value"]


def media() -> Path:
    root = os.environ.get("IMMICH_PORT_MEDIA") or str(Path(os.environ.get("EXOAPP_RUN_DIR") or ".") / "media")
    return Path(root).resolve()


def app_path(path: str) -> str:
    """The absolute path the app means by `path`: its rows hold paths relative to its working directory (its media
    folder is ./upload, server/src/constants.ts#APP_MEDIA_LOCATION) or absolute ones (an import path)."""
    return os.path.normpath(os.path.join(APP_DIR, path))


def on_disk(path: str | None) -> Path | None:
    """Where the port keeps the file the app keeps at `path`, inside MEDIA; None for no path or one that leaves it."""
    if not path:
        return None
    root = media()
    target = (root / app_path(path).lstrip("/")).resolve()
    return target if target == root or root in target.parents else None
