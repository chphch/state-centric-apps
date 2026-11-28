"""Chart reads of measurements in wger 2.7: entries condensed into calendar
buckets, and how often each value occurred.

Entries are dicts {'category_id', 'date' (aware datetime), 'value', 'extra_data'}.
"""

import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

DEFAULT_MAX_POINTS = 200
UNITS = ('hour', 'day', 'week', 'month')


def _trunc(dt: datetime.datetime, unit: str, tz) -> datetime.datetime:
    local = dt.astimezone(tz)
    if unit == 'hour':
        return local.replace(minute=0, second=0, microsecond=0)
    if unit == 'day':
        return local.replace(hour=0, minute=0, second=0, microsecond=0)
    if unit == 'week':
        d = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return d - datetime.timedelta(days=d.weekday())
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def parse_timezone(name: str | None):
    """The zone buckets are cut in: the named IANA zone, or UTC (the instance
    zone) when none; an unknown name raises ValueError (answered with 400).
    Basis: wger/measurements/api/aggregates.py#parse_timezone."""
    if not name:
        return ZoneInfo('UTC')
    try:
        return ZoneInfo(name)
    except Exception:
        raise ValueError(f'Unknown timezone: {name}')


def ladder_unit(entries: list[dict], tz, max_points: int = DEFAULT_MAX_POINTS) -> str:
    """The finest of hour, day, week, month giving at most ``max_points``
    distinct buckets; month otherwise. Basis: wger/measurements/api/aggregates.py#ladder_unit."""
    for unit in UNITS:
        if len({_trunc(e['date'], unit, tz) for e in entries}) <= max_points:
            return unit
    return 'month'


def _bound(entry, key):
    raw = (entry.get('extra_data') or {}).get(key)
    try:
        return Decimal(str(raw)) if raw is not None else Decimal(entry['value'])
    except InvalidOperation:
        return Decimal(entry['value'])


def bucket_rows(entries: list[dict], unit: str, tz, max_points: int = DEFAULT_MAX_POINTS) -> list[dict]:
    """One row per category, bucket start and stored unit (extra_data.unit, may
    be None), oldest first: count, sum of values, min and max (an entry's
    extra_data min/max when present, else its value). ``unit`` 'auto' picks
    ladder_unit; another unknown unit raises ValueError.
    Basis: wger/measurements/api/aggregates.py#bucket_rows."""
    if unit == 'auto':
        unit = ladder_unit(entries, tz, max_points)
    if unit not in UNITS:
        raise ValueError(f'Unknown bucket: {unit}')
    groups = {}
    for e in entries:
        key = (e['category_id'], _trunc(e['date'], unit, tz), (e.get('extra_data') or {}).get('unit'))
        g = groups.setdefault(key, {'category': key[0], 'start': key[1], 'unit': key[2],
                                    'count': 0, 'sum': Decimal(0), 'min': None, 'max': None})
        g['count'] += 1
        g['sum'] += Decimal(e['value'])
        lo, hi = _bound(e, 'min'), _bound(e, 'max')
        g['min'] = lo if g['min'] is None else min(g['min'], lo)
        g['max'] = hi if g['max'] is None else max(g['max'], hi)
    return sorted(groups.values(), key=lambda g: g['start'])


def value_count_rows(entries: list[dict], tz, summed_per_day: bool = False) -> list[dict]:
    """How often each (category, unit, value) occurred with the newest date;
    with ``summed_per_day`` the values are first summed per category, local
    day and unit, and those daily totals are counted.
    Basis: wger/measurements/api/aggregates.py#value_count_rows."""
    if summed_per_day:
        daily = {}
        for e in entries:
            u = (e.get('extra_data') or {}).get('unit')
            key = (e['category_id'], _trunc(e['date'], 'day', tz), u)
            d = daily.setdefault(key, {'value': Decimal(0), 'newest': e['date']})
            d['value'] += Decimal(e['value'])
            d['newest'] = max(d['newest'], e['date'])
        source = [{'category_id': k[0], 'unit': k[2], 'value': v['value'], 'date': v['newest']}
                  for k, v in daily.items()]
    else:
        source = [{'category_id': e['category_id'], 'unit': (e.get('extra_data') or {}).get('unit'),
                   'value': Decimal(e['value']), 'date': e['date']} for e in entries]
    counted = {}
    for s in source:
        key = (s['category_id'], s['unit'], s['value'])
        c = counted.setdefault(key, {'category': key[0], 'unit': key[1], 'value': key[2],
                                     'count': 0, 'newest': s['date']})
        c['count'] += 1
        c['newest'] = max(c['newest'], s['date'])
    rows = list(counted.values())
    if summed_per_day:
        return sorted(rows, key=lambda r: (str(r['category']), r['value']))
    return sorted(rows, key=lambda r: r['value'])
