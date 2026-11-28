"""Balances and piggy-bank amounts of Firefly III 5.4.0, over stored rows.

A transaction row is a dict with the stored columns of firefly.transactions plus the journal date:
{'amount', 'transaction_currency_id', 'foreign_amount', 'foreign_currency_id', 'date'} where amounts
are decimal text and 'date' is a ``datetime`` (the journal's date). Callers pass only non-deleted rows.
Standard library only.
"""
from datetime import date, datetime, time

from money import bc_add, bc_sub, bc_comp, bc_div, bc, positive, negative


def _cut(on) -> datetime:
    day = on.date() if isinstance(on, datetime) else on
    return datetime.combine(day, time(23, 59, 59))


def balance_ignore_virtual(rows: list, currency_id: int, on) -> str:
    """Sum of `amount` of rows in `currency_id` dated up to `on` 23:59:59, plus `foreign_amount` of rows
    whose foreign currency is `currency_id` and whose currency is not.
    Basis: ``app/Support/Steam.php#balanceIgnoreVirtual``.
    """
    limit = _cut(on)
    native = '0'
    foreign = '0'
    for row in rows:
        if row['date'] > limit:
            continue
        if int(row['transaction_currency_id'] or 0) == int(currency_id):
            native = bc_add(native, row['amount'])
        elif row.get('foreign_currency_id') is not None and int(row['foreign_currency_id']) == int(currency_id):
            foreign = bc_add(foreign, row.get('foreign_amount') or '0')
    return bc_add(native, foreign)


def account_balance(rows: list, currency_id: int, on, virtual_balance=None) -> str:
    """Balance of an account on a date in its currency (meta currency_id, else the user's default):
    balance_ignore_virtual plus the virtual balance (NULL counts as 0).
    Basis: ``app/Support/Steam.php#balance``.
    """
    balance = balance_ignore_virtual(rows, currency_id, on)
    return bc_add(balance, '0' if virtual_balance is None else virtual_balance)


def left_on_account(balance_without_virtual: str, piggy_current_amounts: list) -> str:
    """What is left on an account for piggy banks: its balance today without virtual balance minus the
    current amount of every piggy bank on that account.
    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#leftOnAccount``.
    """
    result = balance_without_virtual
    for amount in piggy_current_amounts:
        result = bc_sub(result, amount)
    return result


def _php_float_string(value: float) -> str:
    """(string) of a PHP float with precision 14."""
    text = '%.14G' % value
    if 'E' in text:
        mantissa, exponent = text.split('E')
        if '.' not in mantissa:
            mantissa += '.0'
        return '%sE%+d' % (mantissa, int(exponent))
    return text


def can_add_to_piggy(amount: str, left_on_account_amount: str, target_amount: str, current_amount: str) -> bool:
    """Adding `amount` to a piggy bank is allowed when it is ≤ min(left on account, target − saved),
    both rounded to 12 decimals as PHP floats.
    Basis: ``app/Repositories/PiggyBank/ModifiesPiggyBanks.php#canAddAmount``.
    """
    left_to_save = bc_sub(target_amount, current_amount)
    maximum = min(round(float(left_on_account_amount), 12), round(float(left_to_save), 12))
    return bc_comp(amount, _php_float_string(maximum)) <= 0


def piggy_exact_amount(piggy_account_id: int, target_amount: str, current_amount: str,
                       source: dict, destination: dict,
                       source_account_currency_id: int, destination_account_currency_id: int) -> str:
    """Amount a transfer adds to (positive) or removes from (negative) a piggy bank.

    source/destination: the journal's two firefly.transactions rows ({'account_id', 'amount',
    'transaction_currency_id', 'foreign_amount', 'foreign_currency_id'}); *_account_currency_id: the
    account's meta currency_id, else the user's default currency.
    When the piggy account is the destination: +source amount; when it is the source: −source amount;
    the source's foreign amount is used when the account currency is the source's foreign currency;
    '0' when neither side is the piggy account or no currency matches. A positive amount is capped at
    target − current, a negative one at −current.
    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#getExactAmount``.
    """
    operator, currency = None, None
    if int(source['account_id']) == int(piggy_account_id):
        operator, currency = 'negative', source_account_currency_id
    if int(destination['account_id']) == int(piggy_account_id):
        operator, currency = 'positive', destination_account_currency_id
    if operator is None or currency is None:
        return '0'
    sign = positive if operator == 'positive' else negative
    amount = None
    if int(source['transaction_currency_id'] or 0) == int(currency):
        amount = sign(source['amount'])
    if source.get('foreign_currency_id') is not None and int(source['foreign_currency_id']) == int(currency):
        amount = sign(source['foreign_amount'])
    if amount is None:
        return '0'
    room = bc_sub(target_amount, current_amount)
    compare = bc_sub('0', current_amount)
    if bc_comp(amount, '0') == 1 and bc_comp(room, amount) == -1:
        return room
    if bc_comp(amount, '0') == -1 and bc_comp(compare, amount) == 1:
        return compare
    return amount


def _diff_in_months(start: datetime, end: datetime) -> int:
    """Carbon diffInMonths(end, false): whole months from start to end, signed."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > 0 and (end.day, end.time()) < (start.day, start.time()):
        months -= 1
    elif months < 0 and (end.day, end.time()) > (start.day, start.time()):
        months += 1
    return months


def suggested_monthly_amount(target_amount: str, current_amount: str, target_date, now: datetime) -> str:
    """Suggested monthly saving: with a target date and saved < target, (target − saved) / whole months
    left when more than 0 months remain, all of it when 0 months remain; otherwise '0'.
    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#getSuggestedMonthlyAmount``.
    """
    if target_date is None or not bc(current_amount) < bc(target_amount):
        return '0'
    target = target_date if isinstance(target_date, datetime) else datetime.combine(target_date, time())
    months = _diff_in_months(now, target)
    remaining = bc_sub(target_amount, current_amount)
    if months > 0 and bc_comp(remaining, '0') == 1:
        return bc_div(remaining, str(months))
    if months == 0 and bc_comp(remaining, '0') == 1:
        return remaining
    return '0'
