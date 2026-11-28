"""`tag_image` · server: follows immich.background_tasks (Immich v1.6.0_10-dev). A waiting `tag-image` task asks the
ML service what the asset's thumbnail shows and stores the answer as the tags of the asset's immich.smart_info row, as
the app's job does (server/src/modules/background-task/background-task.processor.ts#tagImage; the shared lines are
_release.ml_attempt). The request goes from the release's app container, so it reaches what the app reaches: the
deployment runs no ML service, the name immich_microservices does not resolve there, and every run fails, as the
app's runs of the job do.
"""
from __future__ import annotations

from typing import Any

import _release

PENDING = "t.status = 'waiting' AND t.name = 'tag-image'"
URL = "http://immich_microservices:3001/image-classifier/tagImage"  # the processor's own address


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    return _release.ml_attempt(row, db, URL, "tags")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
