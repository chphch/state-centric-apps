"""`run_cleanup_jobs` · server: follows immich.jobs, the background clean-ups (Immich v1.105.1,
server/src/services/asset.service.ts#handleAssetDeletionCheck, server/src/services/audit.service.ts#handleCleanup,
server/src/services/session.service.ts#handleCleanup, server/src/services/person.service.ts#handlePersonCleanup).

- asset-deletion-check: `asset-deletion` for each asset trashed at least `trash.days` days ago (0 days while
  `trash.enabled` is false), and not archived, oldest first (assetRepository.getAll with trashedBefore, whose search
  leaves archived assets out unless asked).
- clean-old-audit-logs: the immich.audit rows made more than 100 days ago are deleted.
- clean-old-session-tokens: the sessions not used for 90 days are deleted (none: the job is skipped).
- person-cleanup: the people no face belongs to are deleted; the `delete-files` job for each one's thumbnail is the
  one `person.T2` adds when the row goes, where the app removes the file itself.
"""
from __future__ import annotations

from typing import Any

from _common import done, failed, pending, queue, setting  # noqa: F401 - failed is this body's failure outcome
from exoapp.server_worker import Permanent

PENDING = pending("asset-deletion-check", "clean-old-audit-logs", "clean-old-session-tokens", "person-cleanup")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    name, b = row["name"], db.base
    if name == "asset-deletion-check":
        days = int(setting(db, "trash.days")) if setting(db, "trash.enabled") else 0
        ids = db.query(f'SELECT id FROM {b}.assets WHERE "deletedAt" <= exoapp.now() - make_interval(days => %s) '
                       'AND "isArchived" = false ORDER BY "createdAt", id', [days])
        return done([queue(db, "asset-deletion", {"id": str(r["id"])}) for r in ids])
    if name == "clean-old-audit-logs":
        return done([(f"""DELETE FROM {b}.audit WHERE "createdAt" < exoapp.now() - interval '100 days'""", [])])
    if name == "clean-old-session-tokens":
        return done([(f"""DELETE FROM {b}.sessions WHERE "updatedAt" <= exoapp.now() - interval '90 days'""", [])])
    if name == "person-cleanup":
        people = db.query(f'SELECT p.id FROM {b}.person p LEFT JOIN {b}.asset_faces f ON f."personId" = p.id '
                          'GROUP BY p.id HAVING COUNT(f."assetId") = 0')
        if not people:
            return done()
        return done([(f"DELETE FROM {b}.person WHERE id = ANY(%s)", [[p["id"] for p in people]])])
    raise Permanent(f"run_cleanup_jobs takes no {name} job")
