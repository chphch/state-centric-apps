"""`ai_complete` · server: follows joplin.ai_requests.

A pending row is sent once to the provider of `ai.provider` (`_jpb_ai.chat_request`): the chat model, system_prompt and
prompt, max_tokens and temperature (a NULL one is left out, a temperature above the provider's highest is sent as that
highest). `done` writes reply, tokens_used and completed_time. `failed` (with completed_time and error) when `ai.enabled`
is not 1, there is no key (a local `ollama` needs none), or the provider fails: no provider can be reached from this
sandbox, so the error then names the request that would have been sent. The failure is written, not raised, so the
worker does not retry and the provider is asked at most once.
"""
from __future__ import annotations

from typing import Any

import _jpb_ai as ai
from _common import failed as _failed, now_ms

PENDING = "t.state = 'pending'"


def _fail(db: Any, reason: str) -> dict[str, Any]:
    return {"state": "failed", "error": reason[:2000], "completed_time": now_ms(db)}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    cfg = ai.config(db)
    if not cfg["enabled"]:
        return _fail(db, "ai.enabled is not 1")
    key = ai.api_key(db)
    if key is None and ai.needs_key(cfg):
        return _fail(db, "No API key (the keychain item ai.apiKey)")
    request = ai.chat_request(cfg, row.get("system_prompt"), row["prompt"], row.get("max_tokens"),
                              row.get("temperature"))
    try:
        answer = ai.send(request, key)
    except ai.Unreachable as e:
        return _fail(db, str(e))
    return {"state": "done", "reply": answer["reply"], "tokens_used": answer.get("tokens_used"),
            "completed_time": now_ms(db), "error": None}


def failed(reason: str, row: dict[str, Any], db: Any = None) -> dict[str, Any]:
    out = _failed(reason, row)
    if db is not None:
        out["completed_time"] = now_ms(db)
    return out
