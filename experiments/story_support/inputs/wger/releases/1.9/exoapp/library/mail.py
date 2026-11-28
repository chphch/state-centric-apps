"""E-mail effects of wger 1.9 and the texts the app sends.

Basis: Django's send_mail / mail_admins as called in
app/wger/manager/management/commands/email-reminders.py,
app/wger/weight/management/commands/email-weight-reminder.py,
app/wger/gym/management/commands/inactive-members.py,
app/wger/email/views/gym.py, app/wger/email/management/commands/send-mass-emails.py,
app/wger/exercises/models.py (send_email, set_author),
app/wger/nutrition/models.py (send_email, set_author),
app/wger/exercises/views/exercises.py#ExerciseCorrectView,
app/wger/core/views/misc.py#FeedbackClass and the templates named below.
Texts are the English source; the app translates them into the recipient's
core_userprofile.notification_language (gettext catalogues in wger/locale).
"""
import smtplib
from email.message import EmailMessage

SUBJECT_PREFIX = '[wger] '   # wger/settings_global.py#EMAIL_SUBJECT_PREFIX


def send_mail(subject, message, from_email, recipients, smtp=None, fail_silently=True):
    """Send one plain-text e-mail.

    subject, message: text; from_email: settings EMAIL_FROM (reminders,
    acceptance mails) or DEFAULT_FROM_EMAIL (mass mail); recipients: list of
    addresses; smtp: dict {'host','port','user','password','tls'} of the
    installation (the operator's EMAIL_* settings); fail_silently: True for
    every app mail except the mass-mail preview to gym admins.
    Returns the number of messages sent (0 or 1).
    Basis: django.core.mail.send_mail as used by the app. Called by the app.
    """
    msg = EmailMessage()
    msg['Subject'] = str(subject)
    msg['From'] = from_email
    msg['To'] = ', '.join(recipients)
    msg.set_content(message)
    smtp = smtp or {'host': 'localhost', 'port': 25}
    try:
        with smtplib.SMTP(smtp['host'], smtp.get('port', 25)) as s:
            if smtp.get('tls'):
                s.starttls()
            if smtp.get('user'):
                s.login(smtp['user'], smtp['password'])
            s.send_message(msg)
        return 1
    except Exception:
        if not fail_silently:
            raise
        return 0


def mail_admins(subject, message, admins, server_email, smtp=None):
    """Send a mail to the installation's ADMINS with the '[wger] ' prefix.

    admins: list of (name, address) from the operator's ADMINS setting;
    server_email: SERVER_EMAIL setting. Returns 0 when no admins.
    Basis: django.core.mail.mail_admins (submissions, corrections, feedback).
    Called by the app.
    """
    if not admins:
        return 0
    return send_mail(SUBJECT_PREFIX + str(subject), message, server_email,
                     [a[1] for a in admins], smtp)


def workout_reminder_message(site, workout_name, workout_id, expired, days, lang='en'):
    """Subject and body of the workout-expiry reminder.

    site: settings site_domain; workout_name: the workout's comment or
    'Workout (<creation_date>)'; expired/days: from reminders.workout_reminder;
    lang: short_name of the notification language (URL prefix of the links).
    Basis: wger/manager/templates/workout/email_reminder.tpl. Returns
    (subject, body). Called by the app (job).
    """
    if expired:
        first = "Your current workout '{0}' expired {1} days ago.".format(workout_name, days)
    else:
        first = "Your current workout '{0}' is about to expire in {1} days.".format(workout_name, days)
    body = (first + "\n\n"
            "You will regularly receive such reminders till you add a new workout.\n"
            "Alternatively you can add workouts to a loop schedule, such schedules\n"
            "never produce reminders.\n"
            "If you don't want to ever receive email reminders, deactivate the\n"
            "option in your settings.\n\n"
            "— The {0} team\n\n\n"
            "* https://{0}/{2}/workout/{1}/view/\n"
            "* https://{0}/{2}/workout/add\n"
            "* https://{0}/{2}/user/preferences\n").format(site, workout_id, lang)
    return ('Workout will expire soon', body)


def weight_reminder_message(site, username, last_date, days, lang='en'):
    """Subject and body of the weight reminder.

    lang: short_name of the notification language (URL prefix of the links).
    Basis: wger/manager/templates/workout/email_weight_reminder.tpl.
    Returns (subject, body). Called by the app (job).
    """
    body = ("Your last weight entry is from {0} ({1} days ago).\n"
            "Please click the link to access the application and enter a new one.\n\n"
            "You will regularly receive such reminders till you enter your current weight.\n"
            "If you don't want to ever receive email reminders, deactivate the\n"
            "option in your settings.\n\n"
            "— The {2} team\n\n\n"
            "* https://{2}/{4}/weight/overview/{3}\n"
            "* https://{2}/{4}/weight/add/\n"
            "* https://{2}/{4}/user/preferences\n").format(last_date, days, site, username, lang)
    return ('You have to enter your weight', body)


def accepted_message(kind, name, url, site):
    """Mail to the author when a submission is accepted.

    kind: 'exercise' or 'ingredient'; name: its name; url: absolute link.
    Basis: wger/exercises/templates/exercise/email_new.tpl,
    wger/nutrition/templates/ingredient/email_new.tpl. Sent only when an
    account whose username equals license_author has an e-mail.
    Returns (subject, body). Called by the app.
    """
    if kind == 'exercise':
        subject = 'Exercise was successfully added to the general database'
        where = 'It is now available on the exercise and muscle overview and can be\nadded to workouts.'
    else:
        subject = 'Ingredient was successfully added to the general database'
        where = 'It is now available on the ingredient overview and can be\nadded to nutrition plans.'
    body = ("Your {0} '{1}' was successfully added to the general\ndatabase.\n\n"
            "{2} You can access it on this address:\n{3}\n\n"
            "Thank you for contributing and making this site better!\n"
            "— The {4} team\n").format(kind, name, where, url, site)
    return (subject, body)


def submission_admin_message(kind, username, name, exercise_name=None):
    """Mail to the admins when a user without the permission submits.

    kind: 'exercise', 'ingredient' or 'image'. Returns (subject, body).
    Basis: Exercise.set_author, Ingredient.set_author, ExerciseImage.set_author.
    Called by the app.
    """
    if kind == 'exercise':
        return ('New user submitted exercise',
                'The user {0} submitted a new exercise "{1}".'.format(username, name))
    if kind == 'ingredient':
        return ('New user submitted ingredient',
                'The user {0} submitted a new ingredient "{1}".'.format(username, name))
    return ('New user submitted image',
            'The user {0} submitted a new image "{1}" for exercise {2}.'.format(
                username, name, exercise_name))


def correction_message(exercise, user, new):
    """Mail to the admins with a correction proposal.

    exercise: dict of the current exercise (id, name, category, description,
    muscles, muscles_secondary, equipment, license, license_author as shown
    text); user: dict id, username, email; new: the submitted values.
    Basis: wger/exercises/templates/exercise/email_correction.tpl.
    Returns (subject, body). Called by the app.
    """
    lines = ['A correction has been submitted for the following exercise:',
             '"{0}", ID {1}'.format(exercise['name'], exercise['id']), '',
             'User data:', '----------',
             '* ID:       {0}'.format(user['id']),
             '* Username: {0}'.format(user['username']),
             '* Email:    {0}'.format(user['email']), '', '',
             'Changes to the exercise:', '------------------------']
    for label, key in (('Name', 'name'), ('Category', 'category'),
                       ('Description', 'description'), ('Muscles (primary)', 'muscles'),
                       ('Muscles (secondary)', 'muscles_secondary'), ('Equipment', 'equipment'),
                       ('License', 'license'), ('Author', 'license_author')):
        lines += ['* {0}:'.format(label),
                  '  - Original: {0}'.format(exercise.get(key, '')),
                  '  - New:      {0}'.format(new.get(key, '')), '']
    return ('Correction submitted for exercise #{0}'.format(exercise['id']), '\n'.join(lines))


def inactive_members_message(weeks, inactive, never_active, display_name, today):
    """Mail to a trainer listing inactive members.

    inactive: list of (account, 'YYYY-MM-DD'); never_active: list of accounts;
    display_name(account) gives full name, else e-mail, else username.
    Basis: wger/gym/templates/gym/email_inactive_members.html.
    Returns (subject, body). Called by the app (job).
    """
    lines = ['The following users have not visited the gym in the last {0} weeks'.format(weeks), '',
             '{0} {1}'.format('User'.ljust(25), 'Last activity'), '-' * 57]
    for acc, date in sorted(inactive, key=lambda x: x[1]):
        lines.append('{0} {1}'.format(display_name(acc).ljust(25), date))
    for acc in never_active:
        lines.append('{0} -/-'.format(display_name(acc).ljust(25)))
    return ('Reminder of inactive members', '\n'.join(lines))


def feedback_message(username, user_id, contact, comment):
    """Mail to the admins from the feedback form (username None = anonymous).

    Basis: wger/core/templates/user/email_feedback.html. Returns
    (subject, body). Called by the app.
    """
    who = ('Feedback posted by {0} (ID: {1})'.format(username, user_id) if username
           else 'Feedback posted by an anonymous user')
    body = '{0}\n------------------------------\n\nContact: {1}\nMessage: {2}\n'.format(
        who, contact or 'no contact', comment)
    return ('New feedback', body)
