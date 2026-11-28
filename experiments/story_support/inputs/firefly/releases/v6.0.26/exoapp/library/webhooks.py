"""Webhook messages of Firefly III v6.0.26: building, signing, choosing and sending.

Standard library only (``urllib``, ``hmac``, ``hashlib``, ``uuid``).
"""

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import uuid as _uuid

TRIGGERS = {100: "STORE_TRANSACTION", 110: "UPDATE_TRANSACTION", 120: "DESTROY_TRANSACTION"}
RESPONSES = {200: "TRANSACTIONS", 210: "ACCOUNTS", 220: "NONE"}
DELIVERIES = {300: "JSON"}


def _php_json(value) -> str:
    """``json_encode`` defaults: compact, ``\\/`` for '/', ``\\uXXXX`` for non-ASCII."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).replace("/", "\\/")


def trigger_value(value) -> int:
    """Stored integer of a trigger/response/delivery given by name or number (unknown names → intval).

    Basis: ``app/Api/V1/Requests/Models/Webhook/CreateRequest.php#getData``; ``app/Models/Webhook.php#getTriggersForValidation``.
    """
    names = {v: k for d in (TRIGGERS, RESPONSES, DELIVERIES) for k, v in d.items()}
    if isinstance(value, str) and value in names:
        return names[value]
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def webhook_message(webhook: dict, user_id: int, content, uuid: str = None) -> dict:
    """Payload stored in ``webhook_messages.message`` for one group, as ``StandardMessageGenerator::generateMessage``.

    ``content``: for response 200 the API transformation of the group, for 210 the
    list of the API transformations of the distinct accounts of its transactions,
    for 220 an empty list. Returns ``{'uuid', 'user_id', 'trigger' (name),
    'response' (name), 'url', 'version': 'v0', 'content'}``; ``None`` for an
    unknown response code (the app skips the webhook).
    Basis: ``app/Generator/Webhook/StandardMessageGenerator.php#generateMessage``; ``#storeMessage``.
    """
    if int(webhook["response"]) not in RESPONSES:
        return None
    return {
        "uuid": uuid or str(_uuid.uuid4()),
        "user_id": user_id,
        "trigger": TRIGGERS.get(int(webhook["trigger"]), str(webhook["trigger"])),
        "response": RESPONSES[int(webhook["response"])],
        "url": webhook["url"],
        "version": "v0",
        "content": [] if int(webhook["response"]) == 220 else content,
    }


def sign_message(message: dict, secret: str, timestamp: int = None) -> str:
    """``Signature`` header: ``t=<unix time>,v1=<hex HMAC-SHA3-256 of "<t>.<json>" with the webhook secret>``.

    Basis: ``app/Helpers/Webhook/Sha3SignatureGenerator.php#generate``.
    """
    ts = int(time.time()) if timestamp is None else int(timestamp)
    payload = f"{ts}.{_php_json(message)}"
    digest = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha3_256).hexdigest()
    return f"t={ts},v1={digest}"


def messages_to_send(messages: list, attempt_counts: dict, limit: int = 5) -> list:
    """Messages sent after an event: unsent, at most 2 attempts, the first ``limit`` (5).

    The manual "submit" endpoint uses ``ready_messages`` instead.
    Basis: ``app/Handlers/Events/WebhookEventHandler.php#sendWebhookMessages``.
    """
    ready = [m for m in messages if not m.get("sent") and attempt_counts.get(m["id"], 0) <= 2]
    return ready[:limit]


def ready_messages(messages: list, attempt_counts: dict) -> list:
    """Messages of one webhook a manual submit sends: not sent, not errored, ≤ 2 attempts, first 3.

    Basis: ``app/Repositories/Webhook/WebhookRepository.php#getReadyMessages``.
    """
    ready = [m for m in messages if not m.get("sent") and not m.get("errored") and attempt_counts.get(m["id"], 0) <= 2]
    return ready[:3]


def send_webhook_message(url: str, message: dict, secret: str, version: str = "6.0.26") -> dict:
    """POST the message as JSON to the webhook URL (effect outside the app).

    Headers: Content-Type/Accept application/json, ``Signature`` (``sign_message``),
    User-Agent ``FireflyIII/<version>``; 10 s timeout. Returns
    ``{'sent': bool, 'errored': bool, 'attempt': None | {'status_code', 'logs'}}`` — the
    message's new flags and the attempt row to store on failure (status 0 when no
    response). Basis: ``app/Services/Webhook/StandardWebhookSender.php#send``.
    """
    try:
        body = _php_json(message).encode("utf-8")
        signature = sign_message(message, secret)
    except (TypeError, ValueError) as exc:
        return {"sent": False, "errored": True, "attempt": {"status_code": 0, "logs": f"Json error: {exc}"}}
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "Signature": signature, "User-Agent": f"FireflyIII/{version}",
    })
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        return {"sent": True, "errored": False, "attempt": None}
    except urllib.error.HTTPError as exc:
        return {"sent": False, "errored": True, "attempt": {"status_code": exc.code, "logs": str(exc)}}
    except (urllib.error.URLError, OSError) as exc:
        return {"sent": False, "errored": True, "attempt": {"status_code": 0, "logs": str(exc)}}
