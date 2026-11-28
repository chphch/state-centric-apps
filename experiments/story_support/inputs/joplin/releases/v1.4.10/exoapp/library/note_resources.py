"""Note/attachment association index of Joplin v1.4.10 (ResourceService).

Values are in stored form (epoch ms). Standard library only.
"""

import re
from typing import Dict, Iterable, List, Sequence

DAY_MS = 24 * 60 * 60 * 1000


def set_associated_resources(rows: Sequence[dict], note_id: str, resource_ids: Sequence[str],
                             now_ms: int) -> Dict[str, list]:
    """Plan the writes that record which resources a note links to now.

    Basis: packages/lib/models/NoteResource.ts#setAssociatedResources. For each
    existing note_resources row of the note: still linked -> is_associated 1 and
    last_seen_time now; no longer linked -> is_associated 0 (last_seen_time
    kept). Linked resources without a row get a new row (is_associated 1,
    last_seen_time now). Returns {"update": [(row id, changes)], "insert": [row]}.
    """
    remaining = list(resource_ids)
    updates, inserts = [], []
    for row in rows:
        if row.get("note_id") != note_id:
            continue
        if row["resource_id"] in resource_ids:
            updates.append((row["id"], {"last_seen_time": now_ms, "is_associated": 1}))
            if row["resource_id"] in remaining:
                remaining.remove(row["resource_id"])
        else:
            updates.append((row["id"], {"is_associated": 0}))
    for rid in remaining:
        inserts.append({"note_id": note_id, "resource_id": rid, "is_associated": 1, "last_seen_time": now_ms})
    return {"update": updates, "insert": inserts}


def orphaned_resource_rows(resource_ids: Iterable[str], rows: Sequence[dict]) -> List[dict]:
    """Return the rows added for resources that no note_resources row mentions.

    Basis: packages/lib/models/NoteResource.ts#addOrphanedResources - note_id '',
    is_associated 0, last_seen_time 0 (such resources are never deleted as
    orphans because orphanResources skips last_seen_time 0).
    """
    known = {r["resource_id"] for r in rows}
    return [{"note_id": "", "resource_id": rid, "is_associated": 0, "last_seen_time": 0}
            for rid in resource_ids if rid not in known]


def orphan_resource_ids(rows: Sequence[dict], now_ms: int, ttl_days: int) -> List[str]:
    """Return the resources ResourceService considers orphaned.

    Basis: packages/lib/models/NoteResource.ts#orphanResources with expiry =
    setting `revisionService.ttlDays` days (ResourceService.ts#deleteOrphanResources):
    GROUP BY resource_id HAVING sum(is_associated) <= 0 AND last_seen_time <
    now - expiry AND last_seen_time != 0. last_seen_time is a bare column of the
    aggregate; SQLite takes it from the last row of the group in scan order,
    which is what this function does with `rows` in rowid order.
    """
    cutoff = now_ms - ttl_days * DAY_MS
    groups: Dict[str, List[dict]] = {}
    for r in rows:
        groups.setdefault(r["resource_id"], []).append(r)
    out = []
    for rid, group in groups.items():
        if sum(int(g.get("is_associated") or 0) for g in group) > 0:
            continue
        last_seen = group[-1].get("last_seen_time") or 0
        if last_seen < cutoff and last_seen != 0:
            out.append(rid)
    return out


def note_still_mentions(resource_id: str, notes: Sequence[dict]) -> List[str]:
    """Return ids of notes whose title or body still contains the resource id.

    Basis: ResourceService.ts#deleteOrphanResources runs
    SearchEngine.search(resourceId) before deleting; the full-text index
    (notes_normalized, which excludes conflict and encrypted notes) matches the
    id as a whole token. Approximated here as the id surrounded by non-word
    characters in the lowercased title or body of an indexed note.
    """
    rx = re.compile(r"(?<![0-9a-z])" + re.escape(resource_id.lower()) + r"(?![0-9a-z])")
    return [n["id"] for n in notes
            if not n.get("is_conflict") and not n.get("encryption_applied")
            and (rx.search((n.get("title") or "").lower()) or rx.search((n.get("body") or "").lower()))]
