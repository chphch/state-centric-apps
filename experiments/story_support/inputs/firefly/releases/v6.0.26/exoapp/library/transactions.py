"""Journal assembly of Firefly III v6.0.26 over stored values.

Standard library only.
"""

import hashlib
import json

from money import negative, positive, bccomp


def _php_json(value) -> str:
    """``json_encode`` with PHP's defaults: no spaces, ``\\/`` for '/', ``\\uXXXX`` for non-ASCII."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).replace("/", "\\/")


def import_hash_v2(split: dict) -> str:
    """sha256 hex of the split as the API request builds it, without ``import_hash_v2`` and ``original_source``.

    ``split`` must hold the keys in the order of
    ``app/Api/V1/Requests/Models/Transaction/StoreRequest.php#getTransactionData`` with the
    values PHP holds at that point (dates as Carbon JSON, i.e. ISO 8601 UTC with
    microseconds ``"2023-01-02T00:00:00.000000Z"``; NULL for missing fields). The hash
    is stored in journal_meta ``import_hash_v2`` and compared when the client asks
    ``error_if_duplicate_hash``.
    Basis: ``app/Factory/TransactionJournalFactory.php#hashArray``; ``#errorIfDuplicate``.
    """
    data = {k: v for k, v in split.items() if k not in ("import_hash_v2", "original_source")}
    return hashlib.sha256(_php_json(data).encode("utf-8")).hexdigest()


def journal_currency(transaction_type: str, submitted_currency_id, source_currency_id, destination_currency_id, default_currency_id: int) -> int:
    """Currency of a new journal, as ``TransactionJournalFactory::getCurrencyByAccount``.

    The account that decides is the destination for deposits and the source for
    all other types. Its currency (account meta ``currency_id``, see
    ``accounts.account_currency_id``) wins over the submitted currency; with
    neither, the user's default currency is used.
    Basis: ``app/Factory/TransactionJournalFactory.php#getCurrencyByAccount``; ``#getCurrency``.
    """
    account_currency = destination_currency_id if transaction_type == "Deposit" else source_currency_id
    if account_currency is None and submitted_currency_id is None:
        return default_currency_id
    return account_currency if account_currency is not None else submitted_currency_id


def foreign_currency(transaction_type: str, currency_id: int, submitted_foreign_id, destination_currency_id, default_currency_id: int):
    """Foreign currency of a new journal, as ``compareCurrencies`` + ``getForeignByAccount``.

    A submitted foreign currency equal to the journal currency is dropped. For
    transfers the destination account's currency is used, else the remaining
    foreign currency, else the user's default currency.
    Basis: ``app/Factory/TransactionJournalFactory.php#compareCurrencies``; ``#getForeignByAccount``.
    """
    foreign = submitted_foreign_id
    if foreign is not None and int(foreign) == int(currency_id):
        foreign = None
    if transaction_type == "Transfer":
        if destination_currency_id is None and foreign is None:
            return default_currency_id
        return destination_currency_id if destination_currency_id is not None else foreign
    return foreign


def _cut_bytes(text: str, limit: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    return raw[:limit].decode("utf-8", errors="ignore")


def journal_description(description) -> str:
    """Stored journal description: '' or NULL becomes ``(empty description)``; cut to 1000 bytes.

    PHP ``substr`` cuts bytes (first to 1024, then to 1000).
    Basis: ``app/Factory/TransactionJournalFactory.php#getDescription``; ``#createJournal``.
    """
    text = "" if description is None else str(description)
    if text == "":
        text = "(empty description)"
    return _cut_bytes(_cut_bytes(text, 1024), 1000)


def group_title(title):
    """Stored group title: '' becomes NULL, otherwise cut to 1000 bytes.

    Basis: ``app/Factory/TransactionGroupFactory.php#create``.
    """
    if title is None or title == "":
        return None
    return _cut_bytes(str(title), 1000)


def split_transactions(amount: str, foreign_amount, currency_id: int, foreign_currency_id):
    """The two transaction rows of a journal: (source, destination).

    Source amount = negative(amount), destination = positive(amount); the foreign
    amount (same signs) and foreign currency are kept only when the foreign
    currency is set, differs from the currency and the foreign amount is not
    NULL/''. Returns dicts with ``amount``, ``foreign_amount``, ``transaction_currency_id``,
    ``foreign_currency_id``, ``identifier`` 0, ``description`` None.
    Basis: ``app/Factory/TransactionFactory.php#createNegative``; ``#createPositive``; ``#create``.
    """
    fa = None if foreign_amount in (None, "") else str(foreign_amount)
    keep_foreign = foreign_currency_id is not None and fa is not None and int(foreign_currency_id) != int(currency_id)
    source = {
        "amount": negative(str(amount)), "transaction_currency_id": currency_id,
        "foreign_amount": negative(fa) if keep_foreign else None,
        "foreign_currency_id": foreign_currency_id if keep_foreign else None,
        "identifier": 0, "description": None,
    }
    destination = {
        "amount": positive(str(amount)), "transaction_currency_id": currency_id,
        "foreign_amount": positive(fa) if keep_foreign else None,
        "foreign_currency_id": foreign_currency_id if keep_foreign else None,
        "identifier": 0, "description": None,
    }
    return source, destination


def amount_is_valid_for_update(amount) -> bool:
    """Whether a sent amount changes a journal: not '' and not zero.

    Basis: ``app/Services/Internal/Support/JournalServiceTrait.php#getAmount``; ``app/Services/Internal/Update/JournalUpdateService.php#updateAmount``.
    """
    if amount is None or str(amount) == "":
        return False
    return bccomp("0", str(amount)) != 0


def unify_split_accounts(journals: list) -> list:
    """Account corrections after a split group is changed, as ``UpdatedGroupEventHandler::unifyAccounts``.

    ``journals``: dicts ``{'id', 'date', 'order', 'description', 'type', 'source_account_id',
    'destination_account_id'}`` of one group. With one journal nothing changes. The
    first journal is the one with the latest date, then lowest order, then highest
    id, then highest description. Withdrawals and transfers get the first's source
    account on all source sides; deposits and transfers its destination on all
    destination sides. Returns the corrected list.
    Basis: ``app/Handlers/Events/UpdatedGroupEventHandler.php#unifyAccounts``.
    """
    if len(journals) <= 1:
        return [dict(j) for j in journals]
    ordered = sorted(journals, key=lambda j: (j["date"], -int(j.get("order") or 0), j["id"], j.get("description") or ""), reverse=True)
    # reverse=True gives date DESC, order ASC (via negation), id DESC, description DESC
    first = ordered[0]
    out = []
    for j in journals:
        k = dict(j)
        if first["type"] in ("Transfer", "Withdrawal"):
            k["source_account_id"] = first["source_account_id"]
        if first["type"] in ("Transfer", "Deposit"):
            k["destination_account_id"] = first["destination_account_id"]
        out.append(k)
    return out
