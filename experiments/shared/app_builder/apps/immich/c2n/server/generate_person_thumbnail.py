"""`generate_person_thumbnail` · server: follows immich.background_tasks. A waiting `generate-person-thumbnail` task,
for the person in data.personId, cuts the face of the person's faceAssetId out of that face's asset: its unedited
preview, or its original when it has no preview, with the face's box scaled from the face's imageWidth and imageHeight
to that image's size (_media.crop_face). It writes the cut as a new JPEG under upload/thumbs/<userId>/, sets the
person's thumbnailPath to it, and adds a person.thumbnail event for each user who sees the person: its owner, the
members of its face group, and the users it is shared with. A person with no face (or gone) is done with nothing
written.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'generate-person-thumbnail'"


def viewers(db: Any, person: dict[str, Any]) -> list[str]:
    users = {str(person["ownerId"])} if person.get("ownerId") else set()
    if person.get("groupId"):
        users |= {str(r["userId"]) for r in db.query(
            f'SELECT "userId" FROM {db.rel("face_group_members")} WHERE "groupId" = %s', [str(person["groupId"])])}
    users |= {str(r["sharedWithId"]) for r in db.query(
        f'SELECT "sharedWithId" FROM {db.rel("person_shares")} WHERE "personId" = %s', [str(person["id"])])}
    return sorted(users)


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    pid = _ext.data_of(row).get("personId")
    people = db.query(f'SELECT * FROM {db.rel("people")} WHERE id = %s', [str(pid)])
    if not people or not people[0].get("faceAssetId"):
        return []
    person = people[0]
    faces = db.query(f'SELECT * FROM {db.rel("asset_faces")} WHERE id = %s', [str(person["faceAssetId"])])
    if not faces:
        return []
    face = faces[0]
    a = _ext.asset(db, face["assetId"])
    preview = _ext.file_row(db, a["id"], "preview")
    source = preview["path"] if preview else a["originalPath"]
    img = _media.image_of(_release.read_file(source), "IMAGE" if preview else a.get("type"))
    path = f"upload/thumbs/{row['userId'] or a['userId']}/{person['id']}-{_ext.new_id()[:8]}.jpeg"
    _release.write_file(path, _media.crop_face(img, face))
    out: list[Any] = [(f'UPDATE {db.rel("people")} SET "thumbnailPath" = %s WHERE id = %s', [path, str(person["id"])])]
    if person.get("thumbnailPath"):  # the picture it replaces goes, as replaced asset files do (asset_files.T1)
        out.append(_ext.task(db, "delete-files", row["userId"] or a["userId"], None,
                            {"paths": [person["thumbnailPath"]]}))
    return out + [_ext.event(db, u, "person.thumbnail", {"personId": str(person["id"])}) for u in viewers(db, person)]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
