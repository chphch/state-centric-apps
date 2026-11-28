"""Piggy bank amount logic of Firefly III v6.0.26 over stored values.

Standard library only.
"""

from money import bcadd, bcsub, bcmul, bccomp, positive, negative


def piggy_exact_amount(piggy: dict, current_amount: str, source: dict, destination: dict,
                       account_currency_ids: dict, default_currency_id: int) -> str:
    """Signed change a journal makes to a piggy bank, as ``PiggyBankRepository::getExactAmount``.

    ``piggy``: ``{'account_id', 'targetamount'}``; ``source``/``destination``: the
    journal's transaction rows ``{'account_id', 'amount', 'foreign_amount',
    'transaction_currency_id', 'foreign_currency_id'}``; ``account_currency_ids``:
    ``{account_id: currency id or None}``.

    When the piggy's account is the source, money leaves (negative); when it is
    the destination, money arrives (positive); otherwise '0'. The amount is taken
    from the *source* row: its amount when its currency is that account's
    currency (or the default), its foreign amount when its foreign currency is.
    A positive amount is capped at the room left (target − saved, or the amount
    itself when the target is 0); a negative one at −saved.
    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#getExactAmount``.
    """
    operator = None
    currency = None
    if source["account_id"] == piggy["account_id"]:
        operator = "negative"
        currency = account_currency_ids.get(source["account_id"]) or default_currency_id
    if destination["account_id"] == piggy["account_id"]:
        operator = "positive"
        currency = account_currency_ids.get(destination["account_id"]) or default_currency_id
    if operator is None or currency is None:
        return "0"
    fn = negative if operator == "negative" else positive
    amount = None
    if source.get("transaction_currency_id") is not None and int(source["transaction_currency_id"]) == int(currency):
        amount = fn(source["amount"])
    if source.get("foreign_currency_id") is not None and int(source["foreign_currency_id"]) == int(currency):
        amount = fn(source["foreign_amount"])
    if amount is None:
        return "0"
    room = bcsub(str(piggy["targetamount"]), str(current_amount))
    compare = bcmul(str(current_amount), "-1")
    if bccomp(str(piggy["targetamount"]), "0") == 0:
        room = positive(amount)
    if bccomp(amount, "0") == 1 and bccomp(room, amount) == -1:
        return room
    if bccomp(amount, "0") == -1 and bccomp(compare, amount) == 1:
        return compare
    return amount


def left_on_account(balance: str, current_amounts: list) -> str:
    """Balance of the piggy's account (without virtual balance) minus what all its piggy banks hold.

    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#leftOnAccount``.
    """
    left = str(balance)
    for amount in current_amounts:
        left = bcsub(left, str(amount))
    return left


def can_add_amount(target_amount: str, current_amount: str, left_on_account_amount: str, amount: str) -> bool:
    """Whether ``amount`` may be added: amount ≤ left on account, and ≤ left to save when the target is not 0.

    Basis: ``app/Repositories/PiggyBank/ModifiesPiggyBanks.php#canAddAmount``.
    """
    max_amount = str(left_on_account_amount)
    if bccomp(str(target_amount), "0") != 0:
        left_to_save = bcsub(str(target_amount), str(current_amount))
        max_amount = left_to_save if bccomp(left_on_account_amount, left_to_save) == 1 else left_on_account_amount
    return bccomp(str(amount), max_amount) <= 0


def can_remove_amount(current_amount: str, amount: str) -> bool:
    """Whether ``amount`` ≤ the saved amount. Basis: ``app/Repositories/PiggyBank/ModifiesPiggyBanks.php#canRemoveAmount``."""
    return bccomp(str(amount), str(current_amount)) <= 0


def set_current_amount(target_amount: str, current_amount: str, new_amount: str) -> dict:
    """API ``current_amount``: capped at a non-zero target; returns new amount and the event difference (None when 0).

    Basis: ``app/Repositories/PiggyBank/ModifiesPiggyBanks.php#setCurrentAmount``.
    """
    amount = str(new_amount)
    if bccomp(amount, str(target_amount)) == 1 and bccomp(str(target_amount), "0") != 0:
        amount = str(target_amount)
    diff = bcsub(amount, str(current_amount))
    return {"currentamount": amount, "event_amount": None if bccomp(diff, "0") == 0 else diff}


def rule_update_piggy(target_amount: str, current_amount: str, destination_amount: str, direction: str,
                      left_on_account_amount: str):
    """Change made by rule action ``update_piggy``; returns the signed amount or None when nothing happens.

    Removing (journal leaves the piggy's account): min(destination amount, saved);
    adding (journal arrives): min(destination amount, left to save) when the target
    is not 0; nothing when that is 0 or the add/remove checks fail.
    Basis: ``app/TransactionRules/Actions/UpdatePiggybank.php#removeAmount``; ``#addAmount``.
    """
    amount = str(destination_amount)
    if direction == "remove":
        amount = amount if bccomp(amount, current_amount) == -1 else str(current_amount)
        if bccomp("0", amount) == 0 or not can_remove_amount(current_amount, amount):
            return None
        return bcmul(amount, "-1")
    if bccomp(str(target_amount), "0") != 0:
        to_add = bcsub(str(target_amount), str(current_amount))
        amount = amount if bccomp(amount, to_add) == -1 else to_add
    if bccomp("0", amount) == 0 or not can_add_amount(target_amount, current_amount, left_on_account_amount, amount):
        return None
    return amount
