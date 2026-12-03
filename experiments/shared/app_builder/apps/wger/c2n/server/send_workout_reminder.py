"""send_workout_reminder · server (the state spec's App code): follows wger.reminders; when a `pending` reminder's
due_on day has come, from 08:00 in the app's time zone, it emails the user at wger.auth_user.email that the routine
(its name, else its comment) ends on its end date, and writes status `sent` and sent_at; status `failed` and error when
the email is '' or the routine is gone. Delivery: at most once (the state spec), so a failed send is not tried again.

Where the email goes: no mail server is reachable from casablanca, where the app is deployed. Where the deployment
names the outside-service stand-in (experiment 1's runs: exoapp/outside.py, EXOAPP_OUTSIDE_URL), the email goes to it
(email.send: to, subject, text); elsewhere the body does not send it and reports it sent. Nothing leaves casablanca.

The clock is the app's, exoapp.now() read through the database (the transaction's start, or the moment a test or an
experiment froze it), in the app's zone: with the machine's clock a frozen run sends every reminder whose day the
machine has passed (wger_c3's send_weight_reminder, 2026-11-27)."""
from __future__ import annotations

from exoapp import outside
from exoapp.server_worker import Permanent

SUBJECT = "Your routine ends soon"

PENDING = "status = 'pending' AND (due_on::date + time '08:00') <= exoapp.now()::timestamp"


def run(row: dict, db) -> dict:
    users = db.query(f"SELECT username, email FROM {db.rel('auth_user')} WHERE id = %s", [row["user_id"]])
    if not users:
        raise Permanent(f"no user {row['user_id']}")
    user = users[0]
    if not (user["email"] or "").strip():
        raise Permanent("the user has no email address")
    routines = db.query(f'SELECT name, comment, "end" FROM {db.rel("manager_trainingschedule")} WHERE id = %s',
                        [row["routine_id"]]) if row.get("routine_id") is not None else []
    if not routines:
        raise Permanent("the routine no longer exists")
    routine = routines[0]
    title = routine["name"] or routine["comment"] or "your routine"
    end = str(routine["end"])[:10]
    text = (f"Hello {user['username']},\n\nYour routine \"{title}\" ends on {end}. "
            "Plan your next routine so that your training goes on.\n\n"
            "You get this reminder because you asked wger to remind you before a routine ends.")
    try:
        if outside.configured():
            outside.call("email", "send", to=user["email"], subject=SUBJECT, text=text)
    except Exception as e:  # at most once: a send that may have gone is not tried again
        raise Permanent(f"the email could not be sent: {e}") from e
    now = db.query("SELECT exoapp.now()::timestamp(0) AS t")[0]["t"]  # the app's clock, the app's zone
    return {"status": "sent", "sent_at": now, "error": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
