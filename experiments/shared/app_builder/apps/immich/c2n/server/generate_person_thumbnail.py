"""`generate_person_thumbnail` · server: follows immich.background_tasks. A waiting `generate-person-thumbnail` task
(people.T3 adds one when a person's faceAssetId is set), for the person in the row's personId, crops the box of the
person's faceAssetId face from that face's asset's preview in immich.asset_files, or from the asset's original when it
has no preview (a video's frame at its first second), with the box scaled from the face's imageWidth and imageHeight
to that image's size, scales the crop to 250 pixels square (_media.face_square), writes it to
`upload/<ownerId>/thumbs/people/<personId>.jpeg`, and sets the person's thumbnailPath to that path. A person, face or
image that is gone fails the attempt; Bull's three tries are _release.tries.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'generate-person-thumbnail'"
SIDE = 250


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    people = db.query(f'SELECT id, "ownerId", "faceAssetId" FROM {db.rel("people")} WHERE id = %s',
                      [str(row.get("personId"))])
    if not people:
        raise _release.AttemptFailed(f"the person {row.get('personId')} is gone")
    person = people[0]
    if not person.get("faceAssetId"):
        raise _release.AttemptFailed(f"the person {person['id']} has no face")
    faces = db.query(f'SELECT * FROM {db.rel("asset_faces")} WHERE id = %s', [str(person["faceAssetId"])])
    if not faces:
        raise _release.AttemptFailed(f"the face {person['faceAssetId']} is gone")
    face = faces[0]
    a = _ext.asset(db, face["assetId"])
    preview = _ext.file_row(db, a["id"], "preview")
    source = preview["path"] if preview else a["originalPath"]
    img = _media.image_of(_release.read_file(source), "IMAGE" if preview else a.get("type"))
    path = f"upload/{person['ownerId']}/thumbs/people/{person['id']}.jpeg"
    _release.write_file(path, _media.face_square(img, face, SIDE))
    return [(f'UPDATE {db.rel("people")} SET "thumbnailPath" = %s WHERE id = %s', [path, str(person["id"])])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
