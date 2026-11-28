"""Calendar events and the iCal feed of Grocy v2.1.0 (commit e69346089472).

Rows are dicts keyed by the state schema's column names, values in their
stored form. Standard library only. Paths are relative to the app repository.
"""

import uuid
from datetime import datetime


def _same_id(a, b):
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _name(rows, row_id):
    row = next((r for r in rows if _same_id(r.get('id'), row_id)), None)
    return '' if row is None else (row.get('name') or '')


def calendar_events(products: list, current_stock: list, current_tasks: list, chores: list,
                    current_chores: list, batteries: list, current_batteries: list,
                    localize=lambda text: text) -> list:
    """The calendar's events: [{'title', 'start', 'date_format'}, ...].

    In this order:
    - for each stock_current row with amount > 0, "Product expires: <name>"
      at its best_before_date (date);
    - for each open task, "Task due: <name>" at its due_date (date);
    - for each chores_current row, "Chore due: <name>" at its
      next_estimated_execution_time (datetime);
    - for each batteries_current row, "Battery charge cycle due: <name>" at
      its next_estimated_charge_time (datetime).
    The prefixes are localized with config CULTURE (localize). A missing
    product, chore or battery gives an empty name.
    basis: services/CalendarService.php#GetEvents.
    """
    events = []
    prefix = localize('Product expires') + ': '
    for s in current_stock:
        try:
            amount = float(s.get('amount') or 0)
        except (TypeError, ValueError):
            amount = 0.0
        if amount > 0:
            events.append({'title': prefix + _name(products, s.get('product_id')),
                           'start': s.get('best_before_date'), 'date_format': 'date'})
    prefix = localize('Task due') + ': '
    for t in current_tasks:
        events.append({'title': prefix + (t.get('name') or ''), 'start': t.get('due_date'), 'date_format': 'date'})
    prefix = localize('Chore due') + ': '
    for c in current_chores:
        events.append({'title': prefix + _name(chores, c.get('chore_id')),
                       'start': c.get('next_estimated_execution_time'), 'date_format': 'datetime'})
    prefix = localize('Battery charge cycle due') + ': '
    for b in current_batteries:
        events.append({'title': prefix + _name(batteries, b.get('battery_id')),
                       'start': b.get('next_estimated_charge_time'), 'date_format': 'datetime'})
    return events


def _parse_start(start, now: datetime) -> datetime:
    """PHP `new DateTime($start)`: NULL or empty is now; unparsable is an error."""
    if start is None or start == '':
        return now
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(start), fmt)
        except ValueError:
            continue
    raise ValueError('DateTime::__construct(): Failed to parse time string (%s)' % start)


def _escape(text: str) -> str:
    return (text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
            .replace('\r\n', '\\n').replace('\n', '\\n'))


def _fold(line: str) -> str:
    out, chunk = [], line
    while len(chunk.encode('utf-8')) > 75:
        cut = 75
        while len(chunk[:cut].encode('utf-8')) > 75:
            cut -= 1
        out.append(chunk[:cut])
        chunk = ' ' + chunk[cut:]
    out.append(chunk)
    return '\r\n'.join(out)


def render_ical(events: list, now: datetime) -> str:
    """The text of GET /api/calendar/ical (grocy.ics).

    A VCALENDAR with PRODID grocy and one VEVENT per event whose start and
    end are the event's start, in local time without a zone (setUseUtc
    false). Date events are all-day (VALUE=DATE). A missing start is the
    request time (PHP `new DateTime(null)`); an unparsable start fails the
    request. The app renders with eluceo/ical 0.15.0, whose code is not in
    this folder, so UID, DTSTAMP and folding here follow RFC 5545 rather than
    that library byte for byte.
    basis: controllers/CalendarApiController.php#Ical.
    """
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:grocy']
    stamp = now.strftime('%Y%m%dT%H%M%S')
    for event in events:
        start = _parse_start(event.get('start'), now)
        lines.append('BEGIN:VEVENT')
        lines.append('UID:%s' % uuid.uuid4().hex)
        lines.append('DTSTAMP:%s' % stamp)
        if event.get('date_format') == 'date':
            lines.append('DTSTART;VALUE=DATE:%s' % start.strftime('%Y%m%d'))
            lines.append('DTEND;VALUE=DATE:%s' % start.strftime('%Y%m%d'))
        else:
            lines.append('DTSTART:%s' % start.strftime('%Y%m%dT%H%M%S'))
            lines.append('DTEND:%s' % start.strftime('%Y%m%dT%H%M%S'))
        lines.append('SUMMARY:%s' % _escape(event.get('title') or ''))
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(_fold(l) for l in lines) + '\r\n'
