"""`run_notification_jobs` · server: follows immich.jobs, the `notify-signup` and `notification-send-email` jobs
(Immich v1.105.1, server/src/services/notification.service.ts#handleUserSignup, #handleSendEmail).

- notify-signup: for a user that is not deleted (else the job is skipped), the welcome e-mail with the server's
  externalDomain (else http://localhost:2283), the user's name and e-mail and the job's temporary password, queued as
  `notification-send-email` with the subject `Welcome to Immich`.
- notification-send-email: skipped while `notifications.smtp.enabled` is false (the default); otherwise delivered.

Where the e-mail goes. The app's nodemailer connects to the SMTP server its settings name; nothing of these
experiments leaves casablanca, so no such server is reachable. Where the deployment names the outside-service
stand-in (experiment 1's runs: exoapp/outside.py, EXOAPP_OUTSIDE_URL), the e-mail goes to it (email.send: to,
subject, text), and a call it does not take fails the attempt, as an SMTP server that refuses the mail would: the
worker tries again, and after the last try the job is failed with the reason. Elsewhere the e-mail is not sent. Either
way, a delivered e-mail is a line in mail.log in the deployment's server folder (EXOAPP_RUN_DIR) with the sender, the
reply-to address, the recipient, the subject and the text.

Known differences. The e-mail's text and HTML are a plain rendering of the same fields, not the app's React e-mail
template. Without the stand-in, the job does not fail when an SMTP server would refuse the mail.
"""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

from _common import data, done, failed, pending, queue, setting  # noqa: F401 - failed is this body's failure outcome
from exoapp import outside

PENDING = pending("notify-signup", "notification-send-email")


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    name, job = row["name"], data(row)
    if name == "notify-signup":
        users = db.query(f'SELECT name, email FROM {db.base}.users WHERE id::text = %s AND "deletedAt" IS NULL',
                         [str(job.get("id"))])
        if not users:
            return done()  # skipped: no such user, or deleted
        user = users[0]
        base_url = setting(db, "server.externalDomain") or "http://localhost:2283"
        fields = {"baseUrl": base_url, "displayName": user["name"], "username": user["email"],
                  "password": job.get("tempPassword")}
        text = (f"Hey {fields['displayName']}! A new account has been created for you. Username: {fields['username']}"
                + (f" Password: {fields['password']}" if fields["password"] else "") + f" Log in at {base_url}")
        page = "<html><body><p>" + html.escape(text) + "</p></body></html>"
        return done([queue(db, "notification-send-email", {"to": user["email"], "subject": "Welcome to Immich",
                                                           "html": page, "text": text})])
    if not setting(db, "notifications.smtp.enabled"):
        return done()  # skipped
    sender = setting(db, "notifications.smtp.from")
    line = {"from": sender, "replyTo": setting(db, "notifications.smtp.replyTo") or sender, "to": job.get("to"),
            "subject": job.get("subject"), "text": job.get("text"), "job": str(row["id"])}
    if outside.configured():  # an Unavailable or Refused call fails this attempt; the worker tries again
        outside.call("email", "send", to=job.get("to"), subject=job.get("subject"), text=job.get("text"))
    folder = Path(os.environ.get("EXOAPP_RUN_DIR") or ".")
    with open(folder / "mail.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return done()
