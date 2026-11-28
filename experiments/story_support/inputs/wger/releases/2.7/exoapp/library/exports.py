"""Files wger 2.7 produces or reads for the user: the body weight CSV export and
import, the routine iCal export, and a plain PDF of a routine or nutrition plan.
"""

import csv
import datetime
import io
import uuid
from decimal import Decimal, InvalidOperation

from measurement_rules import limits_for
from units import convert_body_weight, entry_unit

CSV_DATE_FORMATS = (
    '%d.%m.%Y %H:%M:%S', '%d.%m.%Y %H:%M', '%d.%m.%y %H:%M:%S', '%d.%m.%y %H:%M',
    '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%y-%m-%d %H:%M:%S', '%y-%m-%d %H:%M',
    '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', '%m/%d/%y %H:%M:%S', '%m/%d/%y %H:%M',
)
MAX_ROW_COUNT = 1000


def weight_csv(entries: list[dict], category_unit: str, profile_unit: str) -> str:
    """CSV 'Date,Weight' of the official body weight entries ordered by date,
    each value converted to the profile unit. File name Weightdata.csv.
    Basis: wger/weight/views.py#export_csv."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Date', 'Weight'])
    for e in sorted(entries, key=lambda e: e['date']):
        w.writerow([e['date'], convert_body_weight(
            e['value'], entry_unit(e.get('extra_data'), category_unit), profile_unit)])
    return buf.getvalue()


def parse_weight_csv(text: str, date_format: str, existing_dates: set, profile_unit: str,
                     tz) -> tuple[list[dict], list[list[str]]]:
    """(entries to add, rows refused) of a CSV import.

    The dialect is sniffed (Excel when unknown); each row is date (in
    ``date_format``, made aware in ``tz``) and weight ('','.' decimal comma
    accepted). A row is taken when its date is not in ``existing_dates`` (the
    user's body weight entry datetimes), not repeated in the file, and the
    weight is within the body weight bounds of the profile unit; rows after the
    1001st are not read. Entries carry extra_data {'unit': profile_unit}.
    Basis: wger/weight/helpers.py#parse_weight_csv."""
    try:
        dialect = csv.Sniffer().sniff(text)
    except csv.Error:
        dialect = 'excel'
    lo, hi, _, _ = limits_for('body_weight', profile_unit)
    seen, ok, errors, count = set(), [], [], 0
    for row in csv.reader(io.StringIO(text), dialect):
        try:
            when = datetime.datetime.strptime(row[0], date_format).replace(tzinfo=tz)
            weight = Decimal(row[1].replace(',', '.'))
            if when not in seen and when not in existing_dates and lo <= weight <= hi:
                ok.append({'date': when, 'value': weight, 'extra_data': {'unit': profile_unit}})
                seen.add(when)
            else:
                errors.append(row)
        except (ValueError, IndexError, InvalidOperation):
            errors.append(row)
        count += 1
        if count > MAX_ROW_COUNT:
            break
    return ok, errors


def ical(sequence: list[dict], days: dict, version: str) -> str:
    """An iCalendar file with one all-day event per date of the routine's day
    sequence whose day is set and not a rest day: summary the day name,
    description its description, a random uid, priority 5.
    ``days`` maps day id -> {'name', 'description', 'is_rest'}.
    Basis: wger/manager/views/ical.py#get_events_workout."""
    def esc(s):
        return s.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')
    lines = ['BEGIN:VCALENDAR', 'PRODID:-//wger Workout Manager//wger.de//', f'VERSION:{version}']
    for item in sequence:
        day = days.get(item['day_id']) if item['day_id'] is not None else None
        if day is None or day['is_rest']:
            continue
        d = item['date'].strftime('%Y%m%d')
        lines += ['BEGIN:VEVENT', f'SUMMARY:{esc(day["name"])}',
                  f'DESCRIPTION:{esc(day["description"])}', f'DTSTART;VALUE=DATE:{d}',
                  f'DTEND;VALUE=DATE:{d}', f'UID:{uuid.uuid4()}', 'PRIORITY:5', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


def simple_pdf(title: str, lines: list[str]) -> bytes:
    """A one-column PDF with a title and text lines (A4, Helvetica), the shape
    of the routine and nutrition plan PDF exports without their tables and logo.
    Basis: wger/manager/views/pdf.py#workout_log; wger/nutrition/views/plan.py#export_pdf
    (reportlab documents, which the standard library cannot reproduce exactly)."""
    def esc(s):
        return s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    text = ['BT', '/F1 16 Tf', '50 800 Td', f'({esc(title)}) Tj', '/F1 10 Tf']
    for line in lines[:70]:
        text += ['0 -14 Td', f'({esc(line)}) Tj']
    text.append('ET')
    stream = '\n'.join(text).encode('latin-1', 'replace')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R '
            b'/Resources << /Font << /F1 5 0 R >> >> >>',
            b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out, offsets = bytearray(b'%PDF-1.4\n'), []
    for n, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f'{n} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode()
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    return bytes(out)
