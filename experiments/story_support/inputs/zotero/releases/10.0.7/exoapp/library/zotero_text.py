"""Text helpers of Zotero 10.0.7 that write stored values.

Every function works on values in their stored form. Standard library only.
"""

import json
import re
import unicodedata

# ---------------------------------------------------------------------------
# Search normalization (itemDataValues.valueNormalized, creators.*Normalized,
# tags.nameNormalized, itemAnnotations.textNormalized/commentNormalized)
# ---------------------------------------------------------------------------

_SEARCH_NORMALIZE_MAP = {
    "ø": "o",   # ø
    "œ": "oe",  # œ
    "æ": "ae",  # æ
    "ł": "l",   # ł
    "đ": "d",   # đ
    "ð": "d",   # ð
    "þ": "th",  # þ
    "ß": "ss",  # ß
    "ı": "i",   # ı
    "⁄": "/",   # fraction slash
}
_FORMATTING_TAG_RE = re.compile(
    r'</?(?:i|b|sub|sup)>|<span (?:style="font-variant:small-caps;"|class="nocase")>|</span>'
)
_COMBINING_RE = re.compile("[̀-ͯ]")
_MAP_RE = re.compile("[øœæłđðþßı⁄]")
_SINGLE_QUOTES_RE = re.compile("[‘’‚‛′]")
_DOUBLE_QUOTES_RE = re.compile("[“”„‟″]")
_DASHES_RE = re.compile("[‐‑‒–—―−]")


def normalize_for_search(text):
    """Case- and accent-insensitive form of `text` used for searching.

    Strips Zotero's rich-text formatting tags (<i>, <b>, <sub>, <sup>,
    small-caps/nocase spans), applies NFKD, removes combining marks
    U+0300–U+036F, lower-cases, maps ø œ æ ł đ ð þ ß ı ⁄ to ASCII, folds curly
    quotes to ' and ", folds dashes to '-', then recomposes with NFC.
    Empty or falsy input is returned unchanged.

    Basis: `chrome/content/zotero/xpcom/utilities_internal.js#normalizeForSearch`,
    `#_searchNormalizeMap`, `#_searchFormattingTagRE`.
    """
    if not text:
        return text
    if "<" in text:
        text = _FORMATTING_TAG_RE.sub("", text)
    text = unicodedata.normalize("NFKD", text)
    text = _COMBINING_RE.sub("", text).lower()
    text = _MAP_RE.sub(lambda m: _SEARCH_NORMALIZE_MAP[m.group(0)], text)
    text = _SINGLE_QUOTES_RE.sub("'", text)
    text = _DOUBLE_QUOTES_RE.sub('"', text)
    text = _DASHES_RE.sub("-", text)
    return unicodedata.normalize("NFC", text)


def normalize_for_search_storage(value):
    """Value of a normalized search column for `value`, or None.

    Returns `normalize_for_search(value)` only when it differs from `value`
    with just its ASCII letters A–Z lower-cased (all that SQLite's LIKE folds);
    otherwise None, and searches fall back to the raw column. Non-strings and
    '' give None.

    Basis: `chrome/content/zotero/xpcom/utilities_internal.js#normalizeForSearchStorage`;
    used by `xpcom/data/item.js#_saveData` (itemDataValues, itemAnnotations),
    `xpcom/data/creators.js#getIDFromData`, `xpcom/data/tags.js#create`.
    """
    if not isinstance(value, str) or not value:
        return None
    normalized = normalize_for_search(value)
    ascii_lowercased = re.sub("[A-Z]", lambda m: m.group(0).lower(), value)
    return None if normalized == ascii_lowercased else normalized


# ---------------------------------------------------------------------------
# Notes (itemNotes.note, itemNotes.title)
# ---------------------------------------------------------------------------

NOTE_PREFIX = '<div class="zotero-note znv1">'
NOTE_SUFFIX = "</div>"
DEFAULT_NOTE = '<div class="zotero-note znv1"></div>'
_NOTE_WRAPPED_RE = re.compile(r'^<div class="zotero-note znv[0-9]+">[\s\S]*</div>$')
_NOTE_CONTROL_RE = re.compile("[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]")


def clean_note(text: str) -> str:
    """Stored form of a note: control characters stripped, trimmed, wrapped.

    Removes U+0000–U+0008, U+000B, U+000C, U+000E–U+001F and U+007F, trims, and
    wraps the text in `<div class="zotero-note znv1">…</div>` unless it already
    matches `^<div class="zotero-note znv[0-9]+">[\\s\\S]*</div>$`. An empty
    note becomes `<div class="zotero-note znv1"></div>`.

    Basis: `chrome/content/zotero/xpcom/data/item.js#setNote` (stripping and
    trim) and `#_saveData` "Add <div> wrapper if not present";
    `chrome/content/zotero/xpcom/data/notes.js#notePrefix`, `#noteSuffix`.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    text = _NOTE_CONTROL_RE.sub("", text).strip()
    if not _NOTE_WRAPPED_RE.match(text):
        text = NOTE_PREFIX + text + NOTE_SUFFIX
    return text


def _html_to_text(html: str) -> str:
    from html.parser import HTMLParser

    class _P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts = []

        def handle_data(self, data):
            self.parts.append(data)

    p = _P()
    p.feed(html)
    p.close()
    return "".join(p.parts)


def note_to_title(note_html: str, max_length: int = 120) -> str:
    """Title of a note: the first line of its text, at most `max_length` chars.

    Adds a line break after each closing `</p>`, `</div>` or `</hN>`, reduces
    the HTML to its text, trims, cuts to `max_length` characters and keeps the
    part before the first line break.

    Basis: the app sets `itemNotes.title` with
    `Zotero.Utilities.Item.noteToTitle(text)` (`chrome/content/zotero/xpcom/data/item.js#setNote`),
    which is in the `chrome/content/zotero/xpcom/utilities` submodule and not in
    this checkout. This function follows that function's known approach but its
    exact rules (line-break elements, maximum length 120) are NOT verified
    against this release; see the questions file.
    """
    text = (note_html or "").strip()
    text = re.sub(r"(</(h\d|p|div)+>)", r"\1\n", text)
    text = _html_to_text(text).strip()
    t = text[:max_length]
    ln = t.find("\n")
    if ln > -1:
        t = t[:ln]
    return t


# ---------------------------------------------------------------------------
# Dates (itemData date fields)
# ---------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _parse_date_parts(text: str):
    s = text.strip()
    m = re.match(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?(?:[ T]\d{1,2}:\d{2}(?::\d{2})?.*)?$", s)
    if m:
        return int(m.group(1)), (int(m.group(2)) if m.group(2) else None), (int(m.group(3)) if m.group(3) else None)
    m = re.match(r"^(\d{1,2})[/\-.\s](\d{1,2})[/\-.\s](\d{4}|\d{2})$", s)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), m.group(3)
        if month > 12 and day <= 12:
            month, day = day, month
        year = int(year) + (2000 if len(year) == 2 and int(year) < 30 else 1900 if len(year) == 2 else 0)
        return year, month, day
    year = None
    ym = re.search(r"(?<!\d)(\d{4})(?!\d)", s)
    if ym:
        year = int(ym.group(1))
    month = None
    for word in re.findall(r"[A-Za-z]+", s):
        if word.lower() in _MONTHS:
            month = _MONTHS[word.lower()]
            break
    day = None
    if month:
        rest = s if not ym else s[:ym.start()] + s[ym.end():]
        dm = re.search(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?(?!\d)", rest)
        if dm and 1 <= int(dm.group(1)) <= 31:
            day = int(dm.group(1))
    return year, month, day


def str_to_multipart(date_text: str) -> str:
    """Multipart form `YYYY-MM-DD <date as entered>` of a date field value.

    Unknown parts are `00`, an unknown year `0000`; a year outside 1–9999 is
    dropped. '' gives ''. A value already multipart is returned unchanged.

    Basis: `chrome/content/zotero/xpcom/data/item.js#setField` ("Save date
    field as multipart date") calls `Zotero.Date.strToMultipart`, which is in
    the `chrome/content/zotero/xpcom/utilities` submodule and not in this
    checkout. The output form is the one readers here rely on
    (`xpcom/duplicates.js` and `xpcom/data/searchConditions.js` take
    `SUBSTR(value, 1, 4)` as the year and treat `0000` as none). The parsing of
    free-text dates below (ISO, numeric month-first, month names in English,
    a bare year) is an approximation of `Zotero.Date.strToDate` and is NOT
    verified; see the questions file.
    """
    if not date_text:
        return ""
    if is_multipart(date_text):
        return date_text
    year, month, day = _parse_date_parts(date_text)
    if year is not None and not (1 <= year <= 9999):
        year = None
    return "%s-%s-%s %s" % (
        "%04d" % year if year else "0000",
        "%02d" % month if month else "00",
        "%02d" % day if day else "00",
        date_text,
    )


def is_multipart(value: str) -> bool:
    """True when `value` already has the `YYYY-MM-DD ` multipart prefix.

    Basis: counterpart of `Zotero.Date.isMultipart` (absent `utilities`
    submodule) as used by `xpcom/data/item.js#setField`; NOT verified.
    """
    return bool(re.match(r"^\d{4}-\d{2}-\d{2} ", value or ""))


# ---------------------------------------------------------------------------
# ISBN (itemData ISBN field)
# ---------------------------------------------------------------------------

def parse_isbn_ranges(isbn_js_source: str) -> dict:
    """Read the registrant ranges table from the app's `xpcom/isbn.js` text.

    Returns {prefix: {group: [low, high, low, high, ...]}} including the
    aliases the file assigns after the literal (e.g. `ranges['978']['614'] =
    ranges['978']['609']`).

    Basis: `chrome/content/zotero/xpcom/isbn.js` (`Zotero.ISBN.ranges`).
    """
    start = isbn_js_source.index("var ranges = ") + len("var ranges = ")
    end = isbn_js_source.index("\n\t};", start) + len("\n\t}")
    ranges = json.loads(isbn_js_source[start:end])
    for line in isbn_js_source[end:].splitlines():
        targets = re.findall(r"ranges\['(\d+)'\]\['(\d+)'\]", line)
        if len(targets) >= 2 and "=" in line:
            src_prefix, src_group = targets[-1]
            for prefix, group in targets[:-1]:
                ranges[prefix][group] = ranges[src_prefix][src_group]
    return ranges


def _isbn10_ok(s: str) -> bool:
    total = 0
    for i, ch in enumerate(s):
        v = 10 if ch == "X" else int(ch)
        total += v * (10 - i)
    return total % 11 == 0


def _isbn13_ok(s: str) -> bool:
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(s))
    return total % 10 == 0


def clean_isbn(text: str, dont_validate: bool = False):
    """First valid ISBN-10 or ISBN-13 in `text` as bare digits (and X), or False.

    Hyphens and spaces are ignored; the check digit is verified unless
    `dont_validate`.

    Basis: `Zotero.Utilities.cleanISBN`, called by
    `chrome/content/zotero/xpcom/utilities_internal.js#hyphenateISBN`; it is in
    the absent `utilities` submodule, so this is the standard ISBN rule and NOT
    verified against that code.
    """
    s = re.sub(r"[\s‐-―-]", "", (text or "").upper())
    for m in re.finditer(r"(97[89]\d{10})|(\d{9}[\dX])", s):
        cand = m.group(0)
        if dont_validate:
            return cand
        if len(cand) == 13 and _isbn13_ok(cand):
            return cand
        if len(cand) == 10 and _isbn10_ok(cand):
            return cand
    return False


def hyphenate_isbn(isbn: str, ranges: dict, dont_validate: bool = False) -> str:
    """Hyphenated ISBN, or '' when it is not a valid ISBN with a known range.

    Port of the app's algorithm: ISBN-10 uses prefix 978 without printing it;
    finds the group by growing digits until `ranges[prefix][group]` exists,
    then the registrant whose length and value fall in one of the group's
    [low, high] pairs, then publication and check digit.

    Basis: `chrome/content/zotero/xpcom/utilities_internal.js#hyphenateISBN`;
    `chrome/content/zotero/xpcom/isbn.js` for `ranges` (see parse_isbn_ranges).
    Used by `xpcom/data/item.js#setField` for the `ISBN` field: the field value
    is split on `\\s*[,;]\\s*|\\s+` and replaced by the space-joined hyphenated
    ISBNs only when every part hyphenates.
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


def hyphenate_isbn_field(value: str, ranges: dict) -> str:
    """Stored form of an `ISBN` field value.

    Splits on `\\s*[,;]\\s*|\\s+`; when every part hyphenates, returns the
    hyphenated parts joined by single spaces, else the value unchanged.

    Basis: `chrome/content/zotero/xpcom/data/item.js#setField` ("Hyphenate
    ISBNs, but only if everything is in expected format and valid").
    """
    parts = re.split(r"\s*[,;]\s*|\s+", str(value).strip())
    out = []
    for p in parts:
        h = hyphenate_isbn(p, ranges)
        if not h:
            return value
        out.append(h)
    return " ".join(out)


# ---------------------------------------------------------------------------
# Default names (collections, duplicated saved searches)
# ---------------------------------------------------------------------------

def next_name(name: str, existing: list, trim: bool = False) -> str:
    """First free name: `name`, else `name <n>` with the lowest free n ≥ 1.

    With `trim`, a trailing ` <digits>` is removed from `name` first. Only
    existing names of the form `name` + ` <digits>` count as taken numbers.

    Basis: `chrome/content/zotero/xpcom/utilities_internal.js#getNextName`;
    used by `chrome/content/zotero/zoteroPane.js#newCollection` (existing =
    sibling names starting with the localized "Untitled") and
    `chrome/content/zotero/xpcom/data/searches.js#getNextName` (trim=True,
    existing = the library's search names starting with `name`).
    """
    if trim:
        m = re.match(r"^(.+) \d+$", name)
        if m:
            name = m.group(1).strip()
    if name not in existing:
        return name
    suffixes = [x[len(name):] for x in existing if re.match(r"^ (\d+)$", x[len(name):])]
    suffixes.sort(key=lambda s: int(s))
    if not suffixes:
        return name + " 1"
    i = 0
    num = 1
    while i < len(suffixes) and int(suffixes[i]) == num:
        while i + 1 < len(suffixes) and suffixes[i] == suffixes[i + 1]:
            i += 1
        i += 1
        num += 1
    return "%s %d" % (name, num)
