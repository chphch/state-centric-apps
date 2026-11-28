"""Text and date logic of Zotero 1.0.0, over values in their stored form.

Every function reproduces one piece of the app's own computation that the
state schema (out/state_schema/1.0.0.md) refers to.  Standard library only.
Paths in the docstrings are relative to the app folder (app/).

JavaScript quirks that change results are kept on purpose and noted.
"""

import re
import time

# ---------------------------------------------------------------------------
# small JavaScript helpers
# ---------------------------------------------------------------------------


def _js_str(value):
    """String concatenation of a JS value: undefined/None becomes 'undefined'."""
    if value is None:
        return 'undefined'
    return str(value)


def _js_truthy(value):
    return value not in (None, '', 0, False) and value == value  # NaN is falsy


def _lpad(value, pad, length):
    """Zotero.Utilities.prototype.lpad: falsy values become ''.

    basis: chrome/content/zotero/xpcom/utilities.js#lpad
    """
    s = str(value) if _js_truthy(value) else ''
    while len(s) < length:
        s = pad + s
    return s


def _js_parse_int(text):
    """parseInt(text, 10): leading integer or None (NaN)."""
    m = re.match(r'\s*([+-]?[0-9]+)', str(text))
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# notes and titles
# ---------------------------------------------------------------------------

NOTE_TITLE_MAX_LENGTH = 80


def note_to_title(text):
    """Title of a note: the first 80 characters of the text, cut at the first
    newline ('' for empty text).

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Notes.noteToTitle
    (MAX_TITLE_LENGTH 80); Zotero.Notes.add stores '' when the text is empty.
    JavaScript counts UTF-16 code units; this counts code points.
    """
    if not text:
        return ''
    t = text[:NOTE_TITLE_MAX_LENGTH]
    ln = t.find('\n')
    if -1 < ln < NOTE_TITLE_MAX_LENGTH:
        t = t[:ln]
    return t


_SORT_TITLE_RE = re.compile(r'^[\[\'"](.*)[\'"\]]?\Z')


def sort_title(title):
    """Title as compared when sorting.

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Items.getSortTitle
    -- title.replace(/^[\\[\\'\\"](.*)[\\'\\"\\]]?$/, '$1').  Because (.*) is
    greedy the optional closing character always matches empty, so only the
    leading [ ' or " is removed; a title with a newline is left unchanged.
    """
    if title is None:
        return ''
    m = _SORT_TITLE_RE.match(title)
    if m:
        return m.group(1)
    return title


def trim_internal(text):
    """Zotero.Utilities.trimInternal: runs of whitespace become one space, then trim.

    basis: chrome/content/zotero/xpcom/utilities.js#trimInternal
    """
    text = re.sub(r'[\xa0\r\n\s]+', ' ', text)
    return text.strip()


CAPITALIZE_SKIP_WORDS = ["but", "or", "yet", "so", "for", "and", "nor", "a",
                         "an", "the", "at", "by", "from", "in", "into", "of",
                         "on", "to", "with", "up", "down"]


def capitalize_title(title, force=False, enabled=True):
    """Title-case a title as the app does.

    basis: chrome/content/zotero/xpcom/utilities.js#capitalizeTitle; the item
    pane's "Title case" calls it with force on the lower-cased text
    (chrome/content/zotero/itemPane.js#textTransform).  `enabled` is the pref
    capitalizeTitles.
    """
    if not enabled and not force:
        return title
    title = trim_internal(title)
    if not title:
        return ''
    title = title.replace(' : ', ': ')
    words = title.split(' ')
    words[0] = words[0][0].upper() + words[0][1:]
    if len(words) > 1:
        last = len(words) - 1
        words[last] = words[last][0].upper() + words[last][1:]
        if len(words) > 2:
            for i in range(1, last):
                if (words[i].lower() not in CAPITALIZE_SKIP_WORDS or
                        (len(words[i - 1]) and words[i - 1][-1] == ':')):
                    words[i] = words[i][0].upper() + words[i][1:]
                else:
                    words[i] = words[i].lower()
    return ' '.join(words)


def short_title(title):
    """shortTitle the web capture derives from a title, or None when it would
    not set one.

    basis: chrome/content/zotero/xpcom/translate.js#_itemDone (text before the
    first ':'; then up to and including the first '?' when more follows).
    """
    if not title:
        return None
    changed = False
    i = title.find(':')
    if i != -1:
        title = title[:i]
        changed = True
    i = title.find('?')
    if i != -1:
        i += 1
        if i != len(title):
            title = title[:i]
            changed = True
    return title if changed else None


def trim_note_text(text):
    """Trimming applied to note text coming from the toolbar or the page
    context menu.

    basis: chrome/content/zotero/overlay.js#newNote and #addTextToNote --
    text.replace(/^[\\xA0\\r\\n\\s]*(.*)[\\xA0\\r\\n\\s]*$/m, "$1") (first match only).
    """
    if text is None:
        return text
    return re.sub(r'^[\xa0\r\n\s]*(.*)[\xa0\r\n\s]*$', r'\1', text, count=1,
                  flags=re.M)


def snapshot_title(title, mime_type, has_native_handler):
    """Title given to a snapshot of a page when no title is forced.

    basis: chrome/content/zotero/xpcom/attachments.js#importFromDocument --
    images lose a trailing " - …" after "(…, WxH…)"; types the browser cannot
    show natively lose a trailing " (type/subtype)".
    """
    if mime_type and mime_type.startswith('image/'):
        return re.sub(r'(.+ \([^,]+, [0-9]+x[0-9]+[^)]+\)) - .+', r'\1', title,
                      count=1)
    if not has_native_handler:
        return re.sub(r'(.+) \([a-z]+/[^)]+\)', r'\1', title, count=1)
    return title


def file_base_name_from_item(first_creator, date_value, title,
                             format_string='{%c - }{%y - }{%t{50}}'):
    """File base name for a downloaded attachment of an item.

    first_creator: the item's firstCreator text; date_value: the stored
    (multipart) date field; title: the item's title (base-mapped).

    basis: chrome/content/zotero/xpcom/attachments.js#getFileBaseNameFromItem
    and pref attachmentRenameFormatString.  As in the app, when a field has a
    value the whole matched block (including literal text such as ' - ') is
    replaced by the value alone; a block whose field is empty is removed;
    {n} truncates to n characters; then / \\ ? * : | " < > . are removed.
    """
    def year_of(value):
        if not value:
            return ''
        y = multipart_to_sql(value)[:4]
        return '' if y == '0000' else y

    values = {'%c': first_creator or '', '%y': year_of(date_value),
              '%t': title or ''}
    s = format_string
    for marker in ('%c', '%y', '%t'):
        value = values[marker]
        if not value:
            block = re.compile(r'\{[^%]*' + re.escape(marker) +
                               r'(\{[0-9]+\})?[^%]*\}')
            if block.search(s):
                s = block.sub('', s, count=1)
                continue
        any_re = re.compile(r'(\{[^%]*)?' + re.escape(marker) +
                            r'(\{[0-9]+\})?([^%]*\})?')

        def repl(m, value=value):
            chars = re.search(r'\{([0-9]+)\}', m.group(0))
            return value[:int(chars.group(1))] if chars else value
        s = any_re.sub(repl, s, count=1)
    return re.sub(r'[/\\?*:|"<>.]', '', s)


def next_name(existing, name):
    """Next free "Untitled" style name.

    basis: chrome/content/zotero/xpcom/db.js#getNextName -- the names LIKE
    name% sorted case-insensitively; if `name` itself is not first, `name`;
    otherwise the first gap in "name 2", "name 3", … (as in the app, this stops
    working once "name 10" exists).
    """
    lname = name.lower()
    names = [n for n in existing if n is not None and n.lower().startswith(lname)]
    names.sort(key=lambda n: n.lower())
    if not names or names[0] != name:
        return name
    i = 1
    num = 2
    while i < len(names) and names[i] == name + ' ' + str(num):
        while i + 1 < len(names) and names[i] == names[i + 1]:
            i += 1
        i += 1
        num += 1
    return name + ' ' + str(num)


# ---------------------------------------------------------------------------
# creators
# ---------------------------------------------------------------------------


def normalize_creator(first_name, last_name, field_mode):
    """(firstName, lastName, fieldMode) as stored for an item creator.

    basis: chrome/content/zotero/xpcom/data_access.js#setCreator and
    #Zotero.Creators.getID -- missing mode is 0; any true mode is 1; mode 1 or
    an empty first name gives firstName ''; missing last name gives ''.
    """
    field_mode = 1 if field_mode else 0
    if field_mode == 1 or not first_name:
        first_name = ''
    if not last_name:
        last_name = ''
    return first_name, last_name, field_mode


def split_single_field_name(name):
    """Switching a creator from one field to two: all but the last word become
    the first name.  Returns (first_name, last_name).

    basis: chrome/content/zotero/itemPane.js#switchCreatorMode
    (/(.*?)[ ]*([^ ]+[ ]*)$/; nothing moves when the name is one word).
    """
    if not name:
        return '', name or ''
    m = re.search(r'(.*?)[ ]*([^ ]+[ ]*)$', name)
    if m and m.group(2) and m.group(2) != name:
        return m.group(1), m.group(2)
    return '', name


def join_two_field_name(first_name, last_name):
    """Switching a creator from two fields to one: "first last".

    basis: chrome/content/zotero/itemPane.js#switchCreatorMode
    """
    if first_name:
        return first_name + ' ' + (last_name or '')
    return last_name or ''


# ---------------------------------------------------------------------------
# dates
# ---------------------------------------------------------------------------

_SLASH_RE = re.compile(
    r'^(.*?)\b([0-9]{1,4})(?:([\-/.\u5e74])([0-9]{1,2}))?'
    r'(?:([\-/.\u6708])([0-9]{1,4}))?\b(.*?)\Z', re.ASCII)
_YEAR_RE = re.compile(
    r'^(.*?)\b((?:circa |around |about |c\.? ?)?[0-9]{1,4}'
    r'(?: ?B\.? ?C\.?(?: ?E\.?)?| ?C\.? ?E\.?| ?A\.? ?D\.?)|[0-9]{3,4})\b(.*?)\Z',
    re.I | re.ASCII)
# The app's month list is ['Jan', …, 'Jul', + 'Aug', …]: the unary plus turns
# 'Aug' into NaN, so "Aug…" is never recognised and "NaN" is.
_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'NaN', 'Sep',
           'Oct', 'Nov', 'Dec']
_MONTH_RE = re.compile(r'^(.*)\b(' + '|'.join(_MONTHS) + r')[^ ]*(?: (.*)$|$)',
                       re.I | re.ASCII)
_DAY_SUFFIXES = 'st, nd, rd, th'   # en-US date.daySuffixes
_DAY_RE = re.compile(r'\b([0-9]{1,2})(?:' + re.sub(r', ?', '|', _DAY_SUFFIXES) +
                     r')?\b(.*)', re.I | re.ASCII)
_LITTLE_ENDIAN_EXEMPT = ('US', 'FM', 'PW', 'PH')


def str_to_date(text, country='US', current_year=None):
    """Zotero.Date.strToDate: {'year', 'month' (0–11), 'day', 'part'}.

    Missing parts are None ('undefined' in the app).  `country` is the part of
    the app locale after the '-' (US/FM/PW/PH read 1/2/2007 month-first);
    `current_year` decides the century of two-digit years (default: now).

    basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.strToDate.  Only
    English month abbreviations are known (see _MONTHS for the 'Aug' quirk);
    the app adds the CSL locale's month names for non-English locales.
    """
    date = {'year': None, 'month': None, 'day': None, 'part': None}
    if not text:
        return date
    s = str(text).strip()
    s = re.sub(r'\s+', ' ', s, count=1)

    m = _SLASH_RE.match(s)
    if m and (not m.group(5) or m.group(3) == m.group(5) or
              (m.group(3) == '\u5e74' and m.group(5) == '\u6708')) and \
            ((m.group(2) and m.group(4) and m.group(6)) or
             (not m.group(1) and not m.group(7))):
        if len(m.group(2)) in (3, 4) or m.group(3) == '\u5e74':
            date['year'], date['month'], date['day'] = m.group(2), m.group(4), m.group(6)
        else:
            date['year'] = m.group(6)
            if country in _LITTLE_ENDIAN_EXEMPT:
                date['month'], date['day'] = m.group(2), m.group(4)
            else:
                date['month'], date['day'] = m.group(4), m.group(2)
        if _js_truthy(date['year']):
            date['year'] = _js_parse_int(date['year'])
        if _js_truthy(date['day']):
            date['day'] = _js_parse_int(date['day'])
        if _js_truthy(date['month']):
            date['month'] = _js_parse_int(date['month'])
            if date['month'] > 12:
                date['day'], date['month'] = date['month'], date['day']
        if ((not _js_truthy(date['month']) or date['month'] <= 12) and
                (not _js_truthy(date['day']) or date['day'] <= 31)):
            if _js_truthy(date['year']) and date['year'] < 100:
                year = current_year if current_year else time.localtime().tm_year
                two = year % 100
                century = year - two
                if date['year'] <= two:
                    date['year'] = century + date['year']
                else:
                    date['year'] = century - 100 + date['year']
            if _js_truthy(date['month']):
                date['month'] -= 1
            date['part'] = m.group(1) + m.group(7)
        else:
            date = {'year': None, 'month': None, 'day': None, 'part': s}
    else:
        date['part'] = s

    if not _js_truthy(date['year']):
        m = _YEAR_RE.match(date['part'] or '')
        if m:
            date['year'] = m.group(2)
            date['part'] = m.group(1) + m.group(3)

    if not _js_truthy(date['month']):
        m = _MONTH_RE.match(_js_str(date['part']))
        if m:
            word = m.group(2)
            word = word[0].upper() + word[1:].lower()
            idx = _MONTHS.index(word) if word in _MONTHS else -1
            date['month'] = idx % 12 if idx >= 0 else -1
            date['part'] = m.group(1) + _js_str(m.group(3))

    if not _js_truthy(date['day']):
        part = _js_str(date['part'])
        m = _DAY_RE.search(part)
        if m:
            day = int(m.group(1))
            if day <= 31:
                date['day'] = day
                if m.start() > 0:
                    new = part[:m.start()]
                    if m.group(2):
                        new += ' ' + m.group(2)
                    date['part'] = new
                else:
                    date['part'] = m.group(2)

    if date['part']:
        p = re.sub(r'^[^A-Za-z0-9]+', '', date['part'])
        p = re.sub(r'[^A-Za-z0-9]+$', '', p)
        date['part'] = p if p else None
    return date


def str_to_multipart(text, country='US', current_year=None):
    """Multipart date stored for date fields: 'YYYY-MM-DD ' + the text.

    basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.strToMultipart
    (year 0000, month 00 and day 00 when not found; a month found as January
    or not set to a number gives the app's month+1 arithmetic).
    """
    if not text:
        return ''
    parts = str_to_date(text, country, current_year)
    month = parts['month'] + 1 if parts['month'] is not None else ''
    year = _lpad(parts['year'], '0', 4) if _js_truthy(parts['year']) else '0000'
    day = _lpad(parts['day'], '0', 2) if _js_truthy(parts['day']) else '00'
    return year + '-' + _lpad(month, '0', 2) + '-' + day + ' ' + text


_MULTIPART_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2} ')
_SQLDATE_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}')
_SQLDATETIME_RE = re.compile(
    r'^[0-9]{4}-[0-9]{2}-[0-9]{2} ([0-1][0-9]|[2][0-3]):([0-5][0-9]):([0-5][0-9])')


def is_multipart(value):
    """basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.isMultipart"""
    return bool(_MULTIPART_RE.match(str(value)))


def multipart_to_sql(value):
    """basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.multipartToSQL"""
    if not value:
        return ''
    if not is_multipart(value):
        return '0000-00-00'
    return str(value)[:10]


def multipart_to_str(value):
    """basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.multipartToStr"""
    if not value:
        return ''
    if not is_multipart(value):
        return value
    return str(value)[11:]


def is_sql_date(value):
    """basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.isSQLDate (prefix test)"""
    return bool(_SQLDATE_RE.match(str(value)))


def is_sql_datetime(value):
    """basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.isSQLDateTime (prefix test)"""
    return bool(_SQLDATETIME_RE.match(str(value)))


def _sqlite_cast_int(text):
    m = re.match(r'\s*([+-]?[0-9]+)', text)
    return int(m.group(1)) if m else 0


DATE_FIELD_IDS = (14, 52, 96, 100)      # date and the fields mapped to it
ACCESS_DATE_FIELD_ID = 27
TRIGGER_FIELD_IDS = (14, 27, 52, 96, 100)


def date_field_value_ok(value):
    """The insert_date_field / update_date_field trigger's test: the value
    begins with a SQL date (year 0–9999, '-', month 0–12, '-', day 0–31),
    using SQLite's CAST(… AS INT) on the substrings.  NULL passes.

    basis: chrome/content/zotero/xpcom/schema.js#_updateFailsafeSchema
    """
    if value is None:
        return True
    v = str(value)
    return (0 <= _sqlite_cast_int(v[0:4]) <= 9999 and v[4:5] == '-' and
            0 <= _sqlite_cast_int(v[5:7]) <= 12 and v[7:8] == '-' and
            0 <= _sqlite_cast_int(v[8:10]) <= 31)


def utc_now_sql():
    """SQLite CURRENT_TIMESTAMP: 'YYYY-MM-DD HH:MM:SS' in UTC."""
    return time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())


def normalize_field_value(field_id, value, now_utc=None):
    """Value Item.setField stores for a field, or None when the app ignores
    the write.  '' means the field is removed.

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.setField
    and #save -- date fields become multipart unless already multipart;
    accessDate accepts only SQL date/datetime text or CURRENT_TIMESTAMP (stored
    as the current UTC time).
    """
    if value is None or value is False:
        value = ''
    value = str(value)
    if field_id in DATE_FIELD_IDS:
        if not is_multipart(value):
            value = str_to_multipart(value)
        return value
    if field_id == ACCESS_DATE_FIELD_ID:
        if value and not (is_sql_date(value) or is_sql_datetime(value) or
                          value == 'CURRENT_TIMESTAMP'):
            return None
        if value == 'CURRENT_TIMESTAMP':
            return now_utc or utc_now_sql()
    return value


def stored_value_form(value, item_is_new):
    """How itemDataValues.value is bound: an int for /^[1-9]+[0-9]*$/ text on
    an existing item (as text when larger than 64 bits), text otherwise; new
    items always bind text (no field has an integer format).

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.save
    """
    if isinstance(value, int):
        return value
    if not item_is_new and re.match(r'^[1-9]+[0-9]*$', value):
        if int(value) < 9223372036800000000:
            return int(value)
    return value


def _local_to_utc_sql(year, month0, day, hour=0, minute=0, second=0):
    t = time.mktime((int(year), int(month0) + 1, int(day), int(hour),
                     int(minute), int(second), 0, 0, -1))
    return time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(t))


def access_date_from_input(text, country='US'):
    """Access date typed in the item pane, as stored.

    Returns the UTC 'YYYY-MM-DD HH:MM:SS' to store, '' to clear the field, or
    None when the app would leave it unchanged (an unparsable SQL-looking text
    turns into 'NaN…', which setField then rejects).

    basis: chrome/content/zotero/itemPane.js#hideEditor; Zotero.Date.sqlToDate
    (local time) and Zotero.Date.dateToSQL(…, true).  Uses the host's time zone.
    """
    if text is None or text == '':
        return ''
    if is_sql_date(text) or is_sql_datetime(text):
        datetime_parts = text.split(' ')
        dparts = datetime_parts[0].split('-')
        if len(datetime_parts) > 1 and datetime_parts[1]:
            tparts = datetime_parts[1].split(':')
        else:
            tparts = ['0', '0', '0']        # the app passes false (0)
        if len(dparts) < 3 or len(tparts) < 3:
            return None                     # new Date(…, undefined) is NaN
        try:
            y, m, d = (int(x) for x in dparts[:3])
            hh, mm, ss = (int(x) for x in tparts[:3])
        except ValueError:
            return None
        return _local_to_utc_sql(y, m - 1, d, hh, mm, ss)
    d = str_to_date(text, country)
    if _js_truthy(d['year']) and d['month'] is not None and _js_truthy(d['day']):
        try:
            year = int(str(d['year']))
        except ValueError:
            return None
        return _local_to_utc_sql(year, d['month'], d['day'])
    return ''
