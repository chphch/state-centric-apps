"""Budget computations of Firefly III v6.0.26 over stored rows.

Standard library only.
"""

import datetime as _dt

from money import bcadd, bcmul, bcdiv, bccomp, bcround
from periods import start_of_period, end_of_period, add_period, subtract_period


def _days(start: str, end: str) -> int:
    """Length of an inclusive day period (spatie Period, precision DAY, EXCLUDE_NONE)."""
    return (_dt.date.fromisoformat(end[:10]) - _dt.date.fromisoformat(start[:10])).days + 1


def _daily(limit: dict) -> str:
    if not limit.get("id"):
        return "0"
    return bcdiv(str(limit["amount"]), str(_days(limit["start_date"], limit["end_date"])))


def _overlap(a_start, a_end, b_start, b_end):
    s = max(a_start[:10], b_start[:10])
    e = min(a_end[:10], b_end[:10])
    return (s, e) if s <= e else None


def limits_overlapping(limits: list, start: str, end: str) -> list:
    """Limits of live budgets touching [start, end], as ``BudgetLimitRepository::getAllBudgetLimits``.

    A limit is included when its end date or its start date lies in the range, or
    it covers the whole range. Basis: ``app/Repositories/Budget/BudgetLimitRepository.php#getAllBudgetLimits``.
    """
    s, e = start[:10], end[:10]
    out = []
    for lim in limits:
        ls, le = lim["start_date"][:10], lim["end_date"][:10]
        if (s <= le <= e) or (s <= ls <= e) or (ls <= s and le >= e):
            out.append(lim)
    return out


def update_available_budgets(limit: dict, view_range: str, available_budgets: list,
                             limits_in_currency: list, decimal_places: int) -> list:
    """Writes to firefly.available_budgets after a budget limit was added, changed or deleted.

    ``limit``: ``{'id' (None/0 when deleted), 'transaction_currency_id', 'start_date',
    'end_date', 'amount'}``. ``available_budgets``: the user's live rows.
    ``limits_in_currency``: the user's limits of live budgets in that currency as
    they are *after* the change (a deleted limit is no longer among them).

    The covered range is start_of_period(limit start) .. end_of_period(start_of_period(limit end))
    for the user's ``viewRange``. For each period of that range (stepping with
    ``add_period``): an existing row with exactly that start, end and currency is
    recomputed — sum over overlapping limits: the full amount when the limit equals
    or lies inside the period, else daily amount × overlapping days; 0 → the row
    is soft-deleted, else its amount becomes the sum rounded to the currency's
    decimal places; without a row, one is added with daily amount × period days
    (or the limit amount when the period equals the covered range; 0 for a deleted
    limit) unless that is 0.
    Returns a list of ``{'op': 'insert'|'update'|'delete', ...}``.
    Basis: ``app/Handlers/Events/Model/BudgetLimitHandler.php#updateAvailableBudget``; ``#calculateAmount``; ``#getDailyAmount``.
    """
    ops = []
    start = start_of_period(limit["start_date"], view_range)
    end = end_of_period(start_of_period(limit["end_date"], view_range), view_range)
    current = start
    guard = 0
    while current <= end and guard < 1000:
        guard += 1
        current_end = end_of_period(current, view_range)
        existing = next((ab for ab in available_budgets
                         if not ab.get("deleted_at") and ab["start_date"][:10] == current
                         and ab["end_date"][:10] == current_end
                         and ab["transaction_currency_id"] == limit["transaction_currency_id"]), None)
        if existing is not None:
            total = "0"
            for bl in limits_overlapping(limits_in_currency, existing["start_date"], existing["end_date"]):
                ab_s, ab_e = existing["start_date"][:10], existing["end_date"][:10]
                bl_s, bl_e = bl["start_date"][:10], bl["end_date"][:10]
                if (bl_s, bl_e) == (ab_s, ab_e) or (ab_s <= bl_s and bl_e <= ab_e):
                    total = bcadd(total, str(bl["amount"]))
                else:
                    ov = _overlap(ab_s, ab_e, bl_s, bl_e)
                    if ov is not None:
                        total = bcadd(total, bcmul(_daily(bl), str(_days(*ov))))
            if bccomp("0", total) == 0:
                ops.append({"op": "delete", "id": existing["id"]})
            else:
                ops.append({"op": "update", "id": existing["id"], "amount": bcround(total, decimal_places)})
        else:
            amount = bcmul(_daily(limit), str(_days(current, current_end)))
            if (current, current_end) == (start, end):
                amount = "0" if not limit.get("id") else str(limit["amount"])
            if bccomp(amount, "0") != 0:
                ops.append({"op": "insert", "transaction_currency_id": limit["transaction_currency_id"],
                            "start_date": current, "end_date": current_end, "amount": amount})
        current = add_period(current, view_range, 0)
    return ops


def auto_budget_is_magic_day(period: str, date: str) -> bool:
    """Whether ``date`` starts a period of an auto budget, as ``CreateAutoBudgetLimits::isMagicDay``.

    daily: always; weekly: Monday; monthly: day 1; quarterly: 1 Jan/Apr/Jul/Oct;
    half_year: 1 Jan/Jul; yearly: 1 Jan. Raises ``ValueError`` for other periods.
    Basis: ``app/Jobs/CreateAutoBudgetLimits.php#isMagicDay``.
    """
    d = _dt.date.fromisoformat(date[:10])
    md = d.strftime("%m-%d")
    if period == "daily":
        return True
    if period == "weekly":
        return d.weekday() == 0
    if period == "monthly":
        return d.day == 1
    if period == "quarterly":
        return md in ("01-01", "04-01", "07-01", "10-01")
    if period == "half_year":
        return md in ("01-01", "07-01")
    if period == "yearly":
        return md == "01-01"
    raise ValueError(f"isMagicDay() can't handle period \"{period}\"")


def auto_budget_new_limits(auto_budget: dict, date: str, existing_limits: list, spent_previous: str) -> list:
    """Budget limits the auto-budget cron adds for one auto budget on a magic day.

    ``auto_budget``: ``{'budget_id', 'transaction_currency_id', 'auto_budget_type' (1/2/3),
    'amount', 'period'}``; ``existing_limits``: the budget's limits (any currency);
    ``spent_previous``: the budget's expenses in the auto budget's currency over
    the previous period (a negative number, '0' when none).

    Current period = start_of_period(date) .. end_of_period(start). Nothing is added
    when a limit with exactly that start and end exists. Reset: one limit with the
    amount. Rollover: previous period = subtract_period(start) .. its end; without
    a limit there the amount, else amount + (previous limit + spent) when that
    leftover is > 0. Adjusted: without a previous limit the amount; else
    available = previous limit + amount + spent; when available ≥ amount a limit of
    available is added, and (again) when available ≤ amount and > 0; when
    available < 0 a limit of 1 (so equal values give two limits and 0 gives none,
    as coded). Each limit: ``generated`` 1, ``period`` = the auto budget's period.
    Basis: ``app/Jobs/CreateAutoBudgetLimits.php#handleAutoBudget``; ``#createRollover``; ``#createAdjustedLimit``; ``#createBudgetLimit``.
    """
    period = auto_budget["period"]
    start = start_of_period(date, period)
    end = end_of_period(start, period)

    def find(s, e):
        return next((bl for bl in existing_limits if bl["start_date"][:10] == s and bl["end_date"][:10] == e), None)

    def make(amount):
        return {"budget_id": auto_budget["budget_id"], "transaction_currency_id": auto_budget["transaction_currency_id"],
                "start_date": start, "end_date": end, "amount": str(amount), "period": period, "generated": 1}

    if find(start, end) is not None:
        return []
    btype = int(auto_budget["auto_budget_type"])
    amount = str(auto_budget["amount"])
    if btype == 1:
        return [make(amount)]
    prev_start = subtract_period(start, period)
    prev_end = end_of_period(prev_start, period)
    previous = find(prev_start, prev_end)
    if previous is None:
        return [make(amount)]
    spent = str(spent_previous or "0")
    if btype == 2:
        left = bcadd(str(previous["amount"]), spent)
        total = amount
        if bccomp("0", left) == -1:
            total = bcadd(left, amount)
        return [make(total)]
    if btype == 3:
        available = bcadd(bcadd(str(previous["amount"]), amount), spent)
        out = []
        if bccomp(available, amount) != -1:
            out.append(make(available))
        if bccomp(available, amount) != 1 and bccomp(available, "0") == 1:
            out.append(make(available))
        if bccomp(available, amount) != 1 and bccomp(available, "0") == -1:
            out.append(make("1"))
        return out
    return []
