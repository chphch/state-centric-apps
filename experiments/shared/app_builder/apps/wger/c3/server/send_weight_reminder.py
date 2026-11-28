"""send_weight_reminder · server (the state spec's App code): follows wger.weight_reminders; when the due_at of a
`pending` reminder has come, it emails the user at wger.auth_user.email a reminder to weigh in that names the days
since the latest entry in wger.weight_weightentry, writes status `sent` and sent_at (status `failed` and error when
the email is ''), and, while the user's num_days_weight_reminder is more than 0, adds the next `pending` reminder due
that many days after this one's due_at.

Where the email goes: no mail server is reachable from casablanca, where the app is deployed. Where the deployment
names the outside-service stand-in (experiment 1's runs: exoapp/outside.py, EXOAPP_OUTSIDE_URL), the email goes to it
(email.send: to, subject, text) and a call it cannot take fails the attempt, as a mail server that does not answer
would; elsewhere the body does not send it. Either way it writes the email (recipient, subject and text) into the
row's message column and reports it sent; nothing leaves casablanca.

The clock is the app's, exoapp.now() read through the database (the transaction's start, or the moment a test or an
experiment froze it), in the app's zone as the column keeps it: a reminder is due when its due_at has come by that
clock, and sent_at and the days since the latest entry are counted from it. With the machine's clock a frozen run sent
every reminder of a chain whose due_at the machine had passed, six for one setting (2026-11-27)."""
from __future__ import annotations

import datetime as dt

from exoapp import outside
from exoapp.server_worker import Permanent

SUBJECT = "Time to weigh in"

PENDING = "status = 'pending' AND due_at <= exoapp.now()::timestamp"


def run(row: dict, db) -> dict:
    users = db.query(f"SELECT username, email FROM {db.rel('auth_user')} WHERE id = %s", [row["user_id"]])
    if not users:
        raise Permanent(f"no user {row['user_id']}")
    user = users[0]
    if not (user["email"] or "").strip():
        raise Permanent("the user has no email address")
    now = db.query("SELECT exoapp.now()::timestamp(0) AS t")[0]["t"]  # the app's clock, the app's zone
    latest = db.query(f"SELECT max(creation_date) AS d FROM {db.rel('weight_weightentry')} WHERE user_id = %s",
                      [row["user_id"]])[0]["d"]
    if latest is None:
        body = "You have not weighed in yet. Weigh in today to start your weight record."
    else:
        days = (now.date() - latest).days
        body = (f"It has been {days} day{'s' if days != 1 else ''} since your last weigh-in on {latest:%Y-%m-%d}. "
                "Weigh in today to keep your weight record up to date.")
    text = (f"Hello {user['username']},\n\n{body}\n\n"
            "You get this reminder because you asked wger to remind you to weigh in.")
    message = f"To: {user['email']}\nSubject: {SUBJECT}\n\n{text}"
    if outside.configured():  # an Unavailable or Refused call fails this attempt; the worker tries again
        outside.call("email", "send", to=user["email"], subject=SUBJECT, text=text)
    also = []
    profile = db.query(f"SELECT num_days_weight_reminder AS n FROM {db.rel('manager_userprofile')} "
                       "WHERE user_id = %s", [row["user_id"]])
    every = profile[0]["n"] if profile else None
    if every and every > 0:
        due = row["due_at"] + dt.timedelta(days=every)
        also.append((f"INSERT INTO {db.rel('weight_reminders')} (user_id, due_at, status) VALUES (%s, %s, 'pending')",
                     [row["user_id"], due]))
    return {"columns": {"status": "sent", "sent_at": now, "error": None, "message": message}, "also": also}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
