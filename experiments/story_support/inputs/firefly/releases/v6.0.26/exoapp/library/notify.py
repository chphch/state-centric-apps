"""Notifications of Firefly III v6.0.26 (effects outside the app: e-mail and Slack/Discord).

Standard library only (``smtplib``, ``email``, ``urllib``).
"""

import json
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

# which preference gates which notification (default when the preference is missing)
GATES = {
    "bill_reminder": ("notification_bill_reminder", True),
    "new_access_token": ("notification_new_access_token", True),
    "transaction_creation": ("notification_transaction_creation", False),
    "user_login": ("notification_user_login", True),
    "rule_action_failures": ("notification_rule_action_failures", True),
}


def valid_slack_url(url) -> bool:
    """A Slack or Discord incoming-webhook URL. Basis: ``app/Support/Notifications/UrlValidator.php#isValidWebhookURL``."""
    u = "" if url is None else str(url)
    return u.startswith("https://hooks.slack.com/services/") or u.startswith("https://discord.com/api/webhooks/")


def notification_channels(slack_url, mail: bool = True) -> list:
    """Channels of a user notification: mail, plus slack when the user's ``slack_webhook_url`` is valid.

    Rule-action failures go to Slack only (when valid). Basis: ``app/Notifications/User/*.php#via``.
    """
    out = ["mail"] if mail else []
    if valid_slack_url(slack_url):
        out.append("slack")
    return out


def send_mail(to: str, subject: str, body: str, smtp: dict) -> bool:
    """Send one e-mail with the instance's mail settings (``smtp``: host, port, username, password, from, tls).

    Mail errors are swallowed (logged) by the app, so this returns False instead of raising.
    Basis: ``config/mail.php``; ``app/Handlers/Events/BillEventHandler.php#warnAboutBill`` (exception handling).
    """
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp.get("from", "changeme@example.com")
    msg["To"] = to
    msg.set_content(body)
    try:
        with smtplib.SMTP(smtp.get("host", "localhost"), int(smtp.get("port", 25)), timeout=30) as server:
            if smtp.get("tls"):
                server.starttls()
            if smtp.get("username"):
                server.login(smtp["username"], smtp.get("password", ""))
            server.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        return False


def send_slack(url: str, text: str) -> bool:
    """POST ``{"text": ...}`` to a Slack/Discord webhook URL; False on any error."""
    if not valid_slack_url(url):
        return False
    data = json.dumps({"text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            response.read()
        return True
    except (urllib.error.URLError, OSError):
        return False


def send_notification(kind: str, user_email: str, slack_url, preferences: dict, payload: dict, smtp: dict) -> list:
    """Send a user notification when its preference allows it; returns the channels used.

    ``kind``: bill_reminder (payload: bill name, field end_date/extension_date, diff
    days), transaction_creation (created groups), user_login (ip), new_access_token,
    rule_action_failures (rule title, action, group id, error; Slack only).
    ``preferences``: the user's decoded preferences; a missing gate counts as its
    default (``transaction_creation`` false, others true).
    Basis: ``app/Handlers/Events/BillEventHandler.php#warnAboutBill``; ``app/Handlers/Events/AutomationHandler.php#reportJournals``;
    ``app/Handlers/Events/UserEventHandler.php#notifyNewIPAddress``; ``app/Handlers/Events/Model/RuleHandler.php``; ``app/Notifications/User/*.php``.
    """
    key, default = GATES.get(kind, (None, True))
    if key is not None and preferences.get(key, default) is False:
        return []
    subject = {
        "bill_reminder": f"Your subscription \"{payload.get('name', '')}\" {payload.get('field', '')} in {payload.get('diff', '')} day(s)",
        "transaction_creation": "Firefly III created new transactions",
        "user_login": f"New login on Firefly III from {payload.get('ip', '')}",
        "new_access_token": "A new access token was created",
        "rule_action_failures": f"Rule action failed: {payload.get('error', '')}",
    }.get(kind, kind)
    body = json.dumps(payload, default=str, indent=2)
    used = []
    mail_allowed = kind != "rule_action_failures"
    for channel in notification_channels(slack_url, mail=mail_allowed):
        if channel == "mail" and send_mail(user_email, subject, body, smtp):
            used.append("mail")
        if channel == "slack" and send_slack(slack_url, subject):
            used.append("slack")
    return used
