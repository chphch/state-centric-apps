"""Mails Firefly III 5.4.0 sends (effects outside the app). Standard library only.

smtp: {'host', 'port', 'username', 'password', 'encryption' ('tls'|'ssl'|None)} — the app reads these
from MAIL_* environment settings. The app catches every mail error and only logs it, so these
functions return False instead of raising (questions Q15). Subjects are the en_US texts of
``resources/lang/en_US/email.php``; the bodies stand in for the app's Twig templates named below.
"""
import smtplib
import ssl
from email.message import EmailMessage


def send_mail(smtp: dict, sender: str, to: str, subject: str, body: str) -> bool:
    """Send one plain-text mail; True when the server accepted it.
    Basis: Laravel ``Mail::to(...)->send(...)`` calls in ``app/Handlers/Events/*.php``.
    """
    message = EmailMessage()
    message['From'] = sender
    message['To'] = to
    message['Subject'] = subject
    message.set_content(body)
    try:
        if smtp.get('encryption') == 'ssl':
            server = smtplib.SMTP_SSL(smtp['host'], int(smtp.get('port', 465)), context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(smtp['host'], int(smtp.get('port', 25)))
            if smtp.get('encryption') == 'tls':
                server.starttls(context=ssl.create_default_context())
        with server:
            if smtp.get('username'):
                server.login(smtp['username'], smtp.get('password', ''))
            server.send_message(message)
        return True
    except Exception:
        return False


def send_new_ip_warning(smtp: dict, sender: str, to: str, ip_address: str) -> bool:
    """'New login on Firefly III' mail naming the login IP (template emails.new-ip-text).
    Sent for each not-yet-notified login_ip_history entry when SEND_LOGIN_NEW_IP_WARNING is on.
    Basis: ``app/Handlers/Events/UserEventHandler.php#notifyNewIPAddress``; ``app/Mail/NewIPAddressWarningMail.php``.
    """
    body = 'Someone logged in to your Firefly III account from IP address %s.' % ip_address
    return send_mail(smtp, sender, to, 'New login on Firefly III', body)


def send_email_change_confirm(smtp: dict, sender: str, new_email: str, old_email: str, confirm_uri: str,
                              ip_address: str) -> bool:
    """Mail to the new address with the confirm link (route profile.confirm-email-change with the
    email_change_confirm_token) (template emails.confirm-email-change-text).
    Basis: ``app/Handlers/Events/UserEventHandler.php#sendEmailChangeConfirmMail``; ``app/Mail/ConfirmEmailChangeMail.php``.
    """
    body = ('Your Firefly III email address changed from %s to %s (request from %s).\n'
            'Confirm the change: %s' % (old_email, new_email, ip_address, confirm_uri))
    return send_mail(smtp, sender, new_email, 'Your Firefly III email address has changed', body)


def send_email_change_undo(smtp: dict, sender: str, new_email: str, old_email: str, undo_uri: str,
                           ip_address: str) -> bool:
    """Mail to the old address with the undo link (route profile.undo-email-change with the undo token
    and tokens.undo_email_hash) (template emails.undo-email-change-text).
    Basis: ``app/Handlers/Events/UserEventHandler.php#sendEmailChangeUndoMail``; ``app/Mail/UndoEmailChangeMail.php``.
    """
    body = ('Your Firefly III email address changed from %s to %s (request from %s).\n'
            'Undo the change: %s' % (old_email, new_email, ip_address, undo_uri))
    return send_mail(smtp, sender, old_email, 'Your Firefly III email address has changed', body)


def send_new_journals_report(smtp: dict, sender: str, to: str, groups: list) -> bool:
    """After the recurring job, a mail listing the groups it created for the user (only when the list
    is not empty and SEND_REPORT_JOURNALS is on). groups: [{'id', 'title' or first description}].
    Subject 'Firefly III has created a new transaction' / '… :count new transactions'.
    Basis: ``app/Handlers/Events/AutomationHandler.php#reportJournals``; ``app/Mail/ReportNewJournalsMail.php``.
    """
    if not groups:
        return True
    count = len(groups)
    subject = ('Firefly III has created a new transaction' if count == 1
               else 'Firefly III has created %d new transactions' % count)
    lines = ['#%s %s' % (group.get('id'), group.get('title') or '') for group in groups]
    return send_mail(smtp, sender, to, subject, '\n'.join(lines))
