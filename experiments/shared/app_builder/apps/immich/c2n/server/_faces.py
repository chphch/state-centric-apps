"""Face recognition that `detect_faces` and `recognize_faces` share (a helper, not a body): the state spec's
recognize_faces, which detect_faces applies to the faces it has just added ("then gives each new face a person as
`recognize_faces` does").

    recognize(db, owner, todo, extra=()) -> writes
        For each face of `todo` (dicts with id and a normalized embedding `v`, in the order the faces were found), it
        compares the embedding with those of the faces given people that `owner` owns in immich.people or that are
        shared with `owner` in immich.person_shares, and gives the face the person of the nearest one when its cosine
        distance is at most MAX_DISTANCE. When there is none and at least MIN_FACES unassigned visible faces of the
        owner's assets lie within that distance of it (itself among them), it adds a person owned by the owner (name
        empty text) and gives it those faces, which sets its faceAssetId (asset_faces.T1) and so queues its picture
        (people.T3). A face given a person in this run counts for the faces after it. `extra` holds faces not yet in
        the database (detect_faces' new ones), which count as unassigned visible faces of the owner.

The writes add each new person first and then set the faces' personId (only while it is still NULL), so the triggers
of asset_faces and people run on them as on any app write. Embeddings are stored as the bytes of little-endian 32-bit
floats (detect_faces' packed).
"""
from __future__ import annotations

import struct
from typing import Any, Iterable

import _ext

MAX_DISTANCE = 0.5  # the state spec: a match is a cosine distance of at most 0.5
MIN_FACES = 3  # unassigned faces that close that make a new person


def packed(embedding: list[float]) -> bytes:
    return struct.pack(f"<{len(embedding)}f", *embedding)


def normalized(v: list[float]) -> list[float] | None:
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v] if norm else None


def vector(raw: Any) -> list[float] | None:
    """The normalized embedding stored in a face's row, or None when it holds none."""
    if raw is None:
        return None
    data = bytes(raw)
    if not data or len(data) % 4:
        return None
    return normalized(list(struct.unpack(f"<{len(data) // 4}f", data)))


def distance(a: list[float], b: list[float]) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def holdable(db: Any, owner: str) -> list[str]:
    """The people the owner owns and those shared with the owner."""
    rows = db.query(f'SELECT id FROM {db.rel("people")} WHERE "ownerId" = %s UNION SELECT "personId" AS id FROM '
                    f'{db.rel("person_shares")} WHERE "sharedWithId" = %s', [owner, owner])
    return sorted({str(r["id"]) for r in rows})


def faces(db: Any, condition: str, params: list[Any]) -> list[dict[str, Any]]:
    rows = db.query(f'SELECT f.id, f."assetId", f."personId", f.embedding FROM {db.rel("asset_faces")} f '
                    f'JOIN {db.rel("assets")} a ON a.id::text = f."assetId" WHERE {condition} '
                    'ORDER BY f."createdAt", f.id', params)
    out = []
    for r in rows:
        v = vector(r.get("embedding"))
        if v is not None:
            out.append({"id": str(r["id"]), "person": None if r.get("personId") is None else str(r["personId"]),
                        "v": v})
    return out


def open_faces(db: Any, condition: str, params: list[Any]) -> list[dict[str, Any]]:
    """Visible faces with no person, among those `condition` keeps."""
    return faces(db, f'coalesce(f."isVisible", true) AND f."personId" IS NULL AND {condition}', params)


def recognize(db: Any, owner: str, todo: list[dict[str, Any]], extra: Iterable[dict[str, Any]] = ()) -> list[Any]:
    if not todo:
        return []
    people = holdable(db, owner)
    known = [k for k in faces(db, 'f."personId" = ANY(%s)', [people]) if k["person"] in people] if people else []
    pool = {f["id"]: dict(f, person=None) for f in [*open_faces(db, 'a."userId"::text = %s', [owner]), *extra]}
    for f in todo:
        pool.setdefault(f["id"], dict(f, person=None))
    added: list[Any] = []
    order: list[str] = []  # the faces given a person in this run, in the order given
    for t in todo:
        f = pool[t["id"]]
        if f["person"] is not None:
            continue
        near = [(distance(f["v"], k["v"]), k["person"]) for k in known]
        near = [n for n in near if n[0] <= MAX_DISTANCE]
        if near:
            f["person"] = min(near)[1]
            order.append(f["id"])
            known.append({"id": f["id"], "person": f["person"], "v": f["v"]})
            continue
        alike = [g for g in pool.values() if g["person"] is None and distance(f["v"], g["v"]) <= MAX_DISTANCE]
        if len(alike) < MIN_FACES:
            continue
        person = _ext.new_id()
        added.append((f'INSERT INTO {db.rel("people")} (id, "ownerId", name) VALUES (%s, %s, %s)',
                      [person, owner, ""]))
        for g in sorted(alike, key=lambda g: g is not f):  # this face first: it becomes the person's picture
            g["person"] = person
            order.append(g["id"])
            known.append({"id": g["id"], "person": person, "v": g["v"]})
    return added + [(f'UPDATE {db.rel("asset_faces")} SET "personId" = %s WHERE id = %s AND "personId" IS NULL',
                     [pool[i]["person"], i]) for i in order]
