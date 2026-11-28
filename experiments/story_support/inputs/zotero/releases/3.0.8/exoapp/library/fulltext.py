"""Full-text indexing of Zotero 3.0.8 attachments (zotero.fulltextItems / fulltextWords /
fulltextItemWords) and the text scan used by 'Attachment Content' searches.

Standard library only.
"""
import re as _re
from html.parser import HTMLParser as _HTMLParser

FULLTEXT_VERSION = 1          # basis: xpcom/fulltext.js FULLTEXT_VERSION
CACHE_FILE = ".zotero-ft-cache"  # basis: xpcom/fulltext.js CACHE_FILE
INDEX_STATE_UNAVAILABLE, INDEX_STATE_UNINDEXED, INDEX_STATE_PARTIAL, INDEX_STATE_INDEXED = 1, 2, 3, 4
_INVALID_WORD_RE = _re.compile("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff￾￿]")
_BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "table"}


class _Text(_HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in _BLOCK_TAGS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag in _BLOCK_TAGS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html):
    """Plain text of an HTML page. The app first inserts a space after every '>' and then runs the
    platform's text/html -> text/unicode converter; this does the same space insertion and keeps
    text nodes, dropping script/style and breaking lines at block elements.

    basis: xpcom/fulltext.js#indexDocument, #HTMLToText, #findTextInFile
    """
    p = _Text()
    p.feed(_re.sub(r"(>)", r"\1 ", html))
    p.close()
    return "".join(p.out)


def semantic_split(text):
    """Unique lower-cased words of a text, as stored in fulltextWords.

    The app walks the text with the platform's semantic unit scanner (word units; units that are
    a space or a no-break space are skipped) after replacing the first apostrophe by
    'zoteroapostrophe' and restoring it in each word. Word units here are maximal runs of
    letters, digits, marks, underscores and that protected apostrophe.

    basis: xpcom/fulltext.js#semanticSplitter, #_markTroubleChars, #_restoreTroubleChars
    """
    if not text:
        return []
    text = text.replace("'", "zoteroapostrophe", 1)
    seen = []
    known = set()
    for w in _re.findall(r"[\w]+", text, flags=_re.UNICODE):
        lc = w.lower()
        if lc not in known:
            known.add(lc)
            seen.append(lc.replace("zoteroapostrophe", "'", 1))
    return seen


def words_to_store(words):
    """Words the indexer writes: those without characters invalid in XML.

    basis: xpcom/fulltext.js#indexWords
    """
    return [w for w in words if not _INVALID_WORD_RE.search(w)]


def index_text_rows(item_id, text, max_length, existing_words):
    """Rows written when an attachment's text is indexed.

    `existing_words`: {word: wordID} already in fulltextWords. `max_length` is pref
    fulltext.textMaxLength. Returns dict with:
      'fulltextItems': {'itemID', 'version': 1, 'indexedChars', 'totalChars'} (pages NULL),
      'newWords': [word, …] to insert into fulltextWords,
      'itemWords': [word, …] whose (wordID, itemID) go into fulltextItemWords.
    Before this the item's previous fulltextItems/fulltextItemWords rows are deleted.

    basis: xpcom/fulltext.js#indexDocument, #indexString, #indexWords, #clearItemWords, #setChars
    """
    total = len(text)
    used = text[:max_length] if total > max_length else text
    words = words_to_store(semantic_split(used))
    return {
        "fulltextItems": {"itemID": item_id, "version": FULLTEXT_VERSION,
                          "indexedChars": min(max_length, total) or None, "totalChars": total or None,
                          "indexedPages": None, "totalPages": None},
        "newWords": [w for w in words if w not in existing_words],
        "itemWords": words,
    }


def indexed_state(mime_type, row):
    """Index state shown in the attachment pane. `row` is the fulltextItems row or None.

    basis: xpcom/fulltext.js#getIndexedState
    """
    if not row:
        return INDEX_STATE_UNINDEXED
    if mime_type == "application/pdf":
        indexed, total = row.get("indexedPages"), row.get("totalPages")
    else:
        indexed, total = row.get("indexedChars"), row.get("totalChars")
    if not total and not indexed:
        return INDEX_STATE_UNAVAILABLE
    if not indexed:
        return INDEX_STATE_UNINDEXED
    if indexed < total:
        return INDEX_STATE_PARTIAL
    return INDEX_STATE_INDEXED


def find_text(content, search_text, mode=None, is_html=True):
    """Whether an attachment's content contains `search_text` ('Attachment Content' condition).

    mode None/'phrase': case-insensitive substring of the text (HTML converted to text unless a
    'Binary' mode); 'regexp' (case-insensitive) / 'regexpCS'; '/…/flags' slashes are stripped,
    user flags ignored, multiline on.

    basis: xpcom/fulltext.js#findTextInFile, #findTextInItems
    """
    if not search_text:
        return False
    s = content
    if (not mode or "Binary" not in mode) and is_html:
        s = html_to_text(s)
    if mode and mode.startswith("regexp"):
        m = _re.match(r"^/(.*)/([^/]*)", search_text)
        pat = m.group(1) if m else search_text
        flags = _re.M
        if "regexpCS" not in mode:
            flags |= _re.I
        return _re.search(pat, s, flags) is not None
    return search_text.lower() in s.lower()
