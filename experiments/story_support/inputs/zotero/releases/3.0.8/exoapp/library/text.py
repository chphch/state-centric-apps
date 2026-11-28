"""Text helpers of Zotero 3.0.8 used by its writes (notes, fields, tags, file names).

Standard library only.
"""
import html as _html
import re as _re
import unicodedata as _ud
from html.parser import HTMLParser as _HTMLParser

MULTILINE_FIELD_NAMES = ("abstractNote", "extra")  # basis: xpcom/data/itemFields.js#isMultiline (second definition)
NOTE_TITLE_MAX = 80  # basis: xpcom/data/notes.js#MAX_TITLE_LENGTH
_NOTE_WRAPPER_RE = _re.compile(r'^<div class="zotero-note znv[0-9]+">')
_JS_WS = "\\s\u00a0\ufeff\u2028\u2029"


def trim(s):
    """Remove leading and trailing whitespace (JS \\s). basis: xpcom/utilities.js#trim"""
    if not isinstance(s, str):
        raise TypeError("trim: argument must be a string")
    return _re.sub("[" + _JS_WS + "]+$", "", _re.sub("^[" + _JS_WS + "]+", "", s))


def html_special_chars(s):
    """Escape & " ' < > as entities; &lt;ZOTEROBREAK/&gt; -> <br/>, &lt;ZOTEROHELLIP/&gt; -> &#8230;.

    basis: xpcom/utilities.js#htmlSpecialChars
    """
    if not isinstance(s, str):
        raise TypeError("must be a string")
    if not s:
        return ""
    for ch, ent in (("&", "amp"), ('"', "quot"), ("'", "apos"), ("<", "lt"), (">", "gt")):
        s = s.replace(ch, "&" + ent + ";")

    def rep(m):
        return {"BREAK": "<br/>", "HELLIP": "&#8230;"}.get(m.group(1), m.group(1))

    return _re.sub(r"&lt;ZOTERO([^/]+)/&gt;", rep, s)


def text2html(s, single_newline_is_paragraph=False):
    """Plain text -> HTML paragraphs as the app does for quoted text added to notes.

    basis: xpcom/utilities.js#text2html
    """
    s = html_special_chars(s)
    if single_newline_is_paragraph:
        s = "<p>" + s.replace("\n", "</p><p>").replace("  ", "&nbsp; ") + "</p>"
    else:
        s = "<p>" + s.replace("\n\n", "</p><p>").replace("\n", "<br/>").replace("  ", "&nbsp; ") + "</p>"
    return _re.sub(r"<p>\s*</p>", "<p>&nbsp;</p>", s)


class _TextOnly(_HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def unescape_html(s):
    """Text content of an HTML fragment, with runs of 2+ spaces collapsed to one.

    The app sets the fragment as innerHTML of a DOM <div> and reads textContent
    (no tags, entities decoded, <br> contributes nothing). Strings with no '<' and no '&'
    are returned unchanged.

    basis: xpcom/utilities.js#unescapeHTML
    """
    if "<" not in s and "&" not in s:
        return s
    p = _TextOnly()
    p.feed(s)
    p.close()
    return _re.sub(r" {2,}", " ", "".join(p.parts))


def note_to_title(text):
    """Title stored in itemNotes.title: first line of the note's text, at most 80 characters.

    basis: xpcom/data/notes.js#noteToTitle
    """
    text = unescape_html(trim(text))
    t = text[:NOTE_TITLE_MAX]
    ln = t.find("\n")
    if -1 < ln < NOTE_TITLE_MAX:
        t = t[:ln]
    return t


def wrap_note(note_html, on_insert):
    """Stored form of itemNotes.note: the note HTML wrapped in <div class="zotero-note znv1">…</div>.

    On insert the app checks only that the text starts with the wrapper; on update it checks the
    whole text matches ^<div class="zotero-note znv[0-9]+">[\\s\\S]*</div>$.

    basis: xpcom/data/item.js#save (Note, new item and existing item branches)
    """
    note_html = note_html or ""
    if on_insert:
        if not _NOTE_WRAPPER_RE.match(note_html[:36]):
            note_html = '<div class="zotero-note znv1">' + note_html + "</div>"
    else:
        if not _re.match(r'^<div class="zotero-note znv[0-9]+">[\s\S]*</div>$', note_html):
            note_html = '<div class="zotero-note znv1">' + note_html + "</div>"
    return note_html


def quoted_note_html(text, cite_uri=None):
    """HTML the app puts in a note for text the user adds from a web page ('Add Note from
    Selection' / 'Add Selection to Note'): '' when the trimmed text is empty, else
    <blockquote[ cite="uri"]> + text2html(text) + </blockquote>.

    basis: zoteroPane.js#newNote, #addTextToNote
    """
    text = trim(text or "")
    if not text:
        return ""
    return "<blockquote" + (' cite="' + cite_uri + '"' if cite_uri else "") + ">" + text2html(text) + "</blockquote>"


def legacy_note_to_html(stored):
    """Notes stored without the wrapper (plain text from old releases) are converted when read,
    and the converted value is written back to itemNotes.note.

    basis: xpcom/data/item.js#getNote
    """
    if not stored or _NOTE_WRAPPER_RE.match(stored[:36]):
        return stored
    note = html_special_chars(stored)
    note = ('<div class="zotero-note znv1"><p>'
            + note.replace("\n", "</p><p>").replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;").replace("  ", "&nbsp;&nbsp;")
            + "</p></div>")
    return _re.sub(r"<p>\s*</p>", "<p>&nbsp;</p>", note)


def unwrap_note(stored):
    """The note HTML the editor shows: itemNotes.note without its wrapper div.

    basis: xpcom/data/item.js#getNote
    """
    if not stored:
        return ""
    stored = legacy_note_to_html(stored)
    start = len(_NOTE_WRAPPER_RE.match(stored[:36]).group(0))
    return stored[start:len(stored) - 6]


_SKIP_WORDS = ["but", "or", "yet", "so", "for", "and", "nor", "a", "an", "the", "at", "by", "from", "in",
               "into", "of", "on", "to", "with", "up", "down", "as"]
_DELIM_RE = _re.compile("([ /-­‐-―−⸺⸻])")


def trim_internal(s):
    """basis: xpcom/utilities.js#trimInternal"""
    return trim(_re.sub("[ \r\n" + _JS_WS + "]+", " ", s))


def capitalize_title(s, force=None, capitalize_pref=False):
    """Title case used by the item pane's 'Title Case' transform (force=True) and by import when
    pref capitalizeTitles is on; ' : ' becomes ': '; words already capitalized are kept unless the
    whole title is upper case; skip words stay lower case except first, last, or after a colon.

    basis: xpcom/utilities.js#capitalizeTitle; bindings/itembox.xml#textTransform
    """
    s = trim_internal(s).replace(" : ", ": ")
    if force is False or (not capitalize_pref and not force):
        return s
    if not s:
        return ""
    words = _DELIM_RE.split(s)
    is_upper = s.upper() == s
    last = len(words) - 1
    prev = -1
    out = ""
    for i, w in enumerate(words):
        if len(w) != 0 and (len(w) != 1 or not _DELIM_RE.match(w)):
            up, low = w.upper(), w.lower()
            if is_upper or w == low:
                if (_re.sub(r"[^a-zA-Z]+", "", low, count=1) in _SKIP_WORDS and i != 0 and i != last
                        and (prev == -1 or not words[prev].endswith(":"))):
                    words[i] = low
                else:
                    words[i] = up[0] + low[1:]
            prev = i
        out += words[i]
    return out


def sentence_case(s):
    """Item pane 'Sentence case' transform. basis: bindings/itembox.xml#textTransform"""
    return s[0].upper() + s[1:].lower() if s else s


def clean_field_value(value, field_name):
    """Value the app stores for an item field typed by the user: trimmed, and in fields other
    than abstractNote and extra every run of CR/LF becomes one space.

    basis: xpcom/data/item.js#setField
    """
    if not isinstance(value, str):
        return value
    value = trim(value)
    if field_name not in MULTILINE_FIELD_NAMES:
        value = _re.sub(r"[\r\n]+", " ", value)
    return value


def valid_file_name(name, skip_xml=False):
    """File name the app writes for attachment files.

    basis: xpcom/file.js#getValidFileName
    """
    name = _re.sub(r'[/\\?%*:|"<>]', "", name)
    name = _re.sub(r"[\n\t]", " ", name)
    name = _re.sub("[\u2000-\u200A]", " ", name)
    name = _re.sub("[\u200B-\u200E]", "", name)
    if not skip_xml:
        name = _re.sub("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff\ufffe\uffff]", "", name)
    return name or "_"


def remove_diacritics(s):
    """Fold accented Latin letters to their base letters (used by duplicate detection).

    The app uses a fixed table of letters per base letter (lehelk.com map); this folds by
    Unicode decomposition plus the table's multi-letter bases (Æ->AE, Œ->OE, ß stays), which
    agrees with the table for the letters it lists [see questions file: exact table].

    basis: xpcom/utilities.js#removeDiacritics
    """
    if _re.match(r"^[a-zA-Z0-9_-]*$", s):
        return s
    special = {"\u00c6": "AE", "\u00e6": "ae", "\u0152": "OE", "\u0153": "oe", "\u00d8": "O", "\u00f8": "o",
               "\u0110": "D", "\u0111": "d", "\u0141": "L", "\u0142": "l"}
    out = []
    for ch in s:
        if ch in special:
            out.append(special[ch])
            continue
        decomposed = _ud.normalize("NFKD", ch)
        base = "".join(c for c in decomposed if not _ud.combining(c))
        out.append(base if base else ch)
    return "".join(out)


def sort_title(title):
    """Title used to sort notes: leading [ ' " and a matching trailing one removed.

    basis: xpcom/data/items.js#getSortTitle
    """
    if not title:
        return ""
    if isinstance(title, (int, float)):
        return str(title)
    return _re.sub(r"^[\[\'\"](.*)[\'\"\]]?$", r"\1", title, flags=_re.S)


def next_name(existing_names, base):
    """Default name for a new collection or saved search.

    `existing_names` are all collectionName (or savedSearchName) values of every library (the
    app's query has no library condition). If no name is `base` exactly, the result is `base`;
    otherwise `base N` with N the smallest number from 2 up that is not used as a suffix.

    basis: xpcom/db.js#getNextName; zoteroPane.js#newCollection, #newSearch
    """
    suffixes = []
    for n in existing_names:
        if _re.match("^" + _re.escape(base) + r"( [0-9]+)?$", n):
            suffixes.append(n[len(base):].strip())
    if not suffixes or "" not in suffixes:
        return base
    used = set(int(s) for s in suffixes if s)
    num = 2
    while num in used:
        num += 1
    return base + " " + str(num)
