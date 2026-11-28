"""Field-value, note and name handling of Zotero 4.0.29.19.

Standard library only.
"""

import html.parser
import re
import unicodedata

try:
    from . import dates
    from . import isbn as _isbn
except ImportError:  # pragma: no cover - flat import
    import dates
    import isbn as _isbn

#: Fields that keep line breaks (the effective, second definition of isMultiline).
MULTILINE_FIELDS = ("abstractNote", "extra", "address")
#: Fields stored as multipart dates: base field 'date', its type fields, and filingDate.
MULTIPART_DATE_FIELDS = ("date", "dateDecided", "issueDate", "dateEnacted", "filingDate")

NOTE_PREFIX = '<div class="zotero-note znv1">'
NOTE_SUFFIX = "</div>"
DEFAULT_NOTE = NOTE_PREFIX + NOTE_SUFFIX
NOTE_TITLE_MAX = 120
_NOTE_OPEN_RE = re.compile(r'^<div class="zotero-note znv[0-9]+">')
_NOTE_FULL_RE = re.compile(r'^<div class="zotero-note znv[0-9]+">[\s\S]*</div>$')

#: Marker returned by normalize_field_value when the app ignores the write.
IGNORED = object()


def normalize_field_value(field_name, value, isbn_ranges=None, now_sql=None,
                          today=None, locale="en-US"):
    """What `itemData` ends up holding when `value` is written to field
    `field_name` (the item type's own field name, after base mapping).

    Returns '' when the row is removed (empty value), IGNORED when the app
    drops the write (accessDate that is neither SQL date, SQL datetime nor
    'CURRENT_TIMESTAMP'), else the stored text: trimmed, NFC; line breaks
    turned into one space except in multiline fields; ISBN hyphenated when
    every ISBN in it is valid (needs `isbn_ranges`); date fields stored
    multipart; accessDate 'CURRENT_TIMESTAMP' stored as `now_sql`.

    basis: chrome/content/zotero/xpcom/data/item.js#setField, #save (accessDate);
    chrome/content/zotero/xpcom/data/itemFields.js#isMultiline
    """
    if value is None or value is False:
        return ""
    value = unicodedata.normalize("NFC", str(value).strip())
    if value == "":
        return ""
    if field_name not in MULTILINE_FIELDS:
        value = re.sub(r"[\r\n]+", " ", value)
    if field_name == "ISBN" and isbn_ranges is not None:
        value = _isbn.hyphenate_isbn_field(value, isbn_ranges)
    if field_name in MULTIPART_DATE_FIELDS:
        if not dates.is_multipart(value):
            value = dates.str_to_multipart(value, today=today, locale=locale)
    elif field_name == "accessDate":
        if value == "CURRENT_TIMESTAMP":
            return now_sql or dates.utc_now_sql()
        if not dates.is_sql_date(value) and not dates.is_sql_datetime(value):
            return IGNORED
    return value


class _TextContent(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []

    def handle_data(self, data):
        self.out.append(data)


def unescape_html(s):
    """Text content of an HTML fragment with runs of 2+ spaces made one;
    text without '<' or '&' is returned unchanged. (The app uses a DOM
    node's textContent; this parser keeps the same text for well-formed
    notes.)

    basis: chrome/content/zotero/xpcom/utilities.js "unescapeHTML"
    """
    if "<" not in s and "&" not in s:
        return s
    p = _TextContent()
    p.feed(s)
    p.close()
    return re.sub(r" {2,}", " ", "".join(p.out))


def clean_note_text(text):
    """Note text as setNote keeps it: control characters other than tab, LF,
    CR removed, then trimmed.

    basis: chrome/content/zotero/xpcom/data/item.js#setNote
    """
    return re.sub("[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]", "", text).strip()


def note_to_title(text):
    """itemNotes.title for a note: first line of its text (HTML unescaped),
    at most 120 characters.

    basis: chrome/content/zotero/xpcom/data/notes.js#noteToTitle
    """
    orig = text
    text = unescape_html(text.strip())
    if re.match(r"^<[^>\n]+[^/]>\n", orig):
        text = text.strip()
    t = text[:NOTE_TITLE_MAX]
    ln = t.find("\n")
    if -1 < ln < NOTE_TITLE_MAX:
        t = t[:ln]
    return t


def wrap_note(text, is_new):
    """itemNotes.note as saved: wrapped in <div class="zotero-note znv1">…</div>
    unless already wrapped (a new row checks the opening tag in the first 36
    characters; an update checks opening tag and final </div>).

    basis: chrome/content/zotero/xpcom/data/item.js#save (new note, _changedNote)
    """
    text = text or ""
    if is_new:
        return text if _NOTE_OPEN_RE.match(text[:36]) else NOTE_PREFIX + text + NOTE_SUFFIX
    return text if _NOTE_FULL_RE.match(text) else NOTE_PREFIX + text + NOTE_SUFFIX


def html_special_chars(s):
    """basis: chrome/content/zotero/xpcom/utilities.js "htmlSpecialChars" """
    if not s:
        return ""
    s = (str(s).replace("&", "&amp;").replace('"', "&quot;").replace("'", "&apos;")
         .replace("<", "&lt;").replace(">", "&gt;"))
    return re.sub(r"&lt;ZOTERO([^/]+)/&gt;",
                  lambda m: {"BREAK": "<br/>", "HELLIP": "&#8230;"}.get(m.group(1), m.group(1)), s)


def read_note(stored):
    """(text shown in the editor, value written back or None): a legacy
    plain-text note is converted to wrapped HTML paragraphs and written back
    on read; the wrapper is removed from what is returned.

    basis: chrome/content/zotero/xpcom/data/item.js#getNote
    """
    if not stored:
        return "", None
    write_back = None
    note = stored
    if not _NOTE_OPEN_RE.match(note[:36]):
        n = html_special_chars(note)
        n = (NOTE_PREFIX + "<p>" + n.replace("\n", "</p><p>").replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;")
             .replace("  ", "&nbsp;&nbsp;") + "</p>" + NOTE_SUFFIX)
        note = re.sub(r"<p>\s*</p>", "<p>&nbsp;</p>", n)
        write_back = note
    start = len(_NOTE_OPEN_RE.match(note[:36]).group(0))
    return note[start:len(note) - 6], write_back


def has_note(stored):
    """True when an itemNotes.note counts as a note (not '' and not the empty
    wrapper) — used for embedded attachment notes and note counts.

    basis: chrome/content/zotero/xpcom/data/item.js#hasNote, #numNotes
    """
    return bool(stored) and stored != DEFAULT_NOTE


def get_valid_file_name(name, skip_xml=False):
    """File name with path/reserved characters removed, odd spaces fixed,
    no leading dot; '_' when nothing is left.

    basis: chrome/content/zotero/xpcom/file.js#getValidFileName
    """
    name = re.sub(r'[/\\?*:|"<>]', "", name)
    name = re.sub(r"[\r\n\t]+", " ", name)
    name = re.sub("[ - ]", " ", name)
    name = re.sub("[​-‎]", "", name)
    if not skip_xml:
        name = re.sub("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff￾￿]", "", name)
    name = re.sub(r"^\.", "", name)
    if not name or name in (".", ".."):
        name = "_"
    return name


def next_untitled_name(existing_names, base="Untitled"):
    """Default name of a new collection or saved search: `base`, or
    "<base> N" with the first N ≥ 2 after the run of numbers already used.
    `existing_names` are the names in the personal library (the app always
    looks at the personal library here).

    basis: chrome/content/zotero/xpcom/db.js#getNextName;
    chrome/content/zotero/zoteroPane.js#newCollection, #newSearch
    """
    rx = re.compile("^" + base + "( [0-9]+)?$")
    suffixes = [n[len(base):].strip() for n in sorted(existing_names) if rx.match(n)]
    if not suffixes or suffixes[0]:
        return base
    suffixes.sort(key=lambda x: (x != "", int(x) if x else 0))
    i = 1
    while i < len(suffixes) and suffixes[i] == "":
        i += 1
    num = 2
    while i < len(suffixes) and int(suffixes[i]) == num:
        while i + 1 < len(suffixes) and suffixes[i] == suffixes[i + 1]:
            i += 1
        i += 1
        num += 1
    return "%s %d" % (base, num)


def trim_name(value):
    """Trim + NFC as done for collection, tag and search names and creator
    names.

    basis: chrome/content/zotero/xpcom/data/collection.js#_set, xpcom/data/tag.js#_set,
    xpcom/search.js#_set, xpcom/data/creator.js#_set
    """
    return unicodedata.normalize("NFC", re.sub(r"^\s+|\s+$", "", value or ""))
