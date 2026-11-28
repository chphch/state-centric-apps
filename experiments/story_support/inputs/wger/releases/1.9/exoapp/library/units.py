"""Weight unit conversions of wger 1.9.

Basis: app/wger/utils/units.py#AbstractWeight. All values are decimals in their
stored text form (e.g. "80.50"); results are quantized to four places like the
app does (FOURPLACES, app/wger/utils/constants.py).
"""
from decimal import Decimal

FOURPLACES = Decimal('0.0001')
KG_IN_LBS = Decimal(2.20462262)   # the app builds it from a float on purpose
LB_IN_KG = Decimal(0.45359237)


def _q(value):
    return Decimal(value).quantize(FOURPLACES)


def convert_weight(value, from_unit, to_unit):
    """Convert a weight between 'kg', 'g', 'lb' and 'oz'.

    value: decimal text or number, e.g. "80.5".
    from_unit / to_unit: one of 'kg', 'g', 'lb', 'oz'.
    Returns the converted value as text with four decimals.

    Basis: AbstractWeight.__init__ (g -> /1000, oz -> /16, kg and g count as
    metric), .kg, .g, .lb, .oz. Called by the app (BMI/BMR in pounds,
    nutrition values in ounces).
    """
    weight = _q(value)
    if from_unit == 'g':
        weight /= Decimal(1000)
    elif from_unit == 'oz':
        weight /= Decimal(16.0)
    is_kg = from_unit in ('kg', 'g')

    def kg():
        return _q(weight) if is_kg else _q(weight * LB_IN_KG)

    def lb():
        return _q(weight * KG_IN_LBS) if is_kg else _q(weight)

    if to_unit == 'kg':
        out = kg()
    elif to_unit == 'g':
        out = _q(kg() * 1000)
    elif to_unit == 'lb':
        out = lb()
    elif to_unit == 'oz':
        out = _q(lb() * 16)
    else:
        raise ValueError('unknown unit %r' % to_unit)
    return str(out)


def weight_unit_label(unit, profile_weight_unit):
    """Label of a weight unit for a user.

    unit: 'kg' or 'g' (what the template asks for).
    profile_weight_unit: core_userprofile.weight_unit ('kg' or 'lb'), or None
    for anonymous viewers (metric is used).
    Returns 'kg', 'g', 'lb' or 'oz'.

    Basis: app/wger/core/templatetags/wger_extras.py#trans_weight_unit.
    Called by the app when showing weights.
    """
    metric = profile_weight_unit in (None, 'kg')
    if unit == 'kg':
        return 'kg' if metric else 'lb'
    if unit == 'g':
        return 'g' if metric else 'oz'
    return None
