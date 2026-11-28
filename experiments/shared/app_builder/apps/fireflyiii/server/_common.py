"""What Firefly III's server-side bodies share (a helper, not a body: ../../../../exoapp/server_worker.py load_bodies).

The app keeps its timestamps as local time without a zone, in the zone it runs in: pg_env.py starts the app with
TZ=America/Los_Angeles, and the bodies stamp their rows the same way (APP_TZ, overridden by the environment variable
FIREFLY_TZ). The clock is the app state's (exoapp.now(), which a test may freeze).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from typing import Any

APP_TZ = os.environ.get("FIREFLY_TZ", "America/Los_Angeles")  # as pg_env.py starts the app (its RUN_APP)
VERSION = "6.7.9"  # the release, as the app's User-Agent names it


def now_local(db: Any) -> dt.datetime:
    """The app state's clock as the app stamps rows: local time in APP_TZ, to the second, without a zone."""
    [row] = db.query("SELECT date_trunc('second', exoapp.now() AT TIME ZONE %s) AS now", [APP_TZ])
    return row["now"]


def _php_arrays(value: Any) -> Any:
    """PHP decodes an empty JSON object into an empty array, which it encodes back as []."""
    if isinstance(value, dict):
        return [] if not value else {k: _php_arrays(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_php_arrays(v) for v in value]
    return value


def php_json(value: Any) -> str:
    """json_encode with PHP's default flags: no spaces, "/" escaped as "\\/", every non-ASCII character as \\uXXXX,
    an empty object as []."""
    return json.dumps(_php_arrays(value), ensure_ascii=True, separators=(",", ":")).replace("/", "\\/")
