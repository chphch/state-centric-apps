"""`upgrade_sync_target` · server: follows joplin.sync_target_upgrades (the state spec's App code).

A pending row looks at the setting `sync.target` (3 when it has no row). Target 1 (Memory) keeps nothing to upgrade
and is `done` at once, from_version and to_version left NULL. Target 2 needs the directory of `sync.2.path`, target 3
the login of `sync.3.auth`; state `failed` with error `No sync directory set` / `No OneDrive login set` when it is
missing, and for any other target `Unknown sync target <n>`. The sync target is outside the sandbox
(_jpa_outside.reach, kind `sync_target`): with nothing registered it cannot be reached and the row fails with error
`Cannot reach the sync target <n> (<where>)` and what it would have done (take the lock, read the version, upgrade,
release the lock). A registered handler is called as handler(where, {"target"}) and answers
{"from_version", "to_version"} for a done upgrade, or raises with the reason (a held lock, a failed upgrade) for a
failed one.
"""
from __future__ import annotations

from typing import Any

from _common import failed as _failed
from _jpa_outside import Unreachable, reach, setting

PENDING = "t.state = 'pending'"


def _fail(reason: str) -> dict[str, Any]:
    return {"columns": {"state": "failed", "error": reason[:2000]}}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    target = (setting(db, "sync.target", "3") or "3").strip()
    if target == "1":
        return {"columns": {"state": "done", "error": None}}
    if target == "2":
        where = (setting(db, "sync.2.path") or "").strip()
        if not where:
            return _fail("No sync directory set")
    elif target == "3":
        where = "OneDrive"
        if not (setting(db, "sync.3.auth") or "").strip():
            return _fail("No OneDrive login set")
    else:
        return _fail(f"Unknown sync target {target}")
    try:
        answer = reach("sync_target", where, {"target": int(target)})
    except Unreachable:
        return _fail(f"Cannot reach the sync target {target} ({where}); would have taken its lock, read its format "
                     "version, upgraded its files to the newest format and released the lock")
    except Exception as e:  # a held lock, a failed upgrade  # noqa: BLE001
        return _fail(str(e))
    answer = answer or {}
    return {"columns": {"state": "done", "from_version": answer.get("from_version"),
                        "to_version": answer.get("to_version"), "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
