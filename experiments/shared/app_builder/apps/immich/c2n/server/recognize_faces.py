"""`recognize_faces` · server: follows immich.background_tasks. A waiting `recognize-faces` task recognizes the visible
machine-learning faces that have no person and have an embedding: those of one asset (assetId set), of one user's
library (data.userId), or of the assets of all the members of a face group (data.groupId). For a group run the faces
the group's people already have stay theirs (face_group_members.T1 took a leaver's faces off them already).

For each such face, in the order the faces were added, it looks for the nearest face (cosine distance of the
embeddings below MAX_DISTANCE) that has a person the asset's owner may hold (across.S15): the owner's own people, the
people of the owner's face groups, whose faces come from every member's assets, and the people shared with the owner
in immich.person_shares; the face takes that person. When there is none and at least MIN_FACES faces without a person
are that close to it (itself among them), it makes a new person for them in immich.people: a person of the group of a
group run, else of the owner's earliest-joined face group when the owner is in one, else the owner's own. A face
recognized in this run counts for the faces after it. The personId writes run asset_faces.T2 and asset_faces.T3.
"""
from __future__ import annotations

import struct
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'recognize-faces'"
MAX_DISTANCE = 0.5  # the state spec's distance for a match
MIN_FACES = 3  # similar unassigned faces that make a new person


def vector(raw: Any) -> list[float] | None:
    if raw is None:
        return None
    data = bytes(raw)
    if len(data) % 4:
        return None
    v = list(struct.unpack(f"<{len(data) // 4}f", data))
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v] if norm else None


def distance(a: list[float], b: list[float]) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def faces_where(db: Any, condition: str, params: list[Any]) -> list[dict[str, Any]]:
    return db.query(f'SELECT f.id, f."assetId", f."personId", f.embedding, a."userId" AS owner '
                    f'FROM {db.rel("asset_faces")} f JOIN {db.rel("assets")} a ON a.id::text = f."assetId" '
                    f'WHERE coalesce(f."isVisible", true) AND f.embedding IS NOT NULL AND {condition} '
                    'ORDER BY f."createdAt", f.id', params)


def holdable(db: Any, owner: str) -> set[str]:
    rows = db.query(
        f'SELECT p.id FROM {db.rel("people")} p WHERE p."ownerId" = %s '
        f'OR p."groupId" IN (SELECT "groupId" FROM {db.rel("face_group_members")} WHERE "userId" = %s) '
        f'OR p.id IN (SELECT "personId" FROM {db.rel("person_shares")} WHERE "sharedWithId" = %s)',
        [owner, owner, owner])
    return {str(r["id"]) for r in rows}


def members_of(db: Any, group: str) -> set[str]:
    return {str(r["userId"]) for r in db.query(
        f'SELECT "userId" FROM {db.rel("face_group_members")} WHERE "groupId" = %s', [str(group)])}


def home_group(db: Any, owner: str) -> str | None:
    rows = db.query(f'SELECT "groupId" FROM {db.rel("face_group_members")} WHERE "userId" = %s '
                    'ORDER BY "joinedAt", "groupId" LIMIT 1', [owner])
    return str(rows[0]["groupId"]) if rows else None


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    data = _ext.data_of(row)
    group = data.get("groupId")
    if group:
        scope, params = 'a."userId" = ANY(%s)', [sorted(members_of(db, group))]
    elif data.get("userId"):
        scope, params = 'a."userId" = %s', [str(data["userId"])]
    else:
        scope, params = 'f."assetId" = %s', [str(row["assetId"])]
    todo = [f for f in faces_where(db, f"""f."sourceType" = 'machine-learning' AND f."personId" IS NULL AND {scope}""",
                                   params) if vector(f["embedding"]) is not None]
    if not todo:
        return []
    owners = sorted({str(f["owner"]) for f in todo})
    allowed = {o: holdable(db, o) for o in owners}
    people = set().union(*allowed.values())
    known = [{"id": str(f["id"]), "person": str(f["personId"]), "v": vector(f["embedding"])}
             for f in faces_where(db, 'f."personId" = ANY(%s)', [sorted(people)])] if people else []
    known = [k for k in known if k["v"] is not None]
    open_faces = [{"id": str(f["id"]), "owner": str(f["owner"]), "v": vector(f["embedding"]), "person": None}
                  for f in todo]
    out: list[Any] = []
    for f in open_faces:
        if f["person"] is not None:
            continue
        near = [(distance(f["v"], k["v"]), k["person"]) for k in known if k["person"] in allowed[f["owner"]]]
        near = [n for n in near if n[0] < MAX_DISTANCE]
        if near:
            f["person"] = min(near)[1]
        else:
            alike = [g for g in open_faces if g["person"] is None and g["owner"] in owners
                     and distance(f["v"], g["v"]) < MAX_DISTANCE]
            if len(alike) < MIN_FACES:
                continue
            owner_group = str(group) if group else home_group(db, f["owner"])
            person = _ext.new_id()
            out.append((f'INSERT INTO {db.rel("people")} (id, "ownerId", "groupId", "createdAt", "updatedAt") '
                        "VALUES (%s, %s, %s, %s, %s)",
                        [person, None if owner_group else f["owner"], owner_group, _ext.now(db), _ext.now(db)]))
            holders = members_of(db, owner_group) if owner_group else {f["owner"]}  # who may hold it (across.S15)
            for o in owners:
                if o in holders:
                    allowed[o].add(person)
            for g in alike:
                if person in allowed[g["owner"]]:
                    g["person"] = person
            f["person"] = person
        known.append({"id": f["id"], "person": f["person"], "v": f["v"]})
    for f in open_faces:
        if f["person"] is not None:
            out.append((f'UPDATE {db.rel("asset_faces")} SET "personId" = %s WHERE id = %s AND "personId" IS NULL',
                        [f["person"], f["id"]]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
