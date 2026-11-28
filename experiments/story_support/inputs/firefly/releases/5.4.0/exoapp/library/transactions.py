"""Transaction write logic of Firefly III 5.4.0 that the state schema cannot express.

Accounts are dicts {'id': int, 'name': str, 'type': <firefly.account_types.type>} of the user's
non-deleted accounts. Standard library only.
"""
import hashlib
from datetime import datetime

ASSET = 'Asset account'
CASH = 'Cash account'
EXPENSE = 'Expense account'
REVENUE = 'Revenue account'
INITIAL = 'Initial balance account'
RECONCILIATION = 'Reconciliation account'
LOAN = 'Loan'
DEBT = 'Debt'
MORTGAGE = 'Mortgage'

# config/firefly.php#expected_source_types
EXPECTED_SOURCE_TYPES = {
    'source': {
        'Withdrawal': [ASSET, LOAN, DEBT, MORTGAGE],
        'Deposit': [REVENUE, CASH, LOAN, DEBT, MORTGAGE, INITIAL, RECONCILIATION],
        'Transfer': [ASSET, LOAN, DEBT, MORTGAGE],
        'Opening balance': [INITIAL, ASSET, LOAN, DEBT, MORTGAGE],
        'Reconciliation': [RECONCILIATION, ASSET],
        'none': [ASSET, EXPENSE, REVENUE, LOAN, DEBT, MORTGAGE],
    },
    'destination': {
        'Withdrawal': [EXPENSE, CASH, LOAN, DEBT, MORTGAGE],
        'Deposit': [ASSET, LOAN, DEBT, MORTGAGE],
        'Transfer': [ASSET, LOAN, DEBT, MORTGAGE],
        'Opening balance': [INITIAL, ASSET, LOAN, DEBT, MORTGAGE],
        'Reconciliation': [RECONCILIATION, ASSET],
    },
}

# config/firefly.php#source_dests
SOURCE_DESTS = {
    'Withdrawal': {ASSET: [EXPENSE, LOAN, DEBT, MORTGAGE, CASH], LOAN: [EXPENSE, CASH], DEBT: [EXPENSE, CASH],
                   MORTGAGE: [EXPENSE, CASH]},
    'Deposit': {REVENUE: [ASSET, LOAN, DEBT, MORTGAGE], CASH: [ASSET, LOAN, DEBT, MORTGAGE], LOAN: [ASSET],
                DEBT: [ASSET], MORTGAGE: [ASSET]},
    'Transfer': {ASSET: [ASSET], LOAN: [LOAN, DEBT, MORTGAGE], DEBT: [LOAN, DEBT, MORTGAGE],
                 MORTGAGE: [LOAN, DEBT, MORTGAGE]},
    'Opening balance': {ASSET: [INITIAL], LOAN: [INITIAL], DEBT: [INITIAL], MORTGAGE: [INITIAL],
                        INITIAL: [ASSET, LOAN, DEBT, MORTGAGE]},
    'Reconciliation': {RECONCILIATION: [ASSET], ASSET: [RECONCILIATION]},
}

_CAN_CREATE = [EXPENSE, REVENUE, INITIAL]


def _escape(text: str) -> str:
    out = ['"']
    for char in text:
        code = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == '\\':
            out.append('\\\\')
        elif char == '/':
            out.append('\\/')
        elif char == '\b':
            out.append('\\b')
        elif char == '\f':
            out.append('\\f')
        elif char == '\n':
            out.append('\\n')
        elif char == '\r':
            out.append('\\r')
        elif char == '\t':
            out.append('\\t')
        elif code < 0x20:
            out.append('\\u%04x' % code)
        elif code < 0x80:
            out.append(char)
        elif code < 0x10000:
            out.append('\\u%04x' % code)
        else:
            code -= 0x10000
            out.append('\\u%04x\\u%04x' % (0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)))
    out.append('"')
    return ''.join(out)


def php_json_encode(value, timezone: str = 'UTC') -> str:
    """PHP json_encode with default flags: '/' escaped, non-ASCII as \\uXXXX, no spaces; dicts are
    objects in insertion order, lists are arrays; a ``datetime`` is encoded like a Carbon object:
    {"date":"YYYY-MM-DD HH:MM:SS.uuuuuu","timezone_type":3,"timezone":"<timezone>"}.
    Basis: ``app/Factory/TransactionJournalFactory.php#hashArray`` (json_encode of the submitted row).
    """
    if value is None:
        return 'null'
    if value is True:
        return 'true'
    if value is False:
        return 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = repr(value)
        return text[:-2] if text.endswith('.0') else text
    if isinstance(value, str):
        return _escape(value)
    if isinstance(value, datetime):
        return php_json_encode({'date': value.strftime('%Y-%m-%d %H:%M:%S.%f'), 'timezone_type': 3,
                                'timezone': timezone}, timezone)
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(php_json_encode(v, timezone) for v in value) + ']'
    if isinstance(value, dict):
        keys = list(value.keys())
        if keys == list(range(len(keys))):
            return '[' + ','.join(php_json_encode(value[k], timezone) for k in keys) + ']'
        return '{' + ','.join(_escape(str(k)) + ':' + php_json_encode(value[k], timezone) for k in keys) + '}'
    return _escape(str(value))


def journal_hash(row: dict, timezone: str = 'UTC') -> str:
    """sha256 hex of the PHP JSON of one submitted split without 'import_hash_v2' and
    'original_source'. `row` must hold the keys in the order the store request builds them
    (type, date, order, currency_id, currency_code, foreign_currency_id, …, invoice_date — see
    ``app/Api/V1/Requests/TransactionStoreRequest.php#getTransactionData``), with dates as datetimes.
    The result is stored as journal_meta import_hash_v2 and compared when error_if_duplicate_hash is set.
    Basis: ``app/Factory/TransactionJournalFactory.php#hashArray/#errorIfDuplicate``.
    """
    copy = dict(row)
    copy.pop('import_hash_v2', None)
    copy.pop('original_source', None)
    return hashlib.sha256(php_json_encode(copy, timezone).encode('utf-8')).hexdigest()


def expected_account_types(transaction_type: str, direction: str) -> list:
    """Account types a source or destination may have, preferred type first; used to find or create
    the account of a split (the preferred type is created when nothing is found, never an Asset account).
    Basis: ``config/firefly.php#expected_source_types``; ``app/Services/Internal/Support/JournalServiceTrait.php#getAccount``.
    """
    return list(EXPECTED_SOURCE_TYPES[direction].get(transaction_type, []))


def _can_create(types: list) -> bool:
    return any(t in _CAN_CREATE for t in types)


def _find_existing(find_account, valid_types, account_id, name):
    if account_id and int(account_id) > 0:
        first = find_account(account_id=int(account_id))
        if first is not None and first['type'] in valid_types:
            return first
    if name not in (None, ''):
        return find_account(name=name, types=valid_types)
    return None


def validate_accounts(transaction_type: str, source: dict, destination: dict, find_account) -> tuple:
    """Whether a split's source and destination fit its type, as the app's AccountValidator decides.

    transaction_type: the submitted type with its first letter upper-cased ('Withdrawal', 'Deposit',
    'Transfer', 'Opening balance', 'Reconciliation'; 'Opening-balance' from the API is not recognised
    and fails). source/destination: {'id': int|None, 'name': str|None}. find_account(account_id=..)
    returns the user's account with that id (any type) or None; find_account(name=.., types=[..])
    returns the user's first account with exactly that name among those types, or None.
    Returns (ok: bool, side: 'source'|'destination'|None).
    Basis: ``app/Validation/AccountValidator.php#validateSource/#validateDestination``;
    ``app/Validation/Account/WithdrawalValidation.php``; ``DepositValidation.php``; ``TransferValidation.php``;
    ``OBValidation.php``; ``ReconciliationValidation.php``; ``config/firefly.php#source_dests``.
    """
    combos = SOURCE_DESTS
    sid, sname = source.get('id'), source.get('name')
    did, dname = destination.get('id'), destination.get('name')
    src = None
    t = transaction_type
    if t not in combos:
        return False, 'source'
    valid = list(combos[t].keys())
    # ---- source
    if t in ('Withdrawal', 'Transfer'):
        if sid is None and sname is None and not _can_create(valid):
            return False, 'source'
        src = _find_existing(find_account, valid, sid, sname)
        if src is None:
            return False, 'source'
    elif t == 'Deposit':
        result = None
        if sid is not None and sname is None:
            found = find_account(account_id=int(sid))
            if found is not None and found['type'] not in valid:
                result = False
        if result is None and _can_create(valid):
            result = True
            src = {'id': None, 'name': None, 'type': REVENUE}
        if not result:
            return False, 'source'
    elif t == 'Opening balance':
        result = None
        if sid is not None and sname is None:
            found = find_account(account_id=int(sid))
            if found is not None and found['type'] not in valid:
                result = False
            if found is not None and found['type'] in valid:
                src, result = found, True
        if result is None and _can_create(valid):
            result = True
            src = {'id': None, 'name': None, 'type': INITIAL}
        if not result:
            return False, 'source'
    elif t == 'Reconciliation':
        if sid is None:
            return False, 'source'
        found = find_account(account_id=int(sid))
        if found is None or found['type'] not in (ASSET, LOAN, DEBT, MORTGAGE, RECONCILIATION):
            return False, 'source'
        src = found
    # ---- destination
    dvalid = combos[t].get(src['type'], []) if t != 'Reconciliation' else []
    if t == 'Withdrawal':
        if did is None and dname is None and not _can_create(dvalid):
            return False, 'destination'
        if did is not None and int(did) != 0:
            found = find_account(account_id=int(did))
            if found is not None:
                return (found['type'] in dvalid), (None if found['type'] in dvalid else 'destination')
        ok = _can_create(dvalid)
        return ok, (None if ok else 'destination')
    if t in ('Deposit', 'Opening balance'):
        if did is None and dname is None and not _can_create(dvalid):
            return False, 'destination'
        if _can_create(dvalid):
            return True, None
        found = _find_existing(find_account, dvalid, did, dname)
        return (found is not None), (None if found is not None else 'destination')
    if t == 'Transfer':
        if did is None and dname is None and not _can_create(dvalid):
            return False, 'destination'
        found = _find_existing(find_account, dvalid, did, dname)
        if found is None:
            return False, 'destination'
        if src.get('id') is not None and src['id'] == found['id']:
            return False, 'destination'
        return True, None
    if t == 'Reconciliation':
        if did is None:
            return False, 'destination'
        found = find_account(account_id=int(did))
        if found is None:
            return False, 'destination'
        types = [ASSET, LOAN, DEBT, MORTGAGE]
        if src['type'] in (ASSET, LOAN, DEBT, MORTGAGE):
            types = [RECONCILIATION]
        ok = found['type'] in types
        return ok, (None if ok else 'destination')
    return False, 'destination'


def journal_currency_id(transaction_type: str, given_currency_id, source_currency_id, destination_currency_id,
                        user_default_currency_id: int) -> int:
    """Currency of a new journal: the given currency (id, then code; else the user's default — the
    request layer already resolves it) is overridden by the account currency (meta currency_id) of the
    destination for deposits and of the source for every other type.
    Basis: ``app/Factory/TransactionJournalFactory.php#getCurrencyByAccount/#getCurrency``;
    ``app/Repositories/Currency/CurrencyRepository.php#findCurrency``.
    """
    given = given_currency_id if given_currency_id else user_default_currency_id
    account_currency = destination_currency_id if transaction_type == 'Deposit' else source_currency_id
    if account_currency:
        return int(account_currency)
    return int(given)


def foreign_currency_id(transaction_type: str, currency_id: int, given_foreign_id, destination_currency_id,
                        user_default_currency_id: int):
    """Foreign currency of a new journal: NULL when equal to the journal currency; for transfers the
    destination account's currency (else the given foreign currency, else the user's default).
    Basis: ``app/Factory/TransactionJournalFactory.php#compareCurrencies/#getForeignByAccount/#getCurrency``.
    """
    foreign = given_foreign_id
    if foreign is not None and int(foreign) == int(currency_id):
        foreign = None
    if transaction_type == 'Transfer':
        if destination_currency_id:
            return int(destination_currency_id)
        if foreign is None:
            return int(user_default_currency_id)
    return foreign
