"""Unit conversions wger 2.7 performs on stored values.

Values arrive in their stored form: decimals as ``str`` or ``Decimal``, unit
names as stored (``'kg'``/``'lb'`` on measurements and the profile, unit ids
1 = kg / 2 = lb on workout logs).
"""

from decimal import Decimal

KG_IN_LBS = Decimal(2.20462262)
LB_IN_KG = Decimal(0.45359237)
INCHES_IN_CM = Decimal(2.5400)
FOURPLACES = Decimal('0.0001')
TWOPLACES = Decimal('0.01')

WEIGHT_UNIT_KG = 1
WEIGHT_UNIT_LB = 2

BODY_WEIGHT_UNITS = ('kg', 'lb')

LENGTH_UNITS = {
    'mm': Decimal('0.1'),
    'millimeter': Decimal('0.1'),
    'millimeters': Decimal('0.1'),
    'cm': Decimal(1),
    'centimeter': Decimal(1),
    'centimeters': Decimal(1),
    'm': Decimal(100),
    'meter': Decimal(100),
    'meters': Decimal(100),
    'in': INCHES_IN_CM,
    'inch': INCHES_IN_CM,
    'inches': INCHES_IN_CM,
    '"': INCHES_IN_CM,
    '″': INCHES_IN_CM,
}


def _q4(value) -> Decimal:
    return Decimal(value).quantize(FOURPLACES)


def to_kg(value, unit: str) -> Decimal:
    """Weight in kg, four decimals.

    Basis: wger/utils/units.py#AbstractWeight.kg (values normalised to four
    places, lb multiplied by 0.45359237).
    """
    value = _q4(value)
    if unit == 'lb':
        return _q4(value * LB_IN_KG)
    return value


def to_lb(value, unit: str) -> Decimal:
    """Weight in lb, four decimals. Basis: wger/utils/units.py#AbstractWeight.lb."""
    value = _q4(value)
    if unit == 'kg':
        return _q4(value * KG_IN_LBS)
    return value


def convert_body_weight(value, from_unit: str, to_unit: str) -> Decimal:
    """A measurement value in ``to_unit``.

    Same unit returns the value unchanged; otherwise both units must be kg or lb
    and the result is rounded to two decimals; any other pair raises ValueError.
    Basis: wger/measurements/models/measurement.py#Measurement.value_in.
    """
    value = Decimal(value)
    if from_unit == to_unit:
        return value
    if from_unit not in BODY_WEIGHT_UNITS or to_unit not in BODY_WEIGHT_UNITS:
        raise ValueError(f'Cannot convert between {from_unit} and {to_unit}')
    converted = to_kg(value, from_unit) if to_unit == 'kg' else to_lb(value, from_unit)
    return converted.quantize(TWOPLACES)


def entry_unit(extra_data: dict | None, category_unit: str) -> str:
    """The unit a measurement value is stored in: ``extra_data['unit']`` or the
    category's unit. Basis: wger/measurements/models/measurement.py#Measurement.unit."""
    return (extra_data or {}).get('unit') or category_unit


def log_weight_kg(weight, weight_unit_id: int | None) -> Decimal:
    """A workout-log weight in kg: unit 2 is lb, everything else is read as kg.

    Basis: wger/trophies/services/statistics.py#UserStatisticsService._normalize_weight.
    """
    if weight is None:
        return Decimal('0')
    return to_kg(weight, 'lb' if weight_unit_id == WEIGHT_UNIT_LB else 'kg')


def length_factor_to_cm(unit: str | None) -> Decimal | None:
    """Factor turning a value in ``unit`` into centimetres, or None when the unit
    is not a length this release understands (trimmed, lower-cased, trailing dot
    removed). Basis: wger/measurements/dynamic/types.py#WaistToHeightRatio._cm_factor."""
    return LENGTH_UNITS.get((unit or '').strip().lower().rstrip('.'))
