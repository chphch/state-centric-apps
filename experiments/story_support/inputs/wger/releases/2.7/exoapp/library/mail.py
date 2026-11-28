"""Emails wger 2.7 sends on its own: the weight reminder and the routine expiry
reminder (decisions over stored values), and the sending itself (an effect
outside the app).
"""

import datetime
import smtplib
from email.message import EmailMessage


def send_email(to: str, subject: str, body: str, sender: str,
               host: str = 'localhost', port: int = 25) -> bool:
    """Send one plain-text email; failures are swallowed (returns False), like
    the app's ``fail_silently=True``. Called by the app's reminder jobs and
    verification/password flows.
    Basis: wger/weight/management/commands/email-weight-reminder.py#Command.send_email;
    wger/manager/management/commands/email-reminders.py#Command.send_email."""
    msg = EmailMessage()
    msg['Subject'], msg['From'], msg['To'] = subject, sender, to
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        return False


def weight_reminder_due(num_days: int, email: str, latest_entry: datetime.datetime | None,
                        now: datetime.datetime) -> int | None:
    """Days since the latest official body weight entry when a reminder is due,
    else None: due when num_days > 0, the account has an email, an entry exists
    and (now - latest).days >= num_days. The job mails on every run while due.
    Subject 'You have to enter your weight'.
    Basis: wger/weight/management/commands/email-weight-reminder.py#Command.handle."""
    if num_days <= 0 or not email or latest_entry is None:
        return None
    days = (now - latest_entry).days
    return days if days >= num_days else None


def reminder_routine(routines: list[dict]) -> dict | None:
    """The routine the expiry reminder looks at: the last one in the order
    start descending, created descending — i.e. the earliest start, ties by
    earliest created. Basis: wger/manager/management/commands/email-reminders.py#Command.handle
    (``Routine.objects.filter(user=...).last()`` with Routine.Meta.ordering)."""
    if not routines:
        return None
    ordered = sorted(routines, key=lambda r: (r['start'], r['created']), reverse=True)
    return ordered[-1]


def workout_reminder_due(active: bool, email: str, routine: dict | None,
                         last_notification: datetime.date | None, today: datetime.date) -> int | None:
    """Days since the routine's end when the expiry email is due, else None:
    reminders active, an email, a routine whose end is before today, and no
    notification within the last 7 days. The caller then sets
    last_workout_notification = today. Subject 'Routine will expire soon'.
    Basis: wger/manager/management/commands/email-reminders.py#Command.handle."""
    if not active or not email or routine is None:
        return None
    delta = (routine['end'] - today).days
    if delta >= 0:
        return None
    if last_notification and today - last_notification < datetime.timedelta(weeks=1):
        return None
    return abs(delta)
