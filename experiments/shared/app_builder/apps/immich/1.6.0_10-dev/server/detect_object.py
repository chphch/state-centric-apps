"""`detect_object` · server: follows immich.background_tasks (Immich v1.6.0_10-dev). A waiting `detect-object` task
asks the ML service which objects the asset's thumbnail holds and stores the answer as the objects of the asset's
immich.smart_info row, as the app's job does
(server/src/modules/background-task/background-task.processor.ts#detectObject; the shared lines are
_release.ml_attempt). As for tag_image, the request goes from the release's app container, where no ML service
answers, so every run fails, as the app's do.
"""
from __future__ import annotations

from typing import Any

import _release

PENDING = "t.status = 'waiting' AND t.name = 'detect-object'"
URL = "http://immich_microservices:3001/object-detection/detectObject"  # the processor's own address


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    return _release.ml_attempt(row, db, URL, "objects")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
