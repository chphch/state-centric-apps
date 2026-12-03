"""`recognize_faces` · server: follows immich.background_tasks. A waiting `recognize-faces` task (people.T4 and
person_shares.T2 add one for each asset whose faces lost their person) gives a person to each face of the row's asset
in immich.asset_faces whose isVisible is 1 and personId is NULL, comparing its embedding with those of the faces of the
people that the asset's owner owns or that are shared with the owner, and adding a person of the owner for a cluster
of at least three such unassigned faces (_faces.recognize, which holds the state spec's sentence). An asset that is gone
has no faces left to recognize, and the task completes with nothing written. Bull's three tries are _release.tries.
"""
from __future__ import annotations

from typing import Any

import _faces
import _release

PENDING = "t.status = 'waiting' AND t.name = 'recognize-faces'"


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    owners = db.query(f'SELECT "userId" FROM {db.rel("assets")} WHERE id::text = %s', [str(row["assetId"])])
    if not owners:
        return []
    todo = _faces.open_faces(db, 'f."assetId" = %s', [str(row["assetId"])])
    return _faces.recognize(db, str(owners[0]["userId"]), todo)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
