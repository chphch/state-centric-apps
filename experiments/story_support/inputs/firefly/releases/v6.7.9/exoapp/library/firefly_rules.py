"""Rule engine of Firefly III v6.7.9: which rules fire on a journal.

Rules match journals through the app's search language (app/Support/Search/OperatorQuerySearch.php over
app/Helpers/Collector/GroupCollector.php). This module evaluates the operators on one journal given as
a dict of its stored values (see JournalView below) instead of running SQL.

JournalView keys (all from stored rows of the journal and its group):
  journal_id, group_id, recurrence_id (journal_meta, or None), type (transaction_types.type),
  description, group_title, date ('Y-m-d H:i:s'), created_at, updated_at, reconciled (bool),
  amount (positive text, source amount), foreign_amount (positive text or None),
  currency_code, currency_name, foreign_currency_code, foreign_currency_name,
  source {id, name, type, iban, number}, destination {id, name, type, iban, number},
  category (name or None), budget (name or None), bill (name or None), tags [names],
  notes (text or ''), attachments [{filename, title, notes}], meta {name: value} for
  external_id, internal_reference, external_url, sepa_ct_id, interest_date, book_date, process_date,
  due_date, payment_date, invoice_date (values as stored text without JSON quotes),
  source_balance, destination_balance (account balances after the journal, text),
  today ('YYYY-MM-DD', the day relative date values are resolved against; optional).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable, List, Mapping, Optional

__all__ = ["TRIGGER_OPERATORS", "NEED_TRUE", "resolve_operator", "parse_date_value", "trigger_matches",
           "rule_matches", "rules_to_run"]

# name -> (needs_context, alias_for or None); config/search.php#operators.
_OPS = """
user_action 1 -|account_id 1 -|reconciled 0 -|source_account_id 1 -|destination_account_id 1 -|
transaction_type 1 -|type 1 transaction_type|tag_is 1 -|tag_is_not 1 -|tag 1 tag_is|tag_contains 1 -|
tag_ends 1 -|tag_starts 1 -|description_is 1 -|description 1 description_is|description_contains 1 -|
description_ends 1 -|description_starts 1 -|notes_is 1 -|notes_are 1 notes_is|notes_contains 1 -|
notes_contain 1 notes_contains|notes 1 notes_contains|notes_ends 1 -|notes_end 1 notes_ends|notes_starts 1 -|
notes_start 1 notes_starts|source_account_is 1 -|from_account_is 1 source_account_is|
source_account_contains 1 -|source 1 source_account_contains|from 1 source_account_contains|
from_account_contains 1 source_account_contains|source_account_ends 1 -|from_account_ends 1 source_account_ends|
source_account_starts 1 -|from_account_starts 1 source_account_starts|source_account_nr_is 1 -|
from_account_nr_is 1 source_account_nr_is|source_account_nr_contains 1 -|
from_account_nr_contains 1 source_account_nr_contains|source_account_nr_ends 1 -|
from_account_nr_ends 1 source_account_nr_ends|source_account_nr_starts 1 -|
from_account_nr_starts 1 source_account_nr_starts|destination_account_is 1 -|
to_account_is 1 destination_account_is|destination_account_contains 1 -|
destination 1 destination_account_contains|to 1 destination_account_contains|
to_account_contains 1 destination_account_contains|destination_account_ends 1 -|
to_account_ends 1 destination_account_ends|destination_account_starts 1 -|
to_account_starts 1 destination_account_starts|destination_account_nr_is 1 -|
to_account_nr_is 1 destination_account_nr_is|destination_account_nr_contains 1 -|
to_account_nr_contains 1 destination_account_nr_contains|destination_account_nr_ends 1 -|
to_account_nr_ends 1 destination_account_nr_ends|destination_account_nr_starts 1 -|
to_account_nr_starts 1 destination_account_nr_starts|account_is 1 -|account_contains 1 -|account_ends 1 -|
account_starts 1 -|account_nr_is 1 -|account_nr_contains 1 -|account_nr_ends 1 -|account_nr_starts 1 -|
category_is 1 -|category_contains 1 -|category 1 category_contains|category_ends 1 -|category_starts 1 -|
budget_is 1 -|budget_contains 1 -|budget 1 budget_contains|budget_ends 1 -|budget_starts 1 -|bill_is 1 -|
bill_contains 1 -|bill 1 bill_contains|bill_ends 1 -|bill_starts 1 -|subscription_is 1 bill_is|
subscription_contains 1 bill_contains|subscription 1 bill_contains|subscription_ends 1 bill_ends|
subscription_starts 1 bill_starts|external_id_is 1 -|external_id_contains 1 -|external_id 1 external_id_contains|
external_id_ends 1 -|external_id_starts 1 -|internal_reference_is 1 -|internal_reference_contains 1 -|
internal_reference 1 internal_reference_contains|internal_reference_ends 1 -|internal_reference_starts 1 -|
external_url_is 1 -|external_url_contains 1 -|external_url 1 external_url_contains|external_url_ends 1 -|
external_url_starts 1 -|has_attachments 0 -|has_any_category 0 -|has_any_budget 0 -|has_any_bill 0 -|
has_any_subscription 0 has_any_bill|has_any_tag 0 -|any_notes 0 -|has_any_notes 0 any_notes|
has_notes 0 any_notes|any_external_url 0 -|has_any_external_url 0 any_external_url|has_no_attachments 0 -|
has_no_category 0 -|has_no_budget 0 -|has_no_bill 0 -|has_no_subscription 0 has_no_bill|has_no_tag 0 -|
no_notes 0 -|no_external_url 0 -|source_is_cash 0 -|destination_is_cash 0 -|account_is_cash 0 -|
currency_is 1 -|foreign_currency_is 1 -|has_foreign_amount 0 -|id 1 -|journal_id 1 -|recurrence_id 1 -|
date_on 1 -|date 1 date_on|date_is 1 date_on|on 1 date_on|date_before 1 -|before 1 date_before|
date_after 1 -|after 1 date_after|interest_date_on 1 -|interest_date 1 interest_date_on|
interest_date_is 1 interest_date_on|interest_date_before 1 -|interest_date_after 1 -|book_date_on 1 -|
book_date 1 book_date_on|book_date_is 1 book_date_on|book_date_before 1 -|book_date_after 1 -|
process_date_on 1 -|process_date 1 process_date_on|process_date_is 1 process_date_on|process_date_before 1 -|
process_date_after 1 -|due_date_on 1 -|due_date 1 due_date_on|due_date_is 1 due_date_on|due_date_before 1 -|
due_date_after 1 -|payment_date_on 1 -|payment_date 1 payment_date_on|payment_date_is 1 payment_date_on|
payment_date_before 1 -|payment_date_after 1 -|invoice_date_on 1 -|invoice_date 1 invoice_date_on|
invoice_date_is 1 invoice_date_on|invoice_date_before 1 -|invoice_date_after 1 -|created_at_on 1 -|
created_at 1 created_at_on|created_at_is 1 created_at_on|created_at_before 1 -|created_at_after 1 -|
updated_at_on 1 -|updated_at 1 updated_at_on|updated_at_is 1 updated_at_on|updated_at_before 1 -|
updated_at_after 1 -|created_on_on 1 created_at_on|created_on 1 created_at|created_on_before 1 created_at_before|
created_on_after 1 created_at_after|updated_on_on 1 updated_at_on|updated_on 1 updated_at|
updated_on_before 1 updated_at_before|updated_on_after 1 updated_at_after|amount_is 1 -|amount 1 amount_is|
amount_exactly 1 amount_is|amount_less 1 -|amount_max 1 amount_less|less 1 amount_less|amount_more 1 -|
amount_min 1 amount_more|more 1 amount_more|foreign_amount_is 1 -|foreign_amount 1 foreign_amount_is|
foreign_amount_less 1 -|foreign_amount_max 1 foreign_amount_less|foreign_amount_more 1 -|
foreign_amount_min 1 foreign_amount_more|attachment_name_is 1 -|attachment 1 attachment_name_is|
attachment_is 1 attachment_name_is|attachment_name 1 attachment_name_is|attachment_name_contains 1 -|
attachment_name_starts 1 -|attachment_name_ends 1 -|attachment_notes 1 attachment_notes_are|
attachment_notes_are 1 -|attachment_notes_contains 1 -|attachment_notes_contain 1 attachment_notes_contains|
attachment_notes_starts 1 -|attachment_notes_start 1 attachment_notes_starts|attachment_notes_ends 1 -|
attachment_notes_end 1 attachment_notes_ends|exists 0 -|sepa_ct_is 1 -|no_external_id 0 -|any_external_id 0 -|
has_any_external_id 0 any_external_id|source_balance_gte 1 -|source_balance_gt 1 -|source_balance_lte 1 -|
source_balance_lt 1 -|source_balance_is 1 -|destination_balance_gte 1 -|destination_balance_gt 1 -|
destination_balance_lte 1 -|destination_balance_lt 1 -|destination_balance_is 1 -
"""

TRIGGER_OPERATORS = {}
for _item in _OPS.replace("\n", "").split("|"):
    _name, _ctx, _alias = _item.split()
    TRIGGER_OPERATORS[_name] = (_ctx == "1", None if _alias == "-" else _alias)

# app/Repositories/Rule/RuleRepository.php#storeTriggers: values of these are stored as ''.
NEED_TRUE = ("reconciled", "has_attachments", "has_any_category", "has_any_budget", "has_any_bill", "has_any_tag",
             "any_notes", "any_external_url", "has_no_attachments", "has_no_category", "has_no_budget",
             "has_no_bill", "has_no_tag", "no_notes", "no_external_url", "source_is_cash", "destination_is_cash",
             "account_is_cash", "exists", "no_external_id", "any_external_id")


def resolve_operator(trigger_type: str) -> tuple:
    """(root operator, prohibited) for a stored rule_triggers.trigger_type ('-' prefix = prohibited).

    Basis: app/Support/Search/OperatorQuerySearch.php#getRootOperator (aliases followed, possibly twice).
    """
    prohibited = trigger_type.startswith("-")
    name = trigger_type[1:] if prohibited else trigger_type
    seen = 0
    while name in TRIGGER_OPERATORS and TRIGGER_OPERATORS[name][1] is not None and seen < 3:
        name = TRIGGER_OPERATORS[name][1]
        seen += 1
    return name, prohibited


def _l(value) -> str:
    return ("" if value is None else str(value)).lower()


def _string_op(kind: str, haystack: Optional[str], needle: str) -> bool:
    h, n = _l(haystack), _l(needle)
    if kind == "is":
        return h == n
    if kind == "contains":
        return n in h
    if kind == "starts":
        return h.startswith(n)
    if kind == "ends":
        return h.endswith(n)
    return False


def _number(value: str) -> Decimal:
    return abs(Decimal(str(value).replace(",", ".")))


def _date_part(value: Optional[str]) -> str:
    return "" if value is None else str(value)[:10]


_KEYWORDS = ("today", "yesterday", "tomorrow", "start of this week", "end of this week", "start of this month",
             "end of this month", "start of this quarter", "end of this quarter", "start of this year",
             "end of this year")


def parse_date_value(value: str, today: str) -> dict:
    """Parse a rule/search date value the way the app does.

    Returns {'exact': 'YYYY-MM-DD'} or a partial {'year': 'YYYY', 'month': 'MM', 'day': 'DD'} (any subset), or
    {} when the value cannot be parsed (the app then adds no condition, so the operator matches every journal).
    Basis: app/Support/Search/OperatorQuerySearch.php#parseDateRange and app/Support/ParseDateString.php:
    10-character values with 'xx' (not all 'x') are ranges: xxxx-xx-DD, xxxx-MM-xx, YYYY-xx-xx, xxxx-MM-DD,
    YYYY-xx-DD, YYYY-MM-xx (other such values give exact 1984-09-17); keywords today/yesterday/tomorrow/
    start|end of this week|month|quarter|year (weeks Monday..Sunday); YYYY-MM-DD with year 19xx/20xx;
    relative '+3d -1w' parts ([+-]<n>[dwmqy]) applied to today in order; a 4-digit year 1001..3000 -> Jan 1.
    """
    import calendar
    import datetime as dt
    import re

    text = str(value).strip().lower()
    base = dt.date.fromisoformat(str(today)[:10])
    if len(text) == 10 and text != "xxxx-xx-xx" and ("xx" in text):
        patterns = (
            (r"^xxxx-xx-(0[1-9]|[12]\d|3[01])$", ("day",), (2,)),
            (r"^xxxx-(0[1-9]|1[012])-xx$", ("month",), (1,)),
            (r"^(19|20)\d\d-xx-xx$", ("year",), (0,)),
            (r"^xxxx-(0[1-9]|1[012])-(0[1-9]|[12]\d|3[01])$", ("month", "day"), (1, 2)),
            (r"^(19|20)\d\d-xx-(0[1-9]|[12]\d|3[01])$", ("year", "day"), (0, 2)),
            (r"^(19|20)\d\d-(0[1-9]|1[012])-xx$", ("year", "month"), (0, 1)),
        )
        parts = text.split("-")
        for pattern, keys, idx in patterns:
            if re.match(pattern, text):
                return {k: parts[i] for k, i in zip(keys, idx)}
        return {"exact": "1984-09-17"}

    def add_months(day: dt.date, months: int) -> dt.date:
        total = day.year * 12 + day.month - 1 + months
        year, month = divmod(total, 12)
        return dt.date(year, month + 1, 1) + dt.timedelta(days=day.day - 1)

    if text in _KEYWORDS:
        if text == "today":
            return {"exact": base.isoformat()}
        if text == "yesterday":
            return {"exact": (base - dt.timedelta(days=1)).isoformat()}
        if text == "tomorrow":
            return {"exact": (base + dt.timedelta(days=1)).isoformat()}
        if text == "start of this week":
            return {"exact": (base - dt.timedelta(days=base.weekday())).isoformat()}
        if text == "end of this week":
            return {"exact": (base + dt.timedelta(days=6 - base.weekday())).isoformat()}
        if text == "start of this month":
            return {"exact": base.replace(day=1).isoformat()}
        if text == "end of this month":
            return {"exact": base.replace(day=calendar.monthrange(base.year, base.month)[1]).isoformat()}
        q_start = dt.date(base.year, ((base.month - 1) // 3) * 3 + 1, 1)
        if text == "start of this quarter":
            return {"exact": q_start.isoformat()}
        if text == "end of this quarter":
            return {"exact": (add_months(q_start, 3) - dt.timedelta(days=1)).isoformat()}
        if text == "start of this year":
            return {"exact": dt.date(base.year, 1, 1).isoformat()}
        return {"exact": dt.date(base.year, 12, 31).isoformat()}
    if re.match(r"^(19|20)\d\d-(0[1-9]|1[012])-(0[1-9]|[12]\d|3[01])$", text):
        try:
            return {"exact": dt.date.fromisoformat(text).isoformat()}
        except ValueError:
            return {"exact": base.isoformat()}
    if text.startswith("+") or text.startswith("-"):
        day = base
        for part in text.split(" "):
            part = part.strip()
            if not re.search(r"[+-]\d+[wqmdy]", part):
                continue
            sign = 1 if part.startswith("+") else -1
            unit = part[-1]
            try:
                number = int(part[1:-1])
            except ValueError:
                continue
            if unit == "d":
                day += dt.timedelta(days=sign * number)
            elif unit == "w":
                day += dt.timedelta(weeks=sign * number)
            elif unit == "m":
                day = add_months(day, sign * number)
            elif unit == "q":
                day = add_months(day, sign * 3 * number)
            elif unit == "y":
                day = add_months(day, sign * 12 * number)
        return {"exact": day.isoformat()}
    if len(text) == 4 and text.isdigit() and 1000 < int(text) <= 3000:
        return {"exact": "%s-01-01" % text}
    return {}


def _date_matches(kind: str, stored: str, parsed: dict) -> bool:
    if not parsed:
        return True
    day = _date_part(stored)
    if "exact" in parsed:
        target = parsed["exact"]
        return {"on": day == target, "before": day <= target, "after": day >= target}[kind]
    year, month, dom = day[0:4], day[5:7], day[8:10]
    checks = {"year": year, "month": month, "day": dom}
    for key, want in parsed.items():
        have = int(checks[key])
        want_i = int(want)
        if kind == "on" and have != want_i:
            return False
        if kind == "before" and have > want_i:
            return False
        if kind == "after" and have < want_i:
            return False
    return True


def trigger_matches(trigger_type: str, value: str, journal: Mapping) -> bool:
    """Whether one rule trigger matches one journal.

    String operators (*_is/_contains/_starts/_ends) compare case-insensitively (Laravel whereLike is
    case-insensitive; '_is' uses SQL '=' whose case handling depends on the database collation, which this
    function treats as case-insensitive like MySQL's default collation [unverified: collation of the target
    database]). description_* also match the group title (GroupCollector#descriptionIs/Starts/Ends).
    account_* match source or destination; *_nr_* match IBAN or account number. Flag operators ignore value.
    Amount operators compare against the positive source amount (OperatorQuerySearch 'amount_is' uses
    Steam::positive). Date operators parse value with parse_date_value relative to journal['today'] (default:
    the current date): exact -> on: same day, before: day <= value, after: day >= value
    (TimeCollection#setRange/setBefore/setAfter); partial -> each given year/month/day compared with =, <=, >=
    (TimeCollection#yearIs/yearBefore/...); unparsable -> no condition (matches). A '-' prefix negates the
    result. Unknown operators match nothing.
    Basis: app/Support/Search/OperatorQuerySearch.php#updateCollector,
    app/Helpers/Collector/Extensions/*.php, app/Helpers/Collector/GroupCollector.php.
    """
    op, prohibited = resolve_operator(trigger_type)
    result = _match(op, value, journal)
    return (not result) if prohibited else result


def _match(op: str, value: str, j: Mapping) -> bool:
    src = j.get("source") or {}
    dst = j.get("destination") or {}
    meta = j.get("meta") or {}
    for kind in ("is", "contains", "starts", "ends"):
        if op == "description_" + kind:
            return _string_op(kind, j.get("description"), value) or _string_op(kind, j.get("group_title"), value)
        if op == "notes_" + kind:
            return _string_op(kind, j.get("notes"), value)
        if op == "source_account_" + kind:
            return _string_op(kind, src.get("name"), value)
        if op == "destination_account_" + kind:
            return _string_op(kind, dst.get("name"), value)
        if op == "account_" + kind:
            return _string_op(kind, src.get("name"), value) or _string_op(kind, dst.get("name"), value)
        if op == "source_account_nr_" + kind:
            return _string_op(kind, src.get("iban"), value) or _string_op(kind, src.get("number"), value)
        if op == "destination_account_nr_" + kind:
            return _string_op(kind, dst.get("iban"), value) or _string_op(kind, dst.get("number"), value)
        if op == "account_nr_" + kind:
            return any(_string_op(kind, x, value) for x in (src.get("iban"), src.get("number"),
                                                             dst.get("iban"), dst.get("number")))
        if op == "category_" + kind:
            return j.get("category") is not None and _string_op(kind, j.get("category"), value)
        if op == "budget_" + kind:
            return j.get("budget") is not None and _string_op(kind, j.get("budget"), value)
        if op == "bill_" + kind:
            return j.get("bill") is not None and _string_op(kind, j.get("bill"), value)
        if op in ("external_id_" + kind, "internal_reference_" + kind, "external_url_" + kind):
            field = op[: -(len(kind) + 1)]
            return meta.get(field) is not None and _string_op(kind, meta.get(field), value)
        if op == "tag_" + kind:
            return any(_string_op(kind, t, value) for t in j.get("tags") or [])
        if op == "attachment_name_" + kind:
            return any(_string_op(kind, a.get("filename"), value) or _string_op(kind, a.get("title"), value)
                       for a in j.get("attachments") or [])
    if op == "attachment_notes_are":
        return any(_string_op("is", a.get("notes"), value) for a in j.get("attachments") or [])
    for kind in ("contains", "starts", "ends"):
        if op == "attachment_notes_" + kind:
            return any(_string_op(kind, a.get("notes"), value) for a in j.get("attachments") or [])
    if op == "tag_is_not":
        return all(_l(t) != _l(value) for t in j.get("tags") or [])
    if op == "user_action":
        return True
    if op == "exists":
        return True
    if op == "reconciled":
        return bool(j.get("reconciled"))
    if op == "transaction_type":
        return _l(j.get("type")) == _l(value)
    if op in ("id", "journal_id"):
        ids = {v.strip() for v in str(value).split(",")}
        return str(j.get("journal_id")) in ids if op == "journal_id" else str(j.get("group_id")) in ids
    if op == "recurrence_id":
        return str(j.get("recurrence_id")) == str(value)
    if op == "account_id":
        ids = {v.strip() for v in str(value).split(",")}
        return str(src.get("id")) in ids or str(dst.get("id")) in ids
    if op == "source_account_id":
        return str(src.get("id")) == str(value)
    if op == "destination_account_id":
        return str(dst.get("id")) == str(value)
    flags = {
        "has_attachments": bool(j.get("attachments")), "has_no_attachments": not j.get("attachments"),
        "has_any_category": j.get("category") is not None, "has_no_category": j.get("category") is None,
        "has_any_budget": j.get("budget") is not None, "has_no_budget": j.get("budget") is None,
        "has_any_bill": j.get("bill") is not None, "has_no_bill": j.get("bill") is None,
        "has_any_tag": bool(j.get("tags")), "has_no_tag": not j.get("tags"),
        "any_notes": bool(j.get("notes")), "no_notes": not j.get("notes"),
        "any_external_url": bool(meta.get("external_url")), "no_external_url": not meta.get("external_url"),
        "any_external_id": bool(meta.get("external_id")), "no_external_id": not meta.get("external_id"),
        "source_is_cash": src.get("type") == "Cash account",
        "destination_is_cash": dst.get("type") == "Cash account",
        "account_is_cash": "Cash account" in (src.get("type"), dst.get("type")),
        "has_foreign_amount": j.get("foreign_currency_code") is not None,
    }
    if op in flags:
        return flags[op]
    if op == "currency_is":
        return _l(value) in (_l(j.get("currency_code")), _l(j.get("currency_name")))
    if op == "foreign_currency_is":
        return _l(value) in (_l(j.get("foreign_currency_code")), _l(j.get("foreign_currency_name")))
    if op == "sepa_ct_is":
        return meta.get("sepa_ct_id") == value
    amounts = {"amount_is": "=", "amount_less": "<", "amount_more": ">"}
    if op in amounts or op in ("foreign_amount_is", "foreign_amount_less", "foreign_amount_more"):
        field = "foreign_amount" if op.startswith("foreign") else "amount"
        if j.get(field) is None:
            return False
        left, right = _number(j[field]), _number(value)
        kind = op.rsplit("_", 1)[1]
        return {"is": left == right, "less": left < right, "more": left > right}[kind]
    for side in ("source", "destination"):
        for kind, check in (("gte", lambda a, b: a >= b), ("gt", lambda a, b: a > b), ("lte", lambda a, b: a <= b),
                            ("lt", lambda a, b: a < b), ("is", lambda a, b: a == b)):
            if op == "%s_balance_%s" % (side, kind):
                balance = j.get("%s_balance" % side)
                return balance is not None and check(Decimal(str(balance)), Decimal(str(value)))
    for field in ("date", "interest_date", "book_date", "process_date", "due_date", "payment_date",
                  "invoice_date", "created_at", "updated_at"):
        for kind in ("on", "before", "after"):
            if op == "%s_%s" % (field, kind):
                stored = j.get(field) if field in ("date", "created_at", "updated_at") else meta.get(field)
                if stored is None:
                    return False
                return _date_matches(kind, stored, parse_date_value(value, j.get("today") or _today()))
    return False


def _today() -> str:
    import datetime as dt

    return dt.date.today().isoformat()


def rule_matches(rule: Mapping, triggers: Iterable[Mapping], journal: Mapping) -> bool:
    """Whether a rule fires on one journal.

    rule: rules row (strict). triggers: its rule_triggers rows ordered by order.
    Basis: app/TransactionRules/Engine/SearchRuleEngine.php#findStrictRule/findNonStrictRule: inactive triggers
    are skipped; strict -> every active trigger (including 'user_action', which matches any journal) must
    match; non-strict -> 'user_action' is skipped and any active trigger may match; a matching trigger with
    stop_processing ends the evaluation of further triggers (non-strict).
    """
    active = [t for t in triggers if t.get("active", True)]
    if rule.get("strict"):
        return all(trigger_matches(t["trigger_type"], t.get("trigger_value", ""), journal) for t in active)
    for t in active:
        if t["trigger_type"] == "user_action":
            continue
        if trigger_matches(t["trigger_type"], t.get("trigger_value", ""), journal):
            return True
    return False


def rules_to_run(groups: Iterable[Mapping], rules: Iterable[Mapping], triggers: Iterable[Mapping],
                 moment: str) -> List[Mapping]:
    """Rules the engine evaluates for a moment, in order.

    moment: 'store-journal' or 'update-journal'. Basis: app/Repositories/RuleGroup/RuleGroupRepository.php
    #getRuleGroupsWithRules: active, non-deleted groups by order; their active, non-deleted rules by order
    whose 'user_action' trigger value equals moment. The caller stops a group after a rule with
    stop_processing that fired (SearchRuleEngine#fireGroup).
    """
    trig = list(triggers)
    rules = [r for r in rules if r.get("active") and not r.get("deleted_at")]
    out: List[Mapping] = []
    for group in sorted((g for g in groups if g.get("active") and not g.get("deleted_at")),
                        key=lambda g: int(g.get("order", 0))):
        own = sorted((r for r in rules if int(r["rule_group_id"]) == int(group["id"])), key=lambda r: int(r["order"]))
        for rule in own:
            if any(t["rule_id"] == rule["id"] and t["trigger_type"] == "user_action" and t["trigger_value"] == moment
                   for t in trig):
                out.append(rule)
    return out
