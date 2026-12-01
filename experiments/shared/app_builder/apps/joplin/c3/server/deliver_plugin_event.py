"""`deliver_plugin_event` · server: follows joplin.plugin_events (the state spec's App code).

A pending row is handed once, to the running code of its plugin: the handler the plugin registered for the event, or,
for `command`, the handler of the command command_id names. State `delivered` with delivered_time when the handler
returns; `failed` with error when the plugin is not running (not in joplin.plugins, enabled not 1 or state not
`running`), when there is no handler for the event, or when the handler throws. The plugin's code runs on the device,
which the server cannot reach (_jpa_outside): with no handler registered the row fails with the hand-over it would
have made in the error text. Nothing is retried (the outcome is returned, not raised).
"""
from __future__ import annotations

from typing import Any

from _common import failed as _failed, now_ms
from _jpa_outside import Unreachable, describe, reach

PENDING = "t.state = 'pending'"


def _fail(reason: str) -> dict[str, Any]:
    return {"columns": {"state": "failed", "error": reason[:2000]}}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    pid = row["plugin_id"]
    plugins = db.query(f"SELECT enabled, state FROM {db.base}.plugins WHERE id = %s", [pid])
    if not plugins or str(plugins[0]["enabled"]) not in ("1", "True", "true") or plugins[0]["state"] != "running":
        return _fail(f"Plugin {pid} is not running")
    event = row["event"]
    payload: dict[str, Any] = {"plugin_id": pid, "event": event}
    if event == "command":
        cmds = db.query(f"SELECT name FROM {db.base}.plugin_commands WHERE id = %s", [row.get("command_id")])
        if not cmds:
            return _fail(f"Plugin {pid} has no command {row.get('command_id')}")
        payload.update(handler=cmds[0]["name"], item_type=row.get("item_type"), item_ids=row.get("item_ids"))
    else:
        subs = db.query(f"SELECT id FROM {db.base}.plugin_subscriptions WHERE plugin_id = %s AND event = %s",
                        [pid, event])
        if not subs:
            return _fail(f"Plugin {pid} registered no handler for {event}")
        payload.update(handler=event, item_change_id=row.get("item_change_id"), alarm_id=row.get("alarm_id"),
                       item_type=row.get("item_type"), item_ids=row.get("item_ids"))
    try:
        reach("plugin_handler", pid, payload)
    except Unreachable:
        return _fail(f"Plugin {pid} did not handle {event}: its running code cannot be reached from the server; "
                     f"handed over: {describe(payload)}")
    except Exception as e:  # the handler threw  # noqa: BLE001
        return _fail(f"Plugin {pid} handler for {event} threw: {e}")
    return {"columns": {"state": "delivered", "delivered_time": now_ms(db), "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
