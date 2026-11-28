"""Effects of Grocy v4.7.1 outside its state: webhooks, barcode lookup, downloads,
thermal printing and the calendar feed.

Standard library only.
"""

import base64
import json
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime


def run_webhook(url, data, as_json):
    """POST data to a label-printer webhook with a 2-second timeout, as JSON or as form
    fields; the call is logged to stderr.

    The app's catch names a class that does not exist (RequestException without import),
    so a failing call is not swallowed: the error propagates and the API operation answers
    with an error after the rows written before the call (this function re-raises too).
    Basis: helpers/WebhookRunner.php#run; services/StockService.php#AddProduct, #OpenProduct,
    #TransferProduct; controllers/Api/*#…PrintLabel.
    """
    print(f'Running Webhook: {url}\n{data!r}', file=sys.stderr)
    if as_json:
        body = json.dumps(data, default=str).encode()
        headers = {'Content-Type': 'application/json'}
    else:
        body = urllib.parse.urlencode({k: (json.dumps(v, default=str) if isinstance(v, (dict, list)) else v)
                                       for k, v in data.items()}).encode()
        headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=2.0) as resp:
        resp.read()


def _validate_plugin_output(out, locations, quantity_units):
    for prop in ('name', 'location_id', 'qu_id_purchase', 'qu_id_stock', '__qu_factor_purchase_to_stock', '__barcode'):
        if prop not in out:
            raise ValueError(f'Plugin output does not provide needed property {prop}')
    if not any(str(l['id']) == str(out['location_id']) for l in locations):
        raise ValueError(f"Provided location_id ({out['location_id']}) is not a valid location id")
    for k in ('qu_id_purchase', 'qu_id_stock'):
        if not any(str(q['id']) == str(out[k]) for q in quantity_units):
            raise ValueError(f'Provided {k} ({out[k]}) is not a valid quantity unit id')
    f = out['__qu_factor_purchase_to_stock']
    try:
        ok = bool(f) and float(f) == float(f)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError('Provided __qu_factor_purchase_to_stock is empty or not a number')
    return out


def barcode_lookup_openfoodfacts(barcode, locale, locations, quantity_units, user_settings):
    """Look a barcode up at Open Food Facts; None when nothing is found.

    GET https://world.openfoodfacts.org/api/v2/product/<digits of barcode>?fields=
    product_name,image_url,product_name_<first 2 letters of locale>; status 404 or
    'status' != 1 -> None. Otherwise name (localized name when present), location =
    the user's product_presets_location_id unless -1, else the first active location;
    purchase and stock unit = product_presets_qu_id unless -1, else the first active unit;
    factor 1; '__barcode'; '__image_url'. The output is checked as the plugin base class
    does (ValueError). locations and quantity_units are the active rows.
    Basis: plugins/OpenFoodFactsBarcodeLookupPlugin.php#ExecuteLookup;
    helpers/BaseBarcodeLookupPlugin.php#Lookup.
    """
    lang_field = 'product_name_' + locale[:2]
    digits = re.sub(r'[^0-9]', '', barcode)
    url = f'https://world.openfoodfacts.org/api/v2/product/{digits}?fields=product_name,image_url,{lang_field}'
    req = urllib.request.Request(url, headers={'User-Agent': 'GrocyOpenFoodFactsBarcodeLookupPlugin/1.0 (https://grocy.info)'})
    try:
        with urllib.request.urlopen(req) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    data = json.loads(raw.decode('utf-8', errors='replace') or 'null') if raw else None
    if status == 404 or not isinstance(data, dict) or data.get('status') != 1:
        return None
    product = data.get('product') or {}
    location_id = locations[0]['id'] if locations else None
    if str(user_settings.get('product_presets_location_id', -1)) != '-1':
        location_id = user_settings['product_presets_location_id']
    qu_id = quantity_units[0]['id'] if quantity_units else None
    if str(user_settings.get('product_presets_qu_id', -1)) != '-1':
        qu_id = user_settings['product_presets_qu_id']
    name = product.get(lang_field) or product.get('product_name')
    out = {'name': name, 'location_id': location_id, 'qu_id_purchase': qu_id, 'qu_id_stock': qu_id,
           '__qu_factor_purchase_to_stock': 1, '__barcode': barcode, '__image_url': product.get('image_url') or ''}
    return _validate_plugin_output(out, locations, quantity_units)


def download_file(url, user_agent):
    """Fetch a picture for a looked-up product: (bytes, extension).

    http(s) URLs are fetched with the given User-Agent; the extension comes from the URL
    path, else from the Content-Type subtype (before '+'). data:image/<ext>;base64,…
    URLs are decoded. The caller stores it as productpictures/<barcode>.<ext> and ignores
    any failure. Basis: services/StockService.php#ExternalBarcodeLookup.
    """
    if re.match(r'^https?://', url):
        req = urllib.request.Request(url, headers={'User-Agent': user_agent})
        with urllib.request.urlopen(req) as resp:
            body = resp.read()
            ctype = resp.headers.get('Content-Type', '')
        path = urllib.parse.urlparse(url).path
        ext = path.rsplit('.', 1)[1] if '.' in path.rsplit('/', 1)[-1] else ''
        if not ext and '/' in ctype:
            ext = ctype.split('/')[1].split('+')[0].split(';')[0]
        return body, ext
    m = re.match(r'data:image/(\w+?);base64,([A-Za-z0-9+/]*={0,2})$', url)
    if m:
        return base64.b64decode(m.group(2)), m.group(1)
    raise ValueError('Unsupported image URL')


def shopping_list_printable_lines(rows, resolved, products, print_quantity_name, print_notes):
    """Text lines of a shopping list for the thermal printer.

    rows: uihelper_shopping_list rows of the list (product_id, product_name, amount,
    qu_id, qu_name, qu_name_plural, note). Product items: amount converted from the stock
    unit to the item unit (cache factor, 1 when none) and rounded, unit name (plural when
    > 1) when print_quantity_name, ' (note)' when print_notes; note-only items: rounded
    amount and the note. Quantities are left-aligned to the widest, two spaces, then text.
    Basis: services/StockService.php#GetShoppinglistInPrintableStrings.
    """
    by_id = {p['id']: p for p in products}
    qty, text = [], []
    for row in rows:
        valid = row.get('product_id') not in (None, '')
        if valid:
            p = by_id[row['product_id']]
            factor = 1.0
            for r in resolved:
                if r['product_id'] == p['id'] and r['from_qu_id'] == p['qu_id_stock'] and r['to_qu_id'] == row.get('qu_id'):
                    factor = float(r['factor'])
                    break
            amount = round(row['amount'] * factor)
            note = f" ({row['note']})" if print_notes and row.get('note') else ''
            if print_quantity_name:
                unit = row.get('qu_name_plural') if amount > 1 else row.get('qu_name')
                qty.append(f'{amount} {unit}')
            else:
                qty.append(str(amount))
            text.append(row['product_name'] + note)
        else:
            qty.append(str(round(row['amount'])))
            text.append(row.get('note') or '')
    width = max([1] + [len(q) for q in qty])
    return [q.ljust(width) + '  ' + t for q, t in zip(qty, text)]


def print_thermal(lines, print_header, network, ip, port, device, now=None):
    """Print lines on an ESC/POS receipt printer (network socket ip:port or device file).

    Header when asked: centred, double width, size 4x4, reversed 'Grocy', then the date
    'dd/mm/YYYY HH:MM'; each line followed by a line feed; 3 feeds; cut.
    Basis: services/PrintService.php#printShoppingList, #printHeader, #getPrinterHandle.
    """
    esc, gs = b'\x1b', b'\x1d'
    out = bytearray(esc + b'@')
    if print_header:
        stamp = (now or datetime.now()).strftime('%d/%m/%Y %H:%M')
        out += esc + b'a\x01' + esc + b'!\x20' + gs + b'!\x33' + gs + b'B\x01' + b'Grocy'
        out += esc + b'a\x00' + gs + b'!\x00' + gs + b'B\x00' + esc + b'd\x02' + stamp.encode() + esc + b'!\x00' + esc + b'd\x02'
    for line in lines:
        out += line.encode('cp437', errors='replace') + b'\n'
    out += esc + b'd\x03' + gs + b'VA\x03'
    if network:
        with socket.create_connection((ip, int(port))) as s:
            s.sendall(bytes(out))
    else:
        with open(device, 'wb') as f:
            f.write(bytes(out))
    return {'result': 'OK'}


def calendar_events(state, settings, flags, base_url):
    """Calendar events of the household, as CalendarService#GetEvents (English titles;
    the app localizes them).

    state keys: products, current_stock (stock_current rows), current_tasks (open tasks),
    current_chores (chores_current rows with next_estimated_execution_time,
    next_execution_assigned_to_user_id), chores, current_batteries (batteries_current
    rows), batteries, meal_plan, meal_plan_sections, recipes, users_display (id ->
    display name). flags: config feature flags. Products in stock (due dates), open
    tasks, active chores, active batteries and meal-plan recipes/notes/products; a
    meal-plan entry whose section has time_info starts at that time, else is all-day.
    Basis: services/CalendarService.php#GetEvents.
    """
    def url(p):
        return base_url.rstrip('/') + p
    events = []
    prods = {p['id']: p for p in state.get('products', [])}
    if flags.get('STOCK_BEST_BEFORE_DATE_TRACKING', True):
        for c in state.get('current_stock', []):
            if c['amount'] > 0:
                events.append({'title': 'Product due: ' + prods[c['product_id']]['name'], 'start': c.get('best_before_date'),
                               'date_format': 'date', 'link': url('/stockoverview'), 'color': settings['calendar_color_products']})
    if flags.get('TASKS', True):
        for t in state.get('current_tasks', []):
            events.append({'title': 'Task due: ' + t['name'], 'start': t.get('due_date'), 'date_format': 'date',
                           'link': url('/tasks'), 'color': settings['calendar_color_tasks']})
    if flags.get('CHORES', True):
        chores = {c['id']: c for c in state.get('chores', []) if int(c.get('active', 1)) == 1}
        for c in state.get('current_chores', []):
            chore = chores.get(c['chore_id'])
            if chore is None:
                continue
            assigned = ''
            if c.get('next_execution_assigned_to_user_id'):
                assigned = f" (assigned to {state['users_display'][c['next_execution_assigned_to_user_id']]})"
            events.append({'title': 'Chore due: ' + chore['name'] + assigned, 'start': c.get('next_estimated_execution_time'),
                           'date_format': 'datetime', 'link': url('/choresoverview'),
                           'allDay': int(chore.get('track_date_only') or 0) == 1, 'color': settings['calendar_color_chores']})
    if flags.get('BATTERIES', True):
        bats = {b['id']: b for b in state.get('batteries', []) if int(b.get('active', 1)) == 1}
        for b in state.get('current_batteries', []):
            events.append({'title': 'Battery charge cycle due: ' + bats[b['battery_id']]['name'],
                           'start': b.get('next_estimated_charge_time'), 'date_format': 'datetime',
                           'link': url('/batteriesoverview'), 'color': settings['calendar_color_batteries']})
    if flags.get('RECIPES_MEALPLAN', True):
        sections = {s['id']: s for s in state.get('meal_plan_sections', [])}
        recipes = {r['id']: r for r in state.get('recipes', []) if r.get('type') == 'normal'}
        for kind, prefix in (('recipe', 'Meal plan recipe: '), ('note', 'Meal plan note: '), ('product', 'Meal plan product: ')):
            for m in state.get('meal_plan', []):
                if m.get('type') != kind:
                    continue
                section = sections.get(m.get('section_id'), {})
                start, fmt = m['day'], 'date'
                if section.get('time_info'):
                    start, fmt = f"{m['day']} {section['time_info']}:00", 'datetime'
                prefix2 = f"{section['name']}: " if section.get('name') else ''
                if kind == 'recipe':
                    what = (recipes.get(m.get('recipe_id')) or {}).get('name', '')
                    link = url(f"/recipes?recipe={m.get('recipe_id')}#fullscreen")
                elif kind == 'note':
                    what, link = m.get('note') or '', url('/mealplan?start=' + start)
                else:
                    what, link = (prods.get(m.get('product_id')) or {}).get('name', ''), url('/mealplan?start=' + start)
                ev = {'title': prefix + prefix2 + what, 'start': start, 'date_format': fmt, 'link': link,
                      'color': settings['calendar_color_meal_plan']}
                if kind == 'recipe':
                    ev['description'] = url('/mealplan?week=' + m['day'])
                events.append(ev)
    return events


def _ics_escape(s):
    return s.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def ical_document(events, tzid):
    """iCalendar text of the events (GET /api/calendar/ical): events without start are
    skipped; date events and all-day events become single-day events; others a time
    point (start = end) in the server time zone tzid; summary = title, description.
    Basis: controllers/Api/CalendarApiController.php#Ical.
    """
    stamp = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    out = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:Grocy']
    for e in events:
        if not e.get('start'):
            continue
        out += ['BEGIN:VEVENT', f'UID:{uuid.uuid4()}', f'DTSTAMP:{stamp}']
        if e['date_format'] == 'date' or e.get('allDay'):
            out.append('DTSTART;VALUE=DATE:' + e['start'][:10].replace('-', ''))
        else:
            t = datetime.strptime(e['start'], '%Y-%m-%d %H:%M:%S').strftime('%Y%m%dT%H%M%S')
            out += [f'DTSTART;TZID={tzid}:{t}', f'DTEND;TZID={tzid}:{t}']
        out += ['SUMMARY:' + _ics_escape(e['title']), 'DESCRIPTION:' + _ics_escape(e.get('description', '')), 'END:VEVENT']
    out.append('END:VCALENDAR')
    return '\r\n'.join(out) + '\r\n'
