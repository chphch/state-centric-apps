"""Weight unit arithmetic of wger 1.7.

Basis: wger/utils/units.py#AbstractWeight, wger/utils/helpers.py#normalize_decimal,
wger/core/templatetags/wger_extras.py#trans_weight_unit, wger/utils/constants.py#FOURPLACES.
Standard library only.
"""

from decimal import Decimal

FOURPLACES = Decimal('0.0001')

# Same construction as the app: Decimal of a float literal (exact binary value).
KG_IN_LBS = Decimal(2.20462262)
LB_IN_KG = Decimal(0.45359237)


def _normalize(value):
    """Quantize to four decimal places, as AbstractWeight.normalize."""
    return Decimal(value).quantize(FOURPLACES)


def convert_weight(value, mode, to):
    """Convert a weight between kg, g, lb and oz.

    Basis: wger/utils/units.py#AbstractWeight. The app builds AbstractWeight(value, mode):
    the value is first quantized to four places; 'g' is divided by 1000 and kept as
    kilograms, 'oz' is divided by 16 and kept as pounds; then .kg/.g/.lb/.oz are read.

    value: a number or decimal text.
    mode, to: one of 'kg', 'g', 'lb', 'oz'.
    Returns a Decimal quantized to four places.
    Called by the app: BMI and BMR for users with weight_unit 'lb'
    (wger/core/models.py#UserProfile.calculate_bmi), nutrition values in ounces
    (wger/nutrition/models.py#MealItem.get_nutritional_values).
    """
    if mode not in ('kg', 'g', 'lb', 'oz') or to not in ('kg', 'g', 'lb', 'oz'):
        raise ValueError('mode and to must be kg, g, lb or oz')
    weight = _normalize(value)
    if mode == 'g':
        weight /= Decimal(1000)
    elif mode == 'oz':
        weight /= Decimal(16.0)
    is_kg = mode in ('kg', 'g')

    def kg():
        return _normalize(weight) if is_kg else _normalize(weight * LB_IN_KG)

    def lb():
        return _normalize(weight * KG_IN_LBS) if is_kg else _normalize(weight)

    if to == 'kg':
        return kg()
    if to == 'g':
        return _normalize(kg() * 1000)
    if to == 'lb':
        return lb()
    return _normalize(lb() * 16)


def weight_unit_label(unit, weight_unit):
    """Return the label the app shows for a weight.

    Basis: wger/core/templatetags/wger_extras.py#trans_weight_unit.
    unit: 'kg' (body or lifted weight) or 'g' (nutrients).
    weight_unit: the profile's 'kg' or 'lb'; None for an anonymous reader (metric).
    Returns 'kg', 'g', 'lb' or 'oz' (the app then translates it); None for other units.
    Called by the app when rendering weights.
    """
    metric = weight_unit is None or weight_unit == 'kg'
    if metric:
        return {'kg': 'kg', 'g': 'g'}.get(unit)
    return {'kg': 'lb', 'g': 'oz'}.get(unit)


def normalize_decimal(value):
    """Human normalization of a decimal: '15.00' -> '15', '100' stays '100'.

    Basis: wger/utils/helpers.py#normalize_decimal (Decimal.normalize, then the
    exponent is expanded back into zeros).
    value: a Decimal (or decimal text).
    Returns a Decimal without trailing fractional zeros and without exponent.
    Called by the app for planned weights in reps_smart_text.
    """
    d = Decimal(value)
    normalized = d.normalize()
    sign, digits, exponent = normalized.as_tuple()
    if exponent > 0:
        return Decimal((sign, digits + (0,) * exponent, 0))
    return normalized
