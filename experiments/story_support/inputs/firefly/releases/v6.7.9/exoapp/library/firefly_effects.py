"""Effects of Firefly III v6.7.9 outside its database: HTTP calls, mail, files on the upload disk.

Arguments are plain values (decrypted preference/configuration values, stored row values).
Standard library only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import smtplib
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Mapping, Optional

__all__ = [
    "CER_URL",
    "UPDATE_ENDPOINT",
    "fetch_exchange_rates",
    "webhook_signature",
    "post_webhook",
    "send_mail",
    "post_slack",
    "post_pushover",
    "post_ntfy",
    "attachment_path",
    "write_attachment",
    "read_attachment",
    "delete_attachment",
    "sniff_mime",
    "fetch_latest_release",
]

CER_URL = "https://ff3exchangerates.z6.web.core.windows.net"  # config/cer.php#url
UPDATE_ENDPOINT = "https://version.firefly-iii.org/index.json"  # config/firefly.php#update_endpoint


def _php_json(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).replace("/", "\\/")


def fetch_exchange_rates(currency_code: str, year: int, iso_week: int, base_url: str = CER_URL,
                         timeout: float = 30.0) -> Optional[dict]:
    """Download one currency's rates for an ISO week.

    Basis: app/Jobs/DownloadExchangeRates.php#downloadRates: GET <base>/<year>/<isoWeek>/<CODE>.json; any
    connection error, non-200 status or bad JSON -> None (the job logs and skips). The JSON holds
    'date' ('Y-m-d') and 'rates' {code: rate}; the job stores a rate from currency_code to each code that
    is enabled for the user group and has no rate yet on that date (CurrencyRepository#setExchangeRate).
    """
    url = "%s/%d/%d/%s.json" % (base_url, int(year), int(iso_week), currency_code)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - fixed https endpoint
            if response.status != 200:
                return None
            body = response.read().decode("utf-8")
    except (urllib.error.URLError, OSError, ValueError):
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not data:
        return None
    return {"date": data.get("date"), "rates": data.get("rates") or {}}


def webhook_signature(secret: str, message: Mapping, timestamp: Optional[int] = None, version: int = 1) -> str:
    """Value of the 'Signature' header of a webhook POST.

    Basis: app/Helpers/Webhook/Sha3SignatureGenerator.php#generate: payload = '<timestamp>.<json>' where
    json is PHP json_encode of webhook_messages.message; signature = HMAC-SHA3-256(payload, webhooks.secret);
    header 't=<timestamp>,v1=<hex>'.
    """
    ts = int(time.time()) if timestamp is None else int(timestamp)
    payload = "%d.%s" % (ts, _php_json(message))
    digest = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha3_256).hexdigest()
    return "t=%d,v%d=%s" % (ts, version, digest)


def post_webhook(url: str, message: Mapping, secret: str, app_version: str, timestamp: Optional[int] = None,
                 timeout: float = 10.0) -> dict:
    """POST one webhook message.

    Basis: app/Services/Webhook/StandardWebhookSender.php#send: body = JSON of the message; headers
    Content-Type/Accept application/json, Signature, User-Agent 'FireflyIII/<version>'; redirects not
    followed. Returns {'ok': bool, 'status_code': int, 'logs': str}: on success the message stays
    sent = 1; on failure the app sets errored = 1, sent = 0 and stores a webhook_attempts row with the
    status code (0 without a response) and the error text as logs.
    """
    body = _php_json(message).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Signature": webhook_signature(secret, message, timestamp),
        "User-Agent": "FireflyIII/%s" % app_version,
    }

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: D401
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with opener.open(request, timeout=timeout) as response:
            return {"ok": True, "status_code": int(response.status), "logs": ""}
    except urllib.error.HTTPError as exc:
        # Guzzle with allow_redirects false returns 3xx responses without an exception; only 4xx/5xx throw.
        if 300 <= int(exc.code) < 400:
            return {"ok": True, "status_code": int(exc.code), "logs": ""}
        return {"ok": False, "status_code": int(exc.code), "logs": str(exc)}
    except (urllib.error.URLError, OSError) as exc:
        return {"ok": False, "status_code": 0, "logs": str(exc)}


def send_mail(host: str, port: int, sender: str, to: str, subject: str, text: str,
              username: Optional[str] = None, password: Optional[str] = None, use_tls: bool = False) -> None:
    """Send one notification e-mail.

    Basis: app/Notifications/NotificationSender.php#send with the 'mail' channel (Laravel mailer configured
    by config/mail.php); the recipient is users.email, or preference remote_guard_alt_email, or the site
    owner for demo users (app/User.php#routeNotificationFor).
    """
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    with smtplib.SMTP(host, int(port), timeout=30) as smtp:
        if use_tls:
            smtp.starttls(context=ssl.create_default_context())
        if username:
            smtp.login(username, password or "")
        smtp.send_message(msg)


def _post_json(url: str, payload: Mapping, timeout: float = 10.0, headers: Optional[Mapping] = None) -> int:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})},
                                     method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return int(response.status)


def post_slack(webhook_url: str, text: str) -> int:
    """Post a notification to a Slack/Discord incoming webhook (preference or configuration slack_webhook_url).

    Basis: app/User.php#routeNotificationForSlack, app/Notifications/ReturnsAvailableChannels.php.
    """
    return _post_json(webhook_url, {"text": text})


def post_pushover(app_token: str, user_token: str, title: str, message: str) -> int:
    """Send a Pushover notification (preferences pushover_app_token / pushover_user_token).

    Basis: app/User.php#routeNotificationForPushover (Pushover API messages endpoint).
    """
    data = urllib.parse.urlencode({"token": app_token, "user": user_token, "title": title,
                                   "message": message}).encode("utf-8")
    with urllib.request.urlopen("https://api.pushover.net/1/messages.json", data=data, timeout=10) as r:  # noqa: S310
        return int(r.status)


def post_ntfy(server: str, topic: str, title: str, message: str, user: Optional[str] = None,
              password: Optional[str] = None) -> int:
    """Publish an ntfy message (preferences ntfy_server, ntfy_topic, ntfy_auth, ntfy_user, ntfy_pass).

    Basis: app/Notifications/ReturnsSettings.php#getSettings (channel present in code, disabled in
    config/notifications.php#channels).
    """
    headers = {"Title": title}
    if user:
        import base64

        token = base64.b64encode(("%s:%s" % (user, password or "")).encode("utf-8")).decode("ascii")
        headers["Authorization"] = "Basic " + token
    request = urllib.request.Request("%s/%s" % (server.rstrip("/"), topic), data=message.encode("utf-8"),
                                     headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as r:  # noqa: S310
        return int(r.status)


def attachment_path(upload_dir: str, attachment_id: int) -> str:
    """File of an attachment: 'at-<id>.data' on the upload disk (storage/upload).

    Basis: app/Models/Attachment.php#fileName, config/filesystems.php#disks.upload.
    """
    return os.path.join(upload_dir, "at-%d.data" % int(attachment_id))


def write_attachment(upload_dir: str, attachment_id: int, content: bytes) -> dict:
    """Store uploaded content unencrypted and return the column values the app then saves.

    Basis: app/Helpers/Attachments/AttachmentHelper.php#saveAttachmentFromApi/processFile: refuses empty
    content; writes the file; md5 of the content, size = byte length, uploaded = 1.
    """
    if not content:
        raise ValueError("Cannot upload empty file.")
    with open(attachment_path(upload_dir, attachment_id), "wb") as handle:
        handle.write(content)
    return {"md5": hashlib.md5(content).hexdigest(), "size": len(content), "uploaded": 1}  # noqa: S324


def read_attachment(upload_dir: str, attachment_id: int) -> Optional[bytes]:
    """Content of an attachment, or None when the file is missing.

    Basis: app/Repositories/Attachment/AttachmentRepository.php#getContent. Files written before
    unencrypted storage are Laravel-encrypted with APP_KEY and the app decrypts them; that needs AES,
    which the standard library does not have, so such files are returned as stored.
    """
    path = attachment_path(upload_dir, attachment_id)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as handle:
        return handle.read()


def delete_attachment(upload_dir: str, attachment_id: int) -> None:
    """Delete the file; a missing file is ignored. Basis: AttachmentRepository#destroy."""
    try:
        os.remove(attachment_path(upload_dir, attachment_id))
    except FileNotFoundError:
        pass


_MAGIC = (
    (b"%PDF-", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"), (b"BM", "image/bmp"), (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"), (b"\x00\x00\x01\x00", "image/vnd.microsoft.icon"),
)


def sniff_mime(content: bytes) -> str:
    """Approximate the libmagic mime type the app gets from finfo_file.

    Basis: AttachmentHelper#saveAttachmentFromApi (finfo FILEINFO_MIME_TYPE, then the type must be in
    config/firefly.php#allowedMimes). Only common signatures are recognised; other binary content is
    'application/octet-stream' and UTF-8 text 'text/plain'.
    """
    for signature, mime in _MAGIC:
        if content.startswith(signature):
            return mime
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream"
    stripped = content.lstrip()
    if stripped.startswith(b"<?xml"):
        return "text/xml"
    if stripped[:1] in (b"{", b"["):
        try:
            json.loads(content)
            return "application/json"
        except ValueError:
            pass
    return "text/plain"


def fetch_latest_release(endpoint: str = UPDATE_ENDPOINT, timeout: float = 10.0) -> Optional[dict]:
    """Ask the version endpoint for the newest release (owner update check).

    Basis: app/Services/FireflyIII/Update/GitHubUpdateRequest.php, app/Support/Cronjobs/UpdateCheckCronjob.php
    (runs when configuration permission_update_check is 1; stores last_update_check).
    """
    try:
        with urllib.request.urlopen(endpoint, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
