"""`run_sidecar_jobs` · server: follows immich.jobs, the `sidecar-write`, `queue-sidecar`, `sidecar-sync` and
`sidecar-discovery` jobs (Immich v1.105.1, server/src/services/metadata.service.ts#handleSidecarWrite,
#handleQueueSidecar, #processSidecar, and the jobs that follow them, server/src/services/job.service.ts#onDone, which
runs after a job that succeeded or was skipped).

- sidecar-write: the asset (trashed ones too, assetRepository.getByIds) gets the job's description, dateTimeOriginal,
  latitude and longitude, those the job has, in its XMP sidecar, at sidecarPath or else `<originalPath>.xmp`, and
  sidecarPath is set when it was empty. A job with none of the four is skipped. Then `metadata-extraction` with
  {"id", "source": "sidecar-write"} and, as the app's switch falls through to the next case, `link-live-photos` with
  the job's own data.
- queue-sidecar: with force, `sidecar-sync` for every asset that is neither trashed nor archived
  (assetRepository.getAll's defaults); without it, `sidecar-discovery` for the visible assets without a sidecar that
  are not trashed (assetRepository.getWithout SIDECAR), oldest first.
- sidecar-sync and sidecar-discovery: the sidecar is looked for at `<originalPath>.xmp`, then at the original's path
  with its extension replaced by .xmp; a found one becomes sidecarPath. A sync that finds none empties sidecarPath; a
  discovery that finds none fails, as do a sync of an asset without a sidecar and a discovery of a hidden asset or one
  with a sidecar. Then `metadata-extraction` with the job's data.

The files are the port's, inside its media folder (_common.on_disk). Known difference: the app writes the tags into
the sidecar with exiftool, keeping the sidecar's other tags; this body writes a sidecar of the given tags alone. The
comparison with the app reads rows, not files.
"""
from __future__ import annotations

import html
import os
from typing import Any

from _common import data, done, failed, on_disk, pending, queue  # noqa: F401 - failed is this body's failure outcome
from exoapp.server_worker import Permanent

PENDING = pending("sidecar-write", "queue-sidecar", "sidecar-sync", "sidecar-discovery")
TAGS = (("description", "dc:description"), ("dateTimeOriginal", "photoshop:DateCreated"),
        ("latitude", "exif:GPSLatitude"), ("longitude", "exif:GPSLongitude"))
XMP = ("<?xpacket begin='' id='W5M0MpCehiHzreSzNTczkc9d'?>\n<x:xmpmeta xmlns:x='adobe:ns:meta/'>\n"
       "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>\n<rdf:Description rdf:about=''\n"
       " xmlns:dc='http://purl.org/dc/elements/1.1/' xmlns:exif='http://ns.adobe.com/exif/1.0/'\n"
       " xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/'>\n{tags}</rdf:Description>\n</rdf:RDF>\n</x:xmpmeta>\n"
       "<?xpacket end='w'?>\n")


def _asset(db: Any, asset_id: Any) -> dict[str, Any] | None:
    rows = db.query(f'SELECT id, "originalPath", "sidecarPath", "isVisible" FROM {db.base}.assets WHERE id::text = %s',
                    [str(asset_id)])
    return rows[0] if rows else None


def _write(path: str, tags: dict[str, Any]) -> None:
    target = on_disk(path)
    if target is None:
        return
    lines = "".join(f" <{name}>{html.escape('' if value is None else str(value))}</{name}>\n"
                    for key, name in TAGS if key in tags for value in [tags[key]])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(XMP.format(tags=lines), encoding="utf-8")


def _readable(path: str) -> bool:
    target = on_disk(path)
    return target is not None and target.is_file() and os.access(target, os.R_OK)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    name, job, b = row["name"], data(row), db.base
    if name == "queue-sidecar":
        if job.get("force"):
            ids = db.query(f'SELECT id FROM {b}.assets WHERE "deletedAt" IS NULL AND "isArchived" = false '
                           'ORDER BY "createdAt", id')
            follow = "sidecar-sync"
        else:
            ids = db.query(f'SELECT id FROM {b}.assets WHERE "deletedAt" IS NULL AND "isVisible" '
                           """AND ("sidecarPath" IS NULL OR "sidecarPath" = '') ORDER BY "createdAt", id""")
            follow = "sidecar-discovery"
        return done([queue(db, follow, {"id": str(r["id"])}) for r in ids])

    asset = _asset(db, job.get("id"))
    if asset is None:
        raise Permanent(f"{name}: no asset {job.get('id')}")
    also: list[tuple[str, list[Any]]] = []
    if name == "sidecar-write":
        tags = {key: job[key] for key, _ in TAGS if key in job}
        if tags:  # none: the app skips the job, and its follow-ups still run
            path = asset["sidecarPath"] or f"{asset['originalPath']}.xmp"
            _write(path, tags)
            if not asset["sidecarPath"]:
                also.append((f'UPDATE {b}.assets SET "sidecarPath" = %s WHERE id = %s', [path, asset["id"]]))
        also.append(queue(db, "metadata-extraction", {"id": job.get("id"), "source": "sidecar-write"}))
        also.append(queue(db, "link-live-photos", job))
        return done(also)

    sync = name == "sidecar-sync"
    if sync and not asset["sidecarPath"]:
        raise Permanent("sidecar-sync: the asset has no sidecar")
    if not sync and (not asset["isVisible"] or asset["sidecarPath"]):
        raise Permanent("sidecar-discovery: the asset is hidden or has a sidecar")
    original = asset["originalPath"]
    with_ext, without_ext = f"{original}.xmp", f"{os.path.splitext(original)[0]}.xmp"
    found = with_ext if _readable(with_ext) else without_ext if _readable(without_ext) else None
    if found is None and not sync:
        raise Permanent("sidecar-discovery: no sidecar found")
    also.append((f'UPDATE {b}.assets SET "sidecarPath" = %s WHERE id = %s', [found, asset["id"]]))
    also.append(queue(db, "metadata-extraction", job))
    return done(also)
