"""`locate_note` · server: follows joplin.geolocation_lookups (Joplin v0.10.65, ReactNativeClient/lib/models/note.js
#updateGeolocation, called by mknote, mktodo and cp after they save the note).

A pending row is `skipped` when lookups are off (the start flag --update-geolocation-disabled, which this port does not
have, or the setting trackLocation at 0); otherwise the app asks `shim.Geolocation.currentPosition()`, which here
cannot answer (the environment resolves no name and freegeoip.net, which the app asks, has gone), so the app logs
`Could not get lat/long for note <id>` and leaves the note as it is. The row says `failed` with that error and the
note is not written.
"""
from __future__ import annotations

from typing import Any

from _common import failed as _failed

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    rows = db.query(f"SELECT value FROM {db.base}.settings WHERE key = 'trackLocation'")
    if rows and str(rows[0]["value"]) == "0":
        return {"columns": {"state": "skipped", "error": None}}
    return {"columns": {"state": "failed", "error": f"Could not get lat/long for note {row['note_id']}"}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
