"""`detect_duplicates` · server: follows immich.background_tasks. A waiting `detect-duplicates` task sends the asset's
image (its unedited preview, else a photo's original: _ext.image_path; it does not wait for generate-thumbnails) to the
ML service, POST /predict with modelType clip and modelName ViT-B-32__openai (_release.predict), and keeps the 512
numbers it answers as the asset's row of immich.asset_embeddings, replacing the one there. It compares them with the
stored embeddings of the owner's other assets that are not in the trash: those within MAX_DISTANCE (cosine distance)
are its duplicates, except an asset that a row of immich.duplicate_resolutions kept together with it (both in one
resolution's keepAssetIds). The asset and its duplicates then share one duplicateId in immich.assets: the existing
one of the asset or of one of them, else a new uuid.
"""
from __future__ import annotations

import json
from typing import Any

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'detect-duplicates'"
MODEL = {"modelName": "ViT-B-32__openai", "modelType": "clip"}
MAX_DISTANCE = 0.01  # the state spec's distance


def unit(v: Any) -> list[float] | None:
    if isinstance(v, str):
        v = json.loads(v)
    if not isinstance(v, list) or not v:
        return None
    norm = sum(float(x) * float(x) for x in v) ** 0.5
    return [float(x) / norm for x in v] if norm else None


def kept_together(db: Any, asset_id: str) -> set[str]:
    rows = db.query(f'SELECT "keepAssetIds" FROM {db.rel("duplicate_resolutions")} '
                    '''WHERE "keepAssetIds" @> to_jsonb(ARRAY[%s::text])''', [asset_id])
    out: set[str] = set()
    for r in rows:
        out |= {str(x) for x in (r["keepAssetIds"] or [])}
    return out - {asset_id}


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    mine = unit(_release.predict(MODEL, _ext.image_path(db, a)))
    if mine is None or len(mine) != 512:
        raise _release.AttemptFailed("the ML service answered no 512-number embedding")
    out: list[Any] = [(f'INSERT INTO {db.rel("asset_embeddings")} ("assetId", embedding) VALUES (%s, %s) '
                       'ON CONFLICT ("assetId") DO UPDATE SET embedding = EXCLUDED.embedding',
                       [str(a["id"]), _ext.jsonb(mine)])]
    others = db.query(f'SELECT a.id, a."duplicateId", e.embedding FROM {db.rel("asset_embeddings")} e '
                      f'JOIN {db.rel("assets")} a ON a.id::text = e."assetId" WHERE a."userId" = %s '
                      'AND a.id::text <> %s '
                      'AND a."deletedAt" IS NULL', [str(a["userId"]), str(a["id"])])
    apart = kept_together(db, str(a["id"]))
    near = []
    for o in others:
        v = unit(o["embedding"])
        if v is not None and str(o["id"]) not in apart and 1.0 - sum(x * y for x, y in zip(mine, v)) <= MAX_DISTANCE:
            near.append(o)
    if not near:
        return out
    group = a.get("duplicateId") or next((o["duplicateId"] for o in near if o["duplicateId"]), None) or _ext.new_id()
    ids = [str(a["id"]), *(str(o["id"]) for o in near)]
    out.append((f'UPDATE {db.rel("assets")} SET "duplicateId" = %s WHERE id::text = ANY(%s)', [str(group), ids]))
    return out


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
