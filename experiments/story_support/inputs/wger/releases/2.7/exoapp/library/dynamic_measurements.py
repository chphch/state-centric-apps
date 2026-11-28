"""Calculated measurement categories of wger 2.7 (BMI, waist-to-height ratio,
1RM, 1RM total) and the reconcile that keeps their entries.

Rows are plain dicts in stored form:
- measurement: {'id': str, 'date': datetime (aware), 'value': Decimal|str,
  'source': str, 'external_id': str|None, 'extra_data': dict}
- workout log: {'exercise_id': int, 'date': datetime (aware),
  'repetitions': Decimal|str|None, 'repetitions_unit_id': int|None,
  'weight': Decimal|str|None, 'weight_unit_id': int|None}
Desired rows are dicts {'external_id': str, 'date': datetime, 'value': Decimal,
'extra_data': dict}.
"""

import datetime
import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo

from units import convert_body_weight, entry_unit, length_factor_to_cm, to_kg

TWOPLACES = Decimal('0.01')
REP_UNIT_REPETITIONS = 1
WEIGHT_UNIT_KG = 1
WEIGHT_UNIT_LB = 2
DEFAULT_MAX_REPS = 5
DEFAULT_WINDOW_DAYS = 30


def brzycki_one_rm(weight, reps) -> Decimal:
    """weight / (1.0278 - 0.0278 * reps). Basis: wger/manager/helpers.py#brzycki_one_rm."""
    return Decimal(weight) / (Decimal(1.0278) - Decimal(0.0278) * Decimal(reps))


def bmi_rows(height_cm: int | None, body_weight_entries: list[dict], category_unit: str) -> list[dict]:
    """Desired rows of a BMI category.

    ``body_weight_entries`` are the entries of the official body weight
    category; calculated ones are skipped. One row per entry: external_id its
    id, its date, value kg / (height/100)^2 rounded to two decimals. No rows
    while height is missing or not positive.
    Basis: wger/measurements/dynamic/types.py#Bmi.compute.
    """
    if not height_cm or height_cm <= 0:
        return []
    height_sq = (Decimal(height_cm) / 100) ** 2
    rows = []
    for e in body_weight_entries:
        if e.get('source') == 'calculated':
            continue
        kg = convert_body_weight(e['value'], entry_unit(e.get('extra_data'), category_unit), 'kg')
        rows.append({'external_id': str(e['id']), 'date': e['date'],
                     'value': round(kg / height_sq, 2), 'extra_data': {}})
    return rows


def whtr_rows(height_cm: int | None, category_id: str, source_category: dict | None,
              source_entries: list[dict]) -> list[dict]:
    """Desired rows of a waist-to-height-ratio category.

    ``source_category`` is {'id', 'unit'} of the configured source (None when it
    does not exist or is not the user's). One row per non-calculated entry
    whose unit is a length: value_in_cm / height rounded to two decimals.
    Basis: wger/measurements/dynamic/types.py#WaistToHeightRatio.compute.
    """
    if not height_cm or height_cm <= 0:
        return []
    if source_category is None or source_category['id'] == category_id:
        return []
    height = Decimal(height_cm)
    rows = []
    for e in source_entries:
        if e.get('source') == 'calculated':
            continue
        factor = length_factor_to_cm(entry_unit(e.get('extra_data'), source_category['unit']))
        if factor is None:
            continue
        rows.append({'external_id': str(e['id']), 'date': e['date'],
                     'value': round(Decimal(e['value']) * factor / height, 2), 'extra_data': {}})
    return rows


def daily_best_estimates(logs: list[dict], exercise_id: int, max_reps: int, tz: ZoneInfo) -> dict:
    """Per local calendar day, the best Brzycki estimate in kg (two decimals) of
    the qualifying logs of the exercise, with the datetime of that set:
    day -> (value, datetime). Qualifying: 1..max_reps repetitions in unit 1,
    weight > 0 in kg or lb. Ties go to the later set.
    Basis: wger/measurements/dynamic/types.py#daily_best_estimates.
    """
    best = {}
    for log in logs:
        if log['exercise_id'] != exercise_id:
            continue
        reps, weight = log.get('repetitions'), log.get('weight')
        if reps is None or weight is None:
            continue
        reps, weight = Decimal(reps), Decimal(weight)
        if not (1 <= reps <= max_reps) or log.get('repetitions_unit_id') != REP_UNIT_REPETITIONS:
            continue
        if weight <= 0 or log.get('weight_unit_id') not in (WEIGHT_UNIT_KG, WEIGHT_UNIT_LB):
            continue
        kg = weight if log['weight_unit_id'] == WEIGHT_UNIT_KG else to_kg(weight, 'lb')
        one_rm = brzycki_one_rm(kg, reps).quantize(TWOPLACES)
        day = log['date'].astimezone(tz).date()
        if day not in best or (one_rm, log['date']) > best[day]:
            best[day] = (one_rm, log['date'])
    return best


def one_rep_max_rows(category_id: str, params: dict, logs: list[dict], tz: ZoneInfo) -> list[dict]:
    """Desired rows of a ONE_REP_MAX category: one per day, external_id
    uuid5(category id, ISO day). Basis: wger/measurements/dynamic/types.py#OneRepMax.compute."""
    best = daily_best_estimates(logs, params.get('exercise_id'),
                                params.get('max_reps', DEFAULT_MAX_REPS), tz)
    ns = uuid.UUID(str(category_id))
    return [{'external_id': str(uuid.uuid5(ns, day.isoformat())), 'date': date,
             'value': value, 'extra_data': {}} for day, (value, date) in best.items()]


def one_rm_total_rows(category_id: str, params: dict, logs: list[dict], tz: ZoneInfo) -> list[dict]:
    """Desired rows of a ONE_RM_TOTAL category.

    For each day any listed exercise was trained: the sum over the exercises of
    the best estimate among the days in (day - window, day]; skipped when an
    exercise has none; dated at the latest best set of that day.
    Basis: wger/measurements/dynamic/types.py#OneRmTotal.compute.
    """
    max_reps = params.get('max_reps', DEFAULT_MAX_REPS)
    window = datetime.timedelta(days=params.get('window_days', DEFAULT_WINDOW_DAYS))
    per_exercise = [daily_best_estimates(logs, ex, max_reps, tz)
                    for ex in params.get('exercise_ids', [])]
    if not per_exercise:
        return []
    ns = uuid.UUID(str(category_id))
    rows = []
    for day in sorted(set().union(*(d.keys() for d in per_exercise))):
        floor = day - window
        total = Decimal(0)
        for days in per_exercise:
            in_window = [entry for d, entry in days.items() if floor < d <= day]
            if not in_window:
                total = None
                break
            total += max(in_window)[0]
        if total is None:
            continue
        row_dt = max(days[day][1] for days in per_exercise if day in days)
        rows.append({'external_id': str(uuid.uuid5(ns, day.isoformat())), 'date': row_dt,
                     'value': total, 'extra_data': {}})
    return rows


def reconcile_plan(existing: list[dict], desired: list[dict] | None) -> tuple[list, list, list]:
    """What the reconcile writes for one category.

    ``existing`` are the category's entries with source 'calculated';
    ``desired`` the computed rows, or None when the category is not (or no
    longer) calculated. Returns (to_add, to_update, to_delete): to_add are
    desired rows without a matching external_id; to_update are
    (existing_id, desired_row) where date, value or extra_data differ;
    to_delete are ids of existing rows nothing matches (all of them when
    ``desired`` is None). Basis: wger/measurements/dynamic/engine.py#reconcile.
    """
    if desired is None:
        return [], [], [e['id'] for e in existing]
    by_ext = {str(e['external_id']): e for e in existing}
    to_add, to_update = [], []
    for row in desired:
        cur = by_ext.pop(str(row['external_id']), None)
        if cur is None:
            to_add.append(row)
        elif (cur['date'], Decimal(cur['value']), cur.get('extra_data') or {}) != (
            row['date'], Decimal(row['value']), row.get('extra_data') or {}
        ):
            to_update.append((cur['id'], row))
    return to_add, to_update, [e['id'] for e in by_ext.values()]


def affected_dynamic_types(changed_table: str, row: dict | None = None,
                           category_metric_type: str | None = None) -> set[str]:
    """Which calculation types a write to ``changed_table`` makes stale for the
    owner: measurements_measurement → WHTR always and BMI when the entry's
    category is body_weight (writes of 'calculated' entries trigger nothing);
    core_userprofile → BMI, WHTR; manager_workoutlog → ONE_REP_MAX, ONE_RM_TOTAL.
    Basis: wger/measurements/signals.py#_dispatch_source_change; wger/measurements/dynamic/types.py.
    """
    if changed_table == 'measurements_measurement':
        if row is not None and row.get('source') == 'calculated':
            return set()
        types = {'WHTR'}
        if category_metric_type == 'body_weight':
            types.add('BMI')
        return types
    if changed_table == 'core_userprofile':
        return {'BMI', 'WHTR'}
    if changed_table == 'manager_workoutlog':
        return {'ONE_REP_MAX', 'ONE_RM_TOTAL'}
    return set()
