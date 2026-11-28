"""Quantity unit conversions of Grocy v2.5.0."""

from . import phpsem


def _n(v):
    num = phpsem.sql_num(v)
    return num if isinstance(num, (int, float)) else None


def conversions_resolved(products, conversions, quantity_units):
    """View quantity_unit_conversions_resolved: the units a product's amounts can be shown in.

    Per product: (1) its purchase unit -> stock unit with qu_factor_purchase_to_stock; (2) its own
    conversions (product_id = product) whose from unit is its stock unit; (3) default conversions
    (product_id NULL) whose from unit is its stock unit. Rows need both units to exist; identical
    rows are merged. Each row: id (= product id), product_id, from_qu_id, from_qu_name, to_qu_id,
    to_qu_name, factor. The recipe ingredient screen stores amount = shown amount / factor.
    Basis: migrations/0082.sql; public/viewjs/components/productamountpicker.js.
    """
    qu = {_n(q.get("id")): q for q in quantity_units}
    out = []

    def add(p, frm, to, factor):
        f, t = qu.get(_n(frm)), qu.get(_n(to))
        if f is None or t is None:
            return
        row = {"id": p.get("id"), "product_id": p.get("id"), "from_qu_id": frm, "from_qu_name": f.get("name"),
               "to_qu_id": to, "to_qu_name": t.get("name"), "factor": factor}
        if row not in out:
            out.append(row)

    for p in products:
        add(p, p.get("qu_id_purchase"), p.get("qu_id_stock"), p.get("qu_factor_purchase_to_stock"))
    for p in products:
        for c in conversions:
            if _n(c.get("from_qu_id")) == _n(p.get("qu_id_stock")) and c.get("product_id") is not None \
                    and _n(c.get("product_id")) == _n(p.get("id")):
                add(p, c.get("from_qu_id"), c.get("to_qu_id"), c.get("factor"))
    for p in products:
        for c in conversions:
            if _n(c.get("from_qu_id")) == _n(p.get("qu_id_stock")) and c.get("product_id") is None:
                add(p, p.get("qu_id_stock"), c.get("to_qu_id"), c.get("factor"))
    return out


def conversion_conflicts(conversion, conversions, products):
    """The triggers quantity_unit_conversions_custom_unique_constraint_INS/UPD: True when the write is aborted.

    Aborted when another conversion (another id, for an update) has the same from_qu_id, to_qu_id
    and product (NULL counted as 0), or when the conversion's product has qu_id_purchase = from_qu_id
    and qu_id_stock = to_qu_id.
    Basis: migrations/0082.sql.
    """
    pid = conversion.get("product_id")
    for c in conversions:
        if conversion.get("id") is not None and _n(c.get("id")) == _n(conversion.get("id")):
            continue
        if _n(c.get("from_qu_id")) == _n(conversion.get("from_qu_id")) and _n(c.get("to_qu_id")) == _n(conversion.get("to_qu_id")) \
                and (_n(c.get("product_id")) or 0) == (_n(pid) or 0):
            return True
    if pid is not None:
        for p in products:
            if _n(p.get("id")) == _n(pid) and _n(p.get("qu_id_purchase")) == _n(conversion.get("from_qu_id")) \
                    and _n(p.get("qu_id_stock")) == _n(conversion.get("to_qu_id")):
                return True
    return False
