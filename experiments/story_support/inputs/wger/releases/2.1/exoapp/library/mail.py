"""Outgoing email of wger 2.1 (an effect outside the app). Standard library only.

Every mail is plain text, sent with the instance sender address
(``WGER_SETTINGS['EMAIL_FROM']``, default ``wger Workout Manager <wger@example.com>``).
Failures are swallowed and reported as False, like the app's ``fail_silently=True``.
The texts are the English versions of the app's templates; the app renders them
in the user's notification language (wger.core_userprofile.notification_language_id).
"""

import smtplib
from email.message import EmailMessage

DEFAULT_FROM = 'wger Workout Manager <wger@example.com>'
SUBJECT_PREFIX = '[wger] '  # wger/settings_global.py#EMAIL_SUBJECT_PREFIX, used by mail_admins


def send_mail(subject, body, to, from_addr=DEFAULT_FROM, host='localhost', port=25,
              html_body=None):
    """Send one mail and return True when the SMTP server accepted it.

    subject: subject line. body: plain-text body. to: list of addresses
    (empty addresses are dropped; nothing is sent when none is left).
    from_addr: sender. host, port: the SMTP server. html_body: optional HTML part.
    Returns False instead of raising on any SMTP or socket error.

    Basis: Django ``django.core.mail.send_mail`` as called with ``fail_silently=True``
    in ``wger/manager/management/commands/email-reminders.py#Command.send_email`` and
    ``wger/weight/management/commands/email-weight-reminder.py#Command.send_email``.
    Called by the app.
    """
    recipients = [a for a in to if a]
    if not recipients:
        return False
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = from_addr
    msg['To'] = ', '.join(recipients)
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype='html')
    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        return False


def send_verification_email(username, email, link, expiry, **smtp):
    """Mail the email-verification link ("Confirm your email").

    username, email: wger.auth_user values. link: the confirmation URL that the
    django-email-verification package makes (``<EMAIL_PAGE_DOMAIN>email/<token>``;
    the token is made by that package, outside this repository). expiry: the
    time the token expires (EMAIL_TOKEN_LIFE is one hour), as text.

    Basis: ``wger/core/views/user.py#registration`` and ``#confirm_email``,
    ``wger/core/api/views.py#UserProfileViewSet.verify_email`` (``send_email(user)``),
    templates ``wger/core/templates/email_verification/email_body_txt.tpl``,
    settings ``EMAIL_MAIL_SUBJECT``. Called by the app (auth_user.C1, core_userprofile.C5).
    """
    body = (
        'You are almost there, %s!\n'
        'Please click the following link to confirm your email: %s\n'
        'The token expires on %s\n\n\n'
        'the wger Team\n' % (username, link, expiry)
    )
    return send_mail('Confirm your email', body, [email], **smtp)


def send_password_reset(email, username, link, site, **smtp):
    """Mail a password-reset link to an account's email.

    email, username: wger.auth_user values. link: the reset URL
    (``<protocol>://<domain>/user/password/reset/check/<uidb64>/<token>``; the
    token is Django's PasswordResetTokenGenerator). site: the site name.
    Django sends it only to active accounts with a usable password whose email matches.

    Basis: ``wger/core/views/user.py#WgerPasswordResetView``, template
    ``wger/core/templates/registration/password_reset_email.html``.
    Called by the app (auth_user.C3).
    """
    body = (
        "You're receiving this e-mail because you requested a password reset for "
        'your user account at %s.\n\n'
        'Please go to the following page and choose a new password:\n%s\n\n'
        "Your username, in case you've forgotten: %s\n\n"
        'Thanks for using our site!\n\nThe %s team\n' % (site, link, username, site)
    )
    return send_mail('Password reset on %s' % site, body, [email], **smtp)


def send_workout_reminder(email, workout_name, days, expired, site, workout_url, **smtp):
    """Mail "Workout will expire soon".

    email: wger.auth_user.email. workout_name: the current workout's name
    (or "Workout (<creation_date>)"). days: absolute number of days to or since
    expiry. expired: True when the delta is negative. site: domain.
    workout_url: path of the workout page.

    Basis: ``wger/manager/management/commands/email-reminders.py#Command.send_email``,
    template ``wger/manager/templates/workout/email_reminder.tpl``.
    Called by the app (core_userprofile.C6).
    """
    if expired:
        first = "Your current workout '%s' expired %d days ago." % (workout_name, days)
    else:
        first = "Your current workout '%s' is about to expire in %d days." % (workout_name, days)
    body = (
        first + '\n\n'
        'You will regularly receive such reminders till you add a new workout.\n'
        'Alternatively you can add workouts to a loop schedule, such schedules\n'
        'never produce reminders.\n'
        "If you don't want to ever receive email reminders, deactivate the\n"
        'option in your settings.\n\n'
        '— The %s team\n\n\n'
        '* https://%s%s\n* https://%s/workout/add\n* https://%s/user/preferences\n'
        % (site, site, workout_url, site, site)
    )
    return send_mail('Workout will expire soon', body, [email], **smtp)


def send_weight_reminder(email, last_date, days, site, **smtp):
    """Mail "You have to enter your weight".

    email: wger.auth_user.email. last_date: date of the latest
    wger.weight_weightentry ('YYYY-MM-DD'). days: days since it. site: domain.

    Basis: ``wger/weight/management/commands/email-weight-reminder.py#Command.send_email``,
    template ``wger/manager/templates/workout/email_weight_reminder.tpl``.
    Called by the app (core_userprofile.C7).
    """
    body = (
        'Your last weight entry is from %s (%d days ago).\n'
        'Please click the link to access the application and enter a new one.\n\n'
        'You will regularly receive such reminders till you enter your current weight.\n'
        "If you don't want to ever receive email reminders, deactivate the\n"
        'option in your settings.\n\n'
        '— The %s team\n\n\n'
        '* https://%s/weight/overview\n* https://%s/weight/add/\n* https://%s/user/preferences\n'
        % (last_date, days, site, site, site, site)
    )
    return send_mail('You have to enter your weight', body, [email], **smtp)


def mail_admins(subject, message, admins, **smtp):
    """Mail the site administrators; the subject gets the ``[wger] `` prefix.

    subject, message: text. admins: the addresses of settings.ADMINS (empty: nothing sent).

    Basis: Django ``mail_admins``, used by ``wger/nutrition/models/ingredient.py#Ingredient.set_author``
    ("New user submitted ingredient": 'The user <username> submitted a new ingredient "<name>".')
    and ``wger/core/views/misc.py#FeedbackClass.form_valid``. Called by the app (nutrition_ingredient.C1).
    """
    return send_mail(SUBJECT_PREFIX + subject, message, admins, **smtp)


def new_ingredient_message(username, name):
    """Return the admin mail text for a submitted ingredient.

    Basis: ``wger/nutrition/models/ingredient.py#Ingredient.set_author``. Called by the app.
    """
    return 'The user %s submitted a new ingredient "%s".' % (username, name)


def send_feedback(comment, contact, username, admins, user_id=None, **smtp):
    """Mail the feedback form to the admins ("New feedback"); nothing is stored.

    comment: 10-500 characters (required). contact: '' or 10-50 characters
    (prefilled with the user's email). username, user_id: the logged-in user,
    or None for an anonymous visitor (who must also pass reCAPTCHA when enabled).
    Returns False without sending when the form values are invalid.

    Basis: ``wger/core/views/misc.py#FeedbackClass``, ``wger/core/forms.py#FeedbackRegisteredForm``,
    template ``wger/core/templates/user/email_feedback.html``. Called by the app.
    """
    if not (10 <= len(comment) <= 500):
        return False
    if contact and not (10 <= len(contact) <= 50):
        return False
    if username:
        head = 'Feedback posted by %s (ID: %s)' % (username, user_id)
    else:
        head = 'Feedback posted by an anonymous user'
    body = '%s\n------------------------------\n\nContact: %s\nMessage: %s\n' % (
        head, contact if contact else 'no contact', comment)
    return mail_admins('New feedback', body, admins, **smtp)
