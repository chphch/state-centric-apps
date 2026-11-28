"""Budget computations of Firefly III v6.7.9 (auto budgets and available budgets).

Dates 'YYYY-MM-DD'; amounts decimal text as stored.
"""

from __future__ import annotations

import datetime as _dt
from decimal import Decimal
from typing import Iterable, List, Mapping, Optional

from firefly_periods import add_period, end_of_period, start_of_period

__all__ = [
    "AUTO_BUDGET_TYPES",
    "auto_budget_is_magic_day",
    "auto_budget_new_limit_amount",
    "daily_amount",
    "available_budget_amount",
    "available_budget_periods",
]

# app/Enums/AutoBudgetType.php
AUTO_BUDGET_TYPES = {1: "reset", 2: "rollover", 3: "adjusted"}


def _d(value: str) -> _dt.date:
    return _dt.date.fromisoformat(str(value)[:10])


def _dec(value) -> Decimal:
    return Decimal("0") if value is None or str(value) == "" else Decimal(str(value))


def auto_budget_is_magic_day(period: str, today: str) -> bool:
    """Whether the auto-budget job creates a limit today.

    Basis: app/Jobs/CreateAutoBudgetLimits.php#isMagicDay: daily always; weekly Monday; monthly day 1;
    quarterly 01-01/04-01/07-01/10-01; half_year 01-01/07-01; yearly 01-01; other periods raise
    (the app throws FireflyException).
    """
    day = _d(today)
    md = day.strftime("%m-%d")
    if period == "daily":
        return True
    if period == "weekly":
        return day.isoweekday() == 1
    if period == "monthly":
        return day.day == 1
    if period == "quarterly":
        return md in ("01-01", "04-01", "07-01", "10-01")
    if period == "half_year":
        return md in ("01-01", "07-01")
    if period == "yearly":
        return md == "01-01"
    raise ValueError("isMagicDay() can't handle period \"%s\"" % period)


def auto_budget_new_limit_amount(auto_budget_type: int, amount: str, previous_limit_amount: Optional[str],
                                 spent_previous_period: str) -> str:
    """Amount of the budget limit the job creates for the current period.

    previous_limit_amount: amount of the budget's limit whose start/end equal the previous period
    (None when there is none). spent_previous_period: sum of the budget's expenses in that period in the
    auto budget currency, a negative number (OperationsRepository#sumExpenses).
    Basis: app/Jobs/CreateAutoBudgetLimits.php#handleAutoBudget/createRollover/createAdjustedLimit:
    reset -> amount; no previous limit -> amount; rollover: left = previous + spent; left <= 0 -> amount,
    else amount + left; adjusted: available = previous + amount + spent; available >= amount ->
    available; 0 < available < amount -> available; available < 0 -> '1' (available exactly 0 creates
    no limit).
    """
    base = _dec(amount)
    if auto_budget_type == 1 or previous_limit_amount is None:
        return str(amount)
    spent = _dec(spent_previous_period)
    previous = _dec(previous_limit_amount)
    if auto_budget_type == 2:
        left = previous + spent
        return format(base + left, "f") if left > 0 else str(amount)
    available = previous + base + spent
    if available >= base:
        return format(available, "f")
    if available > 0:
        return format(available, "f")
    if available < 0:
        return "1"
    return ""


def daily_amount(limit: Mapping) -> str:
    """Budget limit amount per day (12 decimals, truncated).

    Basis: app/Repositories/Budget/BudgetLimitRepository.php#getDailyAmount (bcdiv(amount, days, 12),
    days = inclusive day count of start_date..end_date).
    """
    days = (_d(limit["end_date"]) - _d(limit["start_date"])).days + 1
    value = _dec(limit["amount"]) / Decimal(days)
    return format(value.quantize(Decimal("1e-12"), rounding="ROUND_DOWN"), "f")


def available_budget_amount(limits: Iterable[Mapping], currency_id: int, start: str, end: str) -> str:
    """Amount of the available budget (currency, start, end).

    limits: the user's budget_limits rows of non-deleted budgets that overlap the range
    (BudgetLimitRepository#getAllBudgetLimits); only those in currency_id count.
    Basis: app/Repositories/Budget/AvailableBudgetRepository.php#recalculateAmount/getAmountFromBudgetLimit:
    limit equal to or inside the period -> full amount; overlapping -> daily amount x overlap days;
    otherwise 0. A result of 0 means the row is deleted.
    """
    s, e = _d(start), _d(end)
    total = Decimal(0)
    for limit in limits:
        if int(limit["transaction_currency_id"]) != int(currency_id):
            continue
        ls, le = _d(limit["start_date"]), _d(limit["end_date"])
        if ls >= s and le <= e:
            total += _dec(limit["amount"])
            continue
        lo, hi = max(s, ls), min(e, le)
        if lo <= hi:
            total += _dec(daily_amount(limit)) * Decimal((hi - lo).days + 1)
    return format(total, "f")


def available_budget_periods(view_range: str, start: str, end: str) -> List[tuple]:
    """(start, end) periods the app refreshes after a budget limit change.

    Basis: app/Support/Models/AvailableBudgetCalculator.php#recalculateByRange/refreshAvailableBudget:
    from start_of_period(start) to end_of_period(start_of_period(end)) in steps of add_period(view_range).
    view_range must already be corrected (firefly_periods.correct_view_range).
    """
    first = start_of_period(start, view_range)
    last = end_of_period(start_of_period(end, view_range), view_range)
    if last < first:
        first, last = last, first
    out = []
    current = first
    count = 0
    while current <= last and count <= 14600:
        out.append((current, end_of_period(current, view_range)))
        nxt = add_period(current, view_range)
        if nxt == current:
            break
        current = nxt
        count += 1
    return out
