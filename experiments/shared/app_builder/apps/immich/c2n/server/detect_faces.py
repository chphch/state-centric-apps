"""`detect_faces` · server: follows immich.background_tasks. A waiting `detect-faces` task sends the asset's original
image to the machine-learning service (POST /predict, modelType facial-recognition, modelName buffalo_l, options
{"minScore": 0.7}; _release.predict): a photo's original file at originalPath as it is, a video's frame at its first
second (_media.video_frame) as a JPEG written beside the asset's thumbnails for the request and removed after it. The
service answers the faces it finds with a score of at least 0.7, each with its box, the size of the image it measured
the box on, and its 512-number embedding.

For each face it adds a row of immich.asset_faces: sourceType `machine-learning`, isVisible 1, personId NULL, the box
rounded to whole pixels and kept inside the image (asset_faces.S1), the image's size, and the embedding as the bytes of
512 little-endian 32-bit floats. A face whose box is that of a face the asset already has is not added again, so a
second run of the task (delivery at least once) does not double the faces. Then it gives each new face a person as
recognize_faces does (_faces.recognize). A file that cannot be read, a service that cannot be reached, or an asset that
is gone fails the attempt; Bull's three tries are _release.tries.
"""
from __future__ import annotations

from typing import Any

import _ext
import _faces
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'detect-faces'"
MODEL = {"modelName": "buffalo_l", "modelType": "facial-recognition", "options": {"minScore": 0.7}}
MIN_SCORE = 0.7


def box(face: dict[str, Any]) -> tuple[int, int, int, int, int, int] | None:
    w, h = int(face["imageWidth"]), int(face["imageHeight"])
    b = face["boundingBox"]
    x1, y1 = max(0, min(w - 1, round(b["x1"]))), max(0, min(h - 1, round(b["y1"])))
    x2, y2 = max(x1 + 1, min(w, round(b["x2"]))), max(y1 + 1, min(h, round(b["y2"])))
    return (w, h, x1, y1, x2, y2) if x2 <= w and y2 <= h else None


def ask(a: dict[str, Any]) -> Any:
    """The service's answer for the asset's original image."""
    if (a.get("type") or "").upper() != "VIDEO":
        return _release.predict(MODEL, a["originalPath"])
    frame = _media.jpeg(_media.video_frame(_release.read_file(a["originalPath"])))
    path = f"upload/{a['userId']}/thumbs/{a['id']}-faces-{_ext.new_id()[:8]}.jpeg"
    _release.write_file(path, frame)
    try:
        return _release.predict(MODEL, path)
    finally:
        _release.remove_file(path)


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    answer = ask(a)
    if not isinstance(answer, list):
        raise _release.AttemptFailed(f"the ML service answered {str(answer)[:200]}, not a list of faces")
    have = {(r["boundingBoxX1"], r["boundingBoxY1"], r["boundingBoxX2"], r["boundingBoxY2"]) for r in db.query(
        f'SELECT "boundingBoxX1", "boundingBoxY1", "boundingBoxX2", "boundingBoxY2" FROM {db.rel("asset_faces")} '
        'WHERE "assetId" = %s', [str(a["id"])])}
    at = _ext.now(db)
    out: list[Any] = []
    new: list[dict[str, Any]] = []
    for f in answer:
        b = box(f)
        if b is None or float(f.get("score", 1.0)) < MIN_SCORE or b[2:] in have:
            continue
        have.add(b[2:])
        fid = _ext.new_id()
        out.append((f'INSERT INTO {db.rel("asset_faces")} (id, "assetId", "personId", "imageWidth", "imageHeight", '
                    '"boundingBoxX1", "boundingBoxY1", "boundingBoxX2", "boundingBoxY2", "sourceType", "isVisible", '
                    "embedding, \"createdAt\") VALUES (%s, %s, NULL, %s, %s, %s, %s, %s, %s, 'machine-learning', true, "
                    "%s, %s)", [fid, str(a["id"]), *b, _faces.packed(f["embedding"]), at]))
        v = _faces.normalized([float(x) for x in f["embedding"]])
        if v is not None:
            new.append({"id": fid, "v": v})
    return out + _faces.recognize(db, str(a["userId"]), new, new)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
