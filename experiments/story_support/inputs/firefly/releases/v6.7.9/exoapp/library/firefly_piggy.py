"""Piggy bank amounts of Firefly III v6.7.9. Amounts are decimal text as stored."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Mapping, Optional

__all__ = ["saved_amount", "piggy_exact_amount", "piggy_can_add", "left_on_account"]


def _dec(value) -> Decimal:
    return Decimal("0") if value is None or str(value) == "" else Decimal(str(value))


def saved_amount(links: Iterable[Mapping], account_id: Optional[int] = None) -> str:
    """Sum of account_piggy_bank.current_amount of a piggy bank (optionally of one account).

    Basis: app/Repositories/PiggyBank/PiggyBankRepository.php#getCurrentAmount.
    """
    total = Decimal(0)
    for row in links:
        if account_id is not None and int(row["account_id"]) != int(account_id):
            continue
        total += _dec(row.get("current_amount"))
    return format(total, "f")


def left_on_account(account_balance: str, links_on_account: Iterable[Mapping]) -> str:
    """Account balance minus what all its piggy banks hold on that account.

    Basis: app/Repositories/PiggyBank/PiggyBankRepository.php#leftOnAccount (balance from
    Steam::accountsBalancesOptimized at today end of day, see firefly_money.account_balance).
    """
    total = _dec(account_balance)
    for row in links_on_account:
        total -= _dec(row.get("current_amount"))
    return format(total, "f")


def piggy_can_add(target_amount: str, saved_total: str, left: str, amount: str) -> bool:
    """Whether amount may be added to a piggy bank on one account.

    Basis: app/Repositories/PiggyBank/ModifiesPiggyBanks.php#canAddAmount: max = left on account; when the
    target is not 0, max = min(left, target - saved); allowed when amount <= max.
    """
    maximum = _dec(left)
    if _dec(target_amount) != 0:
        left_to_save = _dec(target_amount) - _dec(saved_total)
        maximum = left_to_save if _dec(left) > left_to_save else _dec(left)
    return _dec(amount) <= maximum


def piggy_exact_amount(piggy: Mapping, links: Iterable[Mapping], source: Mapping, destination: Mapping,
                       source_account_currency_id: int, destination_account_currency_id: int) -> str:
    """Amount a transaction adds to (+) or removes from (-) a piggy bank it is linked to.

    piggy: piggy_banks row (target_amount). links: its account_piggy_bank rows. source/destination: the
    journal's negative and positive transactions rows (account_id, transaction_currency_id, amount,
    foreign_currency_id, foreign_amount). *_account_currency_id: account currency or the primary currency.
    Basis: app/Repositories/PiggyBank/PiggyBankRepository.php#getExactAmount: '+' when the destination
    account is linked, '-' when the source is; both linked -> '0'; amount from the source row's amount
    when its currency is that account currency, or its foreign amount when the foreign currency is;
    else '0'; positive amounts are capped to target - saved (no cap when target is 0); negative amounts
    are capped to -saved. A result of 0 creates no event (app/Factory/PiggyBankEventFactory.php#create).
    """
    links = list(links)
    linked = {int(r["account_id"]) for r in links}
    operator = None
    currency_id = None
    hits = 0
    for account_id in linked:
        if account_id == int(source["account_id"]):
            operator, currency_id = "negative", source_account_currency_id
            hits += 1
        if account_id == int(destination["account_id"]):
            operator, currency_id = "positive", destination_account_currency_id
            hits += 1
    if hits > 1 or operator is None:
        return "0"
    amount = None
    if int(source["transaction_currency_id"]) == int(currency_id):
        amount = abs(_dec(source["amount"]))
    if source.get("foreign_currency_id") is not None and int(source["foreign_currency_id"]) == int(currency_id):
        amount = abs(_dec(source.get("foreign_amount")))
    if amount is None:
        return "0"
    if operator == "negative":
        amount = -amount
    saved = _dec(saved_amount(links))
    room = _dec(piggy["target_amount"]) - saved
    if _dec(piggy["target_amount"]) == 0:
        room = abs(amount)
    if amount > 0 and room < amount:
        return format(room, "f")
    if amount < 0 and -saved > amount:
        return format(-saved, "f")
    return format(amount, "f")
