"""Money computations of Firefly III v6.7.9.

Amounts are passed and returned in their stored form: decimal text (DECIMAL(32,12) columns,
e.g. '12.340000000000'). Arithmetic uses decimal.Decimal like the app uses bcmath.
"""

from __future__ import annotations

import datetime as _dt
from decimal import Decimal, ROUND_DOWN, getcontext
from typing import Iterable, Mapping, Optional

getcontext().prec = 60

__all__ = [
    "BIG_AMOUNT",
    "amount_check",
    "positive",
    "negative",
    "bcround",
    "exchange_rate",
    "convert_amount",
    "primary_amount",
    "account_balance",
    "running_balances",
    "liability_debt",
]

# app/Support/Validation/ValidatesAmountsTrait.php#BIG_AMOUNT
BIG_AMOUNT = Decimal("10019092020")


def _dec(value) -> Decimal:
    if value is None or str(value).strip() == "":
        return Decimal("0")
    return Decimal(str(value))


def _text(value: Decimal) -> str:
    return format(value, "f")


def amount_check(value: str, kind: str) -> Optional[str]:
    """Return None when value passes the app's amount rule, else the failure key.

    kind = 'positive' (app/Rules/IsValidPositiveAmount.php): non-empty, numeric, no 'E', > 0, < BIG_AMOUNT.
    kind = 'zero_or_more' (app/Rules/IsValidZeroOrMoreAmount.php): same with >= 0.
    kind = 'any' (app/Rules/IsValidAmount.php): numeric, no 'E', > -BIG_AMOUNT and < BIG_AMOUNT.
    Failure keys: 'filled', 'numeric', 'scientific_notation', 'more_than_zero', 'zero_or_more', 'lte', 'gte'.
    """
    text = "" if value is None else str(value)
    if text == "":
        return "filled"
    try:
        number = Decimal(text)
    except Exception:  # noqa: BLE001 - mirrors is_numeric() failing
        return "numeric"
    if not number.is_finite():
        return "numeric"
    if "E" in text.upper():
        return "scientific_notation"
    if kind == "positive" and number <= 0:
        return "more_than_zero"
    if kind == "zero_or_more" and number < 0:
        return "zero_or_more"
    if kind == "any" and number <= -BIG_AMOUNT:
        return "gte"
    if number >= BIG_AMOUNT:
        return "lte"
    return None


def positive(amount: str) -> str:
    """Absolute value; '' -> '0'. Basis: app/Support/Steam.php#positive."""
    if amount == "":
        return "0"
    number = _dec(amount)
    return _text(-number if number < 0 else number)


def negative(amount: str) -> str:
    """Negative of the absolute value; '' -> '0'. Basis: app/Support/Steam.php#negative."""
    if amount == "":
        return "0"
    number = _dec(amount)
    return _text(-number if number > 0 else number)


def bcround(number: Optional[str], precision: int = 0) -> str:
    """Round half away from zero by adding/subtracting 0.5 ulp and truncating.

    Basis: app/Support/Steam.php#bcround (bcadd(number, '0.<zeros>5', precision) for positives,
    bcsub for negatives; numbers without '.' are returned unchanged; None/'' -> '0').
    """
    if number is None or str(number).strip() == "":
        return "0"
    text = str(number)
    if "e" in text.lower():
        text = "%.12f" % float(text)
    if "." not in text:
        return text
    half = Decimal("0." + "0" * precision + "5")
    value = Decimal(text)
    value = value + half if not text.startswith("-") else value - half
    quantum = Decimal(1).scaleb(-precision)
    return _text(value.quantize(quantum, rounding=ROUND_DOWN))


def _latest_rate(rates: Iterable[Mapping], from_id: int, to_id: int, date: str) -> Optional[Decimal]:
    best = None
    for row in rates:
        if row.get("deleted_at"):
            continue
        if int(row["from_currency_id"]) != from_id or int(row["to_currency_id"]) != to_id:
            continue
        if str(row["date"])[:10] > date:
            continue
        if best is None or str(row["date"])[:10] > str(best["date"])[:10]:
            best = row
    if best is None:
        return None
    rate = _dec(best["rate"])
    return None if rate == 0 else rate


def exchange_rate(rates: Iterable[Mapping], from_currency: Mapping, to_currency: Mapping, date: str,
                  euro_currency: Mapping, backup_rates: Mapping[str, str]) -> str:
    """Rate to convert from_currency into to_currency on date.

    rates: the user group's currency_exchange_rates rows (from_currency_id, to_currency_id, date, rate).
    *_currency: transaction_currencies rows (id, code). backup_rates: config/cer.php#rates (EUR -> code).
    Basis: app/Support/Http/Api/ExchangeRateConverter.php#getCurrencyRate/getRate/getFromDB/getEuroRate:
    same currency -> 1; latest rate on or before date from->to; else 1 / latest to->from; else via EUR:
    r(c->EUR) = DB c->EUR, else 1/DB EUR->c, else 1/backup[c], else 0; when either is 0 -> 1;
    else r(from->EUR) * (1 / r(to->EUR)). A found rate of 0 counts as missing.
    """
    day = str(date)[:10]
    if int(from_currency["id"]) == int(to_currency["id"]):
        return "1"
    rates = list(rates)
    direct = _latest_rate(rates, int(from_currency["id"]), int(to_currency["id"]), day)
    if direct is not None:
        return _text(direct)
    inverse = _latest_rate(rates, int(to_currency["id"]), int(from_currency["id"]), day)
    if inverse is not None:
        return _text(Decimal(1) / inverse)

    def euro_rate(currency: Mapping) -> Decimal:
        if int(currency["id"]) == int(euro_currency["id"]):
            return Decimal(1)
        found = _latest_rate(rates, int(currency["id"]), int(euro_currency["id"]), day)
        if found is not None:
            return found
        found = _latest_rate(rates, int(euro_currency["id"]), int(currency["id"]), day)
        if found is not None:
            return Decimal(1) / found
        backup = backup_rates.get(currency["code"])
        if backup is not None:
            return Decimal(1) / _dec(backup)
        return Decimal(0)

    first = euro_rate(from_currency)
    second = euro_rate(to_currency)
    if first == 0 or second == 0:
        return "1"
    return _text(first * (Decimal(1) / second))


def convert_amount(amount: str, rate: str, to_decimal_places: int) -> str:
    """amount * rate rounded to the target currency's decimal places.

    Basis: app/Support/Http/Api/ExchangeRateConverter.php#convert (Steam::bcround(bcmul(amount, rate), decimal_places)).
    """
    return bcround(_text(_dec(amount) * _dec(rate)), int(to_decimal_places))


def primary_amount(amount: Optional[str], currency: Optional[Mapping], primary: Mapping, convert_enabled: bool,
                   rate: Optional[str]) -> dict:
    """Value of a native_* column after a write, per ConvertsAmountToPrimaryAmount.

    Returns {'native': value-or-None, 'amount': amount-or-None, 'changed': bool} where 'changed' False
    means the app leaves the native column as it was.
    Basis: app/Handlers/ExchangeRate/ConvertsAmountToPrimaryAmount.php#convert: when the user does not
    convert (preference convert_to_primary and configuration enable_exchange_rates) the native column is
    set to NULL; no currency -> unchanged; same as primary -> unchanged; amount '' or 0 -> both the
    amount column and the native column are set to NULL; else native = convert(amount, rate).
    """
    if not convert_enabled:
        return {"native": None, "amount": amount, "changed": True}
    if currency is None:
        return {"native": None, "amount": amount, "changed": False}
    if int(currency["id"]) == int(primary["id"]):
        return {"native": None, "amount": amount, "changed": False}
    if amount is None or str(amount) == "" or _dec(amount) == 0:
        return {"native": None, "amount": None, "changed": True}
    return {"native": convert_amount(amount, rate or "1", int(primary["decimal_places"])),
            "amount": amount, "changed": True}


def account_balance(transactions: Iterable[Mapping], journals: Mapping[int, Mapping], account: Mapping,
                    account_currency_code: str, currency_codes: Mapping[int, str], at: str) -> str:
    """Balance of an account in its own currency at a moment.

    transactions: rows of transactions (account_id, transaction_journal_id, transaction_currency_id,
    amount, deleted_at); journals: id -> row (date 'Y-m-d H:i:s', deleted_at).
    Basis: app/Support/Steam.php#accountsBalancesOptimized (not converting): sum of amounts of
    non-deleted journals dated <= at, in the account's currency code, plus virtual_balance;
    when there are no sums for that code the result is just the virtual balance.
    """
    total = None
    for row in transactions:
        if int(row["account_id"]) != int(account["id"]):
            continue
        journal = journals.get(int(row["transaction_journal_id"]))
        if journal is None or journal.get("deleted_at"):
            continue
        if str(journal["date"]) > at:
            continue
        if currency_codes.get(int(row["transaction_currency_id"])) != account_currency_code:
            continue
        total = (total or Decimal(0)) + _dec(row["amount"])
    virtual = _dec(account.get("virtual_balance"))
    return _text((total or Decimal(0)) + virtual)


def running_balances(rows: Iterable[Mapping], start_balance: str = "0") -> list:
    """balance_before/balance_after for one account and currency.

    rows: dicts with id, date, order, journal_id, description, amount for the account's transactions
    in one currency (non-deleted). Basis: app/Support/Models/AccountBalanceCalculator.php#optimizedCalculation:
    order by journal date asc, journal order desc, journal id asc, description asc, amount asc;
    before = previous after (start_balance for the first), after = before + amount.
    Returns [{'id', 'balance_before', 'balance_after'}] in that order.
    """
    ordered = sorted(
        rows,
        key=lambda r: (str(r["date"]), -int(r.get("order", 0)), int(r["journal_id"]),
                       str(r.get("description", "")), _dec(r["amount"])),
    )
    out = []
    before = _dec(start_balance)
    for row in ordered:
        after = before + _dec(row["amount"])
        out.append({"id": row["id"], "balance_before": _text(before), "balance_after": _text(after)})
        before = after
    return out


def liability_debt(account_id: int, direction: str, opening_amount: Optional[str], rows: Iterable[Mapping],
                   account_currency_id: int) -> dict:
    """start_of_debt and current_debt account_meta values of a liability.

    rows: the account's transactions joined to their journal, ordered by journal date ascending, each
    {'account_id', 'type' (transaction_types.type), 'amount', 'foreign_amount', 'foreign_currency_id'}.
    opening_amount: amount of the account's own transaction in its opening balance or liability credit journal.
    Basis: app/Services/Internal/Support/CreditRecalculateService.php#processWorkAccount/processTransaction:
    left = |opening|; skip when direction '' or type is Liability credit / Opening balance; used amount
    = foreign amount when the foreign currency is the account currency; credit: withdrawal in (+) adds,
    withdrawal out (-) subtracts, deposit out subtracts, deposit in adds, transfer in adds; debit:
    withdrawal in subtracts, deposit out adds, withdrawal out adds, transfer in subtracts, transfer out adds;
    any other withdrawal/deposit/transfer adds the negative amount.
    """
    start = opening_amount if opening_amount is not None else "0"
    left = abs(_dec(start))
    for row in rows:
        kind = row["type"]
        if direction == "" or kind in ("Liability credit", "Opening balance"):
            continue
        used = _dec(row["amount"])
        if row.get("foreign_currency_id") is not None and int(row["foreign_currency_id"]) == int(account_currency_id):
            used = _dec(row.get("foreign_amount"))
        same = int(row["account_id"]) == int(account_id)
        mag = abs(used)
        positive_in = used > 0
        negative_out = used < 0
        if same and direction == "credit":
            if kind == "Withdrawal" and positive_in:
                left += mag
                continue
            if kind == "Withdrawal" and negative_out:
                left -= mag
                continue
            if kind == "Deposit" and negative_out:
                left -= mag
                continue
            if kind == "Deposit" and positive_in:
                left += mag
                continue
            if kind == "Transfer" and positive_in:
                left += mag
                continue
        if same and direction == "debit":
            if kind == "Withdrawal" and positive_in:
                left -= mag
                continue
            if kind == "Deposit" and negative_out:
                left += mag
                continue
            if kind == "Withdrawal" and negative_out:
                left += mag
                continue
            if kind == "Transfer" and positive_in:
                left -= mag
                continue
            if kind == "Transfer" and negative_out:
                left += mag
                continue
        if kind in ("Withdrawal", "Deposit", "Transfer"):
            left += -mag
    return {"start_of_debt": str(start), "current_debt": _text(left)}
