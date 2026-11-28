"""Rule validation, matching and actions of Firefly III 5.4.0.

A rule fires through the transaction search: each trigger becomes a search operator applied by the
group collector (SQL). This module reproduces those filters over plain dicts.

journal (one split, its stored values joined):
    {'journal_id', 'group_id', 'type' ('Withdrawal'|'Deposit'|'Transfer'|'Opening balance'|'Reconciliation'),
     'description', 'group_title' (None when NULL), 'date', 'created_at', 'updated_at' (datetimes),
     'source_account_id', 'destination_account_id', 'source_amount' (negative text),
     'destination_amount' (positive text), 'currency_id', 'foreign_currency_id' (of the source transaction),
     'category_ids', 'budget_ids', 'tag_ids' (lists), 'bill_id', 'note_texts' (texts of firefly.notes rows of
     the journal, soft-deleted ones included, as the SQL join does), 'attachment_count' (firefly.attachments rows
     of the journal, soft-deleted included), 'meta' ({'external_id': raw data text, 'internal_reference': raw}),
     and for actions: 'source_account_name', 'destination_account_name', 'source_account_type',
     'current_note' (text of the journal's note or None), 'group_journal_count'}
context (the user's other rows):
    {'accounts': [{'id','name','type','iban','account_number','active','order','account_type_id'}],
     'cash_account_id', 'categories': [{'id','name'}], 'budgets': [{'id','name','active','order'}],
     'bills': [{'id','name'}], 'tags': [{'id','tag'}], 'currencies': [{'id','code','name'}],
     'piggy_banks': [{'id','name','account_id','targetamount','currentamount'}]}

SQL LIKE and '=' are compared case-insensitively here, as on MySQL's default collations
(questions Q3). Standard library only.
"""
import re
from datetime import datetime, time

from money import bc, bc_comp, positive, negative
from periods import parse_date_string, is_date_range, parse_date_range

# config/firefly.php#search.operators: name -> (alias_for or None, needs_context)
OPERATORS = {
    'user_action': (None, True), 'description_starts': (None, True), 'description_ends': (None, True),
    'description_contains': (None, True), 'description_is': (None, True), 'currency_is': (None, True),
    'foreign_currency_is': (None, True), 'has_attachments': (None, False), 'has_no_category': (None, False),
    'has_any_category': (None, False), 'has_no_budget': (None, False), 'has_any_budget': (None, False),
    'has_no_tag': (None, False), 'has_any_tag': (None, False), 'notes_contain': (None, True),
    'notes_start': (None, True), 'notes_end': (None, True), 'notes_are': (None, True), 'no_notes': (None, False),
    'any_notes': (None, False), 'journal_id': (None, True), 'amount_exactly': (None, True),
    'amount_is': ('amount_exactly', True), 'amount': ('amount_exactly', True), 'amount_less': (None, True),
    'amount_max': ('amount_less', True), 'amount_more': (None, True), 'amount_min': ('amount_more', True),
    'source_account_is': (None, True), 'from_account_is': ('source_account_is', True),
    'source_is_cash': (None, False), 'destination_is_cash': (None, False), 'account_is_cash': (None, False),
    'source_account_contains': (None, True), 'from_account_contains': ('source_account_contains', True),
    'source': ('source_account_contains', True), 'from': ('source_account_contains', True),
    'source_account_starts': (None, True), 'from_account_starts': ('source_account_starts', True),
    'source_account_ends': (None, True), 'from_account_ends': ('source_account_ends', True),
    'source_account_id': (None, True), 'from_account_id': ('source_account_id', True),
    'source_account_nr_is': (None, True), 'from_account_nr_is': ('source_account_nr_is', True),
    'source_account_nr_contains': (None, True), 'from_account_nr_contains': ('source_account_nr_contains', True),
    'source_account_nr_starts': (None, True), 'from_account_nr_starts': ('source_account_nr_starts', True),
    'source_account_nr_ends': (None, True), 'from_account_nr_ends': ('source_account_nr_ends', True),
    'destination_account_is': (None, True), 'to_account_is': ('destination_account_is', True),
    'destination_account_contains': (None, True), 'to_account_contains': ('destination_account_contains', True),
    'destination': ('destination_account_contains', True), 'to': ('destination_account_contains', True),
    'destination_account_starts': (None, True), 'to_account_starts': ('destination_account_starts', True),
    'destination_account_ends': (None, True), 'to_account_ends': ('destination_account_ends', True),
    'destination_account_id': (None, True), 'to_account_id': ('destination_account_id', True),
    'destination_account_nr_is': (None, True), 'to_account_nr_is': ('destination_account_nr_is', True),
    'destination_account_nr_contains': (None, True),
    'to_account_nr_contains': ('destination_account_nr_contains', True),
    'destination_account_nr_starts': (None, True), 'to_account_nr_starts': ('destination_account_nr_starts', True),
    'destination_account_nr_ends': (None, True), 'to_account_nr_ends': ('destination_account_nr_ends', True),
    'account_id': (None, True), 'category_is': (None, True), 'category': ('category_is', True),
    'budget_is': (None, True), 'budget': ('budget_is', True), 'bill_is': (None, True), 'bill': ('bill_is', True),
    'transaction_type': (None, True), 'type': ('transaction_type', True), 'date_is': (None, True),
    'date': ('date_is', True), 'on': ('date_is', True), 'date_before': (None, True),
    'before': ('date_before', True), 'date_after': (None, True), 'after': ('date_after', True),
    'tag_is': (None, True), 'tag': ('tag_is', True), 'created_on': (None, True), 'created_at': ('created_on', True),
    'updated_on': (None, True), 'updated_at': ('updated_on', True), 'external_id': (None, True),
    'internal_reference': (None, True),
}

RULE_ACTIONS = ['set_category', 'clear_category', 'set_budget', 'clear_budget', 'add_tag', 'remove_tag',
                'remove_all_tags', 'set_description', 'append_description', 'prepend_description',
                'set_source_account', 'set_destination_account', 'set_notes', 'append_notes', 'prepend_notes',
                'clear_notes', 'link_to_bill', 'convert_withdrawal', 'convert_deposit', 'convert_transfer',
                'update_piggy', 'delete_transaction']

_NUMERIC = re.compile(r'^[ \t\n\r\v\f]*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$')


def _is_numeric(value) -> bool:
    """PHP 7 is_numeric on a string."""
    return value is not None and _NUMERIC.match(str(value)) is not None


def root_operator(name: str) -> str:
    """The operator an alias stands for (amount → amount_exactly, from → source_account_contains, …).
    Unknown names raise, as the app throws.
    Basis: ``app/Support/Search/OperatorQuerySearch.php#getRootOperator``; ``config/firefly.php#search.operators``.
    """
    if name not in OPERATORS:
        raise ValueError('No configuration for search operator "%s"' % name)
    alias = OPERATORS[name][0]
    return alias if alias is not None else name


def rule_trigger_value_valid(trigger_type: str, value: str, transaction_type_names: list, today) -> bool:
    """The app's check of a non-empty trigger value (the check is not run on empty values).

    amount_less/amount_more/amount_exactly: is_numeric; the old name triggers (from_account_*,
    to_account_*, description_*, category_is, budget_is, tag_is, currency_is, notes_*): non-empty;
    transaction_type: exactly one firefly.transaction_types row named ucfirst(value). Every other type —
    including date triggers after their date parses — ends in a lookup of the type name in a plain list,
    which always fails, so the value is refused (questions Q6).
    Basis: ``app/Validation/FireflyValidator.php#validateRuleTriggerValue``.
    """
    if trigger_type is None or trigger_type == 'invalid':
        return False
    if trigger_type in ('amount_less', 'amount_more', 'amount_exactly'):
        return _is_numeric(value)
    length = ['from_account_starts', 'from_account_ends', 'from_account_is', 'from_account_contains',
              'to_account_starts', 'to_account_ends', 'to_account_is', 'to_account_contains', 'description_starts',
              'description_ends', 'description_contains', 'description_is', 'category_is', 'budget_is', 'tag_is',
              'currency_is', 'notes_contain', 'notes_start', 'notes_end', 'notes_are']
    if trigger_type in length:
        return value != ''
    if trigger_type == 'transaction_type':
        name = value[:1].upper() + value[1:]
        return sum(1 for t in transaction_type_names if t == name) == 1
    if trigger_type in ('date_is', 'created_on', 'updated_on', 'date_before', 'date_after'):
        try:
            parse_date_string(value, today)
        except ValueError:
            return False
    return False


def rule_action_value_valid(action_type: str, value: str, budget_names: list, bill_names: list,
                            asset_or_liability_account_names: list) -> bool:
    """The app's check of an action value: set_budget → exactly one of the user's budgets has that exact
    name; link_to_bill → a bill of the user has that exact name; convert_transfer → an account of type
    Default/Asset account, Loan, Debt, Mortgage or Credit card has that exact name; update_piggy → after
    ',' → '.', non-empty and is_numeric; any other known action → valid; 'invalid' → invalid.
    Basis: ``app/Validation/FireflyValidator.php#validateRuleActionValue``.
    """
    value = value or ''
    if action_type is None or action_type == 'invalid':
        return False
    if action_type == 'set_budget':
        return sum(1 for name in budget_names if name == value) == 1
    if action_type == 'link_to_bill':
        return value in bill_names
    if action_type == 'convert_transfer':
        return value in asset_or_liability_account_names
    if action_type == 'update_piggy':
        value = value.replace(',', '.')
        return value != '' and _is_numeric(value)
    return True


def _like(text, pattern: str) -> bool:
    """SQL LIKE with % and _ wildcards, case-insensitive (questions Q3). NULL never matches."""
    if text is None:
        return False
    regex = ''
    for char in pattern:
        if char == '%':
            regex += '.*'
        elif char == '_':
            regex += '.'
        else:
            regex += re.escape(char)
    return re.fullmatch(regex, str(text), re.IGNORECASE | re.DOTALL) is not None


def _eq(text, value) -> bool:
    return text is not None and str(text).lower() == str(value).lower()


def _search_accounts(context: dict, query: str, types: list) -> list:
    """AccountRepository::searchAccount: active accounts of the types whose name contains every
    space-separated part, sorted by order, type id, name, first 25."""
    found = []
    for account in context.get('accounts', []):
        if not account.get('active', True) or account['type'] not in types:
            continue
        if query != '' and not all(_like(account['name'], '%' + part + '%') for part in query.split(' ')):
            continue
        found.append(account)
    found.sort(key=lambda a: (a.get('order', 0), a.get('account_type_id', 0), a['name']))
    return found[:25]


def _search_accounts_nr(context: dict, query: str, types: list) -> list:
    found = []
    for account in context.get('accounts', []):
        if not account.get('active', True) or account['type'] not in types:
            continue
        if query != '':
            ok = True
            for part in query.split(' '):
                pattern = '%' + part + '%'
                if not (_like(account.get('iban'), pattern) or _like(account.get('account_number'), pattern)):
                    ok = False
            if not ok:
                continue
        found.append(account)
    found.sort(key=lambda a: (a.get('order', 0), a.get('account_type_id', 0), a['name']))
    return found[:25]


_STR = {
    1: lambda hay, needle: hay.startswith(needle),
    2: lambda hay, needle: hay.endswith(needle),
    3: lambda hay, needle: needle in hay,
    4: lambda hay, needle: hay == needle,
}

_SOURCE_TYPES = ['Asset account', 'Mortgage', 'Loan', 'Debt', 'Revenue account']
_DEST_TYPES = ['Asset account', 'Mortgage', 'Loan', 'Debt', 'Expense account']


def _account_filter(context, value, direction, position, numbers=False):
    """Returns a set of account ids to filter on, or None when the app applies no filter."""
    types = _SOURCE_TYPES if direction == 1 else _DEST_TYPES
    method = _STR[position]
    if numbers:
        accounts = _search_accounts_nr(context, value, types)
        filtered = [a for a in accounts
                    if method((a.get('iban') or '').lower(), value.lower())
                    or method((a.get('account_number') or '').lower(), value.lower())]
    else:
        accounts = _search_accounts(context, value, types)
        filtered = [a for a in accounts if method(a['name'].lower(), value.lower())]
    if not accounts or not filtered:
        return None
    return {a['id'] for a in filtered}


def _find_currency(context, value):
    if '(' in value and ')' in value:
        value = value.split(' ')[-1].strip('() \t\n\r\0\x0b')
    for currency in context.get('currencies', []):
        if currency['code'] == value:
            return currency
    for currency in context.get('currencies', []):
        if currency['name'] == value:
            return currency
    return None


def _date_range(value, today):
    if is_date_range(value):
        return parse_date_range(value, today)
    day = parse_date_string(value, today)
    return day, day


def _apply_operator(operator: str, value: str, journal: dict, context: dict, today, words: list):
    """Returns True/False for a filter, or None when the operator adds no filter (or only words)."""
    op = root_operator(operator)
    date = journal['date']
    if op == 'user_action':
        return None
    account_ops = {
        'source_account_starts': (1, 1, False), 'source_account_ends': (1, 2, False),
        'source_account_is': (1, 4, False), 'source_account_contains': (1, 3, False),
        'source_account_nr_starts': (1, 1, True), 'source_account_nr_ends': (1, 2, True),
        'source_account_nr_is': (1, 4, True), 'source_account_nr_contains': (1, 3, True),
        'destination_account_starts': (2, 1, False), 'destination_account_ends': (2, 2, False),
        'destination_account_is': (2, 4, False), 'destination_account_contains': (2, 3, False),
        'destination_account_nr_starts': (2, 1, True), 'destination_account_nr_ends': (2, 2, True),
        'destination_account_nr_is': (2, 4, True), 'destination_account_nr_contains': (2, 3, True),
    }
    if op in account_ops:
        direction, position, numbers = account_ops[op]
        ids = _account_filter(context, value, direction, position, numbers)
        if ids is None:
            return None
        side = journal['source_account_id'] if direction == 1 else journal['destination_account_id']
        return side in ids
    accounts_by_id = {a['id']: a for a in context.get('accounts', [])}
    if op == 'source_account_id':
        return None if _php_int(value) not in accounts_by_id else journal['source_account_id'] == _php_int(value)
    if op == 'destination_account_id':
        return None if _php_int(value) not in accounts_by_id else journal['destination_account_id'] == _php_int(value)
    if op == 'account_id':
        ids = {_php_int(p) for p in value.split(',') if _php_int(p) in accounts_by_id}
        if not ids:
            return None
        return journal['source_account_id'] in ids or journal['destination_account_id'] in ids
    if op == 'journal_id':
        return str(journal['journal_id']) in [p.strip() for p in value.split(',')]
    if op in ('source_is_cash', 'destination_is_cash', 'account_is_cash'):
        cash = context.get('cash_account_id')
        if op == 'source_is_cash':
            return journal['source_account_id'] == cash
        if op == 'destination_is_cash':
            return journal['destination_account_id'] == cash
        return cash in (journal['source_account_id'], journal['destination_account_id'])
    title = journal.get('group_title')
    if op == 'description_starts':
        return _like(journal['description'], value + '%') or _like(title, value + '%')
    if op == 'description_ends':
        return _like(journal['description'], '%' + value) or _like(title, '%' + value)
    if op == 'description_is':
        return _eq(journal['description'], value) or _eq(title, value)
    if op == 'description_contains':
        words.append(value)
        return None
    if op in ('currency_is', 'foreign_currency_is'):
        currency = _find_currency(context, value)
        if currency is None:
            return None
        if op == 'currency_is':
            return currency['id'] in (journal['currency_id'], journal.get('foreign_currency_id'))
        return journal.get('foreign_currency_id') == currency['id']
    if op == 'has_attachments':
        return journal.get('attachment_count', 0) > 0
    if op == 'has_no_category':
        return not journal.get('category_ids')
    if op == 'has_any_category':
        return bool(journal.get('category_ids'))
    if op == 'category_is':
        found = [c['id'] for c in context.get('categories', []) if _like(c['name'], '%' + value + '%')][:25]
        return None if not found else any(c in found for c in journal.get('category_ids', []))
    if op == 'has_no_budget':
        return not journal.get('budget_ids')
    if op == 'has_any_budget':
        return bool(journal.get('budget_ids'))
    if op == 'budget_is':
        budgets = [b for b in context.get('budgets', []) if b.get('active', True) and _like(b['name'], '%' + value + '%')]
        budgets.sort(key=lambda b: (b.get('order', 0), b['name']))
        found = [b['id'] for b in budgets][:25]
        return None if not found else any(b in found for b in journal.get('budget_ids', []))
    if op == 'bill_is':
        found = [b['id'] for b in context.get('bills', []) if _like(b['name'], '%' + value + '%')][:25]
        return None if not found else journal.get('bill_id') in found
    if op == 'has_no_tag':
        return not journal.get('tag_ids')
    if op == 'has_any_tag':
        return bool(journal.get('tag_ids'))
    if op == 'tag_is':
        found = [t['id'] for t in context.get('tags', []) if _like(t['tag'], '%' + value + '%')]
        return None if not found else any(t in found for t in journal.get('tag_ids', []))
    notes = journal.get('note_texts', [])
    if op == 'notes_contain':
        return any(_like(n, '%' + value + '%') for n in notes)
    if op == 'notes_start':
        return any(_like(n, value + '%') for n in notes)
    if op == 'notes_end':
        return any(_like(n, '%' + value) for n in notes)
    if op == 'notes_are':
        return any(_eq(n, value) for n in notes)
    if op == 'no_notes':
        return not notes
    if op == 'any_notes':
        return bool(notes)
    if op == 'amount_exactly':
        return bc_comp(journal['source_amount'], negative(positive(value))) == 0
    if op == 'amount_less':
        return bc_comp(journal['destination_amount'], positive(value)) <= 0
    if op == 'amount_more':
        return bc_comp(journal['destination_amount'], positive(value)) >= 0
    if op == 'transaction_type':
        return journal['type'] == value[:1].upper() + value[1:]
    if op == 'date_is':
        start, end = _date_range(value, today)
        return datetime.combine(start, time()) <= date <= datetime.combine(end, time(23, 59, 59))
    if op == 'date_before':
        start, _ = _date_range(value, today)
        return date <= datetime.combine(start, time())
    if op == 'date_after':
        _, end = _date_range(value, today)
        return date >= datetime.combine(end, time())
    if op in ('created_on', 'updated_on'):
        moment = journal['created_at'] if op == 'created_on' else journal['updated_at']
        day = datetime.fromisoformat(value[:10]).date()
        return datetime.combine(day, time()) <= moment <= datetime.combine(day, time(23, 59, 59))
    if op in ('external_id', 'internal_reference'):
        return _like((journal.get('meta') or {}).get(op), '%' + value + '%')
    raise ValueError('Unsupported search operator: "%s"' % op)


def _php_int(text) -> int:
    match = re.match(r'^\s*([+-]?\d+)', str(text))
    return int(match.group(1)) if match else 0


def journal_matches_query(conditions: list, journal: dict, context: dict, today) -> bool:
    """One search as the rule engine runs it: every operator filter must hold; words collected from
    description_contains must all appear in the description, or all in the group title. A query with
    no words and no applied operator raises (the app throws 'Search query is empty').
    Basis: ``app/Support/Search/OperatorQuerySearch.php#parseQuery/#updateCollector/#searchTransactions``;
    ``app/Helpers/Collector/GroupCollector.php``; ``app/Helpers/Collector/Extensions/*.php``.
    """
    words = []
    applied = 0
    for operator, value in conditions:
        if operator.lower() not in OPERATORS:
            continue
        result = _apply_operator(operator.lower(), value, journal, context, today, words)
        if result is None:
            if root_operator(operator.lower()) in ('date_is', 'date_before', 'date_after'):
                applied += 1
            continue
        applied += 1
        if result is False:
            return False
    if not words and applied == 0:
        raise ValueError('Search query is empty.')
    if words:
        in_description = all(_like(journal['description'], '%' + w + '%') for w in words)
        in_title = all(_like(journal.get('group_title'), '%' + w + '%') for w in words)
        if not (in_description or in_title):
            return False
    return True


def journal_matches_trigger(trigger_type: str, value: str, journal: dict, context: dict, today) -> bool:
    """Whether one trigger alone matches the journal (a non-strict rule's single search, plus the
    engine's journal_id operator for the journal itself).
    Basis: ``app/TransactionRules/Engine/SearchRuleEngine.php#findNonStrictRule``.
    """
    conditions = [(trigger_type, value), ('journal_id', str(journal['journal_id']))]
    return journal_matches_query(conditions, journal, context, today)


def journal_matches_rule(strict: bool, triggers: list, journal: dict, context: dict, today) -> bool:
    """Whether a rule fires on a journal after a store or update (the engine adds journal_id).

    triggers: [(trigger_type, trigger_value), …] in stored order. Strict: all triggers in one search,
    where a later trigger of the same type replaces an earlier one; non-strict: any single trigger other
    than user_action (a rule with only user_action never matches).
    Basis: ``app/TransactionRules/Engine/SearchRuleEngine.php#findStrictRule/#findNonStrictRule``.
    """
    extra = ('journal_id', str(journal['journal_id']))
    if strict:
        merged = {}
        for trigger_type, value in triggers:
            merged[trigger_type] = value
        merged[extra[0]] = extra[1]
        return journal_matches_query(list(merged.items()), journal, context, today)
    for trigger_type, value in triggers:
        if trigger_type == 'user_action':
            continue
        if journal_matches_trigger(trigger_type, value, journal, context, today):
            return True
    return False


def action_effect(action_type: str, value: str, journal: dict, context: dict) -> dict:
    """The writes one rule action makes on one journal, as a dict {'ok': bool, 'writes': [...]}.

    Each write is {'op': 'set'|'insert'|'delete'|'create'|'destroy', 'table': …, …}. Lookups use the
    user's rows in `context`; 'create' entries mean the app creates that row first (find-or-create).
    Basis: ``app/TransactionRules/Actions/*.php#actOnArray``.
    """
    jid = journal['journal_id']
    writes = []
    t = journal['type']
    if action_type == 'set_category':
        if value == '':
            return {'ok': False, 'writes': []}
        cat = next((c for c in context.get('categories', []) if c['name'] == value), None)
        if cat is None:
            writes.append({'op': 'create', 'table': 'categories', 'name': value})
        writes.append({'op': 'delete', 'table': 'category_transaction_journal', 'transaction_journal_id': jid})
        writes.append({'op': 'insert', 'table': 'category_transaction_journal', 'transaction_journal_id': jid,
                       'category': cat['id'] if cat else value})
        return {'ok': True, 'writes': writes}
    if action_type == 'clear_category':
        return {'ok': True, 'writes': [{'op': 'delete', 'table': 'category_transaction_journal', 'transaction_journal_id': jid}]}
    if action_type == 'set_budget':
        budget = next((b for b in context.get('budgets', []) if b['name'] == value), None)
        if budget is None:
            return {'ok': False, 'writes': []}
        if t != 'Withdrawal':
            return {'ok': True, 'writes': []}
        return {'ok': True, 'writes': [
            {'op': 'delete', 'table': 'budget_transaction_journal', 'transaction_journal_id': jid},
            {'op': 'insert', 'table': 'budget_transaction_journal', 'transaction_journal_id': jid, 'budget_id': budget['id']}]}
    if action_type == 'clear_budget':
        return {'ok': True, 'writes': [{'op': 'delete', 'table': 'budget_transaction_journal', 'transaction_journal_id': jid}]}
    if action_type == 'add_tag':
        name = value.strip()
        tag = next((g for g in context.get('tags', []) if g['tag'] == name), None)
        if tag is None:
            writes.append({'op': 'create', 'table': 'tags', 'tag': name, 'tagMode': 'nothing'})
        elif tag['id'] in journal.get('tag_ids', []):
            return {'ok': False, 'writes': []}
        writes.append({'op': 'insert', 'table': 'tag_transaction_journal', 'transaction_journal_id': jid,
                       'tag': tag['id'] if tag else name})
        return {'ok': True, 'writes': writes}
    if action_type == 'remove_tag':
        tag = next((g for g in context.get('tags', []) if g['tag'] == value), None)
        if tag is None:
            return {'ok': True, 'writes': []}
        return {'ok': True, 'writes': [{'op': 'delete', 'table': 'tag_transaction_journal', 'transaction_journal_id': jid, 'tag_id': tag['id']}]}
    if action_type == 'remove_all_tags':
        return {'ok': True, 'writes': [{'op': 'delete', 'table': 'tag_transaction_journal', 'transaction_journal_id': jid}]}
    if action_type in ('set_description', 'append_description', 'prepend_description'):
        new = {'set_description': value, 'append_description': journal['description'] + value,
               'prepend_description': value + journal['description']}[action_type]
        return {'ok': True, 'writes': [{'op': 'set', 'table': 'transaction_journals', 'id': jid, 'description': new}]}
    if action_type in ('set_notes', 'append_notes', 'prepend_notes'):
        current = journal.get('current_note')
        old = current if current is not None else ''
        new = {'set_notes': value, 'append_notes': old + value, 'prepend_notes': value + old}[action_type]
        op = 'set' if current is not None else 'insert'
        return {'ok': True, 'writes': [{'op': op, 'table': 'notes', 'noteable_type': 'FireflyIII\\Models\\TransactionJournal',
                                        'noteable_id': jid, 'text': new}]}
    if action_type == 'clear_notes':
        return {'ok': True, 'writes': [{'op': 'destroy', 'table': 'notes', 'noteable_type': 'FireflyIII\\Models\\TransactionJournal', 'noteable_id': jid}]}
    accounts = context.get('accounts', [])

    def by_name(name, types):
        return next((a for a in accounts if a['name'] == name and a['type'] in types), None)
    if action_type == 'set_source_account':
        from transactions import EXPECTED_SOURCE_TYPES
        allowed = EXPECTED_SOURCE_TYPES['source'].get(t, [])
        account = by_name(value, allowed)
        if t in ('Withdrawal', 'Transfer') and account is None:
            return {'ok': False, 'writes': []}
        if t == 'Deposit':
            account = by_name(value, EXPECTED_SOURCE_TYPES['source']['Deposit'])
            if account is None:
                writes.append({'op': 'create', 'table': 'accounts', 'name': value, 'type': 'Revenue account'})
        if account is None and t != 'Deposit':
            return {'ok': False, 'writes': []}
        writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'source',
                       'account': account['id'] if account else value})
        return {'ok': True, 'writes': writes}
    if action_type == 'set_destination_account':
        from transactions import SOURCE_DESTS
        source_type = journal.get('source_account_type')
        expected = SOURCE_DESTS.get(t, {}).get(source_type)
        if expected is None:
            return {'ok': False, 'writes': []}
        account = by_name(value, expected)
        if account is None and 'Expense account' in expected:
            account = by_name(value, ['Expense account'])
            if account is None:
                writes.append({'op': 'create', 'table': 'accounts', 'name': value, 'type': 'Expense account'})
        elif account is None:
            return {'ok': False, 'writes': []}
        writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'destination',
                       'account': account['id'] if account else value})
        return {'ok': True, 'writes': writes}
    if action_type == 'link_to_bill':
        bill = next((b for b in context.get('bills', []) if b['name'] == value), None)
        if bill is not None and t == 'Withdrawal':
            return {'ok': True, 'writes': [{'op': 'set', 'table': 'transaction_journals', 'id': jid, 'bill_id': bill['id']}]}
        return {'ok': False, 'writes': []}
    if action_type == 'convert_withdrawal':
        if t == 'Withdrawal' or t not in ('Deposit', 'Transfer'):
            return {'ok': False, 'writes': []}
        name = value if value != '' else (journal['source_account_name'] if t == 'Deposit' else journal['destination_account_name'])
        expense = by_name(name, ['Expense account'])
        if expense is None:
            writes.append({'op': 'create', 'table': 'accounts', 'name': name, 'type': 'Expense account'})
        if t == 'Deposit':
            writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'source',
                           'account': journal['destination_account_id']})
        writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'destination',
                       'account': expense['id'] if expense else name})
        writes.append({'op': 'set', 'table': 'transaction_journals', 'id': jid, 'type': 'Withdrawal'})
        return {'ok': True, 'writes': writes}
    if action_type == 'convert_deposit':
        if t == 'Deposit' or t not in ('Withdrawal', 'Transfer'):
            return {'ok': False, 'writes': []}
        name = value if value != '' else (journal['destination_account_name'] if t == 'Withdrawal' else journal['source_account_name'])
        revenue = by_name(name, ['Revenue account'])
        if revenue is None:
            writes.append({'op': 'create', 'table': 'accounts', 'name': name, 'type': 'Revenue account'})
        writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'source',
                       'account': revenue['id'] if revenue else name})
        if t == 'Withdrawal':
            writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'destination',
                           'account': journal['source_account_id']})
        writes.append({'op': 'set', 'table': 'transaction_journals', 'id': jid, 'type': 'Deposit'})
        return {'ok': True, 'writes': writes}
    if action_type == 'convert_transfer':
        if t == 'Transfer':
            return {'ok': False, 'writes': []}
        asset = by_name(value, ['Asset account', 'Loan', 'Debt', 'Mortgage'])
        if asset is None:
            return {'ok': False, 'writes': []}
        if t == 'Withdrawal':
            if journal['source_account_id'] == asset['id']:
                return {'ok': False, 'writes': []}
            writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'destination', 'account': asset['id']})
        elif t == 'Deposit':
            if journal['destination_account_id'] == asset['id']:
                return {'ok': False, 'writes': []}
            writes.append({'op': 'set', 'table': 'transactions', 'transaction_journal_id': jid, 'side': 'source', 'account': asset['id']})
        else:
            return {'ok': False, 'writes': []}
        writes.append({'op': 'set', 'table': 'transaction_journals', 'id': jid, 'type': 'Transfer'})
        return {'ok': True, 'writes': writes}
    if action_type == 'update_piggy':
        if t != 'Transfer':
            return {'ok': False, 'writes': []}
        piggy = next((p for p in context.get('piggy_banks', []) if p['name'] == value), None)
        if piggy is None:
            return {'ok': False, 'writes': []}
        amount = journal['destination_amount']
        current = piggy['currentamount']
        if journal['source_account_id'] == piggy['account_id']:
            to_remove = current
            amount = amount if bc_comp(amount, to_remove) == -1 else to_remove
            if bc_comp('0', amount) == 0 or bc_comp(amount, current) > 0:
                return {'ok': True, 'writes': []}
            signed = negative(amount)
        elif journal['destination_account_id'] == piggy['account_id']:
            room = str(bc(piggy['targetamount']) - bc(current))
            amount = amount if bc_comp(amount, room) == -1 else room
            if bc_comp('0', amount) == 0:
                return {'ok': True, 'writes': []}
            # canAddAmount (left on account) is checked by the caller with balances.can_add_to_piggy
            signed = positive(amount)
        else:
            return {'ok': True, 'writes': []}
        return {'ok': True, 'writes': [
            {'op': 'set', 'table': 'piggy_bank_repetitions', 'piggy_bank_id': piggy['id'], 'currentamount_delta': signed},
            {'op': 'insert', 'table': 'piggy_bank_events', 'piggy_bank_id': piggy['id'], 'transaction_journal_id': None,
             'date': 'now', 'amount': signed},
            {'op': 'insert', 'table': 'piggy_bank_events', 'piggy_bank_id': piggy['id'], 'transaction_journal_id': jid,
             'date': journal['date'].strftime('%Y-%m-%d'), 'amount': signed}]}
    if action_type == 'delete_transaction':
        if journal.get('group_journal_count', 1) == 1:
            return {'ok': True, 'writes': [{'op': 'destroy', 'table': 'transaction_groups', 'id': journal['group_id']}]}
        # as written: the journal whose id equals the group id is destroyed (questions Q9)
        return {'ok': True, 'writes': [{'op': 'destroy', 'table': 'transaction_journals', 'id': journal['group_id']}]}
    raise ValueError('Unknown rule action "%s"' % action_type)
