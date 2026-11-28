"""Effects of wger 1.7 outside the app: emails and the reCaptcha check.

Basis: django.core.mail.send_mail / mail_admins as called in wger (fail_silently=True unless
noted), the email templates under wger/*/templates, wger/core/views/misc.py#FeedbackClass,
captcha.fields.ReCaptchaField (wger/core/forms.py). Texts are the English source texts; the app
renders them in the recipient's notification language (translation.activate(...)) or the page
language. Standard library only (smtplib, email, urllib).
"""

import json
import smtplib
import urllib.parse
import urllib.request
from email.mime.text import MIMEText

EMAIL_SUBJECT_PREFIX = '[wger] '     # wger/settings_global.py
SERVER_EMAIL = 'root@localhost'      # Django default sender of mail_admins


def send_mail(subject, body, sender, recipients, smtp_host='localhost', smtp_port=25,
              fail_silently=True):
    """Send one plain-text email to the given recipients through SMTP.

    Basis: django.core.mail.send_mail as used across wger.
    subject, body: text; sender: e.g. site_settings EMAIL_FROM or DEFAULT_FROM_EMAIL;
    recipients: list of addresses.
    Returns 1 when sent, 0 otherwise; errors are swallowed when fail_silently (the default, as
    in every call of the app except the gym email preview).
    Called by the app.
    """
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = sender
    msg['To'] = ', '.join(recipients)
    try:
        with smtplib.SMTP(smtp_host, smtp_port) as smtp:
            smtp.sendmail(sender, list(recipients), msg.as_string())
        return 1
    except Exception:
        if not fail_silently:
            raise
        return 0


def mail_admins(subject, body, admins, sender=SERVER_EMAIL, **smtp):
    """Email the site administrators (setting ADMINS) with subject prefix '[wger] '.

    Basis: django.core.mail.mail_admins as called in wger.
    admins: list of (name, email). Returns what send_mail returns; nothing when ADMINS is empty.
    Called by the app.
    """
    if not admins:
        return 0
    return send_mail(EMAIL_SUBJECT_PREFIX + subject, body, sender, [a[1] for a in admins], **smtp)


def notify_submission(kind, username, name, admins, exercise_name=None, **smtp):
    """Tell the administrators about a submission by a user without the add permission.

    Basis: wger/exercises/models.py#Exercise.set_author ('New user submitted exercise',
    'The user {0} submitted a new exercise "{1}".'), wger/exercises/models.py#ExerciseImage.set_author
    ('New user submitted image', 'The user {0} submitted a new image "{1}" for exercise {2}.'),
    wger/nutrition/views/ingredient.py#IngredientCreateView.form_valid ('New user submitted
    ingredient', 'The user {0} submitted a new ingredient "{1}".').
    kind: 'exercise', 'image' or 'ingredient'.
    Called by the app (exercises_exercise.C1, exercises_exerciseimage.C1, nutrition_ingredient.C1).
    """
    if kind == 'exercise':
        subject, body = 'New user submitted exercise', u'The user {0} submitted a new exercise "{1}".'.format(username, name)
    elif kind == 'image':
        subject = 'New user submitted image'
        body = u'The user {0} submitted a new image "{1}" for exercise {2}.'.format(username, name, exercise_name)
    else:
        subject, body = 'New user submitted ingredient', u'The user {0} submitted a new ingredient "{1}".'.format(username, name)
    return mail_admins(subject, body, admins, **smtp)


def send_workout_reminder(email, workout_name, workout_id, days, expired, domain, sender,
                          lang='en', **smtp):
    """Workout expiry reminder.

    Basis: wger/manager/management/commands/email-reminders.py#Command.send_email and
    wger/manager/templates/workout/email_reminder.tpl. Subject 'Workout will expire soon'.
    days, expired: from reminders.workout_reminder_due. domain: site_settings site_domain.
    lang: URL language prefix of the links (the app uses the recipient's notification language).
    Called by the app (core_userprofile.C8), after setting last_workout_notification.
    """
    if expired:
        first = u"Your current workout '{0}' expired {1} days ago.".format(workout_name, days)
    else:
        first = u"Your current workout '{0}' is about to expire in {1} days.".format(workout_name, days)
    body = (first + "\n\n"
            "You will regularly receive such reminders till you add a new workout.\n"
            "Alternatively you can add workouts to a loop schedule, such schedules\n"
            "never produce reminders.\n"
            "If you don't want to ever receive email reminders, deactivate the\n"
            "option in your settings.\n\n"
            "the wger.de team\n\n\n"
            "* https://{0}/{2}/workout/{1}/view/\n"
            "* https://{0}/{2}/workout/add\n"
            "* https://{0}/{2}/user/preferences\n").format(domain, workout_id, lang)
    return send_mail('Workout will expire soon', body, sender, [email], **smtp)


def send_weight_reminder(email, username, last_date, days, domain, sender, lang='en', **smtp):
    """Body weight reminder.

    Basis: wger/weight/management/commands/email-weight-reminder.py#Command.send_email and
    wger/manager/templates/workout/email_weight_reminder.tpl. Subject 'You have to enter your weight'.
    lang: URL language prefix of the links (the app uses the recipient's notification language).
    Called by the app (core_userprofile.C9).
    """
    body = (u"Your last weight entry is from {0} ({1} days ago).\n"
            u"Please click the link to access the application and enter a new one.\n\n"
            u"You will regularly receive such reminders till you enter your current weight.\n"
            u"If you don't want to ever receive email reminders, deactivate the\n"
            u"option in your settings.\n\n"
            u"the wger.de team\n\n\n"
            u"* https://{2}/{4}/weight/overview/{3}\n"
            u"* https://{2}/{4}/weight/add/\n"
            u"* https://{2}/{4}/user/preferences\n").format(last_date, days, domain, username, lang)
    return send_mail('You have to enter your weight', body, sender, [email], **smtp)


def send_exercise_accepted(email, exercise_name, url, sender, **smtp):
    """Tell the author that a submitted exercise was accepted.

    Basis: wger/exercises/models.py#Exercise.send_email, wger/exercises/templates/exercise/email_new.html.
    Called by the app (exercises_exercise.C3) when an account's username equals license_author
    and it has an email.
    """
    body = (u"Your exercise '{0}' was successfully added to the general\ndatabase.\n\n"
            u"It is now available on the exercise and muscle overview and can be\n"
            u"added to workouts. You can access it on this address:\n{1}\n\n"
            u"Thank you for contributing and making this site better!\n"
            u"   — the wger.de team").format(exercise_name, url)
    return send_mail('Exercise was successfully added to the general database', body, sender,
                     [email], **smtp)


def send_ingredient_accepted(email, ingredient_name, url, sender, **smtp):
    """Tell the submitter that an ingredient was accepted.

    Basis: wger/nutrition/models.py#Ingredient.send_email, wger/nutrition/templates/ingredient/email_new.html.
    Called by the app (nutrition_ingredient.C3) when the submitter has an email.
    """
    body = (u"Your ingredient '{0}' was successfully added to the general\ndatabase.\n\n"
            u"It is now available on the ingredient overview and can be\n"
            u"added to nutrition plans. You can access it on this address:\n{1}\n\n"
            u"Thank you for contributing and making this site better!\n"
            u"   — the wger.de team").format(ingredient_name, url)
    return send_mail('Ingredient was successfully added to the general database', body, sender,
                     [email], **smtp)


def send_exercise_correction(exercise, form_data, user, admins, **smtp):
    """Send a proposed exercise correction to the administrators (nothing is stored).

    Basis: wger/exercises/views/exercises.py#ExerciseCorrectView.form_valid,
    wger/exercises/templates/exercise/email_correction.tpl. Subject 'Correction submitted for
    exercise #<id>'.
    exercise, form_data: dicts with 'id', 'name', 'category', 'description', 'muscles',
    'muscles_secondary', 'equipment' (lists of names), 'license', 'license_author'.
    user: dict with 'id', 'username', 'email'.
    Called by the app (exercises_exercise.C5).
    """
    def j(v):
        return ', '.join(v) if isinstance(v, (list, tuple)) else (v or '')
    parts = ['A correction has been submitted for the following exercise:',
             '"%s", ID %s' % (exercise['name'], exercise['id']), '', 'User data:', '----------',
             '* ID:       %s' % user['id'], '* Username: %s' % user['username'],
             '* Email:    %s' % user['email'], '', '', 'Changes to the exercise:',
             '------------------------']
    for label, key in (('Name', 'name'), ('Category', 'category'), ('Description', 'description'),
                       ('Muscles (primary)', 'muscles'), ('Muscles (secondary)', 'muscles_secondary'),
                       ('Equipment', 'equipment'), ('License', 'license'), ('Author', 'license_author')):
        parts += ['* %s:' % label, '  - Original: %s' % j(exercise.get(key)),
                  '  - New:      %s' % j(form_data.get(key)), '']
    return mail_admins('Correction submitted for exercise #{0}'.format(exercise['id']),
                       '\n'.join(parts), admins, **smtp)


def send_inactive_members(email, weeks, inactive, never_active, today, sender, **smtp):
    """Inactive-members overview to one trainer.

    Basis: wger/gym/management/commands/inactive-members.py, wger/gym/templates/gym/email_inactive_members.html.
    Subject 'Reminder of inactive members'.
    inactive: list of (shown_name, last_activity date) sorted by date; never_active: list of
    shown names (text.format_username).
    Called by the app (gym_gymconfig.C2).
    """
    lines = ['The following users have not visited the gym in the last %s weeks' % weeks, '',
             '%-25s %s' % ('User', 'Last activity'),
             '---------------------------------------------------------']
    for name, last in inactive:
        lines.append('%-25s %s (%s days)' % (name, last, (today - last).days))
    for name in never_active:
        lines.append('%-25s -/-' % name)
    return send_mail('Reminder of inactive members', '\n'.join(lines), sender, [email], **smtp)


def send_feedback(user, contact, comment, admins, **smtp):
    """Contact form: send the feedback to the administrators; nothing is stored.

    Basis: wger/core/views/misc.py#FeedbackClass.form_valid, wger/core/forms.py#FeedbackRegisteredForm,
    wger/core/templates/user/email_feedback.html. The form needs comment 10 to 500 characters,
    contact empty or 10 to 50 characters (prefilled with the user's email), and a reCaptcha for
    anonymous and guest users. Subject 'New feedback'.
    user: None for anonymous, else dict with 'id', 'username'.
    Called by the app.
    """
    if user:
        head = 'Feedback posted by %s (ID: %s)' % (user['username'], user['id'])
    else:
        head = 'Feedback posted by an anonymous user'
    body = '%s\n------------------------------\n\nContact: %s\nMessage: %s\n' % (
        head, contact if contact else 'no contact', comment)
    return mail_admins('New feedback', body, admins, **smtp)


def send_password_reset(email, username, uid, token, domain, site_name, sender, protocol='http',
                        lang='en', **smtp):
    """Password reset email with the one-time link.

    Basis: Django password_reset view as wired in wger/core/urls.py with
    wger/core/templates/user/password_reset_email.html; uid and token from tokens.make_uid and
    tokens.make_token. Sent to each active account with that email and a usable password.
    Called by the app (auth_user.C8).
    """
    body = (u"You're receiving this e-mail because you requested a password reset for your user "
            u"account at {0}.\n\nPlease go to the following page and choose a new password:\n\n"
            u"{1}://{2}/{6}/user/password/reset/check/{3}/{4}\n\n"
            u"Your username, in case you've forgotten: {5}\n\nThanks for using our site!\n\n"
            u"The {0} team\n").format(site_name, protocol, domain, uid, token, username, lang)
    return send_mail(u'Password reset on {0}'.format(site_name), body, sender, [email], **smtp)


def recaptcha_verify(response, secret, remote_ip=None,
                     url='https://www.google.com/recaptcha/api/siteverify'):
    """Check a reCaptcha answer with Google.

    Basis: captcha.fields.ReCaptchaField used by wger/core/forms.py#RegistrationForm (when
    USE_RECAPTCHA is True and not in the Android/Amazon app) and #FeedbackAnonymousForm;
    NOCAPTCHA = True in wger/settings.tpl.
    Returns True when Google answers success.
    Called by the app before registration and anonymous feedback.
    """
    data = {'secret': secret, 'response': response}
    if remote_ip:
        data['remoteip'] = remote_ip
    try:
        with urllib.request.urlopen(url, urllib.parse.urlencode(data).encode('ascii'), timeout=10) as r:
            return bool(json.loads(r.read().decode('utf-8')).get('success'))
    except Exception:
        return False
