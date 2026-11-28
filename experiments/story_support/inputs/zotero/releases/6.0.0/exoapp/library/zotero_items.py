"""Item values of Zotero 6.0.0: field normalization, ISBNs, multipart dates,
creators, tags, notes, display/sort titles, item-type changes, charsets and the
Extra field.

Standard library only. Values are in their stored form: field values are text,
dates are the stored multipart/SQL text, ids are integers.
"""

import datetime
import html
import json
import re
import unicodedata

MULTILINE_FIELDS = frozenset(["abstractNote", "extra", "address"])
NOTE_PREFIX = '<div class="zotero-note znv1">'
NOTE_SUFFIX = "</div>"
NOTE_MAX_TITLE_LENGTH = 120
_NOTE_WRAPPED_RE = re.compile(r'^<div class="zotero-note znv[0-9]+">[\s\S]*</div>$')
_NOTE_START_RE = re.compile(r'^<div class="zotero-note znv[0-9]+">')


class InvalidFieldValue(ValueError):
    """The app discards this write (setField returns false without a change)."""


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_SQL_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SQL_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$"
)
_MULTIPART_RE = re.compile(r"^\d{4}-\d{2}-\d{2} ")
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def is_sql_date(value):
    """True for `YYYY-MM-DD`. Basis: Zotero.Date.isSQLDate as used in
    chrome/content/zotero/xpcom/data/item.js#setField (utilities/date.js not in this folder)."""
    return isinstance(value, str) and bool(_SQL_DATE_RE.match(value))


def is_sql_datetime(value):
    """True for `YYYY-MM-DD HH:MM:SS`. Basis: Zotero.Date.isSQLDateTime as used in
    chrome/content/zotero/xpcom/data/item.js#setField."""
    return isinstance(value, str) and bool(_SQL_DATETIME_RE.match(value))


def is_iso_date(value):
    """True for an ISO 8601 date-time with `T` (not the SQL form).
    Basis: Zotero.Date.isISODate as used in item.js#setField; test/tests/dateTest.js
    (`2015-04-29 17:28` is not ISO)."""
    return isinstance(value, str) and bool(_ISO_RE.match(value))


def iso_to_sql_utc(value):
    """Convert an ISO 8601 date-time to UTC `YYYY-MM-DD HH:MM:SS`.
    Basis: item.js#setField (Zotero.Date.isoToDate + dateToSQL(d, true))."""
    m = _ISO_RE.match(value)
    if not m:
        raise InvalidFieldValue(value)
    y, mo, d, h, mi, s, tz = m.groups()
    dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        tz = tz[1:].replace(":", "")
        offset = datetime.timedelta(hours=int(tz[:2]), minutes=int(tz[2:]))
        dt = dt - sign * offset
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def is_multipart(value):
    """True when a stored date value is in multipart form `YYYY-MM-DD <text>`.
    Basis: chrome/content/zotero/xpcom/data/search.js#_buildQuery (SQL part is
    SUBSTR(value, 1, 10), free text from character 12); Zotero.Date.isMultipart is
    in the absent utilities submodule (questions Q3)."""
    return isinstance(value, str) and bool(_MULTIPART_RE.match(value))


def multipart_to_sql(value):
    """The `YYYY-MM-DD` part of a multipart date (unknown parts are 0000/00).
    Basis: search.js#_buildQuery; attachments.js#getFileBaseNameFromItem (year =
    first 4 characters, `0000` = none); item.js#getField('year')."""
    if is_multipart(value):
        return value[:10]
    return value


def multipart_to_str(value):
    """The text the user typed, shown in the item box.
    Basis: chrome/content/zotero/bindings/itembox.xml (Zotero.Date.multipartToStr)."""
    if is_multipart(value):
        return value[11:]
    return value


def _str_to_date_parts(text):
    """Return (year, month, day) parsed from free text; None for unknown parts.

    Approximates Zotero.Date.strToDate (utilities/date.js, not in this folder;
    questions Q3, Q22): ISO/SQL forms, numeric D/M/Y and M/D/Y, English month
    names, and a lone 4-digit year.
    """
    s = text.strip()
    m = re.match(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?(?:[ T]\d.*)?$", s)
    if m:
        return int(m.group(1)), _int(m.group(2)), _int(m.group(3))
    m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        # The app prefers month/day for "/" and day.month for "." in en-US.
        if "." in s[: m.end()] or a > 12:
            return y, b, a
        return y, a, b
    m = re.match(r"^(\d{4})[/.](\d{1,2})[/.](\d{1,2})", s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    year = month = day = None
    tokens = re.findall(r"[A-Za-z]+|\d+", s)
    for tok in tokens:
        low = tok.lower()
        if low in _MONTHS and month is None:
            month = _MONTHS[low]
        elif tok.isdigit():
            n = int(tok)
            if len(tok) == 4 and year is None:
                year = n
            elif len(tok) <= 2 and 1 <= n <= 31 and day is None and month is not None:
                day = n
            elif len(tok) <= 2 and 1 <= n <= 31 and day is None and year is None:
                day = n
    if month is None:
        day = None
    return year, month, day


def _int(v):
    return int(v) if v else None


def to_multipart_date(text):
    """Store a date field: `YYYY-MM-DD <text>` with 0000/00 for unknown parts.

    Basis: chrome/content/zotero/xpcom/data/item.js#setField (strToMultipart on
    date fields); layout from chrome/content/zotero/xpcom/data/search.js#_buildQuery.
    The parser approximates the absent Zotero.Date.strToMultipart (questions Q3).
    """
    if is_multipart(text):
        return text
    year, month, day = _str_to_date_parts(text)
    if month is not None and not 1 <= month <= 12:
        month = None
    if day is not None and not 1 <= day <= 31:
        day = None
    return "%04d-%02d-%02d %s" % (year or 0, month or 0, day or 0, text)


def normalize_access_date(value, now_utc):
    """Return the stored `accessDate` for a value, or None for no value.

    `CURRENT_TIMESTAMP` becomes `now_utc` (the transaction time, UTC
    `YYYY-MM-DD HH:MM:SS`); an ISO date-time becomes UTC SQL; a SQL date or
    date-time is kept; anything else raises InvalidFieldValue (the app drops the
    write). Basis: chrome/content/zotero/xpcom/data/item.js#setField, #_saveData.
    """
    if value in (None, "", False):
        return None
    if value == "CURRENT_TIMESTAMP":
        return now_utc
    if is_iso_date(value) and not is_sql_date(value):
        value = iso_to_sql_utc(value)
    if not is_sql_date(value) and not is_sql_datetime(value):
        raise InvalidFieldValue(value)
    return value


def parse_descriptive_date(value, today=None):
    """Item box: `today`, `yesterday`, `tomorrow` become `YYYY-MM-DD` (local).
    Basis: chrome/content/zotero/bindings/itembox.xml#hideEditor
    (Zotero.Date.parseDescriptiveString)."""
    today = today or datetime.date.today()
    low = value.strip().lower()
    if low == "today":
        return today.isoformat()
    if low == "yesterday":
        return (today - datetime.timedelta(days=1)).isoformat()
    if low == "tomorrow":
        return (today + datetime.timedelta(days=1)).isoformat()
    return value


# ---------------------------------------------------------------------------
# ISBN
# ---------------------------------------------------------------------------

_ISBN_DASHES = "-­‐‑‒–—―⁃−"
_ISBN_SPACE = (
    "  \r\n\t\u000B\u000C        "
    "        　﻿"
)
_SP = "[" + re.escape(_ISBN_SPACE) + "]"
_ISBN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:97[89]" + _SP + r"*(?:\d" + _SP + r"*){9}\d|(?:\d" + _SP + r"*){9}[\dX])(?![A-Za-z0-9_])"
)


def clean_isbn(isbn, dont_validate=False):
    """Return the first valid ISBN-10/13 in a string (digits and X), or None.

    Dashes and spaces inside the ISBN are ignored; numbers inside longer digit
    runs do not count; check digits are verified unless dont_validate.
    Basis: Zotero.Utilities.cleanISBN (absent submodule) as specified by
    test/tests/utilitiesTest.js#cleanISBN (questions Q5).
    """
    s = str(isbn).upper()
    s = re.sub("[" + re.escape(_ISBN_DASHES) + "]+", "", s)
    pos = 0
    while True:
        m = _ISBN_RE.search(s, pos)
        if not m:
            return None
        candidate = re.sub(_SP + "+", "", m.group(0))
        if dont_validate or _isbn_checksum_ok(candidate):
            return candidate
        pos = m.start() + 1


def _isbn_checksum_ok(isbn):
    if len(isbn) == 10:
        total = sum(int(isbn[i]) * (10 - i) for i in range(9))
        total += 10 if isbn[9] == "X" else int(isbn[9])
        return total % 11 == 0
    if len(isbn) == 13 and "X" not in isbn:
        total = sum(int(isbn[i]) for i in range(0, 12, 2))
        total += sum(int(isbn[i]) * 3 for i in range(1, 12, 2))
        total += int(isbn[12])
        return total % 10 == 0
    return False


def load_isbn_ranges(isbn_js_text):
    """Read the registrant range table from chrome/content/zotero/xpcom/isbn.js.

    Returns {"978": {group: [lo, hi, lo, hi, ...]}, "979": {...}} including the
    aliases assigned after the literal. Basis: chrome/content/zotero/xpcom/isbn.js.
    """
    start = isbn_js_text.index("var ranges = ") + len("var ranges = ")
    decoder = json.JSONDecoder()
    ranges, end = decoder.raw_decode(isbn_js_text[start:])
    rest = isbn_js_text[start + end:]
    for stmt in rest.split(";"):
        names = re.findall(r"ranges\['(\d+)'\]\['(\d+)'\]", stmt)
        if len(names) >= 2 and "=" in stmt:
            src_prefix, src_group = names[-1]
            for prefix, group in names[:-1]:
                ranges.setdefault(prefix, {})[group] = ranges[src_prefix][src_group]
    return ranges


def hyphenate_isbn(isbn, ranges, dont_validate=False):
    """Return the hyphenated ISBN, or '' when invalid or outside known ranges.

    Basis: chrome/content/zotero/xpcom/utilities_internal.js#hyphenateISBN.
    """
    isbn = clean_isbn(isbn, dont_validate)
    if not isbn:
        return ""
    parts = []
    if len(isbn) == 10:
        ucc = "978"
        i = 0
    else:
        ucc = isbn[:3]
        if ucc not in ranges:
            return ""
        parts.append(ucc)
        i = 3
    group = ""
    found = False
    while i < len(isbn) - 3:
        group += isbn[i]
        if group in ranges[ucc]:
            parts.append(group)
            found = True
            break
        i += 1
    if not found:
        return ""
    reg_ranges = ranges[ucc][group]
    registrant = ""
    found = False
    i += 1
    while not found and i < len(isbn) - 2:
        registrant += isbn[i]
        j = 0
        while j < len(reg_ranges) and len(registrant) >= len(reg_ranges[j]):
            if (len(registrant) == len(reg_ranges[j])
                    and reg_ranges[j] <= registrant <= reg_ranges[j + 1]):
                parts.append(registrant)
                found = True
                break
            j += 2
        i += 1
    if not found:
        return ""
    parts.append(isbn[i:len(isbn) - 1])
    parts.append(isbn[-1])
    return "-".join(parts)


# ---------------------------------------------------------------------------
# Field values
# ---------------------------------------------------------------------------

def normalize_field_value(field_name, value, *, is_date_field=False, isbn_ranges=None):
    """Return the value to store for an item field, or None to remove the field.

    Numbers become text; text is trimmed and NFC-normalized; '' / None / False
    remove the field; outside abstractNote/extra/address, runs of CR/LF become one
    space; an ISBN value whose ISBNs (split on , ; or spaces) are all valid is
    rewritten hyphenated and joined by spaces (needs `isbn_ranges` from
    load_isbn_ranges); a date field is stored multipart; accessDate is checked by
    normalize_access_date (CURRENT_TIMESTAMP is kept for the save to replace).
    Raises InvalidFieldValue when the app would drop the write.
    Basis: chrome/content/zotero/xpcom/data/item.js#setField;
    chrome/content/zotero/xpcom/data/itemFields.js#isMultiline.
    """
    if isinstance(value, bool):
        value = None if value is False else value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    elif isinstance(value, str):
        value = unicodedata.normalize("NFC", value.strip())
    if value in ("", None):
        return None
    if isinstance(value, str) and field_name not in MULTILINE_FIELDS:
        value = re.sub(r"[\r\n]+", " ", value)
    if field_name == "ISBN" and isbn_ranges is not None:
        isbns = re.split(r"\s*[,;]\s*|\s+", str(value).strip())
        out = []
        for one in isbns:
            hyph = hyphenate_isbn(one, isbn_ranges)
            if not hyph:
                out = None
                break
            out.append(hyph)
        if out:
            value = " ".join(out)
    if is_date_field and not is_multipart(value):
        value = to_multipart_date(value)
    elif field_name == "accessDate" and value != "CURRENT_TIMESTAMP":
        if is_iso_date(value) and not is_sql_date(value):
            value = iso_to_sql_utc(value)
        if not is_sql_date(value) and not is_sql_datetime(value):
            raise InvalidFieldValue(value)
    return value


# ---------------------------------------------------------------------------
# Creators and tags
# ---------------------------------------------------------------------------

def clean_creator(data, creator_type_ids=None, strict=False):
    """Return creator data in stored form {firstName, lastName, fieldMode[, creatorTypeID]}.

    Accepts API JSON (`name` or `firstName`/`lastName`, `creatorType`) or
    internal data (`fieldMode`, `creatorTypeID`). `creator_type_ids` maps type
    names to ids. Raises ValueError for the same inputs the app refuses.
    Basis: chrome/content/zotero/xpcom/data/creators.js#cleanData.
    """
    name = data.get("name")
    first = data.get("firstName")
    last = data.get("lastName")
    mode = data.get("fieldMode")
    if name is None and last is None:
        raise ValueError("Creator data must contain either 'name' or 'firstName'/'lastName' properties")
    if name is not None and (first is not None or last is not None):
        raise ValueError("Creator data cannot contain both 'name' and 'firstName'/'lastName' properties")
    if name is not None and mode == 0:
        raise ValueError("'fieldMode' cannot be 0 with 'name' property")
    if mode == 1 and first not in (None, ""):
        raise ValueError("'fieldMode' cannot be 1 with 'firstName' property")
    for key, val in (("name", name), ("lastName", last)):
        if val is not None and not isinstance(val, str):
            raise ValueError("'%s' must be a string" % key)
    if first is not None and not isinstance(first, str):
        raise ValueError("'firstName' must be a string")
    out = {"fieldMode": int(mode) if mode else 0, "firstName": "", "lastName": ""}
    if first is not None:
        out["firstName"] = unicodedata.normalize("NFC", first.strip())
    if last is not None:
        out["lastName"] = unicodedata.normalize("NFC", last.strip())
    if name is not None:
        out["lastName"] = unicodedata.normalize("NFC", name.strip())
        out["fieldMode"] = 1
    ctype = data.get("creatorType") or data.get("creatorTypeID")
    if ctype:
        if isinstance(ctype, int):
            out["creatorTypeID"] = ctype
        elif creator_type_ids is not None and ctype in creator_type_ids:
            out["creatorTypeID"] = creator_type_ids[ctype]
        elif strict:
            raise ValueError("Unknown creator type '%s'" % ctype)
        else:
            out["creatorTypeID"] = None
    return out


def clean_tag(data):
    """Return tag data {tag[, type]}: name trimmed and NFC; type only when 1.

    Raises ValueError without `tag` or with a type other than 0/1.
    Basis: chrome/content/zotero/xpcom/data/tags.js#cleanData.
    """
    if isinstance(data, str):
        data = {"tag": data}
    if data.get("tag") is None:
        raise ValueError("Tag data must contain 'tag' property")
    ttype = data.get("type")
    if ttype is not None and str(ttype) not in ("0", "1"):
        raise ValueError("Tag 'type' must be 0 or 1")
    out = {"tag": unicodedata.normalize("NFC", str(data["tag"]).strip())}
    if ttype and int(ttype):
        out["type"] = int(ttype)
    return out


def toggle_colored_tag(item_tags, tag_name, tag_exists=True):
    """Decide what pressing a colored tag's number does on selected items.

    `item_tags` is one list of tag dicts per selected item. Returns 'remove' when
    the tag exists and every item has it, else 'add'.
    Basis: chrome/content/zotero/xpcom/data/tags.js#toggleItemsListTags.
    """
    if tag_exists and all(any(t.get("tag") == tag_name for t in tags) for tags in item_tags):
        return "remove"
    return "add"


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------

def clean_note_text(text):
    """Strip control characters (except tab, LF, CR) and trim.
    Basis: chrome/content/zotero/xpcom/data/item.js#setNote."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    text = re.sub("[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]", "", text)
    return text.strip()


def wrap_note(text):
    """Stored form of a note: wrapped in `<div class="zotero-note znv1">…</div>`
    unless already wrapped. Basis: chrome/content/zotero/xpcom/data/item.js#_saveData."""
    text = text or ""
    if _NOTE_WRAPPED_RE.match(text):
        return text
    return NOTE_PREFIX + text + NOTE_SUFFIX


def unwrap_note(stored):
    """Note HTML as the app returns it (without the wrapper div).
    Basis: chrome/content/zotero/xpcom/data/items.js#_loadNotes."""
    if not stored:
        return ""
    m = _NOTE_START_RE.match(stored[:36])
    if not m:
        return stored
    return stored[len(m.group(0)):len(stored) - 6]


def plain_note_to_html(text):
    """Convert a pre-HTML plain-text note to stored HTML (escaped, one <p> per line,
    tabs to 4 &nbsp;, double spaces to &nbsp;&nbsp;, empty paragraphs to &nbsp;).
    Basis: chrome/content/zotero/xpcom/data/items.js#_loadNotes."""
    t = html.escape(text, quote=True)
    t = t.replace("\n", "</p><p>").replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;").replace("  ", "&nbsp;&nbsp;")
    note = NOTE_PREFIX + "<p>" + t + "</p>" + NOTE_SUFFIX
    return re.sub(r"<p>\s*</p>", "<p>&nbsp;</p>", note)


def note_to_title(note_html, stop_at_line_break=False):
    """Plain-text title of a note: its first line with content, at most 120 characters.

    Block ends (</p>, </hN>, </div>, </li>, </blockquote>, </pre>) and <br> end a
    line; tags are removed and entities decoded; leading empty lines are skipped.
    Basis: chrome/content/zotero/xpcom/data/item.js#setNote calls
    Zotero.Utilities.Item.noteToTitle (absent submodule); behaviour from
    test/tests/utilities_itemTest.js#noteToTitle and notes.js#MAX_TITLE_LENGTH
    (questions Q4).
    """
    text = (note_html or "").strip()
    text = re.sub(r"(</(?:h\d|p|div|li|blockquote|pre)>)", r"\1\n", text, flags=re.I)
    if stop_at_line_break:
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    else:
        text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]*>", "", text)
    text = html.unescape(text)
    for line in text.split("\n"):
        line = line.strip()
        if line:
            return line[:NOTE_MAX_TITLE_LENGTH]
    return ""


# ---------------------------------------------------------------------------
# Creator summary, display and sort titles
# ---------------------------------------------------------------------------

def _creators_of_type(creators, creator_type_ids):
    rows = [c for c in creators if c.get("creatorTypeID") in creator_type_ids]
    return sorted(rows, key=lambda c: c.get("orderIndex", 0))


def first_creator(creators, primary_type_id, editor_type_id, contributor_type_id,
                  and_word="and", et_al="et al."):
    """The Creator column: one, two ("A and B") or more ("A et al.") last names of
    the primary-type creators, else editors, else contributors; '' when none.

    `creators` are rows {firstName, lastName, creatorTypeID, orderIndex}.
    Basis: chrome/content/zotero/xpcom/data/items.js#_getFirstCreatorSQL,
    #getFirstCreatorFromData; strings from chrome/locale/en-US/zotero/zotero.properties
    (general.and, general.etAl).
    """
    for type_id in (primary_type_id, editor_type_id, contributor_type_id):
        rows = _creators_of_type(creators, {type_id})
        if not rows:
            continue
        if len(rows) == 1:
            return rows[0]["lastName"]
        if len(rows) == 2:
            return rows[0]["lastName"] + " " + and_word + " " + rows[1]["lastName"]
        return rows[0]["lastName"] + " " + et_al
    return ""


def sort_creator(creators, primary_type_id, editor_type_id, contributor_type_id):
    """Sort key for the Creator column: "last first" of the first one to three
    creators of the first non-empty group (primary type, editors, contributors);
    None when none. Basis: chrome/content/zotero/xpcom/data/items.js#_getSortCreatorSQL."""
    for type_id in (primary_type_id, editor_type_id, contributor_type_id):
        rows = _creators_of_type(creators, {type_id})
        if not rows:
            continue
        names = [r["lastName"] + " " + r["firstName"] for r in rows[:3 if len(rows) > 2 else len(rows)]]
        return " ".join(names)
    return None


_PARTICIPANT_STRINGS = {
    "letter": ["Letter to %s", "Letter to %s and %s", "Letter to %s, %s, and %s", "Letter to %s et al."],
    "interview": ["Interview by %s", "Interview by %s and %s", "Interview by %s, %s, and %s",
                  "Interview by %s et al."],
}


def display_title(item_type, title, creators, fields, creator_type_names, item_type_label):
    """Title shown in the item list.

    Letters and interviews without a title: "[Letter to A]" / "[Interview by A]"
    from recipients/interviewers (up to 4 names), else "[<type label>]". Cases:
    "title (reporter)" or "title (court)"; without a title "[court, date, author]".
    Others: the title. `creators` rows carry creatorTypeID, lastName, fieldMode,
    orderIndex; `creator_type_names` maps ids to names; `fields` holds court,
    reporter, date (stored form).
    Basis: chrome/content/zotero/xpcom/data/item.js#updateDisplayTitle;
    chrome/locale/en-US/zotero/zotero.properties (pane.items.letter.*, pane.items.interview.*).
    """
    title = title or ""
    ordered = sorted(creators, key=lambda c: c.get("orderIndex", 0))
    if title == "" and item_type in ("letter", "interview"):
        participant_type = "recipient" if item_type == "letter" else "interviewer"
        participants = [c for c in ordered if creator_type_names.get(c["creatorTypeID"]) == participant_type]
        if participants:
            names = [c["lastName"] for c in participants[:4]]
            pattern = _PARTICIPANT_STRINGS[item_type][min(len(names), 4) - 1]
            if len(names) >= 4:
                text = pattern % names[0]
            else:
                text = pattern % tuple(names)
        else:
            text = item_type_label
        return "[" + text + "]"
    if item_type == "case":
        if title:
            if fields.get("reporter"):
                return title + " (" + fields["reporter"] + ")"
            if fields.get("court"):
                return title + " (" + fields["court"] + ")"
            return title
        parts = []
        if fields.get("court"):
            parts.append(fields["court"])
        date_sql = multipart_to_sql(fields.get("date", "")) if fields.get("date") else ""
        if date_sql:
            parts.append(date_sql)
        if ordered and creator_type_names.get(ordered[0]["creatorTypeID"]) == "author":
            parts.append(ordered[0]["lastName"])
        return "[" + ", ".join(parts) + "]"
    return title


_SORT_TITLE_STRIP = [
    r"</?i>", r"</?b>", r"</?sub>", r"</?sup>",
    r'<span style="font-variant:small-caps;">', r'<span class="nocase">', r"</span>",
]


def sort_title(title):
    """Title sort key: removes rich-text tags and all Unicode punctuation.
    Basis: chrome/content/zotero/xpcom/data/items.js#getSortTitle."""
    if not title:
        return ""
    if isinstance(title, (int, float)):
        return str(title)
    for pat in _SORT_TITLE_STRIP:
        title = re.sub(pat, "", title)
    return "".join(ch for ch in title if not unicodedata.category(ch).startswith("P"))


# ---------------------------------------------------------------------------
# Item type changes
# ---------------------------------------------------------------------------

def map_fields_for_type_change(old_type_id, new_type_id, fields, type_fields, base_of,
                               field_for_base, field_ids, book_type_id, book_section_type_id):
    """Field values after changing an item's type.

    `fields`: {fieldID: value} with values set; `type_fields`: {typeID: set of
    fieldIDs}; `base_of`: {(typeID, fieldID): baseFieldID}; `field_for_base`:
    {(typeID, baseFieldID): fieldID}; `field_ids`: ids of 'title', 'bookTitle',
    'shortTitle'. Fields not in the new type move through their base field or are
    dropped; bookSection→book moves bookTitle to an empty title and drops
    shortTitle; book→bookSection moves title to bookTitle and drops title and
    shortTitle. Basis: chrome/content/zotero/xpcom/data/item.js#setType.
    """
    data = {f: v for f, v in fields.items() if v}
    new_valid = type_fields.get(new_type_id, set())
    title_id = field_ids["title"]
    book_title_id = field_ids["bookTitle"]
    short_title_id = field_ids["shortTitle"]
    obsolete = [f for f in data if f not in new_valid]
    copied = []
    if obsolete:
        if old_type_id == book_section_type_id and new_type_id == book_type_id:
            if data.get(book_title_id) and not data.get(title_id):
                copied.append((title_id, data[book_title_id]))
                if data.get(short_title_id):
                    data[short_title_id] = None
        for f in obsolete:
            base = base_of.get((old_type_id, f))
            if base:
                nf = field_for_base.get((new_type_id, base))
                if nf:
                    copied.append((nf, data[f]))
            data[f] = None
    if old_type_id == book_type_id and new_type_id == book_section_type_id:
        if data.get(title_id):
            copied.append((book_title_id, data[title_id]))
            data[title_id] = None
        if data.get(short_title_id):
            data[short_title_id] = None
    for f, v in data.items():
        if v:
            copied.append((f, v))
    out = {}
    for f, v in copied:
        f = field_for_base.get((new_type_id, f), f)
        if f in new_valid and v:
            out[f] = v
    return out


def map_creator_type_for_type_change(creator_type_id, old_type_id, new_type_id, valid, primary):
    """Creator type after an item type change: kept when valid for the new type;
    otherwise the new type's primary type when it was the old primary, else
    contributor (2). `valid`: {typeID: set of creatorTypeIDs}; `primary`:
    {typeID: creatorTypeID}. Basis: chrome/content/zotero/xpcom/data/item.js#setType."""
    if creator_type_id in valid.get(new_type_id, set()):
        return creator_type_id
    new_primary = None
    if primary.get(old_type_id) == creator_type_id:
        new_primary = primary.get(new_type_id)
    return new_primary if new_primary else 2


# ---------------------------------------------------------------------------
# Charsets
# ---------------------------------------------------------------------------

_CHARSET_LIST = {
    "utf-8": ["unicode-1-1-utf-8", "utf-8", "utf8"],
    "ibm866": ["866", "cp866", "csibm866", "ibm866"],
    "iso-8859-2": ["csisolatin2", "iso-8859-2", "iso-ir-101", "iso8859-2", "iso88592", "iso_8859-2", "iso_8859-2:1987", "l2", "latin2"],
    "iso-8859-3": ["csisolatin3", "iso-8859-3", "iso-ir-109", "iso8859-3", "iso88593", "iso_8859-3", "iso_8859-3:1988", "l3", "latin3"],
    "iso-8859-4": ["csisolatin4", "iso-8859-4", "iso-ir-110", "iso8859-4", "iso88594", "iso_8859-4", "iso_8859-4:1988", "l4", "latin4"],
    "iso-8859-5": ["csisolatincyrillic", "cyrillic", "iso-8859-5", "iso-ir-144", "iso8859-5", "iso88595", "iso_8859-5", "iso_8859-5:1988"],
    "iso-8859-6": ["arabic", "asmo-708", "csiso88596e", "csiso88596i", "csisolatinarabic", "ecma-114", "iso-8859-6", "iso-8859-6-e", "iso-8859-6-i", "iso-ir-127", "iso8859-6", "iso88596", "iso_8859-6", "iso_8859-6:1987"],
    "iso-8859-7": ["csisolatingreek", "ecma-118", "elot_928", "greek", "greek8", "iso-8859-7", "iso-ir-126", "iso8859-7", "iso88597", "iso_8859-7", "iso_8859-7:1987", "sun_eu_greek"],
    "iso-8859-8": ["csiso88598e", "csisolatinhebrew", "hebrew", "iso-8859-8", "iso-8859-8-e", "iso-ir-138", "iso8859-8", "iso88598", "iso_8859-8", "iso_8859-8:1988", "visual"],
    "iso-8859-8-i": ["csiso88598i", "iso-8859-8-i", "logical"],
    "iso-8859-10": ["csisolatin6", "iso-8859-10", "iso-ir-157", "iso8859-10", "iso885910", "l6", "latin6"],
    "iso-8859-13": ["iso-8859-13", "iso8859-13", "iso885913"],
    "iso-8859-14": ["iso-8859-14", "iso8859-14", "iso885914"],
    "iso-8859-15": ["csisolatin9", "iso-8859-15", "iso8859-15", "iso885915", "iso_8859-15", "l9"],
    "iso-8859-16": ["iso-8859-16"],
    "koi8-r": ["cskoi8r", "koi", "koi8", "koi8-r", "koi8_r"],
    "koi8-u": ["koi8-u"],
    "macintosh": ["csmacintosh", "mac", "macintosh", "x-mac-roman"],
    "windows-874": ["dos-874", "iso-8859-11", "iso8859-11", "iso885911", "tis-620", "windows-874"],
    "windows-1250": ["cp1250", "windows-1250", "x-cp1250"],
    "windows-1251": ["cp1251", "windows-1251", "x-cp1251"],
    "windows-1252": ["ansi_x3.4-1968", "ascii", "cp1252", "cp819", "csisolatin1", "ibm819", "iso-8859-1", "iso-ir-100", "iso8859-1", "iso88591", "iso_8859-1", "iso_8859-1:1987", "l1", "latin1", "us-ascii", "windows-1252", "x-cp1252"],
    "windows-1253": ["cp1253", "windows-1253", "x-cp1253"],
    "windows-1254": ["cp1254", "csisolatin5", "iso-8859-9", "iso-ir-148", "iso8859-9", "iso88599", "iso_8859-9", "iso_8859-9:1989", "l5", "latin5", "windows-1254", "x-cp1254"],
    "windows-1255": ["cp1255", "windows-1255", "x-cp1255"],
    "windows-1256": ["cp1256", "windows-1256", "x-cp1256"],
    "windows-1257": ["cp1257", "windows-1257", "x-cp1257"],
    "windows-1258": ["cp1258", "windows-1258", "x-cp1258"],
    "x-mac-cyrillic": ["x-mac-cyrillic", "x-mac-ukrainian"],
    "gbk": ["chinese", "csgb2312", "csiso58gb231280", "gb2312", "gb_2312", "gb_2312-80", "gbk", "iso-ir-58", "x-gbk"],
    "gb18030": ["gb18030"],
    "big5": ["big5", "cn-big5", "csbig5", "x-x-big5"],
    "big5-hkscs": ["big5-hkscs"],
    "euc-jp": ["cseucpkdfmtjapanese", "euc-jp", "x-euc-jp"],
    "iso-2022-jp": ["csiso2022jp", "iso-2022-jp"],
    "shift_jis": ["csshiftjis", "ms_kanji", "shift-jis", "shift_jis", "sjis", "windows-31j", "x-sjis"],
    "euc-kr": ["cseuckr", "csksc56011987", "euc-kr", "iso-ir-149", "korean", "ks_c_5601-1987", "ks_c_5601-1989", "ksc5601", "ksc_5601", "windows-949"],
    "replacement": ["csiso2022kr", "hz-gb-2312", "iso-2022-cn", "iso-2022-cn-ext", "iso-2022-kr"],
    "utf-16be": ["utf-16be"],
    "utf-16le": ["utf-16", "utf-16le"],
    "x-user-defined": ["x-user-defined"],
}
_CHARSET_MAP = {}
for _canonical, _labels in _CHARSET_LIST.items():
    _CHARSET_MAP[_canonical] = _canonical
    for _label in _labels:
        _CHARSET_MAP[_label.lower()] = _canonical


def canonical_charset(label):
    """WHATWG canonical charset name for a label, or None when unknown.

    The stored charsetID is the zotero.charsets row with this name; `big5-hkscs`
    has no row (questions Q20).
    Basis: chrome/content/zotero/xpcom/data/cachedTypes.js#toCanonical.
    """
    if not label:
        return None
    return _CHARSET_MAP.get(label.strip().lower())


# ---------------------------------------------------------------------------
# Extra field
# ---------------------------------------------------------------------------

def normalize_extra_key(key):
    """fooBar / "Foo Bar" / foo_bar → foo-bar.
    Basis: chrome/content/zotero/xpcom/utilities_internal.js#_normalizeExtraKey."""
    key = key.strip()
    key = re.sub(r"([a-z])([A-Z])", r"\1-\2", key).lower()
    return re.sub(r"[\s\-_]", "-", key)


def camel_to_title_case(text):
    """numPages → Num Pages. Basis: utilities_internal.js#camelToTitleCase."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return text[:1].upper() + text[1:]


def _extra_key_value(line):
    # `[a-z -_]` is kept as in the app: a range from space to underscore.
    m = re.match(r"^([a-z][a-z -_]+):(.+)", line, re.I)
    if not m:
        m = re.match(r"^{:([a-z -_]+):(.+)}", line, re.I)
    if not m:
        return None, None
    value = m.group(2).strip()
    if value == "":
        return None, None
    return normalize_extra_key(m.group(1)), value


def extract_extra_fields(extra, field_names, creator_types, item_types,
                         csl_type_map=None, item=None, additional_fields=()):
    """Find `Field: value` lines in Extra that name fields, creators or the type.

    `field_names`: normalized key → list of Zotero field names (built from all
    fields plus CSL text/date variables); `creator_types`: normalized key →
    creator type name (plus CSL name variables); `item_types`: Zotero type names;
    `csl_type_map`: CSL type → list of Zotero types; `item` (optional):
    {"itemType": str, "validFields": set, "fields": {name: value},
    "validCreatorTypes": set, "creatorTypesPresent": set}.
    Returns {"itemType", "fields": dict, "creators": list, "extra": remaining text}.
    Basis: chrome/content/zotero/xpcom/utilities_internal.js#extractExtraFields
    (CSL mappings come from the absent global schema, questions Q21).
    """
    csl_type_map = csl_type_map or {}
    additional = set(additional_fields)
    item_type = None
    current_type = item["itemType"] if item else None
    fields = {}
    creators = []
    skip = set()
    lines = extra.split("\n")
    kept = []
    for line in lines:
        key, value = _extra_key_value(line)
        if not key or key != "type" or key in skip or value in ("note", "attachment", "article"):
            kept.append(line)
            continue
        possible = value if value in item_types else None
        if not possible and value in csl_type_map:
            if item and current_type in csl_type_map[value]:
                continue
            possible = csl_type_map[value][0]
        if possible:
            item_type = possible
            current_type = possible
            skip.add(key)
            continue
        kept.append(line)
    lines, kept = kept, []
    for line in lines:
        key, value = _extra_key_value(line)
        if not key or key in skip or key == "type" or key in ("event-place", "publisher-place"):
            kept.append(line)
            continue
        possible_fields = field_names.get(key)
        if possible_fields:
            added = False
            keep_line = False
            for name in possible_fields:
                if item:
                    if (name not in item.get("validFields", set()) or item.get("fields", {}).get(name)
                            or name in additional):
                        keep_line = True
                        break
                fields[name] = value
                added = True
                if item:
                    break
            if keep_line:
                kept.append(line)
                continue
            if added:
                skip.add(key)
                continue
        ctype = creator_types.get(key)
        if ctype and "creators" not in additional:
            c = {"creatorType": ctype}
            if "||" in value:
                last, first = re.split(r"\s*\|\|\s*", value, maxsplit=1)
                c["firstName"] = first
                c["lastName"] = last
            else:
                c["name"] = value
            if item:
                if ctype in item.get("validCreatorTypes", set()) and ctype not in item.get("creatorTypesPresent", set()):
                    creators.append(c)
                    continue
            else:
                creators.append(c)
                continue
        kept.append(line)
    return {"itemType": item_type, "fields": fields, "creators": creators, "extra": "\n".join(kept)}


def combine_extra_fields(extra, fields):
    """Write fields into Extra: existing `Key: value` lines for these fields are
    updated in place; the rest are added first as sorted "Title Case: value" lines.
    Basis: chrome/content/zotero/xpcom/utilities_internal.js#combineExtraFields;
    chrome/content/zotero/xpcom/data/item.js#fromJSON."""
    fields = dict(fields)
    normalized = {}
    key_map = {}
    for key, value in fields.items():
        nk = normalize_extra_key(key)
        normalized[nk] = value
        key_map[nk] = key
    keep = []
    for line in (extra.split("\n") if extra != "" else []):
        m = re.match(r"^([a-z -_]+):(.+)", line, re.I) or re.match(r"^{:([a-z -_]+):(.+)}", line, re.I)
        if not m:
            keep.append(line)
            continue
        original = m.group(1)
        nk = normalize_extra_key(original)
        if nk in normalized:
            keep.append(original + ": " + normalized[nk])
            fields.pop(key_map[nk], None)
        else:
            keep.append(line)
    pairs = sorted(camel_to_title_case(k) + ": " + v for k, v in fields.items())
    return "\n".join(pairs) + ("\n" if pairs and keep else "") + "\n".join(keep)


# ---------------------------------------------------------------------------
# Annotations and per-attachment settings
# ---------------------------------------------------------------------------

def is_valid_annotation_color(color):
    """The app's check: contains `#` and six of 0-9a-f (unanchored, lowercase).
    Basis: chrome/content/zotero/xpcom/data/item.js#annotationColor (questions Q13)."""
    return isinstance(color, str) and bool(re.search(r"#[a-f0-9]{6}", color))


def is_valid_annotation_sort_index(value):
    """`NNNNN|NNNNNN|NNNNN`. Basis: chrome/content/zotero/xpcom/data/item.js#annotationSortIndex."""
    return isinstance(value, str) and bool(re.match(r"^\d{5}\|\d{6}\|\d{5}$", value))


def last_page_index_setting_key(library_type, item_key, group_id=None):
    """Synced-setting name for an attachment's last page: lastPageIndex_u_<key> or
    lastPageIndex_g<groupID>_<key>; other library types have none (ValueError).
    Basis: chrome/content/zotero/xpcom/data/item.js#_getLastPageIndexSettingKey."""
    if library_type == "user":
        return "lastPageIndex_u_" + item_key
    if library_type == "group":
        return "lastPageIndex_g%s_%s" % (group_id, item_key)
    raise ValueError("Can't get last page index key for %s item" % library_type)
