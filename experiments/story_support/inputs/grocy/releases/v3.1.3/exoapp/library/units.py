"""Quantity unit conversion resolution of Grocy v3.1.3.

The app resolves, per product, which unit converts into which with what
factor in the SQL views `quantity_units_resolved`, `product_qu_relations`
(migrations/0126.sql) and `quantity_unit_conversions_resolved`
(migrations/0152.sql). Stock, shopping list and recipe code reads the first
matching row of the resolved list (`->fetch()`), ordered by `source`.
"""

from __future__ import annotations

try:
    from .state import rows, num
except ImportError:  # loaded as plain modules from the library folder
    from state import rows, num


def _qu(state, qu_id):
    for q in rows(state, "quantity_units"):
        if q.get("id") is not None and qu_id is not None and str(q["id"]) == str(qu_id):
            return q
    return None


def quantity_units_resolved(state) -> list:
    """Default (product-independent) conversions per unit.

    Basis: migrations/0126.sql#quantity_units_resolved — every unit joined
    with the conversions from it whose product_id IS NULL.
    """
    out = []
    for qu in rows(state, "quantity_units"):
        for c in rows(state, "quantity_unit_conversions"):
            if c.get("product_id") is None and str(c.get("from_qu_id")) == str(qu["id"]):
                out.append({"qu_id": qu["id"], "related_qu_id": c["to_qu_id"], "factor": c["factor"]})
    return out


def product_qu_relations(state) -> set:
    """Which units each product is related to, as a set of (product_id, qu_id).

    Basis: migrations/0126.sql#product_qu_relations — the stock unit, the
    purchase unit, the to-units of the product's own conversions, and the
    units reached in two default steps from the to-unit of a product
    conversion that starts at the stock or purchase unit.
    """
    rel = set()
    qur = quantity_units_resolved(state)
    for p in rows(state, "products"):
        rel.add((p["id"], p.get("qu_id_stock")))
        rel.add((p["id"], p.get("qu_id_purchase")))
    for c in rows(state, "quantity_unit_conversions"):
        if c.get("product_id") is not None:
            rel.add((c["product_id"], c.get("to_qu_id")))
    for p in rows(state, "products"):
        for c in rows(state, "quantity_unit_conversions"):
            if c.get("product_id") is None or str(c["product_id"]) != str(p["id"]):
                continue
            if str(c.get("from_qu_id")) not in (str(p.get("qu_id_stock")), str(p.get("qu_id_purchase"))):
                continue
            for r1 in qur:
                if str(r1["qu_id"]) != str(c.get("to_qu_id")):
                    continue
                for r2 in qur:
                    if str(r2["qu_id"]) == str(r1["related_qu_id"]):
                        rel.add((p["id"], r2["qu_id"]))
    return rel


def quantity_unit_conversions_resolved(state) -> list:
    """All product-level conversions, ordered by source as the view does.

    Basis: migrations/0152.sql#quantity_unit_conversions_resolved:
    1. each product's purchase→stock factor, and its inverse when the units differ;
    2. the product's own conversions;
    3. default conversions starting at the product's stock unit;
    4. default "indirect" conversions: for a related unit U of the product
       (product_qu_relations) without a product conversion from U, each
       default conversion U→X gives a row from (the from-unit of the first
       product conversion of the product whose to-unit is X) to U with factor
       (that conversion's factor) / (U→X factor).
    Rows are de-duplicated (UNION) and ordered by source; each row has
    product_id, from_qu_id, from_qu_name, from_qu_name_plural, to_qu_id,
    to_qu_name, to_qu_name_plural, factor, source.
    """
    out, seen = [], set()

    def add(product_id, qf, qt, factor, source):
        if qf is None or qt is None:
            return
        row = {"id": -1, "product_id": product_id,
               "from_qu_id": qf["id"], "from_qu_name": qf.get("name"),
               "from_qu_name_plural": qf.get("name_plural"),
               "to_qu_id": qt["id"], "to_qu_name": qt.get("name"),
               "to_qu_name_plural": qt.get("name_plural"),
               "factor": factor, "source": source}
        key = tuple(str(row[k]) for k in sorted(row))
        if key not in seen:
            seen.add(key)
            out.append(row)

    convs = rows(state, "quantity_unit_conversions")
    products = rows(state, "products")
    for p in products:
        qf, qt = _qu(state, p.get("qu_id_purchase")), _qu(state, p.get("qu_id_stock"))
        if qf is None or qt is None:
            continue
        f = num(p.get("qu_factor_purchase_to_stock"))
        add(p["id"], qf, qt, f, "1 product purchase to stock factor")
        if str(p.get("qu_id_stock")) != str(p.get("qu_id_purchase")):
            add(p["id"], qt, qf, (1 / f) if f else None, "1 product purchase to stock factor (inversed)")
    for p in products:
        for c in convs:
            if c.get("product_id") is not None and str(c["product_id"]) == str(p["id"]):
                add(p["id"], _qu(state, c.get("from_qu_id")), _qu(state, c.get("to_qu_id")),
                    num(c.get("factor")), "2 product override")
    for p in products:
        for c in convs:
            if c.get("product_id") is None and str(c.get("from_qu_id")) == str(p.get("qu_id_stock")):
                add(p["id"], _qu(state, c.get("from_qu_id")), _qu(state, c.get("to_qu_id")),
                    num(c.get("factor")), "3 default direct factor")
    rel = product_qu_relations(state)
    for p in products:
        for (pid, qu_id) in sorted(rel, key=lambda t: (str(t[0]), str(t[1]))):
            if str(pid) != str(p["id"]):
                continue
            if any(c.get("product_id") is not None and str(c["product_id"]) == str(p["id"])
                   and str(c.get("from_qu_id")) == str(qu_id) for c in convs):
                continue
            for c in convs:
                if c.get("product_id") is not None or str(c.get("from_qu_id")) != str(qu_id):
                    continue
                first = next((x for x in convs if x.get("product_id") is not None
                              and str(x["product_id"]) == str(p["id"])
                              and str(x.get("to_qu_id")) == str(c.get("to_qu_id"))), None)
                if first is None:
                    continue
                qf = _qu(state, first.get("from_qu_id"))
                qt = _qu(state, c.get("from_qu_id"))
                cf = num(c.get("factor"))
                add(p["id"], qf, qt, (num(first.get("factor")) / cf) if cf else None,
                    "4 default indirect factor")
    out.sort(key=lambda r: r["source"])
    return out


def conversion_factor(state, product_id, from_qu_id, to_qu_id, resolved=None):
    """Factor of the first resolved conversion of a product from one unit to another, else None.

    Basis: the app's lookups `quantity_unit_conversions_resolved()->where('product_id = :1
    AND from_qu_id = :2 AND to_qu_id = :3')->fetch()` (services/StockService.php
    #ConsumeProduct, #OpenProduct, #MergeProducts, #GetShoppinglistInPrintableStrings).
    """
    resolved = resolved if resolved is not None else quantity_unit_conversions_resolved(state)
    for r in resolved:
        if (str(r["product_id"]) == str(product_id) and str(r["from_qu_id"]) == str(from_qu_id)
                and str(r["to_qu_id"]) == str(to_qu_id)):
            return None if r["factor"] is None else float(r["factor"])
    return None
