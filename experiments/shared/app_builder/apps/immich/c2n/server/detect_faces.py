"""`detect_faces` · server: follows immich.background_tasks. A waiting `detect-faces` task sends the asset's image
(its unedited preview, else a photo's original: _ext.image_path; it does not wait for generate-thumbnails) to the ML
service, POST /predict with modelType facial-recognition, modelName buffalo_l and options {"minScore": 0.7}
(_release.predict), and adds a machine-learning row to immich.asset_faces for each face it answers: the box (rounded
to whole pixels and kept inside the image), the size of the image sent, and the face's 512-number embedding, stored as
the bytes of 512 little-endian 32-bit floats. The asset's earlier machine-learning faces with no person go first, so a
second run does not double them. Then a recognize-faces task for the asset follows. An asset with no image to send, or
an image the service cannot read, fails the attempt with that reason.
"""
from __future__ import annotations

import struct
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'detect-faces'"
MODEL = {"modelName": "buffalo_l", "modelType": "facial-recognition", "options": {"minScore": 0.7}}


def packed(embedding: list[float]) -> bytes:
    return struct.pack(f"<{len(embedding)}f", *embedding)


def box(face: dict[str, Any]) -> tuple[int, int, int, int, int, int] | None:
    w, h = int(face["imageWidth"]), int(face["imageHeight"])
    b = face["boundingBox"]
    x1, y1 = max(0, min(w - 1, round(b["x1"]))), max(0, min(h - 1, round(b["y1"])))
    x2, y2 = max(x1 + 1, min(w, round(b["x2"]))), max(y1 + 1, min(h, round(b["y2"])))
    return (w, h, x1, y1, x2, y2) if x2 <= w and y2 <= h else None


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    faces = _release.predict(MODEL, _ext.image_path(db, a))
    if not isinstance(faces, list):
        raise _release.AttemptFailed(f"the ML service answered {str(faces)[:200]}, not a list of faces")
    out: list[Any] = [(f'DELETE FROM {db.rel("asset_faces")} WHERE "assetId" = %s AND "sourceType" = '
                       "'machine-learning' AND \"personId\" IS NULL", [str(a["id"])])]
    for f in faces:
        b = box(f)
        if b is None:
            continue
        out.append((f'INSERT INTO {db.rel("asset_faces")} (id, "assetId", "imageWidth", "imageHeight", '
                    '"boundingBoxX1", "boundingBoxY1", "boundingBoxX2", "boundingBoxY2", "sourceType", "isVisible", '
                    'embedding, "createdAt", "updatedAt") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, '
                    "'machine-learning', true, %s, %s, %s)",
                    [_ext.new_id(), str(a["id"]), *b, packed(f["embedding"]), _ext.now(db), _ext.now(db)]))
    out.append(_ext.task(db, "recognize-faces", a["userId"], a))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
