"""Stock logic of Grocy v4.7.1 that the state schema cannot express.

Standard library only. Rows are dicts with the stored column names; dates are the
stored text 'YYYY-MM-DD'; amounts are in the product's stock unit.
"""

from datetime import date, timedelta
import math

NEVER_DUE = '2999-12-31'
ORIGIN_TYPES = ('purchase', 'inventory-correction', 'self-production')


def _add_days(day, days):
    return (date.fromisoformat(day) + timedelta(days=int(days))).isoformat()


def default_due_date(product, location, today, freezing_enabled):
    """Due date of a stock addition made without a due date.

    When freezing is enabled and the given location is a freezer and the product's
    default_best_before_days_after_freezing >= -1: -1 -> 2999-12-31, else today + that
    many days (0 = today). Otherwise default_best_before_days: -1 -> 2999-12-31,
    > 0 -> today + days, else today. location is None when no location was given.

    Basis: services/StockService.php#AddProduct.
    """
    freezing = int(product.get('default_best_before_days_after_freezing') or 0)
    if freezing_enabled and location is not None and int(location.get('is_freezer') or 0) == 1 and freezing >= -1:
        return NEVER_DUE if freezing == -1 else _add_days(today, freezing)
    days = int(product.get('default_best_before_days') or 0)
    if days == -1:
        return NEVER_DUE
    if days > 0:
        return _add_days(today, days)
    return today


def opened_due_date(product, entry_due, today):
    """Due date of an entry when it is opened: today + default_best_before_days_after_open
    when that is > 0, but never later than the entry's due date; else unchanged.

    Basis: services/StockService.php#OpenProduct.
    """
    days = int(product.get('default_best_before_days_after_open') or 0)
    if days <= 0:
        return entry_due
    new_due = _add_days(today, days)
    if entry_due is not None and new_due > entry_due:
        return entry_due
    return new_due


def transfer_due_date(product, from_location, to_location, entry_due, today, freezing_enabled):
    """Due date of an entry moved between locations.

    With freezing enabled: non-freezer -> freezer and default_best_before_days_after_freezing
    > 0 or -1 gives today + days (or 2999-12-31 for -1); freezer -> non-freezer and
    default_best_before_days_after_thawing > 0 gives today + days; otherwise unchanged.

    Basis: services/StockService.php#TransferProduct.
    """
    if not freezing_enabled:
        return entry_due
    new_due = entry_due
    f_from = int(from_location.get('is_freezer') or 0)
    f_to = int(to_location.get('is_freezer') or 0)
    freezing = int(product.get('default_best_before_days_after_freezing') or 0)
    thawing = int(product.get('default_best_before_days_after_thawing') or 0)
    if f_from == 0 and f_to == 1 and (freezing > 0 or freezing == -1):
        new_due = NEVER_DUE if freezing == -1 else _add_days(today, freezing)
    if f_from == 1 and f_to == 0 and thawing > 0:
        new_due = _add_days(today, thawing)
    return new_due


def _asc_nulls_first(v):
    return (0, '') if v is None else (1, v)


def next_use_order(entries, products_by_id):
    """Order in which stock entries are used: entries at their product's
    default_consume_location_id first, then opened before closed, then earliest due date,
    then earliest purchase date (NULL dates first, as SQLite sorts them).

    Basis: migrations/0200.sql#stock_next_use.
    """
    def key(e):
        p = products_by_id.get(e['product_id'], {})
        dcl = p.get('default_consume_location_id')
        at_default = 0 if (dcl if dcl is not None else -1) == e.get('location_id') else 1
        return (at_default, -int(e.get('open') or 0),
                _asc_nulls_first(e.get('best_before_date')), _asc_nulls_first(e.get('purchased_date')))
    return sorted(entries, key=key)


def tare_booking_amount(kind, gross, stock_amount, tare, exact=False):
    """Net amount booked for a tare-weight product from a gross weight.

    kind 'add': with exact the given amount is net and is made gross first
    (stock + tare + amount); refused (ValueError) when gross <= tare + stock; returns
    gross - stock - tare. kind 'consume': with exact the given amount is the net amount to
    take and becomes stock + tare - amount; refused when gross < tare; returns
    |gross - stock - tare|. Inventory passes the gross new amount to these.

    Basis: services/StockService.php#AddProduct, #ConsumeProduct, #InventoryProduct.
    """
    if kind == 'add':
        if exact:
            gross = stock_amount + tare + gross
        if gross <= tare + stock_amount:
            raise ValueError('The amount cannot be lower or equal than the defined tare weight + current stock amount')
        return gross - stock_amount - tare
    if kind == 'consume':
        if exact:
            gross = stock_amount + tare - gross
        if gross < tare:
            raise ValueError('The amount cannot be lower than the defined tare weight')
        return abs(gross - stock_amount - tare)
    raise ValueError(kind)


def plan_add(product, amount, label_type, new_id):
    """Stock entries created by one addition: with label type 2 one entry of amount 1 per
    whole unit (PHP loop for i = 1 .. amount, so a fractional rest is dropped) with
    stock_id 'x' + uniqid; otherwise one entry of the whole amount with a plain uniqid.
    new_id(prefix) gives a new id (text.unique_id).

    Basis: services/StockService.php#AddProduct.
    """
    if amount <= 0:
        raise ValueError("Amount can't be <= 0")
    if int(label_type) == 2:
        return [{'product_id': product['id'], 'amount': 1, 'stock_id': new_id('x')}
                for _ in range(int(math.floor(amount)))]
    return [{'product_id': product['id'], 'amount': amount, 'stock_id': new_id('')}]


def plan_consume(entries_in_order, amount, requested_product_id=None, factors=None):
    """Bookings of one consume over entries already in next-use order.

    Returns one op per entry used: {'stock_row_id', 'stock_id', 'product_id', 'taken',
    'action': 'delete' | 'reduce', 'rest'}; booking amount = -taken. With sub-product
    substitution, factors maps a child product id to the conversion factor from the
    requested product's stock unit to the child's; the remaining amount is multiplied by
    it before using a child entry and, when the entry is used up, divided back.

    Basis: services/StockService.php#ConsumeProduct.
    """
    ops = []
    factors = factors or {}
    for e in entries_in_order:
        if amount == 0:
            break
        f = None
        if requested_product_id is not None and e['product_id'] != requested_product_id:
            f = factors.get(e['product_id'])
            if f is not None:
                amount = amount * f
        if amount >= e['amount']:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'product_id': e['product_id'],
                        'taken': e['amount'], 'action': 'delete', 'rest': 0})
            amount -= e['amount']
            if f is not None:
                amount = amount / f
        else:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'product_id': e['product_id'],
                        'taken': amount, 'action': 'reduce', 'rest': e['amount'] - amount})
            amount = 0
    return ops


def plan_open(entries_in_order, amount, requested_product_id=None, factors=None):
    """Openings over unopened entries in next-use order.

    Returns ops {'stock_row_id', 'stock_id', 'product_id', 'opened', 'split_rest'}:
    split_rest is None when the whole entry is opened, else the amount left in a new
    closed entry (new stock_id). Child entries convert the remaining amount by factors
    (not converted back, as the app does).

    Basis: services/StockService.php#OpenProduct.
    """
    ops = []
    factors = factors or {}
    for e in entries_in_order:
        if amount == 0:
            break
        if requested_product_id is not None and e['product_id'] != requested_product_id:
            f = factors.get(e['product_id'])
            if f is not None:
                amount = amount * f
        if amount >= e['amount']:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'product_id': e['product_id'],
                        'opened': e['amount'], 'split_rest': None})
            amount -= e['amount']
        else:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'product_id': e['product_id'],
                        'opened': amount, 'split_rest': e['amount'] - amount})
            amount = 0
    return ops


def plan_transfer(entries_in_order, amount):
    """Moves over the source location's entries in next-use order.

    Returns ops {'stock_row_id', 'stock_id', 'moved', 'whole'}: a whole entry changes
    location; a partial one keeps amount - moved and a new entry with the same stock_id
    is made at the destination. Each op gets its own correlation id (transfer_from /
    transfer_to pair).

    Basis: services/StockService.php#TransferProduct.
    """
    ops = []
    for e in entries_in_order:
        if amount == 0:
            break
        if amount >= e['amount']:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'moved': e['amount'], 'whole': True})
            amount -= e['amount']
        else:
            ops.append({'stock_row_id': e['id'], 'stock_id': e['stock_id'], 'moved': amount, 'whole': False})
            amount = 0
    return ops


def compact_groups(stock_rows, stock_ids_with_userfields):
    """Groups of stock rows that compaction merges.

    Rows whose stock_id starts with 'x' or is in stock_ids_with_userfields (has a
    non-empty value of a 'stock' userfield) are skipped; the rest are grouped by
    product_id, best_before_date, purchased_date, price, open, opened_date, location_id,
    shopping_location_id and note (NULL = ''); groups of more than one row give
    {'product_id', 'total_amount', 'stock_id_to_keep' (smallest as text), 'id_to_keep'
    (largest id), 'ids', 'stock_ids'}.

    Basis: migrations/0178.sql#stock_splits; services/StockService.php#CompactStockEntries.
    """
    groups = {}
    for r in stock_rows:
        sid = r['stock_id']
        if sid.startswith('x') or sid in stock_ids_with_userfields:
            continue
        k = (r['product_id'], r.get('best_before_date'), r.get('purchased_date'), r.get('price'),
             r.get('open'), r.get('opened_date'), r.get('location_id'), r.get('shopping_location_id'),
             r.get('note') or '')
        groups.setdefault(k, []).append(r)
    out = []
    for rows in groups.values():
        if len(rows) > 1:
            out.append({'product_id': rows[0]['product_id'],
                        'total_amount': sum(r['amount'] for r in rows),
                        'stock_id_to_keep': min(r['stock_id'] for r in rows),
                        'id_to_keep': max(r['id'] for r in rows),
                        'ids': [r['id'] for r in rows],
                        'stock_ids': [r['stock_id'] for r in rows]})
    return out


def _resolved_parent(p):
    return p['id'] if p.get('parent_product_id') is None else p['parent_product_id']


def current_stock(products, stock, resolved):
    """Current stock per product, as the view stock_current.

    For every active parent product (parent_product_id NULL -> itself) with active
    children: amount = its own stock, amount_aggregated = sum over itself and active
    children of amount x factor (child stock unit -> parent stock unit, 1 when none),
    value = round(sum(price x amount) of its own stock, 2), best_before_date = earliest
    due date over the group, amount_opened = its own opened amount,
    amount_opened_aggregated = opened amounts of the group converted the same way,
    is_aggregated_amount = 1 when a child is in the group; only when the group's raw sum is
    > 0. Each active child also gets its own non-aggregated row. resolved: rows of
    grocy.cache__quantity_unit_conversions_resolved. (The view multiplies the summed opened
    amount by the factor of one joined row; this applies each child's own factor, the
    same when children share it.)

    Basis: migrations/0233.sql#stock_current; migrations/0106.sql#products_resolved.
    """
    by_id = {p['id']: p for p in products}
    active = {p['id']: p for p in products if int(p.get('active') or 0) == 1}

    def factor(sub, parent):
        for r in resolved:
            if r['product_id'] == sub['id'] and r['from_qu_id'] == sub['qu_id_stock'] and r['to_qu_id'] == parent['qu_id_stock']:
                return float(r['factor'])
        return 1.0

    def own(pid, opened_only=False):
        return sum(s['amount'] for s in stock
                   if s['product_id'] == pid and (not opened_only or int(s.get('open') or 0) == 1))

    out = []
    groups = {}
    for p in active.values():
        groups.setdefault(_resolved_parent(p), []).append(p)
    for parent_id, subs in groups.items():
        parent = active.get(parent_id)
        if parent is None:
            continue
        rows = [s for s in stock if s['product_id'] in {p['id'] for p in subs}]
        if not rows or sum(s['amount'] for s in rows) <= 0:
            continue
        agg = sum(s['amount'] * factor(by_id[s['product_id']], parent) for s in rows)
        opened_agg = sum(s['amount'] * factor(by_id[s['product_id']], parent) for s in rows if int(s.get('open') or 0) == 1)
        dues = [s['best_before_date'] for s in rows if s.get('best_before_date') is not None]
        out.append({'product_id': parent_id, 'amount': own(parent_id), 'amount_aggregated': agg,
                    'value': round(sum((s.get('price') or 0) * s['amount'] for s in stock if s['product_id'] == parent_id), 2),
                    'best_before_date': min(dues) if dues else None,
                    'amount_opened': own(parent_id, True), 'amount_opened_aggregated': opened_agg,
                    'is_aggregated_amount': 1 if any(p.get('parent_product_id') is not None for p in subs) else 0,
                    'due_type': parent.get('due_type')})
    for p in active.values():
        if p.get('parent_product_id') is None:
            continue
        rows = [s for s in stock if s['product_id'] == p['id']]
        if not rows or sum(s['amount'] for s in rows) <= 0:
            continue
        dues = [s['best_before_date'] for s in rows if s.get('best_before_date') is not None]
        amt = sum(s['amount'] for s in rows)
        out.append({'product_id': p['id'], 'amount': amt, 'amount_aggregated': amt,
                    'value': round(sum((s.get('price') or 0) * s['amount'] for s in rows), 2),
                    'best_before_date': min(dues) if dues else None,
                    'amount_opened': own(p['id'], True), 'amount_opened_aggregated': own(p['id'], True),
                    'is_aggregated_amount': 0, 'due_type': p.get('due_type')})
    return out


def missing_products(products, current):
    """Products below their minimum stock amount, as the view stock_missing_products.

    Three cases, rows with amount_missing > 0 kept (one row per product):
    1. active top-level products without children and without cumulation:
       min - amount (+ opened amount when treat_opened_as_out_of_stock);
    2. active parents with cumulate_min_stock_amount_of_sub_products = 1: sum of the
       non-zero minimums of itself and its active children - their aggregated amounts
       (+ opened aggregated when the parent treats opened as out of stock);
    3. for active parents without cumulation, each of itself and its active children with
       a non-zero minimum: min - its aggregated amount (+ opened, by the parent's flag).
    Returns {'id', 'name', 'amount_missing', 'is_partly_in_stock'}.

    Basis: migrations/0215.sql#stock_missing_products; migrations/0225.sql#products_view.
    """
    cur = {c['product_id']: c for c in current}
    active = [p for p in products if int(p.get('active') or 0) == 1]
    has_sub = {p['parent_product_id'] for p in products if p.get('parent_product_id') is not None}
    out = {}

    def add(pid, name, missing, partly):
        if missing > 0 and pid not in out:
            out[pid] = {'id': pid, 'name': name, 'amount_missing': missing, 'is_partly_in_stock': partly}

    for p in active:
        c = cur.get(p['id'], {})
        if float(p.get('min_stock_amount') or 0) != 0 and int(p.get('cumulate_min_stock_amount_of_sub_products') or 0) == 0 \
                and p['id'] not in has_sub and p.get('parent_product_id') is None:
            opened = c.get('amount_opened', 0) if int(p.get('treat_opened_as_out_of_stock') or 0) == 1 else 0
            add(p['id'], p['name'], float(p['min_stock_amount']) - c.get('amount', 0) + opened, 1 if c.get('amount', 0) > 0 else 0)
    for p in active:
        subs = [s for s in active if _resolved_parent(s) == p['id']]
        subs = [s for s in subs if float(s.get('min_stock_amount') or 0) != 0]
        if not subs:
            continue
        treat = int(p.get('treat_opened_as_out_of_stock') or 0) == 1
        if int(p.get('cumulate_min_stock_amount_of_sub_products') or 0) == 1:
            mins = sum(float(s['min_stock_amount']) for s in subs)
            agg = sum(cur.get(s['id'], {}).get('amount_aggregated', 0) for s in subs)
            opened = sum(cur.get(s['id'], {}).get('amount_opened_aggregated', 0) for s in subs) if treat else 0
            amt = sum(cur.get(s['id'], {}).get('amount', 0) for s in subs)
            add(p['id'], p['name'], mins - agg + opened, 1 if amt > 0 else 0)
        else:
            for s in subs:
                c = cur.get(s['id'], {})
                opened = c.get('amount_opened_aggregated', 0) if treat else 0
                add(s['id'], s['name'], float(s['min_stock_amount']) - c.get('amount_aggregated', 0) + opened,
                    1 if c.get('amount', 0) > 0 else 0)
    return list(out.values())


def _edited_entries(stock_log):
    """stock_id -> (id of newest stock-edit-new, edited origin amount)."""
    origins = {r['stock_id'] for r in stock_log if r['transaction_type'] in ORIGIN_TYPES and r['amount'] > 0}
    newest = {}
    for r in stock_log:
        if r['transaction_type'] == 'stock-edit-new' and r['stock_id'] in origins:
            newest[r['stock_id']] = max(newest.get(r['stock_id'], 0), r['id'])
    out = {}
    by_id = {r['id']: r for r in stock_log}
    for sid, eid in newest.items():
        consumed = sum(r['amount'] for r in stock_log
                       if r['stock_id'] == sid and r['transaction_type'] in ('consume', 'inventory-correction')
                       and r['id'] < eid and r['amount'] < 0 and int(r.get('undone') or 0) == 0)
        out[sid] = (eid, by_id[eid]['amount'] - consumed)
    return out


def _price_rows(stock_log, product_id):
    edited = _edited_entries(stock_log)
    newest_ids = {v[0] for v in edited.values()}
    rows = []
    for r in stock_log:
        if r['product_id'] != product_id or int(r.get('undone') or 0) != 0:
            continue
        is_origin = r['transaction_type'] in ORIGIN_TYPES and r['stock_id'] not in edited
        is_edit = r['transaction_type'] == 'stock-edit-new' and r['id'] in newest_ids
        if not (is_origin or is_edit):
            continue
        weight = r['amount']
        if r['transaction_type'] == 'stock-edit-new' and r['stock_id'] in edited and edited[r['stock_id']][1] is not None:
            weight = edited[r['stock_id']][1]
        rows.append((r, weight))
    return rows


def average_price(stock_log, product_id):
    """Weighted average unit price of a product's not-undone purchases, inventory
    additions and self-productions with price > 0 and amount > 0; for edited entries the
    newest stock-edit-new booking counts, weighted by its amount plus what had been
    consumed before the edit. None when there is no such booking.

    Basis: migrations/0230.sql#stock_edited_entries, #products_average_price;
    migrations/0226.sql#stock_log_INS.
    """
    rows = [(r, w) for r, w in _price_rows(stock_log, product_id)
            if (r.get('price') or 0) > 0 and (r.get('amount') or 0) > 0]
    total = sum(w for _r, w in rows)
    if not rows or total == 0:
        return None
    return sum(w * r['price'] for r, w in rows) / total


def last_purchased(stock_log, product_id):
    """The product's last purchase-like booking: among the same bookings as
    average_price (without the price filter), those of the latest purchased_date, the one
    with the largest id; price = the price of the latest price-history row (price > 0,
    amount > 0), 0 when none. None when the product has no such booking.

    Basis: migrations/0236.sql#products_last_purchased; migrations/0239.sql#products_price_history.
    """
    rows = [r for r, _w in _price_rows(stock_log, product_id)]
    if not rows:
        return None
    last_day = max(r['purchased_date'] for r in rows if r.get('purchased_date') is not None) \
        if any(r.get('purchased_date') for r in rows) else None
    same_day = [r for r in rows if r.get('purchased_date') == last_day]
    if not same_day:
        return None
    r = max(same_day, key=lambda x: x['id'])
    priced = [x for x, _w in _price_rows(stock_log, product_id)
              if (x.get('price') or 0) > 0 and (x.get('amount') or 0) > 0]
    price = max(priced, key=lambda x: (x.get('purchased_date') or ''))['price'] if priced else 0
    return {'product_id': product_id, 'amount': r['amount'], 'best_before_date': r.get('best_before_date'),
            'purchased_date': r.get('purchased_date'), 'price': price,
            'location_id': r.get('location_id'), 'shopping_location_id': r.get('shopping_location_id')}


def shopping_list_min_amount(decimals):
    """Smallest amount kept on the shopping list when removing: 0.1 for 0 or 1 decimals,
    0.01 for 2, ... ('0.' + (decimals - 1) zeros + '1'; decimals <= 0 behaves as 1).

    Basis: services/StockService.php#RemoveProductFromShoppingList.
    """
    decimals = int(decimals)
    zeros = decimals - (0 if decimals <= 0 else 1)
    return float('0.' + '0' * max(zeros, 0) + '1')


def due_products(current, today, days, exclude_overdue=False):
    """Products whose earliest due date is <= today + days (days = -1: on or before
    yesterday = overdue); with exclude_overdue also >= today.

    Basis: services/StockService.php#GetDueProducts.
    """
    limit = _add_days(today, days)
    return [c for c in current if c.get('best_before_date') is not None and c['best_before_date'] <= limit
            and (not exclude_overdue or c['best_before_date'] >= today)]


def expired_products(current, today):
    """Products with an earliest due date before today and due_type 2.

    Basis: services/StockService.php#GetExpiredProducts.
    """
    return [c for c in current if c.get('best_before_date') is not None and c['best_before_date'] < today
            and int(c.get('due_type') or 1) == 2]
