"""`send_webhook_message` · server: follows fireflyiii.webhook_messages (Firefly III 6.7.9). Each message that waits is
POSTed to its webhook's URL, signed with the webhook's secret, as the app's sender does
(app/Services/Webhook/StandardWebhookSender.php#send, app/Generator/Webhook/Sha3SignatureGenerator.php#generate);
a failed try adds a webhook_attempts row and leaves the message errored, as the app does.

Which messages wait (PENDING), from app/Listeners/Model/Webhook/SendsWebhookMessages.php#handle: sent false, at most two
attempts so far (a message gets three tries), and the configuration allow_webhooks true. That switch is off in a new
install (ALLOW_WEBHOOKS defaults to false), so by default no message is sent, as in the app.

The request, as the app makes it: the message's JSON as PHP's json_encode writes it (_common.php_json), headers
Content-Type and Accept application/json, Signature `t=<unix time>,v1=<hex HMAC-SHA3-256 of "<t>.<body>" keyed with
the secret>`, User-Agent FireflyIII/6.7.9, and the two literal headers the app puts among its headers (connect_timeout,
timeout), no redirects. A 2xx or 3xx answer is sent; a 4xx or 5xx answer or no answer is a failed try. The URL check
of app/Rules/IsValidWebhookUrl.php: the scheme is one of the configuration valid_url_protocols, and the host resolves
to an IPv4 address that is 127.0.0.0/8 or not reserved; a URL that fails it, or a webhook that is gone, stops the
send with the message still marked sent and no attempt, as the app's uncaught exception leaves it. Every outcome also
deletes the sent messages older than 14 days (their attempts go with them), as each pass of the app's listener does.

Known differences. The app tries a failed message again at the next event that sends messages (a transaction write,
a cron run); this body makes a message's remaining tries at once, so the end state after three failures (errored,
three attempt rows) is the app's, reached sooner. The app sets no request timeout; this body waits 30 s. An attempt's
logs hold the Python error, not the PHP stack trace.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from _common import VERSION, now_local, php_json

PENDING = ("t.sent = false AND (SELECT count(*) FROM public.webhook_attempts a WHERE a.webhook_message_id = t.id "
           "AND a.deleted_at IS NULL) <= 2 AND (SELECT c.data FROM public.configuration c WHERE c.name = "
           "'allow_webhooks' AND c.deleted_at IS NULL ORDER BY c.id LIMIT 1) = 'true'")
TRIES = 3  # a message's tries in all (the listener's "at most two attempts so far")
TIMEOUT = 30  # seconds; the app sets none (known difference)
PROTOCOLS = "http,https,ftp,ftps,mailto,abacusfiiiapp"  # config/firefly.php valid_url_protocols


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # a 3xx answer is the answer (the app's allow_redirects false)


_OPENER = urllib.request.build_opener(_NoRedirect)


def signature(secret: str, body: str, at: int) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"{at}.{body}".encode("utf-8"), hashlib.sha3_256).hexdigest()
    return f"t={at},v1={mac}"


def url_allowed(url: str, protocols: str) -> bool:
    """IsValidWebhookUrl: a listed scheme, and a host whose IPv4 address is loopback or not reserved."""
    parts = urllib.parse.urlsplit(url)
    if not any(parts.scheme.startswith(p.strip()) for p in protocols.split(",") if p.strip()):
        return False
    try:
        address = ipaddress.ip_address(socket.gethostbyname(parts.hostname or ""))
    except (OSError, ValueError):
        return False
    return address in ipaddress.ip_network("127.0.0.0/8") or not address.is_reserved


def post(url: str, body: str, secret: str) -> tuple[int | None, str]:
    """One try: (the status of a 2xx or 3xx answer, ""), or (None or the error status, the error)."""
    at = int(time.time())
    req = urllib.request.Request(url, data=body.encode("utf-8"), method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json", "Signature": signature(secret, body, at),
        "User-Agent": f"FireflyIII/{VERSION}", "connect_timeout": "3.14", "timeout": "10"})
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return e.code, ""
        return -e.code, f"{type(e).__name__}: HTTP {e.code} {e.reason}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return None, f"{type(e).__name__}: {getattr(e, 'reason', e)}"


def _config(db: Any, name: str, default: str) -> str:
    rows = db.query(f"SELECT data FROM {db.base}.configuration WHERE name = %s AND deleted_at IS NULL ORDER BY id "
                    "LIMIT 1", [name])
    if not rows:
        return default
    try:
        return str(json.loads(rows[0]["data"]))
    except ValueError:
        return rows[0]["data"]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    now = now_local(db)
    cleanup = (f"DELETE FROM {db.base}.webhook_messages WHERE sent AND created_at < %s", [now - dt.timedelta(days=14)])
    hooks = db.query(f"SELECT url, secret, deleted_at FROM {db.base}.webhooks WHERE id = %s", [row["webhook_id"]])
    protocols = _config(db, "valid_url_protocols", PROTOCOLS)
    if not hooks or hooks[0]["deleted_at"] is not None or not url_allowed(hooks[0]["url"] or "", protocols):
        return {"columns": {"sent": True, "updated_at": now}, "also": [cleanup]}  # the app's exception leaves this
    hook = hooks[0]
    [done] = db.query(f"SELECT count(*) AS n FROM {db.base}.webhook_attempts WHERE webhook_message_id = %s "
                      "AND deleted_at IS NULL", [row["id"]])
    message = json.loads(row["message"]) if isinstance(row["message"], str) else row["message"]
    body = php_json(message)
    attempts = []
    for _ in range(max(0, TRIES - done["n"])):
        status, error = post(hook["url"], body, hook["secret"] or "")
        if status is not None and status > 0:
            return {"columns": {"sent": True, "updated_at": now}, "also": [*attempts, cleanup]}
        attempts.append((f"INSERT INTO {db.base}.webhook_attempts (created_at, updated_at, webhook_message_id, "
                         "status_code, logs, response) VALUES (%s, %s, %s, %s, %s, NULL)",
                         [now, now, row["id"], -status if status else 0, error]))
    return {"columns": {"errored": True, "sent": False, "updated_at": now}, "also": [*attempts, cleanup]}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    """Every try of run failed in this code (not the POST, whose failure run records): the message is left as the app's
    exception leaves it, sent and without an attempt."""
    return {"sent": True}
