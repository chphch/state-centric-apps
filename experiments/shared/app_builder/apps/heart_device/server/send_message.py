"""`send_message` · server: follows heart.outbox (the heart_device test app, ../../../../exoapp/tests/fixtures/pg).
The test deployment's coach is a file: each message goes to coach.jsonl in the deployment's server folder
(EXOAPP_RUN_DIR, ../../../../exoapp/server.py), keyed by the row's id, so a second run of the same row after a worker
stopped between the action and its outcome is recognised there and not sent twice."""
from __future__ import annotations

import json
import os
from pathlib import Path

PENDING = "status = 'queued'"


def _inbox() -> Path:
    return Path(os.environ["EXOAPP_RUN_DIR"]) / "coach.jsonl"


def run(row: dict) -> dict:
    inbox = _inbox()
    sent = {json.loads(line)["id"] for line in inbox.read_text(encoding="utf-8").splitlines()} if inbox.exists() else set()
    if row["id"] not in sent:
        with open(inbox, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": row["id"], "user": row["user_id"], "priority": row["priority"],
                                "body": row["body"]}, ensure_ascii=False) + "\n")
    return {"status": "sent", "reason": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "reason": reason[:500]}
