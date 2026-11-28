"""Checks of Firefly III v6.7.9 that a SQL rule cannot express directly.

Values are in their stored form (text as stored, JSON text for journal_meta.value).
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import unicodedata
from typing import Callable, Optional
from urllib.parse import urlparse

__all__ = [
    "SOURCE_DESTS",
    "iban_is_valid",
    "filter_spaces",
    "bic_is_valid",
    "account_pair_allowed",
    "journal_import_hash",
    "journal_meta_hash",
    "meta_json",
    "webhook_url_is_valid",
    "url_protocol_allowed",
]

ASSET, LOAN, DEBT, MORTGAGE = "Asset account", "Loan", "Debt", "Mortgage"
EXPENSE, REVENUE, CASH = "Expense account", "Revenue account", "Cash account"
INITIAL, RECON, LCREDIT = "Initial balance account", "Reconciliation account", "Liability credit account"

# config/firefly.php#source_dests: transaction type -> source account type -> allowed destination types.
SOURCE_DESTS = {
    "Withdrawal": {
        ASSET: [EXPENSE, LOAN, DEBT, MORTGAGE, CASH],
        LOAN: [EXPENSE, CASH], DEBT: [EXPENSE, CASH], MORTGAGE: [EXPENSE, CASH],
    },
    "Deposit": {
        REVENUE: [ASSET, LOAN, DEBT, MORTGAGE], CASH: [ASSET, LOAN, DEBT, MORTGAGE],
        LOAN: [ASSET], DEBT: [ASSET], MORTGAGE: [ASSET],
    },
    "Transfer": {
        ASSET: [ASSET],
        LOAN: [LOAN, DEBT, MORTGAGE], DEBT: [LOAN, DEBT, MORTGAGE], MORTGAGE: [LOAN, DEBT, MORTGAGE],
    },
    "Opening balance": {
        ASSET: [INITIAL], LOAN: [INITIAL], DEBT: [INITIAL], MORTGAGE: [INITIAL],
        INITIAL: [ASSET, LOAN, DEBT, MORTGAGE],
    },
    "Reconciliation": {RECON: [ASSET], ASSET: [RECON]},
    "Liability credit": {
        LOAN: [LCREDIT], DEBT: [LCREDIT], MORTGAGE: [LCREDIT],
        LCREDIT: [LOAN, DEBT, MORTGAGE],
    },
}

_IBAN_STRIP = (
    [" ", "-", "?", " ", " ", "᠎", " ", "　", "﻿", "\u007f"]
    + [chr(c) for c in range(0x01, 0x09)]
    + [chr(c) for c in range(0x0E, 0x20)]
    + [chr(c) for c in range(0x2000, 0x200C)]
)


def iban_is_valid(value: str) -> bool:
    """IBAN mod-97 check.

    Basis: app/Validation/FireflyValidator.php#validateIban: must be a string of length >= 6; spaces,
    control characters, '-' and '?' removed; upper-cased; transliterated to ASCII; first four characters
    moved to the end; letters A..Z replaced by 10..35; valid when the number mod 97 == 1.
    """
    if not isinstance(value, str) or len(value) < 6:
        return False
    for char in _IBAN_STRIP:
        value = value.replace(char, "")
    value = value.upper()
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    moved = (value[4:] + value[:4]).replace(" ", "")
    digits = "".join(str(ord(c) - 55) if "A" <= c <= "Z" else c for c in moved).strip()
    if digits == "" or not digits.isdigit():
        return False
    return int(digits) % 97 == 1


def filter_spaces(value: str) -> str:
    """Remove control characters and space-like characters (stored IBANs and account numbers).

    Basis: app/Support/Steam.php#filterSpaces (applied to accounts.iban on write,
    app/Services/Internal/Update/AccountUpdateService.php#updateAccount, and account_number meta,
    app/Factory/AccountMetaFactory.php#crud which also removes ' ', tab, CR, LF).
    """
    for char in _IBAN_STRIP:
        value = value.replace(char, "")
    return value


_BIC = re.compile(r"^[a-z]{6}[0-9a-z]{2}([0-9a-z]{3})?\Z", re.IGNORECASE)


def bic_is_valid(value: str) -> bool:
    """Basis: app/Validation/FireflyValidator.php#validateBic (length >= 8 and regex)."""
    return isinstance(value, str) and len(value) >= 8 and _BIC.match(value) is not None


def account_pair_allowed(transaction_type: str, source_type: str, destination_type: str) -> bool:
    """True when the source/destination account types are allowed for the journal type.

    Basis: config/firefly.php#source_dests used by app/Validation/Account/*Validation.php.
    """
    return destination_type in SOURCE_DESTS.get(transaction_type, {}).get(source_type, [])


def _php_json(value) -> str:
    # json_encode default flags: escape '/' and non-ASCII as \uXXXX, no spaces.
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    return text.replace("/", "\\/")


def journal_import_hash(split: dict) -> str:
    """sha256 stored in journal_meta 'import_hash_v2'.

    Basis: app/Factory/TransactionJournalFactory.php#hashArray: the submitted split array without the
    keys import_hash_v2, original_source and batch_submission, JSON-encoded (PHP json_encode, keys in
    submission order), hashed with sha256. Dates inside the split are Carbon objects in the app; pass them
    as the JSON form PHP gives them ({"date":"Y-m-d H:i:s.uuuuuu","timezone_type":3,"timezone":"..."}).
    """
    data = {k: v for k, v in split.items() if k not in ("import_hash_v2", "original_source", "batch_submission")}
    return hashlib.sha256(_php_json(data).encode("utf-8")).hexdigest()


def meta_json(value) -> str:
    """Stored form of journal_meta.value / account_meta.value (the app's column `data`): PHP json_encode of the value.

    Basis: app/Models/TransactionJournalMeta.php#data, app/Models/AccountMeta.php#data.
    """
    return _php_json(value)


def journal_meta_hash(data_json: str) -> str:
    """journal_meta.hash = sha256 of the stored JSON text. Basis: app/Models/TransactionJournalMeta.php#data."""
    return hashlib.sha256(data_json.encode("utf-8")).hexdigest()


def url_protocol_allowed(url: str, valid_protocols: str) -> bool:
    """Scheme starts with one of the comma-separated protocols (configuration valid_url_protocols).

    Basis: app/Rules/Webhook/IsValidWebhookUrl.php#validate (str_starts_with(scheme, part)).
    """
    scheme = urlparse(url).scheme
    return bool(scheme) and any(scheme.startswith(part) for part in valid_protocols.split(","))


def webhook_url_is_valid(url: str, valid_protocols: str,
                         resolve: Optional[Callable[[str], str]] = None) -> bool:
    """Webhook URL check done before a webhook is stored and before every send.

    Basis: app/Rules/Webhook/IsValidWebhookUrl.php: the host must parse; it is resolved with
    gethostbyname (an unresolvable name stays the name itself); an IPv4 in 127.0.0.0/8 passes at once;
    otherwise the resolved value must be an IP outside reserved ranges (FILTER_FLAG_NO_RES_RANGE) and
    the scheme must start with an allowed protocol. resolve defaults to socket.gethostbyname.
    """
    host = urlparse(url).hostname
    if not host:
        return False
    resolver = resolve or _gethostbyname
    resolved = resolver(host)
    try:
        address = ipaddress.ip_address(resolved)
    except ValueError:
        return False
    if address.version == 4 and address in ipaddress.ip_network("127.0.0.0/8"):
        return True
    if address.is_reserved or address.is_unspecified or address.is_loopback or address.is_link_local:
        return False
    if address.version == 4 and address in ipaddress.ip_network("240.0.0.0/4"):
        return False
    return url_protocol_allowed(url, valid_protocols)


def _gethostbyname(host: str) -> str:
    try:
        return socket.gethostbyname(host)
    except OSError:
        return host
