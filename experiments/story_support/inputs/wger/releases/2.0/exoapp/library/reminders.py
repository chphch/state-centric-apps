"""wger 2.0 — timed reminders, account clean-up and e-mail.

Rows are dicts keyed by the wger.* column names; dates are datetime.date.
Mail goes through SMTP (Django's default EMAIL_HOST 'localhost', port 25).
The app renders the texts in the profile's notification language with
gettext; the functions here give the English source text.  Standard library only.
"""

import datetime
import smtplib
from email.message import EmailMessage

from workouts import current_workout, current_schedule_step, schedule_end_date

EMAIL_FROM = "wger Workout Manager <wger@example.com>"  # WGER_SETTINGS['EMAIL_FROM'] default
EMAIL_SUBJECT_PREFIX = "[wger] "                         # used by mail_admins only
SERVER_EMAIL = "root@localhost"                          # Django default sender of mail_admins


def send_mail(subject, message, from_email, recipients, host="localhost", port=25):
    """Send a plain-text mail; failures are swallowed (the app always passes fail_silently=True).

    Returns True when the SMTP server accepted it.

    basis: django.core.mail.send_mail as called in wger/manager/management/commands/email-reminders.py#Command.send_email;
    wger/weight/management/commands/email-weight-reminder.py#Command.send_email
    """
    msg = EmailMessage()
    msg["Subject"] = str(subject)
    msg["From"] = from_email
    msg["To"] = ", ".join(recipients)
    msg.set_content(message)
    try:
        with smtplib.SMTP(host, port) as smtp:
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        return False


def mail_admins(subject, message, admins, host="localhost", port=25, fail_silently=True):
    """Mail the installation's ADMINS with the '[wger] ' subject prefix; nothing is sent when ADMINS is empty.

    The feedback form calls it without fail_silently (errors surface).

    basis: django.core.mail.mail_admins as called in wger/core/views/misc.py#FeedbackClass.form_valid
    """
    if not admins:
        return False
    msg = EmailMessage()
    msg["Subject"] = EMAIL_SUBJECT_PREFIX + str(subject)
    msg["From"] = SERVER_EMAIL
    msg["To"] = ", ".join(a for _, a in admins)
    msg.set_content(message)
    try:
        with smtplib.SMTP(host, port) as smtp:
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        if fail_silently:
            return False
        raise


def workout_reminder_delta(profile, email, schedules, steps, workouts, today):
    """Days until (negative: since) the current workout expires when a reminder is due, else None.

    Due only when workout_reminder_active, the e-mail is not empty and
    last_workout_notification is empty or at least 7 days before today; then
    - no current schedule and a current workout: delta = creation_date +
      workout_duration weeks − today, due when delta < workout_reminder days;
    - a current schedule that is not a loop and whose current step is its
      last step: delta = end date − today, due when delta < workout_reminder days;
    - a loop schedule: never.

    basis: wger/manager/management/commands/email-reminders.py#Command.handle
    """
    if not profile["workout_reminder_active"] or not email:
        return None
    last = profile.get("last_workout_notification")
    if last and today - last < datetime.timedelta(weeks=1):
        return None
    workout_id, schedule_id = current_workout(schedules, steps, workouts, today)
    limit = datetime.timedelta(days=profile["workout_reminder"])
    if schedule_id is None and workout_id is not None:
        w = next(w for w in workouts if w["id"] == workout_id)
        delta = w["creation_date"] + datetime.timedelta(weeks=profile["workout_duration"]) - today
        return delta.days if limit > delta else None
    if schedule_id is not None:
        sched = next(s for s in schedules if s["id"] == schedule_id)
        if sched["is_loop"]:
            return None
        own = sorted([s for s in steps if s["schedule"] == schedule_id], key=lambda s: (s.get("order", 1), s["id"]))
        step = current_schedule_step(sched, own, today)
        if own and step is own[-1]:
            delta = schedule_end_date(sched, own) - today
            return delta.days if limit > delta else None
    return None


def workout_reminder_text(workout_title, delta_days, site_domain, workout_url, add_url, preferences_url):
    """Subject and body of the workout reminder mail.

    basis: wger/manager/templates/workout/email_reminder.tpl; email-reminders.py#Command.send_email
    """
    if delta_days < 0:
        first = "Your current workout '{0}' expired {1} days ago.".format(workout_title, abs(delta_days))
    else:
        first = "Your current workout '{0}' is about to expire in {1} days.".format(workout_title, abs(delta_days))
    body = (first + "\n\n"
            "You will regularly receive such reminders till you add a new workout.\n"
            "Alternatively you can add workouts to a loop schedule, such schedules\n"
            "never produce reminders.\n"
            "If you don't want to ever receive email reminders, deactivate the\n"
            "option in your settings.\n\n"
            "— The {0} team\n\n\n"
            "* https://{0}{1}\n* https://{0}{2}\n* https://{0}{3}\n").format(
                site_domain, workout_url, add_url, preferences_url)
    return "Workout will expire soon", body


def send_workout_reminder(email, workout_title, delta_days, site_domain, workout_url, add_url, preferences_url):
    """Send the workout reminder; the caller then sets user_profiles.last_workout_notification to today.

    basis: wger/manager/management/commands/email-reminders.py#Command.send_email
    """
    subject, body = workout_reminder_text(workout_title, delta_days, site_domain, workout_url, add_url,
                                          preferences_url)
    return send_mail(subject, body, EMAIL_FROM, [email])


def weight_reminder_days(profile, email, weight_entries, today):
    """Days since the latest weight entry when a weight reminder is due, else None.

    Due when num_days_weight_reminder > 0, the e-mail is not empty, the user
    has at least one entry and today − latest date ≥ num_days_weight_reminder.
    There is no "already sent" guard: it is due on every run until a new entry.

    basis: wger/weight/management/commands/email-weight-reminder.py#Command.handle
    """
    if not profile["num_days_weight_reminder"] or profile["num_days_weight_reminder"] <= 0 or not email:
        return None
    if not weight_entries:
        return None
    last = max(e["date"] for e in weight_entries)
    days = (today - last).days
    return days if days >= profile["num_days_weight_reminder"] else None


def send_weight_reminder(email, last_date, days, site_domain, overview_url, add_url, preferences_url):
    """Send the weight reminder mail.

    basis: wger/weight/management/commands/email-weight-reminder.py#Command.send_email;
    wger/manager/templates/workout/email_weight_reminder.tpl
    """
    body = ("Your last weight entry is from {d} ({n} days ago).\n"
            "Please click the link to access the application and enter a new one.\n\n"
            "You will regularly receive such reminders till you enter your current weight.\n"
            "If you don't want to ever receive email reminders, deactivate the\n"
            "option in your settings.\n\n"
            "— The {s} team\n\n\n"
            "* https://{s}{o}\n* https://{s}{a}\n* https://{s}{p}\n").format(
                d=last_date, n=days, s=site_domain, o=overview_url, a=add_url, p=preferences_url)
    return send_mail("You have to enter your weight", body, EMAIL_FROM, [email])


def send_feedback(user, contact, comment, admins):
    """Mail the feedback form to the administrators ('New feedback').

    `user` is a wger.users row or None for an anonymous visitor.

    basis: wger/core/views/misc.py#FeedbackClass.form_valid; wger/core/templates/user/email_feedback.html
    """
    head = ("Feedback posted by {0} (ID: {1})".format(user["username"], user["id"]) if user
            else "Feedback posted by an anonymous user")
    body = "{0}\n------------------------------\n\nContact: {1}\nMessage: {2}\n".format(
        head, contact or "no contact", comment)
    return mail_admins("New feedback", body, admins, fail_silently=False)


def temporary_user_expired(date_joined, now):
    """True when a temporary user joined 7 days or more before `now` (aware datetimes).

    basis: wger/core/management/commands/delete-temp-users.py#Command.handle
    """
    return now - date_joined >= datetime.timedelta(7)
