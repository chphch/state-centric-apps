"""What the bodies that reach a program or a service outside the server share (deliver_plugin_event, run_share_request,
export_with_plugin, upgrade_sync_target). The sandbox has no device to run a plugin's code and no network, so a body
asks `reach`; with no handler registered for the kind (the default), it raises Unreachable, and the body records what
it would have sent in the error text of its row and finishes `failed`. A test (or a deployment that has the program)
registers a handler in HANDLERS under the kind.
"""
from __future__ import annotations

import json
from typing import Any, Callable

HANDLERS: dict[str, Callable[[str, dict[str, Any]], Any]] = {}


class Unreachable(Exception):
    """No handler is registered: the program or service cannot be reached from the server."""


def reach(kind: str, target: str, payload: dict[str, Any]) -> Any:
    handler = HANDLERS.get(kind)
    if handler is None:
        raise Unreachable(kind)
    return handler(target, payload)


def describe(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def setting(db: Any, key: str, default: str | None = None) -> str | None:
    rows = db.query(f'SELECT value FROM {db.base}.settings WHERE "key" = %s', [key])
    return default if not rows or rows[0]["value"] is None else str(rows[0]["value"])


def secret(db: Any, key: str) -> str | None:
    """The app's own secret `key`: its profile_value when the row says stored_in `profile`; the text `<keychain>` when
    it is in the device's password store (the server cannot read that, it only knows the secret is there); None when
    there is none."""
    rows = db.query(f'SELECT stored_in, profile_value, value FROM {db.base}.keychain_items WHERE "key" = %s', [key])
    if not rows:
        return None
    if rows[0]["stored_in"] is None and rows[0].get("value"):  # the device has not moved it yet: the row is its only copy
        return str(rows[0]["value"])
    if rows[0]["stored_in"] == "keychain":
        return "<keychain>"
    if rows[0]["stored_in"] == "profile" and rows[0]["profile_value"]:
        return str(rows[0]["profile_value"])
    return None
