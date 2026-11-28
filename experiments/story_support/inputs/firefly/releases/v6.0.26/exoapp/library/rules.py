"""Rule engine of Firefly III v6.0.26 over stored rows.

The app turns each rule trigger into a search operator and runs its search engine
(``app/Support/Search/OperatorQuerySearch.php``) restricted to the journals at hand;
the matching is SQL (``LIKE``, ``=``) on the joined rows. Here the same conditions
are evaluated on one journal at a time.

Journal view (``journal``), built from the stored rows of one live journal:

    {'id', 'group_id', 'group_title', 'group_journal_count', 'type' ('Withdrawal', ...),
     'description', 'date' ('YYYY-MM-DD HH:MM:SS'), 'created_at', 'updated_at',
     'bill_id', 'bill_name',
     'source': {'account_id', 'name', 'type', 'iban', 'account_number', 'active',
                'amount', 'foreign_amount', 'currency_id', 'foreign_currency_id', 'reconciled'},
     'destination': {... same keys ...},
     'category': {'id', 'name'} | None, 'budget': {'id', 'name'} | None,
     'tags': [{'id', 'tag'}], 'notes': str | None,
     'meta': {name: decoded string value},   # journal_meta, e.g. 'external_id', 'due_date'
     'attachments': [{'filename', 'title', 'notes'}],
     'user_id'}

Lookups (``lookups``): the user's rows the repositories search:

    {'accounts': [account rows incl. 'type', 'active', 'iban', 'deleted_at'],
     'account_numbers': {account_id: number},
     'currencies': [{'id', 'code', 'name'}],
     'categories': [{'id', 'name'}], 'budgets': [{'id', 'name', 'active'}],
     'bills': [{'id', 'name', 'active'}], 'tags': [{'id', 'tag'}],
     'piggy_banks': [{'id', 'name', 'account_id', 'targetamount', 'currentamount'}],
     'cash_account_id': int | None, 'transaction_types': ['Withdrawal', ...],
     'case_insensitive': True}

``case_insensitive`` stands for the database collation: MySQL/MariaDB (default
utf8mb4 *_ci) and SQLite ``LIKE`` compare case-insensitively, PostgreSQL ``LIKE``
and ``=`` do not. Account-name operators are always case-insensitive (the app
lower-cases both sides in PHP).

Standard library only.
"""

import json
import re

from money import bccomp, negative, positive
from periods import parse_date_string

# config/search.php#operators: name -> (alias_for or None, needs_context)
OPERATORS = {
    "user_action": (None, True), "account_id": (None, True), "reconciled": (None, False),
    "source_account_id": (None, True), "destination_account_id": (None, True),
    "transaction_type": (None, True), "type": ("transaction_type", True),
    "tag_is": (None, True), "tag_is_not": (None, True), "tag": ("tag_is", True),
    "description_is": (None, True), "description": ("description_is", True),
    "description_contains": (None, True), "description_ends": (None, True), "description_starts": (None, True),
    "notes_is": (None, True), "notes_are": ("notes_is", True), "notes_contains": (None, True),
    "notes_contain": ("notes_contains", True), "notes": ("notes_contains", True),
    "notes_ends": (None, True), "notes_end": ("notes_ends", True),
    "notes_starts": (None, True), "notes_start": ("notes_starts", True),
    "source_account_is": (None, True), "from_account_is": ("source_account_is", True),
    "source_account_contains": (None, True), "source": ("source_account_contains", True),
    "from": ("source_account_contains", True), "from_account_contains": ("source_account_contains", True),
    "source_account_ends": (None, True), "from_account_ends": ("source_account_ends", True),
    "source_account_starts": (None, True), "from_account_starts": ("source_account_starts", True),
    "source_account_nr_is": (None, True), "from_account_nr_is": ("source_account_nr_is", True),
    "source_account_nr_contains": (None, True), "from_account_nr_contains": ("source_account_nr_contains", True),
    "source_account_nr_ends": (None, True), "from_account_nr_ends": ("source_account_nr_ends", True),
    "source_account_nr_starts": (None, True), "from_account_nr_starts": ("source_account_nr_starts", True),
    "destination_account_is": (None, True), "to_account_is": ("destination_account_is", True),
    "destination_account_contains": (None, True), "destination": ("destination_account_contains", True),
    "to": ("destination_account_contains", True), "to_account_contains": ("destination_account_contains", True),
    "destination_account_ends": (None, True), "to_account_ends": ("destination_account_ends", True),
    "destination_account_starts": (None, True), "to_account_starts": ("destination_account_starts", True),
    "destination_account_nr_is": (None, True), "to_account_nr_is": ("destination_account_nr_is", True),
    "destination_account_nr_contains": (None, True), "to_account_nr_contains": ("destination_account_nr_contains", True),
    "destination_account_nr_ends": (None, True), "to_account_nr_ends": ("destination_account_nr_ends", True),
    "destination_account_nr_starts": (None, True), "to_account_nr_starts": ("destination_account_nr_starts", True),
    "account_is": (None, True), "account_contains": (None, True), "account_ends": (None, True),
    "account_starts": (None, True), "account_nr_is": (None, True), "account_nr_contains": (None, True),
    "account_nr_ends": (None, True), "account_nr_starts": (None, True),
    "category_is": (None, True), "category_contains": (None, True), "category": ("category_contains", True),
    "category_ends": (None, True), "category_starts": (None, True),
    "budget_is": (None, True), "budget_contains": (None, True), "budget": ("budget_contains", True),
    "budget_ends": (None, True), "budget_starts": (None, True),
    "bill_is": (None, True), "bill_contains": (None, True), "bill": ("bill_contains", True),
    "bill_ends": (None, True), "bill_starts": (None, True),
    "external_id_is": (None, True), "external_id_contains": (None, True), "external_id": ("external_id_contains", True),
    "external_id_ends": (None, True), "external_id_starts": (None, True),
    "internal_reference_is": (None, True), "internal_reference_contains": (None, True),
    "internal_reference": ("internal_reference_contains", True),
    "internal_reference_ends": (None, True), "internal_reference_starts": (None, True),
    "external_url_is": (None, True), "external_url_contains": (None, True), "external_url": ("external_url_contains", True),
    "external_url_ends": (None, True), "external_url_starts": (None, True),
    "has_attachments": (None, False), "has_any_category": (None, False), "has_any_budget": (None, False),
    "has_any_bill": (None, False), "has_any_tag": (None, False), "any_notes": (None, False),
    "has_any_notes": ("any_notes", False), "any_external_url": (None, False),
    "has_any_external_url": ("any_external_url", False), "has_no_attachments": (None, False),
    "has_no_category": (None, False), "has_no_budget": (None, False), "has_no_bill": (None, False),
    "has_no_tag": (None, False), "no_notes": (None, False), "no_external_url": (None, False),
    "source_is_cash": (None, False), "destination_is_cash": (None, False), "account_is_cash": (None, False),
    "currency_is": (None, True), "foreign_currency_is": (None, True),
    "id": (None, True), "journal_id": (None, True), "recurrence_id": (None, True),
    "date_on": (None, True), "date": ("date_on", True), "date_is": ("date_on", True), "on": ("date_on", True),
    "date_before": (None, True), "before": ("date_before", True), "date_after": (None, True), "after": ("date_after", True),
    "exists": (None, False), "sepa_ct_is": (None, True), "no_external_id": (None, False), "any_external_id": (None, False),
    "amount_is": (None, True), "amount": ("amount_is", True), "amount_exactly": ("amount_is", True),
    "amount_less": (None, True), "amount_max": ("amount_less", True),
    "amount_more": (None, True), "amount_min": ("amount_more", True),
    "foreign_amount_is": (None, True), "foreign_amount": ("foreign_amount_is", True),
    "foreign_amount_less": (None, True), "foreign_amount_max": ("foreign_amount_less", True),
    "foreign_amount_more": (None, True), "foreign_amount_min": ("foreign_amount_more", True),
    "attachment_name_is": (None, True), "attachment": ("attachment_name_is", True),
    "attachment_is": ("attachment_name_is", True), "attachment_name": ("attachment_name_is", True),
    "attachment_name_contains": (None, True), "attachment_name_starts": (None, True), "attachment_name_ends": (None, True),
    "attachment_notes": ("attachment_notes_are", True), "attachment_notes_are": (None, True),
    "attachment_notes_contains": (None, True), "attachment_notes_contain": ("attachment_notes_contains", True),
    "attachment_notes_starts": (None, True), "attachment_notes_start": ("attachment_notes_starts", True),
    "attachment_notes_ends": (None, True), "attachment_notes_end": ("attachment_notes_ends", True),
}
for _field in ("interest_date", "book_date", "process_date", "due_date", "payment_date", "invoice_date", "created_at", "updated_at"):
    OPERATORS[f"{_field}_on"] = (None, True)
    OPERATORS[_field] = (f"{_field}_on", True)
    OPERATORS[f"{_field}_is"] = (f"{_field}_on", True)
    OPERATORS[f"{_field}_before"] = (None, True)
    OPERATORS[f"{_field}_after"] = (None, True)
for _a, _b in (("created_on_on", "created_at_on"), ("created_on", "created_at"), ("created_on_before", "created_at_before"),
               ("created_on_after", "created_at_after"), ("updated_on_on", "updated_at_on"), ("updated_on", "updated_at"),
               ("updated_on_before", "updated_at_before"), ("updated_on_after", "updated_at_after")):
    OPERATORS[_a] = (_b, True)

SOURCE_TYPES = ["Asset account", "Mortgage", "Loan", "Debt", "Revenue account"]
DEST_TYPES = ["Asset account", "Mortgage", "Loan", "Debt", "Expense account"]
BOTH_TYPES = ["Asset account", "Mortgage", "Loan", "Debt", "Expense account", "Revenue account"]

RULE_ACTIONS = [
    "set_category", "clear_category", "set_budget", "clear_budget", "add_tag", "remove_tag", "remove_all_tags",
    "set_description", "append_description", "prepend_description", "set_source_account", "set_destination_account",
    "set_notes", "append_notes", "prepend_notes", "clear_notes", "link_to_bill", "convert_withdrawal",
    "convert_deposit", "convert_transfer", "switch_accounts", "update_piggy", "delete_transaction",
    "append_descr_to_notes", "append_notes_to_descr", "move_descr_to_notes", "move_notes_to_descr",
]
CONTEXT_ACTIONS = [
    "set_category", "set_budget", "add_tag", "remove_tag", "set_description", "append_description",
    "prepend_description", "set_source_account", "set_destination_account", "set_notes", "append_notes",
    "prepend_notes", "link_to_bill", "convert_transfer",
]


def root_operator(operator: str) -> str:
    """Resolve an operator alias, keeping a leading '-' (negation), as ``OperatorQuerySearch::getRootOperator``.

    Raises ``KeyError`` for unknown operators. Basis: ``app/Support/Search/OperatorQuerySearch.php#getRootOperator``; ``config/search.php``.
    """
    neg = operator.startswith("-")
    name = operator[1:] if neg else operator
    alias, _ctx = OPERATORS[name]
    root = alias if alias else name
    return ("-" + root) if neg else root


def needs_context(operator: str) -> bool:
    """Whether the operator takes a value (``config/search.php``); unknown operators count as needing one."""
    name = operator[1:] if operator.startswith("-") else operator
    return OPERATORS.get(name, (None, True))[1]


# --------------------------------------------------------------------------- matching helpers


def _like(text, pattern: str, ci: bool) -> bool:
    """SQL LIKE: '%' any run, '_' one char; NULL never matches."""
    if text is None:
        return False
    rx = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in pattern)
    return re.fullmatch(rx, str(text), re.DOTALL | (re.IGNORECASE if ci else 0)) is not None


def _eq(a, b, ci: bool) -> bool:
    if a is None or b is None:
        return False
    return str(a).lower() == str(b).lower() if ci else str(a) == str(b)


def _active_accounts(lookups, types, query):
    """``AccountRepository::searchAccount``: active accounts of the types whose name contains every space-separated part."""
    out = []
    for a in lookups.get("accounts", []):
        if a.get("deleted_at") or not a.get("active", 1) or a["type"] not in types:
            continue
        if query != "" and not all(_like(a["name"], f"%{p}%", True) for p in query.split(" ")):
            continue
        out.append(a)
    return out


def _string_match(position: int, haystack: str, needle: str) -> bool:
    if position == 1:
        return haystack.startswith(needle)
    if position == 2:
        return haystack.endswith(needle)
    if position == 3:
        return needle in haystack
    return haystack == needle


def _account_set(lookups, value, direction, position, by_number):
    types = {1: SOURCE_TYPES, 2: DEST_TYPES, 3: BOTH_TYPES}[direction]
    if by_number:
        numbers = lookups.get("account_numbers", {})
        candidates = []
        for a in lookups.get("accounts", []):
            if a.get("deleted_at") or not a.get("active", 1) or a["type"] not in types:
                continue
            nr = numbers.get(a["id"])
            if value == "" or any(_like(x, f"%{p}%", True) for p in value.split(" ") for x in (a.get("iban"), nr)):
                candidates.append(a)
        hits = [a for a in candidates
                if _string_match(position, str(a.get("iban") or "").lower(), value.lower())
                or (numbers.get(a["id"]) is not None and _string_match(position, str(numbers[a["id"]]).lower(), value.lower()))]
    else:
        hits = [a for a in _active_accounts(lookups, types, value)
                if _string_match(position, a["name"].lower(), value.lower())]
    return {a["id"] for a in hits}


def _sides(journal, direction):
    s = journal["source"]["account_id"]
    d = journal["destination"]["account_id"]
    return {1: [s], 2: [d], 3: [s, d]}[direction]


def _account_op(journal, lookups, value, direction, position, by_number, negated):
    ids = _account_set(lookups, value, direction, position, by_number)
    if not ids:
        return False  # findNothing(), also when negated
    sides = _sides(journal, direction)
    if negated:
        return all(x not in ids for x in sides)
    return any(x in ids for x in sides)


def _date_range_match(stamp, rng: dict, mode: str) -> bool:
    """mode 'on'/'before'/'after' for an exact date or a day/month/year range (``TimeCollection``)."""
    if stamp is None:
        return False
    text = str(stamp)
    day, month, year = int(text[8:10]), int(text[5:7]), int(text[0:4])
    ok = True
    for key, val in rng.items():
        if key == "exact":
            if mode == "on":
                ok = ok and text[:10] == val
            elif mode == "before":
                ok = ok and (text[:10] < val or text[:19] == f"{val} 00:00:00" or (len(text) == 10 and text <= val))
            else:
                ok = ok and text[:10] >= val
        else:
            part = {"day": day, "month": month, "year": year}[key]
            v = int(val)
            ok = ok and (part == v if mode == "on" else part <= v if mode == "before" else part >= v)
    return ok


def _meta_text(journal, name):
    return journal.get("meta", {}).get(name)


def _find_currency(lookups, value):
    if "(" in value and ")" in value:
        value = value.split(" ")[-1].strip("() \t\n\r\0\x0b")
    for c in lookups.get("currencies", []):
        if c["code"] == value:
            return c
    for c in lookups.get("currencies", []):
        if c["name"] == value:
            return c
    return None


def trigger_matches(trigger_type: str, trigger_value: str, journal: dict, lookups: dict, today: str) -> bool:
    """Whether one rule trigger holds for a journal, with the semantics of ``OperatorQuerySearch::updateCollector``.

    ``trigger_type`` may be an alias and may start with '-' (negated). Operators
    without context are negated also by the value ``false``. Highlights of the
    semantics reproduced: account operators look up the user's *active* accounts
    of the search types (source: asset/loan/debt/mortgage/revenue; destination:
    asset/loan/debt/mortgage/expense) and compare lower-cased names (or IBAN /
    account number); when no such account exists the trigger never holds, negated
    or not; ``description_*`` test the journal description OR the group title;
    ``amount_is`` compares the source amount with −|value|, ``amount_less`` /
    ``amount_more`` the destination amount with ≤ / ≥ |value| (commas read as dots);
    ``*_is`` for category/budget/bill/tag look the name up first (no such object →
    never holds, except a negated category/tag); date ``before`` compares with
    ``<= day 00:00:00`` and ``after`` with ``>= day 00:00:00``; ``exists`` holds for
    journals other than opening balance, reconciliation, liability credit.
    Raises ``KeyError`` for an unknown operator (the app throws).
    Basis: ``app/Support/Search/OperatorQuerySearch.php#updateCollector``; ``#searchAccount``; ``#searchAccountNr``;
    ``#findCurrency``; ``#parseDateRange``; ``app/Helpers/Collector/GroupCollector.php``; ``app/Helpers/Collector/Extensions/*.php``.
    """
    ci = lookups.get("case_insensitive", True)
    negated = trigger_type.startswith("-")
    value = "" if trigger_value is None else str(trigger_value)
    base = trigger_type[1:] if negated else trigger_type
    if not needs_context(base) and value == "false":
        negated = True
    op = root_operator(base)
    j = journal
    src, dst = j["source"], j["destination"]
    desc_fields = [j.get("description"), j.get("group_title")]

    def neg(result: bool) -> bool:
        return (not result) if negated else result

    # ---- ignored
    if op == "user_action":
        return True
    # ---- accounts by name / number
    m = re.fullmatch(r"(source|destination|account)_account(_nr)?_(is|contains|ends|starts)", op) or \
        re.fullmatch(r"(account)(_nr)?_(is|contains|ends|starts)", op)
    if m:
        direction = {"source": 1, "destination": 2, "account": 3}[m.group(1)]
        position = {"starts": 1, "ends": 2, "contains": 3, "is": 4}[m.group(3)]
        return _account_op(j, lookups, value, direction, position, bool(m.group(2)), negated)
    if op in ("source_account_id", "destination_account_id"):
        ids = {a["id"] for a in lookups.get("accounts", []) if not a.get("deleted_at")}
        try:
            aid = int(value)
        except ValueError:
            return False
        if aid not in ids:
            return False
        side = src if op == "source_account_id" else dst
        return neg(side["account_id"] == aid)
    if op == "account_id":
        ids = {a["id"] for a in lookups.get("accounts", []) if not a.get("deleted_at")}
        wanted = {int(x) for x in value.split(",") if x.strip().isdigit() and int(x) in ids}
        if not wanted:
            return False
        hit = src["account_id"] in wanted or dst["account_id"] in wanted
        return (src["account_id"] not in wanted and dst["account_id"] not in wanted) if negated else hit
    if op in ("journal_id", "id"):
        wanted = {x.strip() for x in value.split(",")}
        key = str(j["id"] if op == "journal_id" else j["group_id"])
        return neg(key in wanted)
    if op in ("source_is_cash", "destination_is_cash", "account_is_cash"):
        cash = lookups.get("cash_account_id")
        sides = {"source_is_cash": [src], "destination_is_cash": [dst], "account_is_cash": [src, dst]}[op]
        hit = any(s["account_id"] == cash for s in sides)
        if negated and op == "account_is_cash":
            return all(s["account_id"] != cash for s in sides)
        return neg(hit)
    # ---- description
    if op == "description_starts":
        return neg(any(_like(f, f"{value}%", ci) for f in desc_fields))
    if op == "description_ends":
        return neg(any(_like(f, f"%{value}", ci) for f in desc_fields))
    if op == "description_contains":
        if negated:
            return not _like(j.get("description"), f"%{value}%", ci) and \
                (j.get("group_title") is None or not _like(j.get("group_title"), f"%{value}%", ci))
        return any(_like(f, f"%{value}%", ci) for f in desc_fields)
    if op == "description_is":
        if negated:
            return not _eq(j.get("description"), value, ci) and (j.get("group_title") is None or not _eq(j.get("group_title"), value, ci))
        return any(_eq(f, value, ci) for f in desc_fields)
    # ---- currency
    if op in ("currency_is", "foreign_currency_is"):
        cur = _find_currency(lookups, value)
        if cur is None:
            return False
        if op == "currency_is":
            hit = src.get("currency_id") == cur["id"] or src.get("foreign_currency_id") == cur["id"]
            if negated:
                return src.get("currency_id") != cur["id"] and src.get("foreign_currency_id") != cur["id"]
            return hit
        return neg(src.get("foreign_currency_id") == cur["id"])
    # ---- attachments presence
    if op == "has_attachments":
        return neg(len(j.get("attachments", [])) > 0)
    if op == "has_no_attachments":
        return neg(len(j.get("attachments", [])) == 0)
    # ---- category / budget / bill
    if op == "has_any_category":
        return neg(j.get("category") is not None)
    if op == "has_no_category":
        return neg(j.get("category") is None)
    if op == "has_any_budget":
        return neg(j.get("budget") is not None)
    if op == "has_no_budget":
        return neg(j.get("budget") is None)
    if op == "has_any_bill":
        return neg(j.get("bill_id") is not None)
    if op == "has_no_bill":
        return neg(j.get("bill_id") is None)
    if op in ("category_is", "budget_is", "bill_is"):
        kind = op.split("_")[0]
        rows = {"category": lookups.get("categories", []), "budget": lookups.get("budgets", []), "bill": lookups.get("bills", [])}[kind]
        found = next((r for r in rows if r["name"] == value), None)
        current = j.get("category") if kind == "category" else j.get("budget") if kind == "budget" else (
            {"id": j.get("bill_id")} if j.get("bill_id") else None)
        if found is None:
            return True if (negated and kind == "category") else False
        hit = current is not None and current["id"] == found["id"]
        return (not hit) if negated else hit
    m = re.fullmatch(r"(category|budget|bill)_(contains|starts|ends)", op)
    if m:
        kind, pos = m.group(1), m.group(2)
        pattern = {"contains": f"%{value}%", "starts": f"{value}%", "ends": f"%{value}"}[pos]
        rows = {"category": lookups.get("categories", []), "budget": lookups.get("budgets", []), "bill": lookups.get("bills", [])}[kind]
        if kind == "budget" or (kind == "bill" and pos != "contains"):
            rows = [r for r in rows if r.get("active", 1)]
        ids = {r["id"] for r in rows if _like(r["name"], pattern, ci)}
        if not ids:
            return False
        current = j.get("category") if kind == "category" else j.get("budget") if kind == "budget" else (
            {"id": j.get("bill_id")} if j.get("bill_id") else None)
        hit = current is not None and current["id"] in ids
        return (not hit) if negated else hit
    # ---- tags
    if op == "has_any_tag":
        return neg(len(j.get("tags", [])) > 0)
    if op == "has_no_tag":
        return neg(len(j.get("tags", [])) == 0)
    if op in ("tag_is", "tag_is_not"):
        positive_form = (op == "tag_is") != negated
        if positive_form:
            found = next((t for t in lookups.get("tags", []) if t["tag"] == value), None)
            if found is None:
                return False
            return any(t["id"] == found["id"] for t in j.get("tags", []))
        ids = {t["id"] for t in lookups.get("tags", []) if _like(t["tag"], f"%{value}%", ci)}
        return all(t["id"] not in ids for t in j.get("tags", []))
    # ---- notes
    notes = j.get("notes")
    if op == "notes_contains":
        return (notes is None or not _like(notes, f"%{value}%", ci)) if negated else _like(notes, f"%{value}%", ci)
    if op == "notes_starts":
        return (notes is None or not _like(notes, f"{value}%", ci)) if negated else _like(notes, f"{value}%", ci)
    if op == "notes_ends":
        return (notes is None or not _like(notes, f"%{value}", ci)) if negated else _like(notes, f"%{value}", ci)
    if op == "notes_is":
        return (notes is None or not _eq(notes, value, ci)) if negated else _eq(notes, value, ci)
    if op == "any_notes":
        return neg(notes is not None)
    if op == "no_notes":
        return neg(notes is None)
    if op == "reconciled":
        hit = bool(src.get("reconciled")) and bool(dst.get("reconciled"))
        return (not bool(src.get("reconciled")) or not bool(dst.get("reconciled"))) if negated else hit
    # ---- amounts
    if op in ("amount_is", "amount_less", "amount_more", "foreign_amount_is", "foreign_amount_less", "foreign_amount_more"):
        v = positive(value.replace(",", "."))
        foreign = op.startswith("foreign")
        kind = op.split("_")[-1]
        if negated:
            kind = {"is": "is_not", "less": "more", "more": "less"}[kind]
        field = "foreign_amount" if foreign else "amount"
        if kind in ("is", "is_not"):
            got = src.get(field)
            if got is None:
                return kind == "is_not" and foreign
            same = bccomp(got, negative(v)) == 0
            return same if kind == "is" else not same
        got = dst.get(field)
        if got is None:
            return False
        return bccomp(got, v) <= 0 if kind == "less" else bccomp(got, v) >= 0
    # ---- type
    if op == "transaction_type":
        return neg(j["type"] == value[:1].upper() + value[1:])
    # ---- dates
    m = re.fullmatch(r"(date|interest_date|book_date|process_date|due_date|payment_date|invoice_date|created_at|updated_at)_(on|before|after)", op)
    if m:
        field, mode = m.group(1), m.group(2)
        try:
            rng = parse_date_string(value, today)
        except ValueError:
            return False
        if negated:
            if mode == "before":
                mode = "after"
            elif mode == "after":
                mode = "before"
        if field == "date":
            stamp = j.get("date")
        elif field in ("created_at", "updated_at"):
            stamp = j.get(field)
        else:
            stamp = _meta_text(j, field)
        hit = _date_range_match(stamp, rng, mode)
        if negated and m.group(2) == "on":
            return not hit
        return hit
    # ---- external url / id / internal reference / sepa
    if op in ("any_external_url", "no_external_url"):
        has = _meta_text(j, "external_url") is not None
        return neg(has if op == "any_external_url" else not has)
    if op in ("any_external_id", "no_external_id"):
        has = _meta_text(j, "external_id") is not None
        return neg(has if op == "any_external_id" else not has)
    m = re.fullmatch(r"(external_url|external_id|internal_reference)_(is|contains|starts|ends)", op)
    if m:
        field, pos = m.group(1), m.group(2)
        got = _meta_text(j, field)
        if got is None:
            return False
        if pos == "is":
            hit = _eq(got, value, ci)
        else:
            hit = _like(got, {"contains": f"%{value}%", "starts": f"{value}%", "ends": f"%{value}"}[pos], ci)
        return neg(hit)
    if op == "recurrence_id":
        got = _meta_text(j, "recurrence_id")
        return (got is not None and str(got) != value) if negated else (got is not None and str(got) == value)
    if op == "sepa_ct_is":
        return _eq(_meta_text(j, "sepa_ct_id"), value, ci)
    # ---- attachments by name / notes
    m = re.fullmatch(r"attachment_(name|notes)_(is|are|contains|starts|ends)", op)
    if m:
        field = "filename" if m.group(1) == "name" else "notes"
        pos = m.group(2)
        pattern = {"contains": f"%{value}%", "starts": f"{value}%", "ends": f"%{value}"}.get(pos)

        def one(att):
            got = att.get(field)
            if field == "filename" and pos in ("is", "are"):
                return _eq(got, value, ci) or _eq(att.get("title"), value, ci)
            if pos in ("is", "are"):
                return _eq(got, value, ci)
            hit = _like(got, pattern, ci)
            if field == "filename":
                hit = hit or _like(att.get("title"), pattern, ci)
            return hit

        atts = j.get("attachments", [])
        if negated:
            return len(atts) > 0 and all(not one(a) for a in atts)
        return any(one(a) for a in atts)
    if op == "exists":
        if negated:
            return False
        return j["type"] not in ("Liability credit", "Opening balance", "Reconciliation")
    raise KeyError(f'Unsupported search operator: "{trigger_type}"')


def rule_matches(rule: dict, triggers: list, journal: dict, lookups: dict, today: str) -> bool:
    """Whether a rule fires on a journal, as ``SearchRuleEngine::findStrictRule`` / ``#findNonStrictRule``.

    Inactive rules never fire. Only active triggers count. Strict rules: every
    trigger must hold (``user_action`` is ignored, so a strict rule with only
    ``user_action`` fires on every journal). Non-strict rules: any one trigger
    other than ``user_action`` must hold (none → no match).
    Basis: ``app/TransactionRules/Engine/SearchRuleEngine.php#fireRule``; ``#findStrictRule``; ``#findNonStrictRule``.
    """
    if not rule.get("active"):
        return False
    active = sorted((t for t in triggers if t["rule_id"] == rule["id"] and t.get("active", 1)), key=lambda t: t.get("order", 0))
    if rule.get("strict"):
        return all(trigger_matches(t["trigger_type"], t["trigger_value"], journal, lookups, today)
                   for t in active if t["trigger_type"] != "user_action")
    return any(trigger_matches(t["trigger_type"], t["trigger_value"], journal, lookups, today)
               for t in active if t["trigger_type"] != "user_action")


def rules_to_run(rule_groups: list, rules: list, triggers: list, event):
    """Ordered rules the engine considers after an event, as ``RuleGroupRepository::getRuleGroupsWithRules``.

    Live, active rule groups by ``order``; inside each, live rules by ``order``;
    with ``event`` ('store-journal' / 'update-journal') only rules with a
    ``user_action`` trigger of that value (``event`` None: all rules, for on-demand
    runs). Each item is ``{'group': row, 'rules': [rows]}``; ``stop_processing`` of a
    rule that fired ends its group (see ``transaction_journals.C9``).
    Basis: ``app/Repositories/RuleGroup/RuleGroupRepository.php#getRuleGroupsWithRules``; ``app/TransactionRules/Engine/SearchRuleEngine.php#fireGroup``.
    """
    out = []
    for g in sorted((g for g in rule_groups if not g.get("deleted_at") and g.get("active", 1)), key=lambda g: g.get("order", 0)):
        rs = sorted((r for r in rules if r["rule_group_id"] == g["id"] and not r.get("deleted_at")), key=lambda r: r.get("order", 0))
        if event is not None:
            rs = [r for r in rs if any(t["rule_id"] == r["id"] and t["trigger_type"] == "user_action" and t["trigger_value"] == event
                                       for t in triggers)]
        out.append({"group": g, "rules": rs})
    return out


# --------------------------------------------------------------------------- value validation


def validate_rule_trigger_value(trigger_type: str, value, transaction_types: list) -> bool:
    """Value check of ``FireflyValidator::validateRuleTriggerValue`` (API/web rule forms).

    'invalid' types fail; amount_less/more/exactly need a number; the listed
    text operators need a non-empty value; source/destination_account_id a
    positive integer; transaction_type an existing type (first letter upper-cased);
    date operators a value ``parse_date_string`` accepts; everything else passes.
    Basis: ``app/Validation/FireflyValidator.php#validateRuleTriggerValue``.
    """
    if trigger_type == "invalid":
        return False
    v = "" if value is None else str(value)
    if trigger_type in ("amount_less", "amount_more", "amount_exactly"):
        try:
            float(v)
            return v.strip() != ""
        except ValueError:
            return False
    text_ops = ["source_account_starts", "source_account_ends", "source_account_is", "source_account_contains",
                "destination_account_starts", "destination_account_ends", "destination_account_is",
                "destination_account_contains", "description_starts", "description_ends", "description_contains",
                "description_is", "category_is", "budget_is", "tag_is", "currency_is", "notes_contain",
                "notes_start", "notes_end", "notes_are"]
    if trigger_type in text_ops:
        return v != ""
    if trigger_type in ("destination_account_id", "source_account_id"):
        return v.isdigit() and int(v) > 0
    if trigger_type == "transaction_type":
        return (v[:1].upper() + v[1:]) in transaction_types
    if trigger_type in ("date_is", "created_on", "updated_on", "date_before", "date_after"):
        try:
            parse_date_string(v, "2000-01-01")
        except ValueError:
            return False
    return True


def validate_rule_action_value(action_type: str, value, budgets: list, bills: list, asset_names: list, piggy_banks: list) -> bool:
    """Value check of ``FireflyValidator::validateRuleActionValue``.

    set_budget → an existing budget name; link_to_bill → an existing bill name;
    convert_transfer → the name of an existing Default/Asset/Loan/Debt/Mortgage/Credit
    card account; update_piggy → an existing piggy bank name; other types pass.
    Basis: ``app/Validation/FireflyValidator.php#validateRuleActionValue``.
    """
    v = "" if value is None else str(value)
    if action_type == "invalid":
        return False
    if action_type == "set_budget":
        return v in budgets
    if action_type == "link_to_bill":
        return v in bills
    if action_type == "convert_transfer":
        return v in asset_names
    if action_type == "update_piggy":
        return v in piggy_banks
    return True


# --------------------------------------------------------------------------- actions


def _clear(text):
    return "" if text is None else str(text)


def apply_rule_action(action_type: str, action_value: str, journal: dict, lookups: dict) -> dict:
    """Effect of one rule action on one journal, as ``TransactionRules/Actions/*::actOnArray``.

    Returns ``{'ok': bool, 'writes': [...], 'audit': [(action, before, after)], 'error': str|None}``.
    ``writes`` items name the table and operation in stored terms, e.g.
    ``{'table': 'category_transaction_journal', 'op': 'replace', 'category_id': 5}``,
    ``{'table': 'categories', 'op': 'insert', 'name': 'X'}`` (find-or-create),
    ``{'table': 'transactions', 'op': 'set_account', 'side': 'source', 'account_id': 3}``,
    ``{'table': 'accounts', 'op': 'insert', 'type': 'Expense account', 'name': 'X'}``,
    ``{'table': 'transaction_journals', 'op': 'update', 'fields': {...}}``,
    ``{'table': 'notes', 'op': 'upsert'|'delete', 'text': ...}``,
    ``{'table': 'piggy_bank_repetitions', 'op': 'add', 'piggy_bank_id', 'amount'}``,
    ``{'table': 'transaction_groups', 'op': 'destroy', 'group_id'}`` / ``{'table': 'transaction_journals', 'op': 'destroy', 'journal_id'}``.
    On failure ``error`` holds the reason that the app notifies (``notification_rule_action_failures``).

    Behaviour per action (exact name comparisons are SQL ``=``):
    set_category — find or make the category by name; fails when it is already the
    journal's category; clear_category / clear_budget / remove_all_tags — remove links
    (always ok); set_budget — budget by exact name, only on withdrawals, fails when
    already set; add_tag — find or make the trimmed tag, fails when already linked;
    remove_tag — fails when the tag does not exist or is not linked;
    set_description / append_description / prepend_description — set or concatenate
    without separator; set_notes / append_notes / prepend_notes — idem on the note;
    clear_notes — delete the note for real (fails when there is none); set_source_account — withdrawals/transfers need an
    existing account of the source types by name, deposits use or make a revenue
    account; fails when equal to the destination; set_destination_account — mirror
    (withdrawals use or make an expense account); link_to_bill — bill by exact name,
    withdrawals only, fails when already linked; convert_withdrawal / convert_deposit /
    convert_transfer — only single-journal groups, rewrite accounts and type
    (convert to deposit/transfer also clears ``bill_id``; budget links are kept);
    switch_accounts — transfers in single-journal groups swap the accounts;
    update_piggy — add or remove the destination amount on the named piggy bank of
    the source/destination account (capped; see ``piggy_banks.rule_update_piggy``);
    delete_transaction — single-journal groups are destroyed whole, otherwise the
    journal whose *id equals the group id* is destroyed (as coded);
    append_descr_to_notes / move_descr_to_notes — note = note + "  \\n" + description
    (move also sets the description to ``(no description)``); append_notes_to_descr /
    move_notes_to_descr — description gets the note (move deletes the note; empty
    notes fail for append).
    Basis: ``app/TransactionRules/Actions/*.php#actOnArray``; ``app/TransactionRules/Factory/ActionFactory.php``.
    """
    j = journal
    res = {"ok": True, "writes": [], "audit": [], "error": None}
    v = _clear(action_value)

    def fail(msg):
        res["ok"] = False
        res["error"] = msg
        return res

    def find(rows, key, value):
        return next((r for r in rows if r.get(key) == value and not r.get("deleted_at")), None)

    if action_type == "set_category":
        cat = find(lookups.get("categories", []), "name", v)
        if v == "":
            return fail("cannot_find_category")
        if cat is not None and j.get("category") and j["category"]["id"] == cat["id"]:
            return fail("already_linked_to_category")
        if cat is None:
            res["writes"].append({"table": "categories", "op": "insert", "name": v})
        res["writes"].append({"table": "category_transaction_journal", "op": "replace",
                              "category_id": None if cat is None else cat["id"], "category_name": v})
        res["audit"].append(("set_category", (j.get("category") or {}).get("name"), v))
        return res
    if action_type == "clear_category":
        res["writes"].append({"table": "category_transaction_journal", "op": "delete"})
        res["audit"].append(("clear_category", (j.get("category") or {}).get("name"), None))
        return res
    if action_type == "set_budget":
        bud = find(lookups.get("budgets", []), "name", v)
        if bud is None:
            return fail("cannot_find_budget")
        if j["type"] != "Withdrawal":
            return fail("cannot_set_budget")
        if j.get("budget") and j["budget"]["id"] == bud["id"]:
            return fail("already_linked_to_budget")
        res["writes"].append({"table": "budget_transaction_journal", "op": "replace", "budget_id": bud["id"]})
        res["audit"].append(("set_budget", (j.get("budget") or {}).get("name"), bud["name"]))
        return res
    if action_type == "clear_budget":
        res["writes"].append({"table": "budget_transaction_journal", "op": "delete"})
        res["audit"].append(("clear_budget", (j.get("budget") or {}).get("name"), None))
        return res
    if action_type == "add_tag":
        name = v.strip()
        tag = find(lookups.get("tags", []), "tag", name)
        if tag is not None and any(t["id"] == tag["id"] for t in j.get("tags", [])):
            return fail("tag_already_added")
        if tag is None:
            res["writes"].append({"table": "tags", "op": "insert", "tag": name, "tagMode": "nothing"})
        res["writes"].append({"table": "tag_transaction_journal", "op": "insert",
                              "tag_id": None if tag is None else tag["id"], "tag": name})
        res["audit"].append(("add_tag", None, name))
        return res
    if action_type == "remove_tag":
        tag = find(lookups.get("tags", []), "tag", v)
        if tag is None:
            return fail("cannot_find_tag")
        if not any(t["id"] == tag["id"] for t in j.get("tags", [])):
            return fail("cannot_unlink_tag")
        res["writes"].append({"table": "tag_transaction_journal", "op": "delete", "tag_id": tag["id"]})
        res["audit"].append(("clear_tag", tag["tag"], None))
        return res
    if action_type == "remove_all_tags":
        res["writes"].append({"table": "tag_transaction_journal", "op": "delete_all"})
        res["audit"].append(("clear_all_tags", None, None))
        return res
    if action_type in ("set_description", "append_description", "prepend_description"):
        before = _clear(j.get("description"))
        after = {"set_description": v, "append_description": before + v, "prepend_description": v + before}[action_type]
        res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"description": after}})
        res["audit"].append(("update_description", before, after))
        return res
    if action_type in ("set_notes", "append_notes", "prepend_notes"):
        before = _clear(j.get("notes"))
        after = {"set_notes": v, "append_notes": before + v, "prepend_notes": v + before}[action_type]
        res["writes"].append({"table": "notes", "op": "upsert", "text": after})
        res["audit"].append(("update_notes", before, after))
        return res
    if action_type == "clear_notes":
        if j.get("notes") is None:
            return fail("journal_already_no_notes")
        # DB::table('notes')->delete(): the note row is removed for real, not soft-deleted
        res["writes"].append({"table": "notes", "op": "hard_delete"})
        res["audit"].append(("clear_notes", j.get("notes"), None))
        return res
    accounts = [a for a in lookups.get("accounts", []) if not a.get("deleted_at")]

    def by_name(name, types):
        return next((a for a in accounts if a["name"] == name and a["type"] in types), None)

    if action_type in ("set_source_account", "set_destination_account"):
        source_side = action_type == "set_source_account"
        from accounts import expected_types
        t = j["type"]
        new = by_name(v, expected_types("source" if source_side else "destination", t))
        needs_existing = t in (("Withdrawal", "Transfer") if source_side else ("Deposit", "Transfer"))
        if needs_existing and new is None:
            return fail("cannot_find_asset")
        other = j["destination"] if source_side else j["source"]
        if new is not None and new["id"] == other["account_id"]:
            return fail("already_has_source" if source_side else "already_has_destination")
        creates = (source_side and t == "Deposit") or (not source_side and t == "Withdrawal")
        if creates:
            new = by_name(v, expected_types("source" if source_side else "destination", t))
            if new is None:
                kind = "Revenue account" if source_side else "Expense account"
                res["writes"].append({"table": "accounts", "op": "insert", "type": kind, "name": v, "active": 1})
                new = {"id": None, "name": v}
        res["writes"].append({"table": "transactions", "op": "set_account", "side": "source" if source_side else "destination",
                              "account_id": new["id"], "account_name": new["name"]})
        res["audit"].append(("set_source" if source_side else "set_destination", None, new["name"]))
        return res
    if action_type == "link_to_bill":
        bill = find(lookups.get("bills", []), "name", v)
        if bill is not None and j["type"] == "Withdrawal":
            if j.get("bill_id") == bill["id"]:
                return fail("already_linked_to_subscription")
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"bill_id": bill["id"]}})
            res["audit"].append(("set_bill", None, bill["name"]))
            return res
        return fail("cannot_find_subscription")
    if action_type in ("convert_withdrawal", "convert_deposit", "convert_transfer", "switch_accounts"):
        if j.get("group_journal_count", 1) > 1:
            return fail("split_group")
        t = j["type"]
        src, dst = j["source"], j["destination"]
        if action_type == "switch_accounts":
            if t != "Transfer":
                return fail("is_not_transfer")
            res["writes"].append({"table": "transactions", "op": "swap_accounts"})
            res["audit"].append(("switch_accounts", src["account_id"], dst["account_id"]))
            return res
        target = {"convert_withdrawal": "Withdrawal", "convert_deposit": "Deposit", "convert_transfer": "Transfer"}[action_type]
        if t == target:
            return fail(f"is_already_{target.lower()}")
        if action_type == "convert_withdrawal" and t in ("Deposit", "Transfer"):
            name = v if v != "" else (src["name"] if t == "Deposit" else dst["name"])
            opp = by_name(name, ["Loan", "Debt", "Mortgage", "Expense account", "Cash account"])
            if opp is None:
                res["writes"].append({"table": "accounts", "op": "find_or_insert", "type": "Expense account", "name": name})
            if t == "Deposit":
                res["writes"].append({"table": "transactions", "op": "set_account", "side": "source", "account_id": dst["account_id"]})
            res["writes"].append({"table": "transactions", "op": "set_account", "side": "destination",
                                  "account_id": None if opp is None else opp["id"], "account_name": name})
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"type": "Withdrawal"}})
            res["audit"].append(("update_transaction_type", t, "Withdrawal"))
            return res
        if action_type == "convert_deposit" and t in ("Withdrawal", "Transfer"):
            name = v if v != "" else (dst["name"] if t == "Withdrawal" else src["name"])
            opp = by_name(name, ["Loan", "Debt", "Mortgage", "Revenue account", "Cash account"])
            if opp is None:
                res["writes"].append({"table": "accounts", "op": "find_or_insert", "type": "Revenue account", "name": name})
            if t == "Withdrawal":
                res["writes"].append({"table": "transactions", "op": "set_account", "side": "destination", "account_id": src["account_id"]})
            res["writes"].append({"table": "transactions", "op": "set_account", "side": "source",
                                  "account_id": None if opp is None else opp["id"], "account_name": name})
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"type": "Deposit", "bill_id": None}})
            res["audit"].append(("update_transaction_type", t, "Deposit"))
            return res
        if action_type == "convert_transfer" and t in ("Withdrawal", "Deposit"):
            expected = src["type"] if t == "Withdrawal" else dst["type"]
            opp = by_name(v, [expected])
            if opp is None:
                return fail("no_valid_opposing")
            side = "destination" if t == "Withdrawal" else "source"
            same = src if t == "Withdrawal" else dst
            if same["account_id"] == opp["id"]:
                return fail("already_has_source_asset" if t == "Withdrawal" else "already_has_destination_asset")
            res["writes"].append({"table": "transactions", "op": "set_account", "side": side, "account_id": opp["id"]})
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"type": "Transfer", "bill_id": None}})
            res["audit"].append(("update_transaction_type", t, "Transfer"))
            return res
        return fail(f"unsupported_transaction_type_{target.lower()}")
    if action_type == "update_piggy":
        piggy = next((p for p in lookups.get("piggy_banks", []) if p["name"] == v and not p.get("deleted_at")), None)
        if piggy is None:
            return fail("cannot_find_piggy")
        if j["source"]["account_id"] == piggy["account_id"]:
            res["writes"].append({"table": "piggy_bank_repetitions", "op": "remove", "piggy_bank_id": piggy["id"],
                                  "amount": j["destination"]["amount"]})
            res["audit"].append(("remove_from_piggy", None, {"amount": j["destination"]["amount"], "piggy": piggy["name"]}))
            return res
        if j["destination"]["account_id"] == piggy["account_id"]:
            res["writes"].append({"table": "piggy_bank_repetitions", "op": "add", "piggy_bank_id": piggy["id"],
                                  "amount": j["destination"]["amount"]})
            res["audit"].append(("add_to_piggy", None, {"amount": j["destination"]["amount"], "piggy": piggy["name"]}))
            return res
        return fail("no_link_piggy")
    if action_type == "delete_transaction":
        if j.get("group_journal_count", 1) == 1:
            res["writes"].append({"table": "transaction_groups", "op": "destroy", "group_id": j["group_id"]})
            res["audit"].append(("delete_group", None, None))
            return res
        res["writes"].append({"table": "transaction_journals", "op": "destroy", "journal_id": j["group_id"]})
        res["audit"].append(("delete_journal", None, None))
        return res
    if action_type in ("append_descr_to_notes", "move_descr_to_notes"):
        note = _clear(j.get("notes"))
        desc = _clear(j.get("description"))
        after = (note + "  \n" + desc).strip() if note != "" else desc
        res["writes"].append({"table": "notes", "op": "upsert", "text": after})
        res["audit"].append(("update_notes", note, after))
        if action_type == "move_descr_to_notes":
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"description": "(no description)"}})
            res["audit"].insert(0, ("update_description", desc, "(no description)"))
        return res
    if action_type in ("append_notes_to_descr", "move_notes_to_descr"):
        note = j.get("notes")
        desc = _clear(j.get("description"))
        if action_type == "append_notes_to_descr":
            if note is None or note == "":
                return fail("new_notes_empty")
            after = (desc + " " + note).strip()
            res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"description": after}})
            res["audit"].append(("update_description", desc, after))
            return res
        if note is None or note == "":
            if note == "":
                res["writes"].append({"table": "notes", "op": "delete"})
            return fail("new_notes_empty")
        res["writes"].append({"table": "transaction_journals", "op": "update", "fields": {"description": note}})
        res["writes"].append({"table": "notes", "op": "delete"})
        res["audit"].append(("update_description", desc, note))
        res["audit"].append(("clear_notes", note, None))
        return res
    raise KeyError(f"No such rule action: {action_type}")
