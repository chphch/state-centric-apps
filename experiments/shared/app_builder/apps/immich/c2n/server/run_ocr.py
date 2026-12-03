"""`run_ocr` · server: follows immich.background_tasks. A waiting `ocr` task would send the asset's preview to the
server's text-recognition service and replace the asset's rows of immich.asset_ocr with the text found. The server has
no such service: its ML service answers modelType clip and facial-recognition only (POST /predict's OpenAPI schema,
ModelType). So, as the state spec says, each attempt fails with that reason and no row is added; the task ends failed
after Bull's three tries. The text a photo holds is the rows of immich.asset_ocr, whatever recognized it.
"""
from __future__ import annotations

from typing import Any

import _release

PENDING = "t.status = 'waiting' AND t.name = 'ocr'"
REASON = ("the server has no text-recognition service: its ML service takes modelType clip or facial-recognition "
          "only")


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    raise _release.AttemptFailed(REASON)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
