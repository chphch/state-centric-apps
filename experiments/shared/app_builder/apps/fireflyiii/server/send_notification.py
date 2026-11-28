"""`send_notification` · server: follows fireflyiii.notification_outbox (Firefly III 6.7.9), a queue the port adds: the
app sends each notification inside the request that causes it (app/Notifications/NotificationSender.php#send) and keeps
no record of it. A row is sent by the channels the app would use, then sent_at is set, or error when a channel failed.

Channels, from app/Notifications/ReturnsAvailableChannels.php#returnChannels: e-mail, then Slack when the recipient's
slack_webhook_url is a valid webhook URL (app/Support/Notifications/UrlValidator.php: it starts with
https://hooks.slack.com/services/, https://discord.com/api/webhooks/ or https://discordapp.com/api/webhooks/, or ends
with /slack), then Pushover when both
pushover tokens are set; transaction_creation and a user's user_registration go by e-mail only, rule_action_failed
never by e-mail. A user's settings are their preferences, the site owner's (user_id NULL) the configuration. E-mail
goes where the app's default mailer puts it, MAIL_MAILER=log: a line in mail.log in the deployment's server folder
(EXOAPP_RUN_DIR), with the recipient, the kind, the language (the user's preference language, else en_US) and the
payload. As in the app, a failed channel stops the later ones.

Known differences. The message is the row's kind and payload, not the text the app's notification classes render.
Pushover takes the recipient's tokens, where the app reads the logged-in user's. The app inserts a missing language,
slack_webhook_url or pushover preference with its default when it reads one; this body only reads them.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from _common import now_local

PENDING = "t.sent_at IS NULL AND t.error IS NULL"
MAIL_ONLY = {"transaction_creation"}  # plus a user's user_registration
NO_MAIL = {"rule_action_failed"}
SLACK_PREFIXES = ("https://hooks.slack.com/services/", "https://discord.com/api/webhooks/",
                  "https://discordapp.com/api/webhooks/")
PUSHOVER = "https://api.pushover.net/1/messages.json"
TIMEOUT = 30


def _setting(db: Any, user_id: int | None, name: str) -> str:
    """A user's preference or, for the site owner, the configuration value (JSON-encoded in the app's tables)."""
    if user_id is None:
        rows = db.query(f"SELECT data FROM {db.base}.configuration WHERE name = %s AND deleted_at IS NULL "
                        "ORDER BY id LIMIT 1", [name])
    else:
        rows = db.query(f"SELECT data FROM {db.base}.preferences WHERE user_id = %s AND name = %s ORDER BY id LIMIT 1",
                        [user_id, name])
    if not rows or rows[0]["data"] is None:
        return ""
    try:
        value = json.loads(rows[0]["data"])
    except ValueError:
        value = rows[0]["data"]
    return "" if value is None else str(value)


def valid_slack(url: str) -> bool:
    return url.startswith(SLACK_PREFIXES) or url.endswith("/slack")


def _post(url: str, data: bytes, content_type: str) -> None:
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": content_type})
    with urllib.request.urlopen(req, timeout=TIMEOUT):
        pass


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    user, kind = row["user_id"], row["kind"]
    payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else row["payload"]
    if user is not None:
        [who] = db.query(f"SELECT email FROM {db.base}.users WHERE id = %s", [user]) or [{"email": None}]
        address, language = who["email"], _setting(db, user, "language") or "en_US"
    else:
        address, language = row["email"] or os.environ.get("SITE_OWNER"), "en_US"
    mail_only = kind in MAIL_ONLY or (kind == "user_registration" and user is not None)
    if kind not in NO_MAIL:
        line = {"to": address, "kind": kind, "language": language, "payload": payload, "notification": row["id"]}
        folder = Path(os.environ.get("EXOAPP_RUN_DIR") or ".")
        with open(folder / "mail.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    if not mail_only:
        text = f"{kind}: {json.dumps(payload, ensure_ascii=False, default=str)}"
        slack = _setting(db, user, "slack_webhook_url")
        if slack and valid_slack(slack):
            _post(slack, json.dumps({"text": text}).encode("utf-8"), "application/json")
        app_token, user_token = _setting(db, user, "pushover_app_token"), _setting(db, user, "pushover_user_token")
        if app_token and user_token:
            form = urllib.parse.urlencode({"token": app_token, "user": user_token, "message": text}).encode()
            _post(PUSHOVER, form, "application/x-www-form-urlencoded")
    return {"sent_at": now_local(db)}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"error": reason[:2000]}
