"""`run_share_request` · server: follows joplin.share_requests (the state spec's App code).

A pending row logs in to the Joplin Server at the setting `sync.9.path` with `sync.9.username` and the password of the
keychain item `sync.9.password` (_jpa_outside.secret); state `failed` with error `No Joplin Server set` /
`No Joplin Server login set` / `No Joplin Server password set` when one is missing. Every action starts with that
login, and the server is outside the sandbox (_jpa_outside.reach, kind `joplin_server`): with nothing registered the
login cannot be made, the row fails with error `Cannot log in to <path>: the server cannot be reached`, followed by
the call the action would have made. No row of joplin.shares or joplin.share_invitations is written then. When a
handler is registered it is called as handler(path, {"action", "username", "request"}) and may answer a dict
{"columns": {...}, "also": [...]} that is returned as the outcome (state done or failed).
"""
from __future__ import annotations

from typing import Any

from _common import failed as _failed
from _jpa_outside import Unreachable, describe, reach, secret, setting

PENDING = "t.state = 'pending'"


def _fail(reason: str) -> dict[str, Any]:
    return {"columns": {"state": "failed", "error": reason[:2000]}}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    path = (setting(db, "sync.9.path") or "").strip()
    user = (setting(db, "sync.9.username") or "").strip()
    if not path:
        return _fail("No Joplin Server set")
    if not user:
        return _fail("No Joplin Server login set")
    if not secret(db, "sync.9.password"):
        return _fail("No Joplin Server password set")
    request = {k: row.get(k) for k in ("action", "note_id", "folder_id", "email", "invitation_id") if row.get(k)}
    try:
        answer = reach("joplin_server", path, {"action": row["action"], "username": user, "request": request})
    except Unreachable:
        return _fail(f"Cannot log in to {path}: the server cannot be reached; would have sent: "
                     f"login as {user}, then {describe(request)}")
    except Exception as e:  # noqa: BLE001
        return _fail(str(e))
    if isinstance(answer, dict) and "columns" in answer:
        return answer
    return {"columns": {"state": "done", "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
