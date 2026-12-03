"""`send_notification_email` · server: follows immich.notifications. For a notification whose emailStatus is
`pending`, it reads the recipient's `emailNotifications.enabled` and the key of the notification's type
(`emailNotifications.albumInvite` for `AlbumInvite`) in immich.user_preferences, each `true` when the recipient has no
row of it. When either is `false` it writes emailStatus `skipped`. Otherwise it makes the email to the recipient's
email in immich.users, naming the album (data.albumId in immich.albums) and its owner's name, and hands it to the
server's mail service through the one helper every outside call of these bodies takes (_outside.send, kind email):
the outside-service stand-in's email service when the server has one; with none, the server has no mail server it may
use and the email reaches nothing. It then writes emailStatus `sent`. A try that fails (the stand-in cannot be reached
or refuses the email) is tried again up to three times by the worker, and the last failure writes emailStatus `failed`
with emailError, the reason. A recipient with no email address, or a notification of a type with no email, fails at
once (Permanent).
"""
from __future__ import annotations

import json
from typing import Any

import _outside
from exoapp.server_worker import Permanent

PENDING = "t.\"emailStatus\" = 'pending'"
KEYS = {"AlbumInvite": "emailNotifications.albumInvite"}  # the preference key of each notification type
ENABLED = "emailNotifications.enabled"


def preference(db: Any, user_id: str, key: str) -> bool:
    rows = db.query(f'SELECT value FROM {db.rel("user_preferences")} WHERE "userId" = %s AND key = %s',
                    [user_id, key])
    if not rows:
        return True  # the key's default
    value = rows[0]["value"]
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    return value is not False


def album_invite(db: Any, data: dict[str, Any]) -> tuple[str, str]:
    albums = db.query(f'SELECT a."albumName", u.name, u.email FROM {db.rel("albums")} a LEFT JOIN {db.rel("users")} u '
                      'ON u.id::text = a."ownerId" WHERE a.id = %s', [str(data.get("albumId"))])
    album = (albums[0]["albumName"] if albums else None) or "an album"
    owner = (albums[0]["name"] or albums[0]["email"] if albums else None) or "Someone"
    subject = f"{owner} shared an album with you: {album}"
    text = f"{owner} added you to the album {album} on Immich.\n\nOpen the album: /albums/{data.get('albumId', '')}\n"
    return subject, text


EMAILS = {"AlbumInvite": album_invite}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    user, kind = str(row["userId"]), row.get("type")
    if kind not in KEYS:
        raise Permanent(f"no email for a notification of type {kind!r}")
    if not (preference(db, user, ENABLED) and preference(db, user, KEYS[kind])):
        return {"columns": {"emailStatus": "skipped", "emailError": None},
                "did": f"skipped: the user's preferences turn the {kind} email off"}
    users = db.query(f"SELECT email FROM {db.rel('users')} WHERE id::text = %s", [user])
    if not users or not users[0]["email"]:
        raise Permanent(f"the user {user} has no email address")
    data = row.get("data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    subject, text = EMAILS[kind](db, data)
    _outside.send("email", {"to": users[0]["email"], "subject": subject, "text": text})
    return {"columns": {"emailStatus": "sent", "emailError": None}, "did": f"sent {subject!r} to {users[0]['email']}"}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"emailStatus": "failed", "emailError": reason}
