"""Stock bookings and stock-derived values of Grocy v2.1.0 (commit e69346089472).

Rows are dicts keyed by the column names of the state schema (grocy.stock,
grocy.stock_log, grocy.products, ...), holding values in their stored form:
dates as text 'YYYY-MM-DD', moments as text 'YYYY-MM-DD HH:MM:SS', booleans
as 0/1, amounts and prices as numbers or None. Standard library only.

Paths in the docstrings are relative to the app repository.
"""

from datetime import date, timedelta


def _num(value, default=0.0):
    """PHP-style numeric reading of a stored value (None/'' -> default)."""
    if value is None or value == '':
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _is_one(value):
    """PHP loose `$value == 1`."""
    return _num(value, 0.0) == 1.0


def _is_zero(value):
    """PHP 7 loose `$value == 0` (also true for None and '')."""
    if value is None or value == '':
        return True
    try:
        return float(value) == 0.0
    except (TypeError, ValueError):
        return True  # PHP 7: non-numeric string == 0 is true


def _same_id(a, b):
    """Loose id comparison as SQLite/PHP do between integer and text ids."""
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _sql_key(value):
    """Sort key putting NULL first, as SQLite ORDER BY ... ASC does."""
    return (0, '') if value is None else (1, str(value))


def new_stock_id(now: float) -> str:
    """The booking id of a new lot, as PHP `uniqid()` makes it.

    PHP's uniqid() without arguments is the seconds as 8 hex digits followed by
    the microseconds as 5 hex digits (13 characters).
    basis: services/StockService.php#AddProduct (`$stockId = uniqid();`).
    """
    seconds = int(now)
    micro = int(round((now - seconds) * 1_000_000)) % 1_000_000
    return '%08x%05x' % (seconds, micro)


def net_purchase_amount(amount: float, product: dict, stock_amount: float) -> float:
    """The amount a purchase books, with tare-weight handling.

    For a product with enable_tare_weight_handling 1 the posted amount is the
    gross weight of the container: it must be greater than tare_weight plus
    the current summed stock (else ValueError with the app's message), and the
    booked amount is gross - stock - tare_weight. Other products book the
    posted amount unchanged (no positivity check).
    basis: services/StockService.php#AddProduct.
    """
    amount = float(amount)
    if _is_one(product.get('enable_tare_weight_handling')):
        tare = _num(product.get('tare_weight'))
        stock = _num(stock_amount)
        if amount <= tare + stock:
            raise ValueError('The amount cannot be lower or equal than the defined tare weight + current stock amount')
        return amount - stock - tare
    return amount


def net_consume_amount(amount: float, product: dict, stock_amount: float) -> float:
    """The amount a consume takes, with tare-weight handling.

    For a tare product the posted gross amount must be at least tare_weight
    (else ValueError with the app's message); the amount taken is
    abs(gross - stock - tare_weight). Other products take the posted amount.
    basis: services/StockService.php#ConsumeProduct.
    """
    amount = float(amount)
    if _is_one(product.get('enable_tare_weight_handling')):
        tare = _num(product.get('tare_weight'))
        if amount < tare:
            raise ValueError('The amount cannot be lower than the defined tare weight')
        return abs(amount - _num(stock_amount) - tare)
    return amount


def stock_entries_in_use_order(stock_rows: list, product_id: int, exclude_opened: bool = False) -> list:
    """The product's lots in the order the app uses them up.

    "First expiring first, then first in first out": best_before_date ASC,
    then purchased_date ASC (NULL first, as in SQLite). With exclude_opened
    only lots with open = 0. SQLite leaves the order of ties open; this takes
    the row id as the last key.
    basis: services/StockService.php#GetProductStockEntries.
    """
    rows = [r for r in stock_rows if _same_id(r.get('product_id'), product_id)]
    if exclude_opened:
        rows = [r for r in rows if _is_zero(r.get('open'))]
    return sorted(rows, key=lambda r: (_sql_key(r.get('best_before_date')),
                                       _sql_key(r.get('purchased_date')),
                                       _num(r.get('id'))))


def plan_consume(stock_rows: list, product_id: int, amount: float, specific_stock_id: str = 'default'):
    """Which lots a consume takes, or None when it writes nothing.

    Returns None when amount is greater than the product's summed stock (the
    app returns false and books nothing). Otherwise walks the lots in use
    order, limited to the lots whose stock_id equals specific_stock_id unless
    it is 'default', and returns a list of steps:
      {'stock_row': row, 'action': 'delete', 'taken': row amount} for a lot
      taken whole, or
      {'stock_row': row, 'action': 'update', 'taken': amount, 'rest': row
      amount - amount} for a lot taken in part (its amount becomes 'rest').
    Each step gets a stock_log row with amount -taken (see stock.C2). A
    negative amount falls into the 'update' branch and enlarges the first lot,
    as in the app.
    basis: services/StockService.php#ConsumeProduct.
    """
    amount = float(amount)
    product_rows = [r for r in stock_rows if _same_id(r.get('product_id'), product_id)]
    total = sum(_num(r.get('amount')) for r in product_rows)
    if amount > total:
        return None
    entries = stock_entries_in_use_order(stock_rows, product_id)
    if specific_stock_id != 'default':
        entries = [r for r in entries if str(r.get('stock_id')) == str(specific_stock_id)]
    plan = []
    for entry in entries:
        if amount == 0:
            break
        entry_amount = _num(entry.get('amount'))
        if amount >= entry_amount:
            plan.append({'stock_row': entry, 'action': 'delete', 'taken': entry_amount})
            amount -= entry_amount
        else:
            plan.append({'stock_row': entry, 'action': 'update', 'taken': amount,
                         'rest': entry_amount - amount})
            amount = 0
    return plan


def opened_best_before_date(best_before_date: str, days_after_open: int, today: str) -> str:
    """The best-before date a lot gets when it is opened.

    today + default_best_before_days_after_open days when that value is > 0
    (even when this is later than the old date), else the old date.
    basis: services/StockService.php#OpenProduct.
    """
    days = int(_num(days_after_open))
    if days > 0:
        return (date.fromisoformat(today) + timedelta(days=days)).isoformat()
    return best_before_date


def plan_open(stock_rows: list, product_id: int, amount: float, specific_stock_id: str = 'default'):
    """Which unopened lots an opening touches, or None when it writes nothing.

    Returns None when amount is greater than the summed amount of the
    product's unopened lots. Otherwise walks the unopened lots in use order
    (optionally only those with stock_id = specific_stock_id) and returns:
      {'stock_row': row, 'action': 'open', 'taken': row amount} for a lot
      opened whole, or
      {'stock_row': row, 'action': 'split', 'taken': amount, 'rest': row
      amount - amount} for a lot opened in part: a new unopened row holds
      'rest' (same product, best_before_date, purchased_date, stock_id, price;
      location_id NULL) and the row itself becomes 'taken', opened.
    basis: services/StockService.php#OpenProduct.
    """
    amount = float(amount)
    unopened = stock_entries_in_use_order(stock_rows, product_id, exclude_opened=True)
    total = sum(_num(r.get('amount')) for r in unopened)
    if amount > total:
        return None
    entries = unopened
    if specific_stock_id != 'default':
        entries = [r for r in entries if str(r.get('stock_id')) == str(specific_stock_id)]
    plan = []
    for entry in entries:
        if amount == 0:
            break
        entry_amount = _num(entry.get('amount'))
        if amount >= entry_amount:
            plan.append({'stock_row': entry, 'action': 'open', 'taken': entry_amount})
            amount -= entry_amount
        else:
            plan.append({'stock_row': entry, 'action': 'split', 'taken': amount,
                         'rest': entry_amount - amount})
            amount = 0
    return plan


def plan_inventory(new_amount, product: dict, stock_amount: float) -> tuple:
    """What an inventory books: ('add', amount), ('consume', amount) or ('none', 0).

    new_amount is first cut to a whole number (the service's `int` parameter).
    For a tare product the compared stock is stock + tare_weight and the
    booked amount is the gross new_amount, which the add/consume then nets
    (net_purchase_amount / net_consume_amount). Otherwise the booked amount
    is the difference. Both bookings use transaction_type inventory-correction.
    basis: services/StockService.php#InventoryProduct.
    """
    new_amount = int(float(new_amount))
    stock = _num(stock_amount)
    tare_on = _is_one(product.get('enable_tare_weight_handling'))
    container = _num(product.get('tare_weight')) if tare_on else 0.0
    if new_amount > stock + container:
        return ('add', float(new_amount) if tare_on else new_amount - stock)
    if new_amount < stock + container:
        return ('consume', float(new_amount) if tare_on else stock - new_amount)
    return ('none', 0)


def plan_undo_booking(log_row, stock_log_rows: list) -> str:
    """How an undo changes grocy.stock, or ValueError when it is refused.

    Refused when the booking is missing or already undone, or when any
    stock_log row with the same stock_id has a greater id (undone or not).
    Returns 'delete_lots' (purchase, or inventory-correction with amount > 0:
    delete every stock row with the stock_id), 'readd_lot' (consume, or
    inventory-correction with amount < 0: add a lot with -amount, the row's
    dates, stock_id, price, opened_date, open 0, no location) or 'reset_open'
    (product-opened: set open 0 and opened_date NULL on the lot with the same
    stock_id, amount and purchased_date). Any other type is refused. In all
    accepted cases the log row gets undone = 1 and undone_timestamp = now.
    basis: services/StockService.php#UndoBooking.
    """
    if log_row is None or not _is_zero(log_row.get('undone')):
        raise ValueError('Booking does not exist or was already undone')
    for other in stock_log_rows:
        if (str(other.get('stock_id')) == str(log_row.get('stock_id'))
                and _num(other.get('id')) > _num(log_row.get('id'))):
            raise ValueError('Booking has subsequent dependent bookings, undo not possible')
    kind = log_row.get('transaction_type')
    amount = _num(log_row.get('amount'))
    if kind == 'purchase' or (kind == 'inventory-correction' and amount > 0):
        return 'delete_lots'
    if kind == 'consume' or (kind == 'inventory-correction' and amount < 0):
        return 'readd_lot'
    if kind == 'product-opened':
        return 'reset_open'
    raise ValueError('This booking cannot be undone')


def stock_missing_products(stock_rows: list, products: list) -> list:
    """Products below their minimum stock (view stock_missing_products).

    For each product with min_stock_amount != 0 whose summed stock (0 when it
    has no lots) is below min_stock_amount: id, name, amount_missing =
    min_stock_amount - summed stock, is_partly_in_stock = 1 when it has any
    lot, else 0.
    basis: migrations/0038.sql.
    """
    result = []
    for p in products:
        minimum = _num(p.get('min_stock_amount'))
        if minimum == 0:
            continue
        lots = [r for r in stock_rows if _same_id(r.get('product_id'), p.get('id'))]
        summed = sum(_num(r.get('amount')) for r in lots)
        if summed < minimum:
            result.append({'id': p.get('id'), 'name': p.get('name'),
                           'amount_missing': minimum - summed,
                           'is_partly_in_stock': 1 if lots else 0})
    return result


def stock_current(stock_rows: list, products: list) -> list:
    """Current stock per product (view stock_current).

    One row per product_id that has lots: amount = summed amount,
    best_before_date = the smallest non-NULL best_before_date, amount_opened =
    summed amount of lots with open = 1 (0 when none). Lots of deleted
    products are included. Added to those, products below their minimum with
    no lot at all appear with amount 0, best_before_date None, amount_opened 0.
    SQL gives no order; this sorts by product_id.
    basis: migrations/0045.sql; services/StockService.php#GetCurrentStock.
    """
    groups = {}
    for r in stock_rows:
        groups.setdefault(r.get('product_id'), []).append(r)
    result = []
    for product_id, lots in groups.items():
        dates = [r.get('best_before_date') for r in lots if r.get('best_before_date') is not None]
        result.append({'product_id': product_id,
                       'amount': sum(_num(r.get('amount')) for r in lots),
                       'best_before_date': min(dates) if dates else None,
                       'amount_opened': sum(_num(r.get('amount')) for r in lots if _is_one(r.get('open')))})
    for missing in stock_missing_products(stock_rows, products):
        if missing['is_partly_in_stock'] == 0:
            result.append({'product_id': missing['id'], 'amount': 0,
                           'best_before_date': None, 'amount_opened': 0})
    return sorted(result, key=lambda r: _num(r['product_id']))


def stock_current_locations(stock_rows: list, products: list) -> list:
    """Where each product's lots are (view stock_current_locations).

    Distinct (product_id, location_id) pairs over lots whose product exists,
    taking the lot's location_id or, when it is NULL, the product's.
    basis: migrations/0051.sql.
    """
    by_id = {str(p.get('id')): p for p in products}
    seen, result = set(), []
    for r in stock_rows:
        p = by_id.get(str(r.get('product_id')))
        if p is None:
            continue
        location = r.get('location_id') if r.get('location_id') is not None else p.get('location_id')
        key = (str(r.get('product_id')), str(location))
        if key not in seen:
            seen.add(key)
            result.append({'product_id': r.get('product_id'), 'location_id': location})
    return result


def products_current_price(stock_log_rows: list, products: list) -> list:
    """Each product's current price (view products_current_price).

    last_price = the price of the product's non-undone purchase booking with
    the greatest id, 0 when it has none or that price is NULL. Used for
    recipe costs.
    basis: migrations/0054.sql.
    """
    result = []
    for p in products:
        purchases = [r for r in stock_log_rows
                     if _same_id(r.get('product_id'), p.get('id'))
                     and _is_zero(r.get('undone')) and r.get('transaction_type') == 'purchase']
        price = 0
        if purchases:
            newest = max(purchases, key=lambda r: _num(r.get('id')))
            price = newest.get('price') if newest.get('price') is not None else 0
        result.append({'product_id': p.get('id'), 'last_price': price})
    return result


def product_last_price(stock_log_rows: list, product_id: int):
    """The price the product card shows and inventory additions copy.

    The price of the product's non-undone purchase with the newest
    row_created_timestamp (None when there is none, or when that row has no
    price). Ties in the timestamp are left open by SQLite; this takes the
    lowest id among them (table scan order).
    basis: services/StockService.php#GetProductDetails.
    """
    purchases = [r for r in stock_log_rows
                 if _same_id(r.get('product_id'), product_id)
                 and r.get('transaction_type') == 'purchase' and _is_zero(r.get('undone'))]
    if not purchases:
        return None
    newest = max(r.get('row_created_timestamp') or '' for r in purchases)
    ties = [r for r in purchases if (r.get('row_created_timestamp') or '') == newest]
    return min(ties, key=lambda r: _num(r.get('id'))).get('price')


def product_details(product_id: int, products: list, stock_rows: list, stock_log_rows: list,
                    quantity_units: list, locations: list) -> dict:
    """What GET /api/stock/products/{id} answers (the product card).

    ValueError('Product does not exist') for an unknown product. stock_amount
    and stock_amount_opened are SQL sums (None when there are no rows),
    last_purchased = max purchased_date of non-undone purchases, last_used =
    max used_date of non-undone consumes, next_best_before_date = smallest
    best_before_date of the lots, last_price = product_last_price.
    basis: services/StockService.php#GetProductDetails.
    """
    product = next((p for p in products if _same_id(p.get('id'), product_id)), None)
    if product is None:
        raise ValueError('Product does not exist')
    lots = [r for r in stock_rows if _same_id(r.get('product_id'), product_id)]
    opened = [r for r in lots if _is_one(r.get('open'))]
    logs = [r for r in stock_log_rows if _same_id(r.get('product_id'), product_id) and _is_zero(r.get('undone'))]

    def _max(values):
        values = [v for v in values if v is not None]
        return max(values) if values else None

    dates = [r.get('best_before_date') for r in lots if r.get('best_before_date') is not None]
    return {
        'product': product,
        'last_purchased': _max(r.get('purchased_date') for r in logs if r.get('transaction_type') == 'purchase'),
        'last_used': _max(r.get('used_date') for r in logs if r.get('transaction_type') == 'consume'),
        'stock_amount': sum(_num(r.get('amount')) for r in lots) if lots else None,
        'stock_amount_opened': sum(_num(r.get('amount')) for r in opened) if opened else None,
        'quantity_unit_purchase': next((q for q in quantity_units if _same_id(q.get('id'), product.get('qu_id_purchase'))), None),
        'quantity_unit_stock': next((q for q in quantity_units if _same_id(q.get('id'), product.get('qu_id_stock'))), None),
        'last_price': product_last_price(stock_log_rows, product_id),
        'next_best_before_date': min(dates) if dates else None,
        'location': next((l for l in locations if _same_id(l.get('id'), product.get('location_id'))), None),
    }


def product_price_history(stock_log_rows: list, product_id: int) -> list:
    """The price history of the product card: [{'date', 'price'}, ...].

    Non-undone purchases of the product with a price, newest purchased_date
    first.
    basis: services/StockService.php#GetProductPriceHistory.
    """
    rows = [r for r in stock_log_rows
            if _same_id(r.get('product_id'), product_id) and r.get('transaction_type') == 'purchase'
            and _is_zero(r.get('undone')) and r.get('price') is not None]
    rows.sort(key=lambda r: _sql_key(r.get('purchased_date')), reverse=True)
    return [{'date': r.get('purchased_date'), 'price': r.get('price')} for r in rows]


def expiring_products(current_stock: list, days: int, today: date, exclude_expired: bool = False) -> list:
    """Expiring or expired products as /api/stock/volatile reports them.

    From stock_current rows with a best_before_date: those with
    best_before_date < today + days (text comparison of YYYY-MM-DD), and with
    exclude_expired also best_before_date > today. The API's
    expiring_products are (days = expiring_days, default 5, exclude_expired)
    and expired_products are (days = -1), i.e. dates before yesterday.
    basis: services/StockService.php#GetExpiringProducts; controllers/StockApiController.php#CurrentVolatilStock.
    """
    limit = (today + timedelta(days=int(days))).isoformat()
    rows = [r for r in current_stock if r.get('best_before_date') is not None]
    rows = [r for r in rows if str(r['best_before_date']) < limit]
    if exclude_expired:
        rows = [r for r in rows if str(r['best_before_date']) > today.isoformat()]
    return rows


def overview_status(entry: dict, missing_ids: set, today: date, next_x_days: int = 5) -> str:
    """The stock overview's status of one stock_current row.

    'expired' when best_before_date < yesterday 23:59:59 and amount > 0,
    else 'expiring' when best_before_date < (today + next_x_days) 23:59:59 and
    amount > 0, else 'belowminstockamount' when the product is in
    missing_ids, else ''. (Text comparison, as the template does.)
    basis: views/stockoverview.blade.php.
    """
    bbd = entry.get('best_before_date') or ''
    amount = _num(entry.get('amount'))
    yesterday = (today - timedelta(days=1)).isoformat() + ' 23:59:59'
    soon = (today + timedelta(days=int(next_x_days))).isoformat() + ' 23:59:59'
    if str(bbd) < yesterday and amount > 0:
        return 'expired'
    if str(bbd) < soon and amount > 0:
        return 'expiring'
    if str(entry.get('product_id')) in {str(i) for i in missing_ids}:
        return 'belowminstockamount'
    return ''
