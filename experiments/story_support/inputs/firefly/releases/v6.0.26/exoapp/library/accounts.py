"""Account logic of Firefly III v6.0.26 over stored rows.

Rows are plain dicts in their stored form:

* account: ``{'id': int, 'name': str, 'iban': str|None, 'type': str (firefly.account_types.type),
  'active': 0|1, 'order': int, 'deleted_at': str|None}``
* account meta: ``{'account_id': int, 'key': str, 'value': str}`` (firefly.account_meta; the
  app's columns ``name`` and ``data``) where ``value`` is the JSON-encoded value as stored
  (``'"EUR"'``, ``'"12"'``).

Standard library only.
"""

import json
import re
import unicodedata

from money import bcadd, bcsub, bccomp, positive, negative

ASSET = "Asset account"
CASH = "Cash account"
DEBT = "Debt"
EXPENSE = "Expense account"
INITIAL_BALANCE = "Initial balance account"
LIABILITY_CREDIT = "Liability credit account"
LOAN = "Loan"
MORTGAGE = "Mortgage"
RECONCILIATION = "Reconciliation account"
REVENUE = "Revenue account"
CREDITCARD = "Credit card"
DEFAULT = "Default account"
IMPORT = "Import account"

VALID_LIABILITIES = [DEBT, LOAN, MORTGAGE]

# config/firefly.php#source_dests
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
        ASSET: [INITIAL_BALANCE], LOAN: [INITIAL_BALANCE], DEBT: [INITIAL_BALANCE], MORTGAGE: [INITIAL_BALANCE],
        INITIAL_BALANCE: [ASSET, LOAN, DEBT, MORTGAGE],
    },
    "Reconciliation": {RECONCILIATION: [ASSET], ASSET: [RECONCILIATION]},
    "Liability credit": {
        LOAN: [LIABILITY_CREDIT], DEBT: [LIABILITY_CREDIT], MORTGAGE: [LIABILITY_CREDIT],
        LIABILITY_CREDIT: [LOAN, DEBT, MORTGAGE],
    },
}

# config/firefly.php#expected_source_types
EXPECTED_TYPES = {
    "source": {
        "Withdrawal": [ASSET, LOAN, DEBT, MORTGAGE],
        "Deposit": [LOAN, DEBT, MORTGAGE, REVENUE, CASH],
        "Transfer": [ASSET, LOAN, DEBT, MORTGAGE],
        "Opening balance": [INITIAL_BALANCE, ASSET, LOAN, DEBT, MORTGAGE],
        "Reconciliation": [RECONCILIATION, ASSET],
        "Liability credit": [LIABILITY_CREDIT, LOAN, DEBT, MORTGAGE],
        "none": [ASSET, EXPENSE, REVENUE, LOAN, DEBT, MORTGAGE],
    },
    "destination": {
        "Withdrawal": [LOAN, DEBT, MORTGAGE, EXPENSE, CASH],
        "Deposit": [ASSET, LOAN, DEBT, MORTGAGE],
        "Transfer": [ASSET, LOAN, DEBT, MORTGAGE],
        "Opening balance": [INITIAL_BALANCE, ASSET, LOAN, DEBT, MORTGAGE],
        "Reconciliation": [RECONCILIATION, ASSET],
        "Liability credit": [LIABILITY_CREDIT, LOAN, DEBT, MORTGAGE],
    },
}

# config/firefly.php#dynamic_creation_allowed
DYNAMIC_CREATION_ALLOWED = [EXPENSE, REVENUE, INITIAL_BALANCE, RECONCILIATION, LIABILITY_CREDIT]

# config/firefly.php#valid_currency_account_types
VALID_CURRENCY_ACCOUNT_TYPES = [ASSET, LOAN, DEBT, MORTGAGE, CASH, INITIAL_BALANCE, LIABILITY_CREDIT, RECONCILIATION]

_SPACES = [chr(c) for c in list(range(0x01, 0x09)) + list(range(0x0E, 0x20))] + [
    "\x7f", " ", " ", "᠎", " ", " ", " ", " ", " ",
    " ", " ", " ", " ", " ", " ", "​", " ", "　", "﻿",
]


def _meta(meta, account_id: int, name: str):
    """Decoded meta value of an account (``getMetaValue``: case-insensitive name, single row)."""
    found = [m for m in meta if m["account_id"] == account_id and m["key"].lower() == name.lower()]
    if len(found) != 1:
        return None
    try:
        value = json.loads(found[0]["value"])
    except (ValueError, TypeError):
        value = found[0]["value"]
    return None if value is None else str(value)


def filter_spaces(value: str) -> str:
    """Remove control characters and exotic spaces, as ``Steam::filterSpaces`` (used on stored IBANs).

    Basis: ``app/Support/Steam.php#filterSpaces``.
    """
    out = value
    for ch in _SPACES + [" "]:
        out = out.replace(ch, "")
    return out


def validate_iban(value) -> bool:
    """IBAN check of ``FireflyValidator::validateIban``.

    Strings shorter than 6 chars fail; spaces, control characters, '-' and '?' are
    removed, the rest upper-cased and transliterated to ASCII; the first four
    chars move to the end, letters become 10..35, and the number mod 97 must be 1.
    Basis: ``app/Validation/FireflyValidator.php#validateIban``.
    """
    if not isinstance(value, str) or len(value) < 6:
        return False
    v = value
    for ch in [" ", "-", "?"] + _SPACES:
        v = v.replace(ch, "")
    v = v.upper()
    v = unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode("ascii")
    moved = v[4:] + v[:4]
    digits = "".join(str(ord(c) - 55) if "A" <= c <= "Z" else c for c in moved).strip()
    if digits == "" or not digits.isdigit():
        return False
    return int(digits) % 97 == 1


def validate_bic(value) -> bool:
    """BIC check: 6 letters, 2 alphanumerics, optional 3 alphanumerics (case-insensitive).

    Basis: ``app/Validation/FireflyValidator.php#validateBic``.
    """
    return bool(re.fullmatch(r"[a-z]{6}[0-9a-z]{2}([0-9a-z]{3})?", str(value), re.IGNORECASE))


def allowed_pair(transaction_type: str, source_type: str, destination_type: str) -> bool:
    """Whether a journal of this type may go from an account of ``source_type`` to one of ``destination_type``.

    Uses ``config/firefly.php#source_dests`` exactly as the account validator does
    (the destination list is looked up under the source's type).
    Basis: ``app/Validation/AccountValidator.php#validateDestination``; ``app/Validation/Account/*Validation.php``.
    """
    return destination_type in SOURCE_DESTS.get(transaction_type, {}).get(source_type, [])


def expected_types(direction: str, transaction_type: str) -> list:
    """Account types a source/destination of a journal may have, in order of preference.

    Basis: ``config/firefly.php#expected_source_types``.
    """
    return list(EXPECTED_TYPES[direction].get(transaction_type, []))


def creatable_type(types: list):
    """First type in ``types`` the app may create on the fly, or None.

    Basis: ``app/Services/Internal/Support/JournalServiceTrait.php#getCreatableType``; ``config/firefly.php#dynamic_creation_allowed``.
    """
    for t in types:
        if t in DYNAMIC_CREATION_ALLOWED:
            return t
    return None


def account_currency_id(account_type: str, meta_currency_id):
    """The account's currency id, or None (then the user default applies).

    Only types in ``valid_currency_account_types`` have one; it is the integer of
    meta ``currency_id`` when > 0. Basis: ``app/Repositories/Account/AccountRepository.php#getAccountCurrency``.
    """
    if account_type not in VALID_CURRENCY_ACCOUNT_TYPES:
        return None
    try:
        cid = int(meta_currency_id)
    except (TypeError, ValueError):
        return None
    return cid if cid > 0 else None


def resolve_account(accounts: list, account_meta: list, transaction_type: str, direction: str, given: dict) -> dict:
    """Find or plan the source/destination account of a new journal, as ``JournalServiceTrait::getAccount``.

    ``given`` holds ``id``, ``name``, ``iban``, ``number``, ``bic``, ``currency_id`` (any may be None).
    Search order over the user's live accounts of the expected types
    (``expected_types``): by id; by IBAN (preferred type first, then any expected);
    by account number (active accounts only, meta ``account_number``); by name
    (preferred type first). When a name hit has an IBAN but the given IBAN found
    nothing, the name search is redone with ``"<name> (<iban>)"``. When nothing is
    found but an id of an account of another type was given, a new account of the
    creatable type is planned with that account's name and IBAN. Otherwise a new
    account of the creatable type is planned (name falls back to IBAN, then number;
    no name → nothing); an asset account is never created. Finally, with no name
    and Cash allowed, the user's "Cash account" is used (made when missing).

    Returns ``{'use': account_id}``, ``{'create': {...type, name, iban, bic, number, currency_id}}``,
    ``{'cash': True}`` or ``{'none': True}``; raises ``ValueError`` when an asset account would be created.
    Basis: ``app/Services/Internal/Support/JournalServiceTrait.php#getAccount``; ``#findAccountById``;
    ``#findAccountByIban``; ``#findAccountByNumber``; ``#findAccountByName``; ``#createAccount``; ``#getCashAccount``;
    ``app/Repositories/Account/AccountRepository.php#findByName``; ``#findByIbanNull``; ``#findByAccountNumber``.
    """
    types = expected_types(direction, transaction_type)
    live = [a for a in accounts if not a.get("deleted_at")]

    def by_id(aid, allowed):
        if aid is None:
            return None
        for a in live:
            if a["id"] == int(aid) and (a["type"] in allowed or len(allowed) == 0):
                return a
        return None

    def by_iban(iban, allowed):
        if not iban:
            return None
        for group in ([allowed[0]], allowed):
            for a in live:
                if a.get("iban") and a["iban"] == iban and a["type"] in group:
                    return a
        return None

    def by_number(number, allowed):
        if not number:
            return None
        encoded = json.dumps(str(number))
        for group in ([allowed[0]], allowed):
            for a in live:
                if not a.get("active", 1) or a["type"] not in group:
                    continue
                for m in account_meta:
                    if m["account_id"] == a["id"] and m["key"] == "account_number" and m["value"] == encoded:
                        return a
        return None

    def by_name(name, allowed):
        if not name:
            return None
        for group in ([allowed[0]], allowed):
            for a in live:
                if a["name"] == name and a["type"] in group:
                    return a
        return None

    data = dict(given)
    result = by_id(data.get("id"), types)
    result = result or by_iban(data.get("iban"), types)
    iban_result = result
    result = result or by_number(data.get("number"), types)
    number_result = result
    result = result or by_name(data.get("name"), types)
    name_result = result
    if name_result is not None and number_result is None and iban_result is None and data.get("iban") and name_result.get("iban"):
        data["name"] = f"{data.get('name')} ({data['iban']})"
        result = by_name(data["name"], types)
    if result is not None:
        return {"use": result["id"]}

    ctype = creatable_type(types)
    if data.get("id") is not None and ctype is not None:
        temp = by_id(data["id"], [])
        if temp is not None:
            return {"create": {"type": ctype, "name": temp["name"], "iban": temp.get("iban"), "bic": None,
                               "number": None, "currency_id": data.get("currency_id")}}
    if ctype is not None:
        if ctype == ASSET:
            raise ValueError("Cannot create asset account")
        name = data.get("name") or ""
        if name == "" and data.get("iban"):
            name = data["iban"]
        if name == "" and data.get("number"):
            name = str(data["number"])
        if name != "":
            return {"create": {"type": ctype, "name": name, "iban": data.get("iban"), "bic": data.get("bic"),
                               "number": data.get("number"), "currency_id": data.get("currency_id")}}
    if (data.get("name") or "") == "" and CASH in types:
        return {"cash": True}
    return {"none": True}


def reset_account_order(accounts: list) -> dict:
    """New ``order`` values written by ``AccountRepository::resetAccountOrder``.

    For the asset set (Default, Asset) and the liability set (Loan, Debt, Credit
    card, Mortgage), live accounts sorted by order, then active first, then name
    are numbered 1..n counting active accounts only; inactive accounts are skipped
    and keep their stored order (the code sets 0 in memory but never saves it).
    Returns ``{account_id: new_order}`` for the rows whose order changes.
    Basis: ``app/Repositories/Account/AccountRepository.php#resetAccountOrder``; ``#getAccountsByType``.
    """
    changes = {}
    for group in ([DEFAULT, ASSET], [LOAN, DEBT, CREDITCARD, MORTGAGE]):
        rows = [a for a in accounts if a["type"] in group and not a.get("deleted_at")]
        rows.sort(key=lambda a: (int(a.get("order") or 0), -int(bool(a.get("active", 1))), a["name"]))
        index = 1
        for a in rows:
            if not a.get("active", 1):
                continue
            if index != int(a.get("order") or 0):
                changes[a["id"]] = index
            index += 1
    return changes


def recalculate_liability_debt(account: dict, meta: dict, opening_amount, transactions: list) -> dict:
    """``start_of_debt`` and ``current_debt`` of a Loan/Debt/Mortgage, as ``CreditRecalculateService``.

    ``meta``: the account's decoded meta (``liability_direction``, ``currency_id``).
    ``opening_amount``: amount of the account's own transaction in its first
    Opening balance / Liability credit journal, or None.
    ``transactions``: the account's live transactions ordered by journal date,
    each ``{'account_id', 'amount', 'foreign_amount', 'foreign_currency_id', 'type'
    (journal type), 'source_account_id', 'destination_account_id'}``.

    start = opening amount or '0'; left = positive(start). Each transaction (skipped
    when the direction is empty or the type is Liability credit / Opening balance)
    uses its foreign amount when its foreign currency is the account's currency,
    then: credit direction — withdrawal into the account +; withdrawal out of it −;
    deposit out of it −; deposit into it +; transfer into it +; debit direction —
    withdrawal into it −; deposit out of it +; every other withdrawal/deposit/transfer
    adds −|amount|. Returns ``{'start_of_debt': start, 'current_debt': left}``.
    Basis: ``app/Services/Internal/Support/CreditRecalculateService.php#processWorkAccount``; ``#processTransaction``.
    """
    start = opening_amount if opening_amount is not None else "0"
    left = positive(start)
    direction = str(meta.get("liability_direction") or "")
    currency_id = account_currency_id(account["type"], meta.get("currency_id"))
    for tr in transactions:
        if direction == "":
            continue
        ttype = tr["type"]
        if ttype in ("Liability credit", "Opening balance"):
            continue
        used = tr["amount"]
        if tr.get("foreign_currency_id") is not None and currency_id is not None and int(tr["foreign_currency_id"]) == currency_id:
            used = tr.get("foreign_amount")
        aid = account["id"]
        if ttype == "Withdrawal" and aid == tr["account_id"] and bccomp(used, "0") == 1 and direction == "credit":
            left = bcadd(left, positive(used))
            continue
        if ttype == "Withdrawal" and aid == tr["source_account_id"] and bccomp(used, "0") == -1 and direction == "credit":
            left = bcsub(left, positive(used))
            continue
        if ttype == "Deposit" and aid == tr["account_id"] and bccomp(used, "0") == -1 and direction == "credit":
            left = bcsub(left, positive(used))
            continue
        if ttype == "Deposit" and aid == tr["destination_account_id"] and bccomp(used, "0") == 1 and direction == "credit":
            left = bcadd(left, positive(used))
            continue
        if ttype == "Transfer" and aid == tr["destination_account_id"] and bccomp(used, "0") == 1 and direction == "credit":
            left = bcadd(left, positive(used))
            continue
        if ttype == "Withdrawal" and aid == tr["account_id"] and bccomp(used, "0") == 1 and direction == "debit":
            left = bcsub(left, positive(used))
            continue
        if ttype == "Deposit" and aid == tr["account_id"] and bccomp(used, "0") == -1 and direction == "debit":
            left = bcadd(left, positive(used))
            continue
        if ttype in ("Withdrawal", "Deposit", "Transfer"):
            left = bcadd(left, negative(used))
    return {"start_of_debt": start, "current_debt": left}


def meta_value(account_meta: list, account_id: int, name: str):
    """Decoded meta value of one account, as ``AccountRepository::getMetaValue`` (None when absent or ambiguous)."""
    return _meta(account_meta, account_id, name)
