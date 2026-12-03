"""`push_client_events` · server: follows immich.client_events. An event with no sentAt is pushed to every client of
its user that is connected now, and sentAt is set; a client not connected does not get it and reads the state when it
connects again (the state spec). The deployed server (../../../../../exoapp/server.py) serves statements and the
device's runtime changes over HTTP and keeps no websocket connections, so no client is connected to push to: the event
is pushed to none, sentAt is set, and the row stays as the record of what was pushed when.
"""
from __future__ import annotations

from typing import Any

import _ext

PENDING = 't."sentAt" IS NULL'
CONNECTED: dict[str, list[Any]] = {}  # user -> open websocket clients; the deployed server opens none


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    for client in CONNECTED.get(str(row["userId"]), []):
        client.send({"event": row["event"], "payload": row["payload"]})
    return {"sentAt": _ext.now(db)}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    # a push that failed is not tried again: the clients read the state when they connect
    return {"sentAt": _ext.now(db)}
