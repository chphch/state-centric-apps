"""Grocy v0.1.0 stock writes that the state schema cannot express.

Values are in their stored form (grocy.stock / grocy.products rows as dicts
with the column names of the state schema). Standard library only.
"""

import math
import re

_JS_WS = " \t\n\r\x0b\x0c ﻿  "
_DEC = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def _js_number(value):
    """JavaScript Number(value) for the strings and numbers this app sends.

    Returns a float, or math.nan when JavaScript gives NaN.
    """
    if value is None:
        return 0.0  # Number(null) is 0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip(_JS_WS)
    if s == "":
        return 0.0  # Number('') is 0
    if s in ("Infinity", "+Infinity"):
        return math.inf
    if s == "-Infinity":
        return -math.inf
    low = s.lower()
    for prefix, base in (("0x", 16), ("0o", 8), ("0b", 2)):
        if low.startswith(prefix):
            try:
                return float(int(s[2:], base))
            except ValueError:
                return math.nan
    if _DEC.match(s):
        return float(s)
    return math.nan


def _stored_number(x):
    """What SQLite keeps in an INTEGER-affinity column for number x."""
    if x is None:
        return None
    if float(x).is_integer():
        return int(x)
    return float(x)


def purchase_stock_amount(purchase_amount, qu_factor_purchase_to_stock):
    """Amount of the grocy.stock row that a purchase adds, in stock units.

    The purchase screen reads the product, multiplies the entered amount
    (purchase units, the form's text) by the product's
    qu_factor_purchase_to_stock (as returned by the DB, text or number) in
    JavaScript, and posts the product to /api/add-object/stock.
    JSON turns NaN and +/-Infinity into null; the returned None means the
    NOT NULL on stock.amount refuses the row. A whole result is stored as an
    integer, a fractional one as a real (INTEGER affinity).

    Basis: views/purchase.js#save-purchase-button
    (`jsonForm.amount = jsonForm.amount * product.qu_factor_purchase_to_stock`);
    grocy.php#MigrateDb migration 4 (`amount INTEGER NOT NULL`).
    """
    result = _js_number(purchase_amount) * _js_number(qu_factor_purchase_to_stock)
    if math.isnan(result) or math.isinf(result):
        return None
    return _stored_number(result)


def _fifo_key(row):
    # SQLite ORDER BY purchased_date ASC: NULL first, then text order.
    # Ties are not ordered by the app's SQL; id order is taken here
    # (see the questions file).
    pd = row.get("purchased_date")
    return (0 if pd is None else 1, "" if pd is None else str(pd), row["id"])


def consume_product(stock_rows, product_id, amount, spoiled=0):
    """Record a consumption of `amount` (stock units) of product `product_id`.

    `stock_rows` are the grocy.stock rows (dicts with id, product_id, amount,
    best_before_date, purchased_date). The result says which writes the app
    does:
      {"refused": bool,
       "consumptions": [ {product_id, amount, best_before_date,
                          purchased_date, spoiled}, ... ],   # in insert order
       "stock_updates": [ (stock id, new amount), ... ],
       "stock_deletes": [ stock id, ... ]}
    used_date of each new consumption is stamped by the DB default (local now).

    What the code does, step by step:
    1. sum(stock.amount) of the product; refused (HTTP 400, nothing written)
       when amount > sum. With no stock rows the sum is NULL and PHP 7's
       `"N" > null` is true, so it is refused.
    2. The product's stock rows ordered by purchased_date ASC (FIFO).
    3. For each row, until amount == 0:
       - amount >= row.amount: a consumption of row.amount; the row is deleted.
       - else: a consumption of amount; the row's amount becomes
         row.amount - amount.
       then `amount -= row.amount`, where row.amount is read after the update.
       LessQL's Row::update sets the object's property, so after a split this
       subtracts the rest, not the original amount (believed; LessQL is not
       in the repo, see the questions file). The loop then goes on unless the
       rest equals the taken amount: it over-consumes later rows, or, when
       amount turns negative, writes negative consumptions and raises later
       rows.
    4. spoiled is 1 when the request's `spoiled` query value is '1', else 0.

    Basis: index.php#/api/consume-product/{productId}/{amount};
    views/consumption.js#save-consumption-button.
    """
    spoiled_flag = 1 if str(spoiled) == "1" else 0
    rows = [dict(r) for r in stock_rows if r["product_id"] == product_id]
    result = {"refused": False, "consumptions": [], "stock_updates": [], "stock_deletes": []}

    if not rows:
        result["refused"] = True
        return result
    total = sum(float(r["amount"]) for r in rows)
    remaining = float(amount)
    if remaining > total:
        result["refused"] = True
        return result

    rows.sort(key=_fifo_key)
    for row in rows:
        if remaining == 0:
            break
        entry_amount = float(row["amount"])
        if remaining >= entry_amount:
            result["consumptions"].append({
                "product_id": row["product_id"],
                "amount": _stored_number(entry_amount),
                "best_before_date": row.get("best_before_date"),
                "purchased_date": row.get("purchased_date"),
                "spoiled": spoiled_flag,
            })
            result["stock_deletes"].append(row["id"])
            remaining -= entry_amount
        else:
            result["consumptions"].append({
                "product_id": row["product_id"],
                "amount": _stored_number(remaining),
                "best_before_date": row.get("best_before_date"),
                "purchased_date": row.get("purchased_date"),
                "spoiled": spoiled_flag,
            })
            rest = entry_amount - remaining
            result["stock_updates"].append((row["id"], _stored_number(rest)))
            remaining -= rest  # the object's amount is the rest after update()
    return result
