"""Full-text indexing and content search of Zotero 1.0.0.

Works on an sqlite3 connection with the zotero.* tables (app table names:
fulltextItems, fulltextWords, fulltextItemWords, itemAttachments, items,
charsets) and on the data directory's files.  Runs the pdftotext / pdfinfo
executables the user installed in the data directory, as the app does.
Standard library only.  Paths in the docstrings are relative to app/.
"""

import html
import os
import re
import subprocess

from zotero_files import item_directory, resolve_attachment_path

FULLTEXT_VERSION = 1
PDF_CACHE_FILE = '.zotero-ft-cache'
PDF_INFO_FILE = '.zotero-ft-info'

INDEX_STATE_UNAVAILABLE = 0
INDEX_STATE_UNINDEXED = 1
INDEX_STATE_PARTIAL = 2
INDEX_STATE_INDEXED = 3

_CJK = '぀-ヿ㐀-䶿一-鿿가-힯豈-﫿'
_WORD_RE = re.compile('[' + _CJK + ']|[^\\W' + _CJK + ']+')


def semantic_split(text, charset=None):
    """Distinct lowercase words of a text, in order of first appearance;
    None for empty text (the app returns undefined).

    basis: chrome/content/zotero/xpcom/fulltext.js#semanticSplitter -- the
    first apostrophe in the text is kept inside its word (_markTroubleChars
    replaces only the first one), units starting with a space or no-break
    space are skipped, words are lower-cased and kept once.  The unit scanner
    (nsISemanticUnitScanner) is approximated: runs of letters/digits, and one
    unit per CJK character.
    """
    if not text:
        return None
    marked = text.replace("'", 'zoteroapostrophe', 1)
    words, seen = [], set()
    for unit in _WORD_RE.findall(marked):
        lc = unit.lower()
        if lc not in seen:
            seen.add(lc)
            words.append(lc.replace('zoteroapostrophe', "'", 1))
    return words


def html_to_text(text):
    """Plain text of HTML for indexing (approximation of nsIFormatConverter
    text/html -> text/unicode): scripts and styles dropped, block ends and
    <br> become newlines, tags removed, entities decoded.

    basis: chrome/content/zotero/xpcom/fulltext.js#HTMLToText (callers first
    add a space after every '>' so words of adjacent elements stay apart).
    """
    text = re.sub(r'(?is)<(script|style)\b.*?</\1\s*>', ' ', text)
    text = re.sub(r'(?i)<br\s*/?>|</(p|div|li|tr|h[1-6]|blockquote|pre|table)\s*>', '\n', text)
    text = re.sub(r'(?s)<[^>]*>', '', text)
    return html.unescape(text)


def _charset_name(conn, charset):
    if charset is None or charset == '':
        return None
    if isinstance(charset, int) or str(charset).isdigit():
        row = conn.execute('SELECT charset FROM charsets WHERE charsetID=?',
                           (int(charset),)).fetchone() if conn is not None else None
        return row[0] if row else None
    return str(charset).lower()


def read_text(path, charset=None, max_length=None):
    """Contents of a file as Zotero.File.getContents reads them.

    Reads 4096-character chunks in `charset` (default UTF-8, bad bytes
    replaced); with max_length it stops before the chunk that brings the
    running count (which starts at 4096) to max_length or more; the chunks are
    joined with ',' (Array.join() without separator, as in the app).

    basis: chrome/content/zotero/xpcom/file.js#getContents
    """
    enc = charset or 'utf-8'
    try:
        fh = open(path, 'r', encoding=enc, errors='replace', newline='')
    except LookupError:
        fh = open(path, 'r', encoding='utf-8', errors='replace', newline='')
    chunks = []
    chars = 4096
    with fh:
        while True:
            chunk = fh.read(4096)
            if not chunk:
                break
            if max_length:
                chars += 4096
                if chars >= max_length:
                    break
            chunks.append(chunk)
    return ','.join(chunks)


# ---------------------------------------------------------------------------
# index writes
# ---------------------------------------------------------------------------

def clear_item_words(conn, item_id):
    """Delete an attachment's fulltextItems row and word links.

    basis: chrome/content/zotero/xpcom/fulltext.js#clearItemWords.  The app
    then calls clearCacheFile, which looks in storage/undefined/ (it omits the
    itemID) and so removes nothing; no file is touched here either.
    """
    conn.execute('DELETE FROM fulltextItems WHERE itemID=?', (item_id,))
    conn.execute('DELETE FROM fulltextItemWords WHERE itemID=?', (item_id,))


def index_words(conn, item_id, words):
    """basis: chrome/content/zotero/xpcom/fulltext.js#indexWords -- nothing
    when there are no words; else REPLACE the fulltextItems row (version 1,
    counts NULL), add unknown words, link every word once."""
    if not words or not item_id:
        return False
    conn.execute('REPLACE INTO fulltextItems (itemID, version) VALUES (?,?)',
                 (item_id, FULLTEXT_VERSION))
    for word in words:
        row = conn.execute('SELECT wordID FROM fulltextWords WHERE word=?', (word,)).fetchone()
        if row:
            word_id = row[0]
        else:
            word_id = conn.execute('INSERT INTO fulltextWords (word) VALUES (?)', (word,)).lastrowid
        conn.execute('INSERT OR IGNORE INTO fulltextItemWords VALUES (?,?)', (word_id, item_id))
    return True


def index_text(conn, item_id, text):
    """Index a text for an attachment: its words replace the attachment's
    previous words.

    basis: chrome/content/zotero/xpcom/fulltext.js#indexString
    """
    words = semantic_split(text)
    clear_item_words(conn, item_id)
    index_words(conn, item_id, words)


def _set_counts(conn, item_id, kind, indexed, total):
    """basis: fulltext.js#setPages / #setChars (falsy values stored as NULL)."""
    conn.execute('UPDATE fulltextItems SET indexed%s=?, total%s=? WHERE itemID=?' % (kind, kind),
                 (indexed if indexed else None, total if total else None, item_id))


def _attachment_row(conn, item_id):
    return conn.execute('SELECT linkMode, mimeType, charsetID, path FROM itemAttachments '
                        'WHERE itemID=?', (item_id,)).fetchone()


def _tool_file(data_dir, name, platform):
    file_name = name + '-' + platform.replace(' ', '-', 1)
    if platform.startswith('Win'):
        file_name += '.exe'
    path = os.path.join(data_dir, file_name)
    return path if os.path.exists(path) else None


def total_pages_from_file(data_dir, item_id):
    """Pages from storage/<itemID>/.zotero-ft-info ('Pages: n'), or None.
    basis: chrome/content/zotero/xpcom/fulltext.js#getTotalPagesFromFile"""
    path = os.path.join(item_directory(data_dir, item_id), PDF_INFO_FILE)
    if not os.path.exists(path):
        return None
    m = re.search(r'Pages:[^0-9]+([0-9]+)', read_text(path))
    return int(m.group(1)) if m else None


def index_file(conn, data_dir, item_id, path, mime_type, charset, max_length,
               is_cache_file=False, pdf_max_pages=100, platform='Linux-i686',
               text_max_length=500000):
    """Index one file for an attachment.

    max_length: a number limits the characters read; None/False reads all.
    basis: chrome/content/zotero/xpcom/fulltext.js#indexFile -- PDFs go to
    index_pdf; other non-text/* types and text without a charset are not
    indexed; then charsets counts are recorded (indexed = min(limit, total)).
    """
    if not path or not os.path.exists(path):
        return False
    if not mime_type:
        return False
    if mime_type == 'application/pdf':
        return index_pdf(conn, data_dir, item_id, path, not max_length,
                         pdf_max_pages, platform)
    if not mime_type.startswith('text/'):
        return False
    name = _charset_name(conn, charset)
    if not name:
        return False
    text = read_text(path, name, max_length or None)
    text = re.sub(r'(>)', r'\1 ', text)
    text = html_to_text(text)
    index_text(conn, item_id, text)
    if not is_cache_file:
        total = _total_chars(conn, data_dir, item_id)
        indexed = min(max_length, total) if max_length else total
        _set_counts(conn, item_id, 'Chars', indexed, total)
    return True


def _total_chars(conn, data_dir, item_id):
    """basis: chrome/content/zotero/xpcom/fulltext.js#getTotalCharsFromFile"""
    row = _attachment_row(conn, item_id)
    if not row:
        return 0
    if row[1] == 'application/pdf':
        path = os.path.join(item_directory(data_dir, item_id), PDF_CACHE_FILE)
        if not os.path.exists(path):
            return 0
    else:
        path, _ = resolve_attachment_path(data_dir, row[0], row[3])
        if not path:
            return 0
    return len(read_text(path))


def index_pdf(conn, data_dir, item_id, pdf_path, all_pages, pdf_max_pages, platform):
    """Run pdfinfo and pdftotext for a PDF attachment and index the text.

    basis: chrome/content/zotero/xpcom/fulltext.js#indexPDF -- needs
    pdftotext-<platform> in the data directory; the cache files go next to an
    imported file, or into storage/<itemID>/ for a linked file; pdfinfo is
    called with the PDF and the info file path (Zotero's builds write there;
    standard output is saved as a fallback); pdftotext gets -nopgbrk and
    -l <pdfMaxPages> unless all pages; indexedPages = min(max, total) (0 →
    NULL when the total is unknown), or the total when all pages.
    """
    converter = _tool_file(data_dir, 'pdftotext', platform)
    if not converter:
        return False
    row = _attachment_row(conn, item_id)
    link_mode = row[0] if row else None
    if link_mode == 2:
        cache_dir = item_directory(data_dir, item_id)
        os.makedirs(cache_dir, exist_ok=True)
    else:
        cache_dir = os.path.dirname(pdf_path)
    cache_file = os.path.join(cache_dir, PDF_CACHE_FILE)
    total_pages = None
    info = _tool_file(data_dir, 'pdfinfo', platform)
    if info:
        info_file = os.path.join(cache_dir, PDF_INFO_FILE)
        res = subprocess.run([info, pdf_path, info_file], capture_output=True)
        if not os.path.exists(info_file) and res.stdout:
            with open(info_file, 'wb') as fh:
                fh.write(res.stdout)
        total_pages = total_pages_from_file(data_dir, item_id)
    args = [converter, '-nopgbrk']
    if all_pages:
        pages_indexed = total_pages if total_pages else None
    else:
        args += ['-l', str(pdf_max_pages)]
        pages_indexed = min(pdf_max_pages, total_pages or 0)
    args += [pdf_path, cache_file]
    subprocess.run(args, capture_output=True)
    if not os.path.exists(cache_file):
        return False
    index_file(conn, data_dir, item_id, cache_file, 'text/plain', 'utf-8', False,
               is_cache_file=True)
    _set_counts(conn, item_id, 'Pages', pages_indexed, total_pages)
    return True


def index_attachment(conn, data_dir, item_id, complete=False, text_max_length=500000,
                     pdf_max_pages=100, platform='Linux-i686'):
    """Index one attachment (fulltextItems.C1).

    complete=False limits text to text_max_length characters and PDFs to
    pdf_max_pages pages (prefs fulltext.textMaxLength / fulltext.pdfMaxPages);
    complete=True (Re-index) reads everything.

    basis: chrome/content/zotero/xpcom/fulltext.js#indexItems
    """
    item = conn.execute('SELECT itemTypeID FROM items WHERE itemID=?', (item_id,)).fetchone()
    if not item or item[0] != 14:
        return False
    row = _attachment_row(conn, item_id)
    path, _ = resolve_attachment_path(data_dir, row[0], row[3])
    if not path:
        return False
    return index_file(conn, data_dir, item_id, path, row[1], row[2],
                      None if complete else text_max_length,
                      pdf_max_pages=pdf_max_pages, platform=platform)


# ---------------------------------------------------------------------------
# state, stats, clear, rebuild
# ---------------------------------------------------------------------------

def indexed_state(conn, item_id):
    """0 unavailable, 1 unindexed (shown "No"), 2 partial, 3 indexed ("Yes").

    basis: chrome/content/zotero/xpcom/fulltext.js#getIndexedState (pages for
    PDFs, characters otherwise)
    """
    row = _attachment_row(conn, item_id)
    if row is None:
        raise ValueError('Item %s is not an attachment' % item_id)
    kind = 'Pages' if row[1] == 'application/pdf' else 'Chars'
    counts = conn.execute('SELECT indexed%s, total%s FROM fulltextItems WHERE itemID=?'
                          % (kind, kind), (item_id,)).fetchone()
    if not counts:
        return INDEX_STATE_UNINDEXED
    indexed, total = counts
    if not total and not indexed:
        return INDEX_STATE_UNAVAILABLE
    if not indexed:
        return INDEX_STATE_UNINDEXED
    if total is not None and indexed < total:
        return INDEX_STATE_PARTIAL
    return INDEX_STATE_INDEXED


def can_reindex(conn, item_id):
    """basis: chrome/content/zotero/xpcom/fulltext.js#canReindex"""
    row = _attachment_row(conn, item_id)
    if not row or row[0] == 3:
        return False
    return indexed_state(conn, item_id) in (INDEX_STATE_UNAVAILABLE, INDEX_STATE_UNINDEXED,
                                            INDEX_STATE_PARTIAL)


def index_stats(conn):
    """Counts shown in the Search preferences.
    basis: chrome/content/zotero/xpcom/fulltext.js#getIndexStats"""
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        'indexed': q('SELECT COUNT(*) FROM fulltextItems WHERE (indexedPages IS NOT NULL AND '
                     'indexedPages=totalPages) OR (indexedChars IS NOT NULL AND '
                     'indexedChars=totalChars)'),
        'partial': q('SELECT COUNT(*) FROM fulltextItems WHERE (indexedPages IS NOT NULL AND '
                     'indexedPages<totalPages) OR (indexedChars IS NOT NULL AND '
                     'indexedChars<totalChars)'),
        'unindexed': q('SELECT COUNT(*) FROM itemAttachments WHERE itemID NOT IN (SELECT '
                       'itemID FROM fulltextItems WHERE indexedPages IS NOT NULL OR '
                       'indexedChars IS NOT NULL)'),
        'words': q('SELECT COUNT(*) FROM fulltextWords'),
    }


def purge_unused_words(conn):
    """basis: chrome/content/zotero/xpcom/fulltext.js#purgeUnusedWords"""
    conn.execute('DELETE FROM fulltextWords WHERE wordID NOT IN '
                 '(SELECT wordID FROM fulltextItemWords)')


def clear_index(conn, data_dir, skip_linked_urls=False):
    """Clear Index (fulltextItems.C2).

    basis: chrome/content/zotero/xpcom/fulltext.js#clearIndex (cache files:
    clearCacheFiles → clearCacheFile, which removes nothing because of the
    missing itemID).
    """
    link_sql = 'SELECT itemID FROM itemAttachments WHERE linkMode = 3'
    if skip_linked_urls:
        conn.execute('DELETE FROM fulltextItems WHERE itemID NOT IN (%s)' % link_sql)
        conn.execute('DELETE FROM fulltextItemWords WHERE itemID NOT IN (%s)' % link_sql)
        purge_unused_words(conn)
    else:
        conn.execute('DELETE FROM fulltextItems')
        conn.execute('DELETE FROM fulltextItemWords')
        conn.execute('DELETE FROM fulltextWords')


def rebuild_index(conn, data_dir, unindexed_only=False, **limits):
    """Rebuild Index (fulltextItems.C3); limits are index_attachment's keyword
    arguments (text_max_length, pdf_max_pages, platform).

    basis: chrome/content/zotero/xpcom/fulltext.js#rebuildIndex (re-indexes
    with the limits, not complete)
    """
    sql = 'SELECT itemID FROM itemAttachments WHERE linkMode!=3'
    if unindexed_only:
        sql += (' AND itemID NOT IN (SELECT itemID FROM fulltextItems WHERE '
                'indexedChars IS NOT NULL OR indexedPages IS NOT NULL)')
    items = [r[0] for r in conn.execute(sql)]
    if items:
        conn.execute('DELETE FROM fulltextItemWords WHERE itemID IN (%s)' % sql)
        conn.execute('DELETE FROM fulltextItems WHERE itemID IN (%s)' % sql)
        for item_id in items:
            index_attachment(conn, data_dir, item_id, False, **limits)


# ---------------------------------------------------------------------------
# content search
# ---------------------------------------------------------------------------

_TEXT_TYPES = ('application/xhtml+xml', 'application/xml', 'application/x-javascript')


def find_text_in_file(path, charset, search_text, mode=None, max_length=500000):
    """First 50 characters from the match, or -1.

    basis: chrome/content/zotero/xpcom/fulltext.js#findTextInFile -- unless
    the mode contains 'Binary', HTML is turned into text first; regexp modes
    (case-insensitive unless 'regexpCS', multiline, /…/ slashes optional and
    their flags ignored); otherwise a case-insensitive substring search.
    """
    s = read_text(path, charset, max_length)
    if not mode or 'Binary' not in mode:
        s = re.sub(r'(>)', r'\1 ', s)
        s = html_to_text(s)
    if mode in ('regexp', 'regexpCS', 'regexpBinary', 'regexpCSBinary'):
        flags = re.M
        m = re.match(r'^/(.*)/([^/]*)', search_text)
        if m:
            search_text = m.group(1)
        if 'regexpCS' not in mode:
            flags |= re.I
        found = re.search(search_text, s, flags)
        if found:
            return s[found.start():found.start() + 50]
        return -1
    low_s, low_t = s.lower(), search_text.lower()
    pos = low_s.find(low_t)
    if pos != -1:
        return low_s[pos:pos + 50]
    return -1


def find_text_in_items(conn, data_dir, item_ids, text, mode=None, max_length=500000):
    """[{'id', 'match'}] for attachments among item_ids whose content contains
    text ('fulltextContent' condition).

    basis: chrome/content/zotero/xpcom/fulltext.js#findTextInItems -- PDFs are
    searched in their .zotero-ft-cache (UTF-8); other files only when their
    type is text unless the mode contains 'Binary'.
    """
    if not text or not data_dir:
        return []
    found = []
    for item_id in item_ids or []:
        row = _attachment_row(conn, item_id)
        if not row:
            continue
        path, _ = resolve_attachment_path(data_dir, row[0], row[3])
        if not path:
            continue
        mime = row[1] or ''
        if mime == 'application/pdf':
            path = os.path.join(item_directory(data_dir, item_id), PDF_CACHE_FILE)
            if not os.path.exists(path):
                continue
            charset = 'utf-8'
        else:
            if not mode or 'Binary' not in mode:
                if not (mime.startswith('text/') or mime in _TEXT_TYPES):
                    continue
            charset = _charset_name(conn, row[2])
        match = find_text_in_file(path, charset, text, mode, max_length)
        if match != -1:
            found.append({'id': item_id, 'match': match})
    return found
