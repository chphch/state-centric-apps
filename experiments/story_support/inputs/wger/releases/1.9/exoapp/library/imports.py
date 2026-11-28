"""CSV import of body weights in wger 1.9.

Basis: app/wger/weight/helpers.py#parse_weight_csv,
app/wger/weight/forms.py#CSV_DATE_FORMAT, app/wger/weight/views.py#WeightCsvImportFormPreview.
"""
import csv
import datetime
import decimal
import io

DATE_FORMATS = ('%d.%m.%Y', '%d.%m.%y', '%Y-%m-%d', '%y-%m-%d', '%m/%d/%Y', '%m/%d/%y')
MAX_ROW_COUNT = 1000


def parse_weight_csv(csv_input, date_format, existing_dates):
    """Entries to add from a pasted CSV text, and the rejected rows.

    csv_input: the pasted text; date_format: one of DATE_FORMATS (the user
    picks it); existing_dates: set of 'YYYY-MM-DD' of the user's
    weight_weightentry rows.
    The dialect is sniffed (excel when that fails). Each row's first field is
    the date, the second the weight with ',' or '.' as decimal mark. A row is
    taken when it parses, its weight is not 0, its date is not in
    existing_dates and not already taken from the paste; otherwise it goes to
    the error list. Reading stops after 1001 rows. No 30–600 range check is
    made (the app inserts with bulk_create).
    Returns (entries, errors): entries a list of {'date': 'YYYY-MM-DD',
    'weight': text}; errors a list of the raw rows. The preview shows both;
    confirming inserts the entries (weight_weightentry.C2).
    Called by the app.
    """
    try:
        dialect = csv.Sniffer().sniff(csv_input)
    except csv.Error:
        dialect = 'excel'
    entries, errors, seen = [], [], set()
    rows = 0
    for row in csv.reader(io.StringIO(csv_input), dialect):
        try:
            parsed_date = datetime.datetime.strptime(row[0], date_format).date().isoformat()
            parsed_weight = decimal.Decimal(row[1].replace(',', '.'))
            if parsed_date not in seen and parsed_date not in existing_dates and parsed_weight:
                entries.append({'date': parsed_date, 'weight': str(parsed_weight)})
                seen.add(parsed_date)
            else:
                errors.append(row)
        except (ValueError, IndexError, decimal.InvalidOperation):
            errors.append(row)
        rows += 1
        if rows > MAX_ROW_COUNT:
            break
    return entries, errors
