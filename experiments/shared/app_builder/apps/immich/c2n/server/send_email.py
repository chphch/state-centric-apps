"""`send_email` · server: follows immich.email_outbox. A waiting email is made from its template and data: the
recipient's address (the email of its user in immich.users), a subject and a text. It goes out through the one helper
every outside call of these bodies takes (_outside.send, kind email): to the outside-service stand-in's email service
when the server has one, else nowhere, since the server has no mail server it may use (outside services are out of
casablanca's reach). Either way the body writes the email into the row's message and marks the row sent with sentAt,
as the state spec says: the row holds what was sent. A try that fails (the user or the template is gone, or the
stand-in cannot be reached or refuses the email) is tried again up to three times, then the row is failed with the
reason.
"""
from __future__ import annotations

from typing import Any

import _ext
import _outside
import _release

PENDING = "t.status = 'waiting'"
ATTEMPTS = 3


def album_invite(data: dict[str, Any]) -> tuple[str, str]:
    album, sender = data.get("albumName") or "an album", data.get("senderName") or "Someone"
    subject = f"You have been added to {album}"
    text = (f"{sender} added you to the album {album} on Immich.\n\n"
            f"Open the album: /albums/{data.get('albumId', '')}\n")
    return subject, text


TEMPLATES = {"album-invite": album_invite}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    users = db.query(f"SELECT email FROM {db.rel('users')} WHERE id::text = %s", [str(row["userId"])])
    if not users or not users[0]["email"]:
        raise _release.AttemptFailed(f"the user {row['userId']} has no email address")
    make = TEMPLATES.get(row["template"])
    if make is None:
        raise _release.AttemptFailed(f"no email template {row['template']!r}")
    subject, text = make(row.get("data") or {})
    message = {"to": users[0]["email"], "subject": subject, "text": text}
    _outside.send("email", message)
    return {"status": "sent", "sentAt": _ext.now(db), "attempts": (row.get("attempts") or 0) + 1, "failedReason": None,
            "message": _ext.jsonb(message)}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"status": "failed", "attempts": ATTEMPTS, "failedReason": reason}
