"""Stock logic of Grocy v4.2.0 that the state schema cannot express.

Values are in their stored form: rows are dicts with the column names of
the grocy tables (dates as ``YYYY-MM-DD`` text, moments as
``YYYY-MM-DD HH:MM:SS`` text, booleans 0/1). Standard library only.
"""

from datetime import date, datetime, timedelta

NEVER_DUE = "2999-12-31"
ADD_TYPES = ("purchase", "inventory-correction", "self-production")


def _plus_days(today: str, days: int) -> str:
    return (date.fromisoformat(today) + timedelta(days=int(days))).isoformat()


def _sql_key(value):
    """Sort key giving SQLite's ascending order: NULL first, then the value."""
    return (value is not None, value if value is not None else "")


def _cached_factor(cache_rows, product_id, from_qu_id, to_qu_id):
    """Same lookup as ``quantity_units.cached_factor`` (kept here so this file
    imports nothing from its siblings)."""
    for r in cache_rows:
        if r["product_id"] == product_id and r["from_qu_id"] == from_qu_id and r["to_qu_id"] == to_qu_id:
            return float(r["factor"])
    return None


# ---------------------------------------------------------------------------
# Due dates
# ---------------------------------------------------------------------------

def default_best_before_date(product, location, today: str, freezing_enabled: bool) -> str:
    """Due date of stock added without a valid due date.

    Basis: ``app/services/StockService.php#AddProduct``: when the freezing
    flag is on, a location is given, it is a freezer and
    ``default_best_before_days_after_freezing`` >= -1: 2999-12-31 for -1,
    else today + that many days; otherwise 2999-12-31 when
    ``default_best_before_days`` is -1, today + n when n > 0, else today.
    ``location`` is the grocy.locations row or None.
    """
    freezing_days = int(product.get("default_best_before_days_after_freezing") or 0)
    days = int(product.get("default_best_before_days") or 0)
    if freezing_enabled and location is not None and int(location.get("is_freezer") or 0) == 1 and freezing_days >= -1:
        return NEVER_DUE if freezing_days == -1 else _plus_days(today, freezing_days)
    if days == -1:
        return NEVER_DUE
    if days > 0:
        return _plus_days(today, days)
    return today


def open_due_date(product, entry_due, today: str):
    """Due date of a stock entry when it is opened.

    Basis: ``app/services/StockService.php#OpenProduct``: when
    ``default_best_before_days_after_open`` > 0 the new date is today + n,
    but never later than the entry's due date; otherwise unchanged. When the
    entry has no due date PHP compares against ``strtotime(null)`` (false),
    which makes the result NULL; this returns None then.
    """
    days = int(product.get("default_best_before_days_after_open") or 0)
    if days <= 0:
        return entry_due
    new = _plus_days(today, days)
    if entry_due is None:
        return None
    return entry_due if new > entry_due else new


def transfer_due_date(product, location_from, location_to, entry_due, today: str, freezing_enabled: bool):
    """Due date of stock moved between locations.

    Basis: ``app/services/StockService.php#TransferProduct``: with the
    freezing flag on, non-freezer -> freezer with freezing days >= -1 gives
    2999-12-31 (-1) or today + days; freezer -> non-freezer with thawing
    days > 0 gives today + days; otherwise unchanged.
    """
    new = entry_due
    if freezing_enabled:
        f_from = int(location_from.get("is_freezer") or 0)
        f_to = int(location_to.get("is_freezer") or 0)
        freezing_days = int(product.get("default_best_before_days_after_freezing") or 0)
        thawing_days = int(product.get("default_best_before_days_after_thawing") or 0)
        if f_from == 0 and f_to == 1 and freezing_days >= -1:
            new = NEVER_DUE if freezing_days == -1 else _plus_days(today, freezing_days)
        if f_from == 1 and f_to == 0 and thawing_days > 0:
            new = _plus_days(today, thawing_days)
    return new


def due_status(best_before_date, due_type, now: str, due_soon_days) -> str:
    """``ok``, ``due_soon``, ``overdue`` or ``expired`` of a product.

    Basis: ``app/migrations/0177.sql#products_volatile_status``: the days
    from now (a moment, so a date equal to today is already past) to the due
    date; below 0: ``overdue`` (due_type 1) or ``expired`` (due_type 2);
    below the user setting ``stock_due_soon_days``: ``due_soon``; else (also
    without a due date) ``ok``.
    """
    if best_before_date is None:
        return "ok"
    due = datetime.fromisoformat(best_before_date[:10])
    current = datetime.fromisoformat(now)
    diff = (due - current).total_seconds() / 86400.0
    if diff < 0:
        return "overdue" if int(due_type) == 1 else "expired"
    if diff < int(due_soon_days):
        return "due_soon"
    return "ok"


def due_products(current_rows, today: str, days: int, exclude_overdue: bool = False):
    """Current-stock rows whose due date is within ``days`` days.

    Basis: ``app/services/StockService.php#GetDueProducts``:
    ``best_before_date <= date('now', '<days> days')`` and, with
    ``exclude_overdue``, ``best_before_date >= date()``. ``days`` = -1 gives
    the overdue products (``shopping_list.C6``).
    """
    limit = _plus_days(today, days)
    out = []
    for r in current_rows:
        bbd = r.get("best_before_date")
        if bbd is None or bbd > limit:
            continue
        if exclude_overdue and bbd < today:
            continue
        out.append(r)
    return out


def expired_products(current_rows, today: str):
    """Current-stock rows with due date before today and ``due_type`` 2.

    Basis: ``app/services/StockService.php#GetExpiredProducts``.
    """
    return [r for r in current_rows if r.get("best_before_date") is not None and r["best_before_date"] < today and int(r.get("due_type") or 0) == 2]


# ---------------------------------------------------------------------------
# Amounts
# ---------------------------------------------------------------------------

def tare_amount_to_post(kind: str, given: float, stock_amount: float, tare_weight: float, exact: bool = False) -> float:
    """Net amount to book for a product with tare weight handling.

    Basis: ``app/services/StockService.php#AddProduct`` (``kind='add'``: with
    ``exact`` the given amount is first stock + tare + given; refused
    (ValueError) unless it exceeds tare + stock; result given - stock - tare)
    and ``#ConsumeProduct`` (``kind='consume'``: with ``exact`` the given amount
    is first stock + tare - given; refused when below tare; result
    |given - stock - tare|). ``stock_amount`` is the product's own current
    amount (not aggregated).
    """
    if kind == "add":
        if exact:
            given = stock_amount + tare_weight + given
        if given <= tare_weight + stock_amount:
            raise ValueError("The amount cannot be lower or equal than the defined tare weight + current stock amount")
        return given - stock_amount - tare_weight
    if kind == "consume":
        if exact:
            given = stock_amount + tare_weight - given
        if given < tare_weight:
            raise ValueError("The amount cannot be lower than the defined tare weight")
        return abs(given - stock_amount - tare_weight)
    raise ValueError("kind must be 'add' or 'consume'")


def next_use_order(entries, default_consume_location_ids):
    """Stock entries in the order the app uses them up.

    Basis: ``app/migrations/0200.sql#stock_next_use``: entries at their
    product's ``default_consume_location_id`` first, then opened before
    unopened, then earliest due date, then earliest purchase date (NULL dates
    first, as SQLite sorts). ``default_consume_location_ids`` maps product id
    to that location id (or None).
    """
    def key(e):
        dcl = default_consume_location_ids.get(e["product_id"])
        at_default = 0 if (dcl if dcl is not None else -1) == e.get("location_id") else 1
        return (at_default, -int(e.get("open") or 0), _sql_key(e.get("best_before_date")), _sql_key(e.get("purchased_date")))
    return sorted(entries, key=key)


def plan_consume(entries, amount: float, product_id: int, factor_for=None):
    """Steps of a consume over ``entries`` (already filtered and in
    ``next_use_order``).

    Each step is ``{'entry': e, 'action': 'delete'|'reduce', 'log_amount': -x,
    'new_amount': rest or None}``. ``factor_for(sub_product_id)`` returns the
    cached factor from the requested product's stock unit to the sub-product's
    (None = none) and is used only for entries of another product
    (sub-product substitution); the remaining amount is converted to the
    sub-product unit for the step and back after a whole entry is used.

    Basis: ``app/services/StockService.php#ConsumeProduct`` (the loop over
    ``$potentialStockEntries``). The caller checks the amount against the
    aggregated stock first (``round(amount, 2) > round(stock, 2)`` refuses).
    """
    steps = []
    for e in entries:
        if amount == 0:
            break
        conv = None
        if factor_for is not None and e["product_id"] != product_id:
            conv = factor_for(e["product_id"])
            if conv is not None:
                amount = amount * conv
        if amount >= e["amount"]:
            steps.append({"entry": e, "action": "delete", "log_amount": -e["amount"], "new_amount": None})
            amount -= e["amount"]
            if conv is not None:
                amount = amount / conv
        else:
            steps.append({"entry": e, "action": "reduce", "log_amount": -amount, "new_amount": e["amount"] - amount})
            amount = 0
    return steps


def plan_open(entries, amount: float, product_id: int, factor_for=None):
    """Steps of an open over unopened ``entries`` in ``next_use_order``.

    Each step is ``{'entry': e, 'action': 'whole'|'split', 'opened_amount': x,
    'rest_amount': r or None}``: ``whole`` marks the entry opened; ``split``
    adds a new unopened row with ``rest_amount`` and keeps ``opened_amount`` in
    the opened entry. Sub-product entries convert the remaining amount with
    ``factor_for`` like ``plan_consume`` but, as in the code, never convert it
    back.

    Basis: ``app/services/StockService.php#OpenProduct``. The caller refuses
    tare products and amounts above the unopened aggregated stock first.
    """
    steps = []
    for e in entries:
        if amount == 0:
            break
        if factor_for is not None and e["product_id"] != product_id:
            conv = factor_for(e["product_id"])
            if conv is not None:
                amount = amount * conv
        if amount >= e["amount"]:
            steps.append({"entry": e, "action": "whole", "opened_amount": e["amount"], "rest_amount": None})
            amount -= e["amount"]
        else:
            steps.append({"entry": e, "action": "split", "opened_amount": amount, "rest_amount": e["amount"] - amount})
            amount = 0
    return steps


# ---------------------------------------------------------------------------
# Undo, compacting
# ---------------------------------------------------------------------------

def undo_blocked(stock_log, booking) -> bool:
    """True when undoing ``booking`` (a stock_log row) is refused because of
    later bookings.

    Basis: ``app/services/StockService.php#UndoBooking``: a not-undone row of
    the same ``stock_id`` with a higher id and the condition
    ``(correlation_id IS NOT NULL OR correlation_id != <booking's>)``, which in
    SQL is true only when that row's ``correlation_id`` is not NULL
    (questions file, item 5).
    """
    for r in stock_log:
        if r["stock_id"] == booking["stock_id"] and r["id"] != booking["id"] and r["id"] > booking["id"] and int(r.get("undone") or 0) == 0:
            if r.get("correlation_id") is not None:
                return True
    return False


def stock_splits(stock, stock_userfield_object_ids):
    """Groups of stock rows the app merges after add and edit.

    Returns dicts ``product_id``, ``total_amount``, ``stock_id_to_keep`` (the
    smallest stock id), ``id_to_keep`` (the highest row id), ``id_group``,
    ``stock_id_group`` (lists). Rows qualify when their ``stock_id`` does not
    start with ``x``/``X`` (SQL ``NOT LIKE 'x%'``) and is not in
    ``stock_userfield_object_ids`` (object ids having a non-empty value of a
    field of entity ``stock``); groups have equal product, due date, purchase
    date, price, open, opened date, location, store and note (NULL note = '')
    and more than one row.

    Basis: ``app/migrations/0178.sql#stock_splits``;
    ``app/services/StockService.php#CompactStockEntries`` (which then sets
    every stock id of the group, in grocy.stock and grocy.stock_log, to
    ``stock_id_to_keep``, deletes the other rows and gives ``id_to_keep`` the
    total amount).
    """
    groups = {}
    order = []
    for s in stock:
        sid = s["stock_id"] or ""
        if sid[:1].lower() == "x" or sid in stock_userfield_object_ids:
            continue
        key = (s["product_id"], s.get("best_before_date"), s.get("purchased_date"), s.get("price"), s.get("open"),
               s.get("opened_date"), s.get("location_id"), s.get("shopping_location_id"), s.get("note") or "")
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(s)
    out = []
    for key in order:
        rows = groups[key]
        if len(rows) > 1:
            out.append({
                "product_id": key[0],
                "total_amount": sum(r["amount"] for r in rows),
                "stock_id_to_keep": min(r["stock_id"] for r in rows),
                "id_to_keep": max(r["id"] for r in rows),
                "id_group": [r["id"] for r in rows],
                "stock_id_group": [r["stock_id"] for r in rows],
            })
    return out


# ---------------------------------------------------------------------------
# Price history and the price caches
# ---------------------------------------------------------------------------

def stock_edited_entries(stock_log):
    """Edited purchase entries: ``{stock_id: {'stock_log_id_of_newest_edited_entry',
    'edited_origin_amount'}}``.

    Basis: ``app/migrations/0230.sql#stock_edited_entries``: stock ids with an
    added row (purchase, inventory-correction or self-production, amount > 0)
    and a ``stock-edit-new`` row; the newest edit row's amount minus the sum of
    not-undone negative consume/inventory-correction rows of that stock id
    before it.
    """
    added = {r["stock_id"] for r in stock_log if r["transaction_type"] in ADD_TYPES and (r["amount"] or 0) > 0}
    newest = {}
    for r in stock_log:
        if r["transaction_type"] == "stock-edit-new" and r["stock_id"] in added:
            if r["stock_id"] not in newest or r["id"] > newest[r["stock_id"]]["id"]:
                newest[r["stock_id"]] = r
    out = {}
    for sid, edit in newest.items():
        consumed = sum(r["amount"] for r in stock_log
                       if r["stock_id"] == sid and r["transaction_type"] in ("consume", "inventory-correction")
                       and r["id"] < edit["id"] and r["amount"] < 0 and int(r.get("undone") or 0) == 0)
        out[sid] = {"stock_log_id_of_newest_edited_entry": edit["id"], "edited_origin_amount": edit["amount"] - consumed}
    return out


def _origin_rows(stock_log, edited):
    newest_ids = {v["stock_log_id_of_newest_edited_entry"] for v in edited.values()}
    for r in stock_log:
        if int(r.get("undone") or 0) != 0:
            continue
        if r["transaction_type"] in ADD_TYPES and r["stock_id"] not in edited:
            yield r, None
        elif r["transaction_type"] == "stock-edit-new" and r["id"] in newest_ids:
            yield r, edited.get(r["stock_id"], {}).get("edited_origin_amount")


def products_price_history(stock_log):
    """Rows of the view ``products_price_history``: per origin row with a
    price and amount > 0: ``product_id``, ``price``, ``amount`` (the edited
    origin amount for edited entries), ``purchased_date``,
    ``shopping_location_id``, plus the stock_log ``id``.

    Basis: ``app/migrations/0230.sql#products_price_history``.
    """
    edited = stock_edited_entries(stock_log)
    out = []
    for r, edited_amount in _origin_rows(stock_log, edited):
        if (r.get("price") or 0) > 0 and (r.get("amount") or 0) > 0:
            out.append({"id": r["id"], "product_id": r["product_id"], "price": r["price"],
                        "amount": edited_amount if edited_amount is not None else r["amount"],
                        "purchased_date": r.get("purchased_date"), "shopping_location_id": r.get("shopping_location_id")})
    return out


def products_average_price(stock_log):
    """``{product_id: price}``: the amount-weighted average price per stock
    unit of the origin rows with price and amount > 0 (None when the amounts
    sum to 0).

    Basis: ``app/migrations/0230.sql#products_average_price``; cached in
    grocy.cache__products_average_price by ``app/migrations/0226.sql#stock_log_INS``.
    """
    sums = {}
    for h in products_price_history(stock_log):
        num, den = sums.get(h["product_id"], (0.0, 0.0))
        sums[h["product_id"]] = (num + h["amount"] * h["price"], den + h["amount"])
    return {pid: (num / den if den else None) for pid, (num, den) in sums.items()}


def products_last_purchased(stock_log):
    """``{product_id: {amount, best_before_date, purchased_date, price,
    location_id, shopping_location_id}}`` of the last purchase.

    Basis: ``app/migrations/0236.sql#products_last_purchased``: among the
    not-undone origin rows (unedited purchase/inventory-correction/
    self-production rows, and the newest stock-edit-new row of edited
    entries) of the product, those with the latest ``purchased_date``, and of
    them the highest id; the price is that of the price-history row with the
    latest purchase date (ties: highest stock_log id), 0 when none. Cached in
    grocy.cache__products_last_purchased.
    """
    edited = stock_edited_entries(stock_log)
    candidates = {}
    for r, _ in _origin_rows(stock_log, edited):
        if r["transaction_type"] == "stock-edit-new" and r["stock_id"] not in edited:
            continue
        candidates.setdefault(r["product_id"], []).append(r)
    history = {}
    for h in products_price_history(stock_log):
        cur = history.get(h["product_id"])
        if cur is None or (_sql_key(h["purchased_date"]), h["id"]) > (_sql_key(cur["purchased_date"]), cur["id"]):
            history[h["product_id"]] = h
    out = {}
    for pid, rows in candidates.items():
        dates = [r["purchased_date"] for r in rows if r.get("purchased_date") is not None]
        if not dates:
            continue
        last = max(dates)
        row = max((r for r in rows if r.get("purchased_date") == last), key=lambda r: r["id"])
        out[pid] = {"amount": row["amount"], "best_before_date": row.get("best_before_date"), "purchased_date": row["purchased_date"],
                    "price": history[pid]["price"] if pid in history else 0,
                    "location_id": row.get("location_id"), "shopping_location_id": row.get("shopping_location_id")}
    return out


# ---------------------------------------------------------------------------
# Current stock and missing products
# ---------------------------------------------------------------------------

def products_resolved(products):
    """``[(parent_product_id, sub_product_id)]`` for active products: the
    parent, or the product itself when it has none.

    Basis: ``app/migrations/0106.sql#products_resolved``.
    """
    return [(p["parent_product_id"] if p.get("parent_product_id") is not None else p["id"], p["id"])
            for p in products if int(p.get("active") or 0) == 1]


def stock_current(products, stock, cache_rows):
    """``{product_id: row}`` of the view ``stock_current`` with ``amount``,
    ``amount_aggregated``, ``value``, ``best_before_date``, ``amount_opened``,
    ``amount_opened_aggregated``, ``is_aggregated_amount``, ``due_type``.

    Basis: ``app/migrations/0233.sql#stock_current``. Parents (every active
    product that is not a child) aggregate the stock of their active children
    converted with the cached factor child stock unit -> parent stock unit
    (1 when none); children also get their own row. Only products with stock
    summing above 0 appear. The view multiplies the opened amount of the
    group (the parent's own and its children's) by the factor of an arbitrary
    row of the group (an SQLite bare column); this applies each product's own
    factor.
    """
    cached_factor = _cached_factor

    by_id = {p["id"]: p for p in products}
    stock_by_product = {}
    for s in stock:
        stock_by_product.setdefault(s["product_id"], []).append(s)
    pr = products_resolved(products)
    out = {}

    def own(pid):
        rows = stock_by_product.get(pid, [])
        return (sum(r["amount"] for r in rows),
                round(sum((r.get("price") or 0) * r["amount"] for r in rows), 2),
                sum(r["amount"] for r in rows if int(r.get("open") or 0) == 1))

    parents = {}
    for parent, sub in pr:
        parents.setdefault(parent, []).append(sub)
    for parent, subs in parents.items():
        p_parent = by_id.get(parent)
        if p_parent is None or int(p_parent.get("active") or 0) != 1:
            continue
        total = 0.0
        aggregated = 0.0
        opened_agg = 0.0
        dates = []
        child_rows = 0
        for sub in subs:
            p_sub = by_id[sub]
            f = cached_factor(cache_rows, sub, p_sub["qu_id_stock"], p_parent["qu_id_stock"])
            f = 1.0 if f is None else f
            for s in stock_by_product.get(sub, []):
                total += s["amount"]
                aggregated += s["amount"] * f
                if s.get("best_before_date") is not None:
                    dates.append(s["best_before_date"])
                if p_sub.get("parent_product_id") is not None:
                    child_rows += 1
                if int(s.get("open") or 0) == 1:
                    opened_agg += s["amount"] * f
        if total > 0:
            amount, value, opened = own(parent)
            out[parent] = {"product_id": parent, "amount": amount, "amount_aggregated": aggregated, "value": value,
                           "best_before_date": min(dates) if dates else None, "amount_opened": opened,
                           "amount_opened_aggregated": opened_agg, "is_aggregated_amount": 1 if child_rows > 0 else 0,
                           "due_type": p_parent.get("due_type")}
    for parent, sub in pr:
        if parent == sub:
            continue
        rows = stock_by_product.get(sub, [])
        amount = sum(r["amount"] for r in rows)
        if amount > 0:
            opened = sum(r["amount"] for r in rows if int(r.get("open") or 0) == 1)
            dates = [r["best_before_date"] for r in rows if r.get("best_before_date") is not None]
            out[sub] = {"product_id": sub, "amount": amount, "amount_aggregated": amount,
                        "value": round(sum((r.get("price") or 0) * r["amount"] for r in rows), 2),
                        "best_before_date": min(dates) if dates else None, "amount_opened": opened,
                        "amount_opened_aggregated": opened, "is_aggregated_amount": 0, "due_type": by_id[sub].get("due_type")}
    return out


def missing_products(products, current):
    """Rows ``{id, name, amount_missing, is_partly_in_stock}`` of the view
    ``stock_missing_products`` (amount_missing > 0).

    Basis: ``app/migrations/0215.sql#stock_missing_products``: (a) active
    products without parent or children and not cumulating, with a minimum:
    min - amount (+ opened amount when ``treat_opened_as_out_of_stock``);
    (b) active parents that cumulate: the sum of their resolved products'
    minimums against their aggregated stock; (c) resolved products of active
    non-cumulating parents (including each product itself), each against its
    own aggregated stock. Identical rows are merged as SQL ``UNION`` does.
    ``current`` is the result of ``stock_current``.
    """
    by_id = {p["id"]: p for p in products}
    pr = products_resolved(products)
    has_subs = {p.get("parent_product_id") for p in products if p.get("parent_product_id") is not None}
    rows = []

    def cur(pid, col):
        r = current.get(pid)
        return (r.get(col) or 0) if r else 0

    for p in products:
        if (p.get("min_stock_amount") or 0) != 0 and int(p.get("cumulate_min_stock_amount_of_sub_products") or 0) == 0 \
                and p["id"] not in has_subs and p.get("parent_product_id") is None and int(p.get("active") or 0) == 1:
            miss = p["min_stock_amount"] - cur(p["id"], "amount") + (cur(p["id"], "amount_opened") if int(p.get("treat_opened_as_out_of_stock") or 0) == 1 else 0)
            rows.append((p["id"], p["name"], miss, 1 if cur(p["id"], "amount") > 0 else 0))
    groups_b = {}
    groups_c = {}
    for parent, sub in pr:
        p = by_id.get(parent)
        sp = by_id[sub]
        if p is None or (sp.get("min_stock_amount") or 0) == 0 or int(p.get("active") or 0) != 1:
            continue
        if int(p.get("cumulate_min_stock_amount_of_sub_products") or 0) == 1:
            groups_b.setdefault(parent, []).append(sub)
        else:
            groups_c.setdefault(sub, []).append(parent)
    for parent, subs in groups_b.items():
        p = by_id[parent]
        miss = sum(by_id[s]["min_stock_amount"] for s in subs) - sum(cur(s, "amount_aggregated") for s in subs)
        if int(p.get("treat_opened_as_out_of_stock") or 0) == 1:
            miss += sum(cur(s, "amount_opened_aggregated") for s in subs)
        rows.append((parent, p["name"], miss, 1 if sum(cur(s, "amount") for s in subs) > 0 else 0))
    for sub, parents in groups_c.items():
        # every product has exactly one resolved parent, so the group has one row
        sp = by_id[sub]
        p = by_id[parents[0]]
        miss = sp["min_stock_amount"] - cur(sub, "amount_aggregated")
        if int(p.get("treat_opened_as_out_of_stock") or 0) == 1:
            miss += cur(sub, "amount_opened_aggregated")
        rows.append((sub, sp["name"], miss, 1 if cur(sub, "amount") > 0 else 0))
    seen = set()
    out = []
    for r in rows:
        if r in seen or not r[2] > 0:
            continue
        seen.add(r)
        out.append({"id": r[0], "name": r[1], "amount_missing": r[2], "is_partly_in_stock": r[3]})
    return out


# ---------------------------------------------------------------------------
# Shopping list
# ---------------------------------------------------------------------------

def shopping_list_remove_threshold(decimal_places: int) -> float:
    """Below this amount ``RemoveProductFromShoppingList`` deletes the row:
    ``'0.' + '0' * (d - 1) + '1'`` (``0.1`` when d is 0).

    Basis: ``app/services/StockService.php#RemoveProductFromShoppingList``;
    PHP ``str_repeat`` with a negative count fails, so d < 0 raises.
    """
    d = int(decimal_places)
    if d < 0:
        raise ValueError("str_repeat(): Argument #2 ($times) must be greater than or equal to 0")
    return float("0." + "0" * (d - (0 if d <= 0 else 1)) + "1")


def _php_round(x: float) -> int:
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def shopping_list_printable_lines(rows, products, units, cache_rows, print_quantity_name: bool, print_notes: bool):
    """Lines of the thermal shopping list printout.

    ``rows`` are the list's grocy.shopping_list rows; ``products`` and
    ``units`` map ids to rows. Product rows print ``round(amount * factor)``
    (factor = cached stock unit -> item unit, 1 when none), the unit name
    (plural when > 1) when ``print_quantity_name``, the product name and
    `` (note)`` when ``print_notes``; note-only rows print ``round(amount)``
    and the note. Quantities are left-aligned to the longest one, followed by
    two spaces.

    Basis: ``app/services/StockService.php#GetShoppinglistInPrintableStrings``
    (config ``TPRINTER_PRINT_QUANTITY_NAME``, ``TPRINTER_PRINT_NOTES``).
    """
    cached_factor = _cached_factor
    quantities = []
    names = []
    amount = 0
    note = ""
    for row in rows:
        valid = row.get("product_id") not in (None, "")
        if valid:
            product = products[row["product_id"]]
            factor = cached_factor(cache_rows, product["id"], product["qu_id_stock"], row.get("qu_id"))
            amount = _php_round(row["amount"] * (1.0 if factor is None else factor))
            note = ""
            if print_notes and (row.get("note") or "") != "":
                note = " (" + row["note"] + ")"
        if print_quantity_name and valid:
            unit = units.get(row.get("qu_id")) or {}
            qname = unit.get("name_plural") if amount > 1 else unit.get("name")
            quantities.append("%s %s" % (amount, qname or ""))
            names.append(product["name"] + note)
        elif valid:
            quantities.append(str(amount))
            names.append(product["name"] + note)
        else:
            quantities.append(str(_php_round(row["amount"])))
            names.append(row.get("note") or "")
    width = max([1] + [len(q.encode("utf-8")) for q in quantities])
    return [q + " " * (width - len(q.encode("utf-8"))) + "  " + n for q, n in zip(quantities, names)]
