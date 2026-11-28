"""Checks and derived values for measurement categories and entries (wger 2.7).

Arguments are stored values: metric types and units as text, JSON columns as
already-decoded Python objects (or JSON text where noted), ids as text.
"""

import json
import uuid
from decimal import Decimal

CATEGORY_NAMESPACE = uuid.UUID('4c5ef6dd-97c9-5b18-9f8b-2a5c1ed70a2f')

VALUE_MAX_DIGITS = 8
VALUE_DECIMAL_PLACES = 2
SCHEMA_MAX_VALUE = Decimal(10) ** (VALUE_MAX_DIGITS - VALUE_DECIMAL_PLACES) - Decimal('0.01')
EXTRA_DATA_MAX_BYTES = 1000
CHART_CONFIG_MAX_BYTES = 1000

GROUP_COMPONENTS = {
    'blood_pressure': [
        ('blood_pressure_systolic', 'Systolic'),
        ('blood_pressure_diastolic', 'Diastolic'),
    ],
    'sleep': [
        ('sleep_total', 'Total sleep'),
        ('sleep_light', 'Light sleep'),
        ('sleep_deep', 'Deep sleep'),
        ('sleep_rem', 'REM sleep'),
        ('sleep_awake', 'Awake'),
    ],
}
COMPONENT_GROUPS = {c: g for g, comps in GROUP_COMPONENTS.items() for c, _ in comps}

_D = Decimal
_BW_KG = (_D(20), _D(350), _D(30), _D(300))
_SLEEP_STAGE = (_D(0), _D(1440), _D(0), _D(720))
METRIC_LIMITS = {
    'body_weight': {'kg': _BW_KG, 'lb': (_D(44), _D(770), _D(66), _D(661)), None: _BW_KG},
    'body_fat': {None: (_D(2), _D(60), _D(5), _D(50))},
    'lean_body_mass': {None: (_D(10), _D(250), _D(30), _D(90))},
    'height': {None: (_D(50), _D(250), _D(140), _D(210))},
    'blood_pressure_systolic': {None: (_D(50), _D(250), _D(90), _D(180))},
    'blood_pressure_diastolic': {None: (_D(30), _D(150), _D(50), _D(110))},
    'heart_rate': {None: (_D(30), _D(250), _D(40), _D(200))},
    'resting_heart_rate': {None: (_D(30), _D(120), _D(40), _D(100))},
    'blood_oxygen': {None: (_D(50), _D(100), _D(90), _D(100))},
    'steps': {None: (_D(0), _D(100000), _D(0), _D(30000))},
    'distance': {None: (_D(0), _D(500), _D(0), _D(30))},
    'energy': {None: (_D(0), _D(10000), _D(0), _D(2000))},
    'sleep_total': {None: (_D(0), _D(1440), _D(180), _D(720))},
    'sleep_light': {None: _SLEEP_STAGE},
    'sleep_deep': {None: _SLEEP_STAGE},
    'sleep_rem': {None: _SLEEP_STAGE},
    'sleep_awake': {None: _SLEEP_STAGE},
}
DEFAULT_LIMITS = (_D(0), SCHEMA_MAX_VALUE, None, None)


def limits_for(metric_type: str, unit: str | None = None) -> tuple:
    """(min, max, soft_min, soft_max) for a value of ``metric_type`` in ``unit``.

    Only min/max are enforced; the soft bounds are hints for clients. Unknown
    units of body weight fall back to the kg bounds; types without bounds get
    0..999999.99. Basis: wger/measurements/limits.py#limits_for.
    """
    per_unit = METRIC_LIMITS.get(metric_type)
    if per_unit is None:
        return DEFAULT_LIMITS
    return per_unit.get(unit) or per_unit[None]


def value_in_bounds(metric_type: str, unit: str | None, value) -> bool:
    """True when ``value`` lies within the hard bounds of ``limits_for``.

    Called by SQL for rule measurements_measurement.R3 and R4.
    Basis: wger/measurements/api/serializers.py#MeasurementSerializer._validate_value_range.
    """
    lo, hi, _, _ = limits_for(metric_type, unit)
    return lo <= Decimal(value) <= hi


def value_needs_check(value_in_write: bool, old_bounds: tuple | None, new_bounds: tuple) -> bool:
    """Whether a write must have its value checked: always when it sets a value
    or adds an entry (``old_bounds`` None); else only when the bounds moved.
    Basis: wger/measurements/api/serializers.py#MeasurementSerializer._validate_value_range."""
    return value_in_write or old_bounds is None or old_bounds[:2] != new_bounds[:2]


def json_object_fits(value, max_bytes: int) -> bool:
    """True when ``value`` (a decoded JSON value, or JSON text) is an object whose
    compact UTF-8 serialisation is at most ``max_bytes`` bytes.

    Basis: wger/measurements/api/serializers.py#validate_json_object.
    """
    if isinstance(value, str):
        try:
            value = json.loads(value) if value else {}
        except ValueError:
            return False
    if not isinstance(value, dict):
        return False
    size = len(json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode())
    return size <= max_bytes


def extra_data_ok(extra_data) -> bool:
    """extra_data rule: an object of at most 1000 bytes whose ``min``/``max``,
    when present, are numbers and not booleans.
    Basis: wger/measurements/api/serializers.py#MeasurementSerializer.validate_extra_data."""
    if not json_object_fits(extra_data, EXTRA_DATA_MAX_BYTES):
        return False
    if isinstance(extra_data, str):
        extra_data = json.loads(extra_data) if extra_data else {}
    for key in ('min', 'max'):
        v = extra_data.get(key)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
            return False
    return True


def has_deterministic_id(metric_type: str) -> bool:
    """Whether a new category of this type gets a derived id (every type except
    ``custom`` and ``body_weight``). Basis: wger/measurements/models/category.py#Category.has_deterministic_id."""
    return metric_type not in ('custom', 'body_weight')


def deterministic_category_id(user_id: int, metric_type: str) -> str:
    """The derived id: uuid5 of the fixed namespace and ``'<user_id>:<metric_type>'``.
    Basis: wger/measurements/models/category.py#Category.deterministic_id."""
    return str(uuid.uuid5(CATEGORY_NAMESPACE, f'{user_id}:{metric_type}'))


def components_to_create(user_id: int, group_type: str, group_id: str, unit: str,
                         existing_ids: set[str]) -> list[dict]:
    """Rows of the components a group lacks, in group order.

    Each row: id (derived), user_id, name, unit (the group's), metric_type,
    parent_id (the group), order (index). Empty for non-group types.
    Basis: wger/measurements/models/category.py#Category.create_components.
    """
    rows = []
    for order, (metric_type, name) in enumerate(GROUP_COMPONENTS.get(group_type, [])):
        cid = deterministic_category_id(user_id, metric_type)
        if cid in existing_ids:
            continue
        rows.append({'id': cid, 'user_id': user_id, 'name': name, 'unit': unit,
                     'metric_type': metric_type, 'parent_id': group_id, 'order': order})
    return rows


def structure_error(metric_type: str, parent_metric_type: str | None, unit: str | None) -> str | None:
    """The structural refusal of a category write, or None.

    ``parent_metric_type`` is the parent's type (None without parent), ``unit``
    the unit after the write. Basis: wger/measurements/api/serializers.py#CategorySerializer.validate.
    """
    if metric_type in COMPONENT_GROUPS:
        group = COMPONENT_GROUPS[metric_type]
        if parent_metric_type != group:
            return f'A {metric_type} category must be part of a {group} group'
    elif metric_type != 'custom' and parent_metric_type is not None:
        return f'A {metric_type} category cannot be nested'
    if parent_metric_type in GROUP_COMPONENTS:
        if metric_type not in [c for c, _ in GROUP_COMPONENTS[parent_metric_type]]:
            return f'A {parent_metric_type} group only holds its own components'
    if metric_type == 'body_weight' and unit not in ('kg', 'lb'):
        return 'Body weight categories only support kg and lb as unit'
    return None


def dynamic_params_error(dynamic_type: str, params) -> str | None:
    """Shape check of dynamic_params for a calculation type (the JSON schema of
    each type, without existence checks), or None when it fits.

    Basis: wger/measurements/dynamic/types.py (params_schema of Bmi,
    WaistToHeightRatio, OneRepMax, OneRmTotal).
    """
    if not isinstance(params, dict):
        return 'dynamic_params must be an object'

    def is_int(v):
        return isinstance(v, int) and not isinstance(v, bool)

    allowed = {
        'BMI': set(),
        'WHTR': {'category_id'},
        'ONE_REP_MAX': {'exercise_id', 'max_reps'},
        'ONE_RM_TOTAL': {'exercise_ids', 'max_reps', 'window_days'},
    }
    if dynamic_type not in allowed:
        return None
    extra = set(params) - allowed[dynamic_type]
    if extra:
        return f'Additional properties are not allowed ({", ".join(sorted(extra))})'
    if 'max_reps' in params and not (is_int(params['max_reps']) and 1 <= params['max_reps'] <= 10):
        return 'max_reps must be an integer from 1 to 10'
    if dynamic_type == 'WHTR':
        if not isinstance(params.get('category_id'), str):
            return "'category_id' is a required string"
    if dynamic_type == 'ONE_REP_MAX':
        if not (is_int(params.get('exercise_id')) and params['exercise_id'] >= 1):
            return "'exercise_id' is a required integer >= 1"
    if dynamic_type == 'ONE_RM_TOTAL':
        ids = params.get('exercise_ids')
        if not isinstance(ids, list) or not 2 <= len(ids) <= 5:
            return "'exercise_ids' is a required list of 2 to 5 items"
        if any(not (is_int(i) and i >= 1) for i in ids) or len(set(ids)) != len(ids):
            return "'exercise_ids' holds distinct integers >= 1"
        if 'window_days' in params and not (
            is_int(params['window_days']) and 7 <= params['window_days'] <= 120
        ):
            return 'window_days must be an integer from 7 to 120'
    return None
