"""Full-text indexing of Zotero 6.0.0: word splitting, text extraction (an
external program for PDFs), writing the word index, indexed state and phrase
search in extracted text.

Standard library only.
"""

import html
import os
import re
import subprocess

PDF_CONVERTER_CACHE_FILE = ".zotero-ft-cache"
PDF_INFO_CACHE_FILE = ".zotero-ft-info"
PROCESSOR_CACHE_FILE = ".zotero-ft-unprocessed"

INDEX_STATE_UNAVAILABLE = 0
INDEX_STATE_UNINDEXED = 1
INDEX_STATE_PARTIAL = 2
INDEX_STATE_INDEXED = 3
INDEX_STATE_QUEUED = 4

SYNC_STATE_UNSYNCED = 0
SYNC_STATE_IN_SYNC = 1
SYNC_STATE_TO_PROCESS = 2
SYNC_STATE_TO_DOWNLOAD = 3
SYNC_STATE_MISSING = 4

_SPACE, _ALPHA, _PUNCT, _HAN, _KATAKANA, _HIRAGANA, _HWKATAKANA, _THAI = range(8)


def _char_class(c, cc):
    if cc < 0x2E80:
        if (cc & 0xFF80) == 0:
            if c in (" ", "\t", "\r", "\n"):
                return _SPACE
            if ("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9"):
                return _ALPHA
            return _PUNCT
        if (0xFF80 & cc) == 0x0E00:
            return _THAI
        if cc == 0x00A0:
            return _SPACE
        if 0x2000 <= cc <= 0x206F or 0x2E00 <= cc <= 0x2E7F:
            return _PUNCT
        return _ALPHA
    if 0x3400 <= cc <= 0x9FFF or 0xF900 <= cc <= 0xFAFF:
        return _HAN
    if 0x30A0 <= cc <= 0x30FF:
        return _KATAKANA
    if 0x3040 <= cc <= 0x309F:
        return _HIRAGANA
    if 0xFF60 <= cc <= 0xFF9F:
        return _HWKATAKANA
    return _ALPHA


def semantic_splitter(text):
    """Distinct lower-cased words of a text, in first-seen order.

    Words break at spaces and punctuation and where the character class changes
    (Latin/Thai/kana); each Han character is a word; curly single quotes count as
    `'`, which inside a word is a letter; a trailing `'` is dropped. Characters
    outside the BMP are letters, as their UTF-16 halves are in the app.
    Basis: chrome/content/zotero/xpcom/fulltext.js#semanticSplitter, #getClass.
    """
    if not text:
        return []
    words = {}
    word = ""
    cclass = None
    for ch in text:
        code = ord(ch)
        if code > 0xFFFF:
            # Both UTF-16 halves of an astral character fall in the letter class
            # in the app, so the character joins the current letter run.
            code = 0xD800
        if code in (8216, 8217):
            c = "'"
        else:
            c = ch
        cc = None
        if c == "'" and word != "":
            cc = _ALPHA
        if cc is None:
            cc = _char_class(c, code)
        if cc in (_SPACE, _PUNCT):
            if word != "":
                words[word] = True
                word = ""
        elif cc == _HAN:
            if word != "":
                words[word] = True
                word = ""
            words[c] = True
        elif cc == cclass:
            word += c.lower()
        else:
            if word != "":
                words[word] = True
            word = c.lower()
        cclass = cc
    if word != "":
        words[word] = True
    out = []
    for w in words:
        if w.endswith("'"):
            w = w[:-1]
        out.append(w)
    return out


def html_to_text(html_text):
    """Plain text of an HTML document for indexing: `>` is followed by a space so
    elements do not run together, scripts/styles are dropped, tags removed,
    entities decoded, whitespace collapsed per line.
    Basis: chrome/content/zotero/xpcom/fulltext.js#convertItemHTMLToText, #HTMLToText
    (Mozilla's nsIFormatConverter is approximated, questions Q10)."""
    s = html_text.replace(">", "> ")
    s = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", s)
    s = re.sub(r"(?i)<(br|/p|/div|/h\d|/li|/tr)\b[^>]*>", "\n", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in s.split("\n")]
    return "\n".join(line for line in lines if line)


def text_for_index(path, content_type, charset, max_length):
    """Read a text or HTML attachment for indexing.

    Returns {"text", "indexedChars", "totalChars"}; HTML is converted with
    html_to_text; `max_length` (pref fulltext.textMaxLength; None for a complete
    reindex) truncates the text. Returns None for non-text types, a missing
    charset, a missing file, or max_length 0.
    Basis: chrome/content/zotero/xpcom/fulltext.js#indexFile.
    """
    if not os.path.exists(path) or not content_type:
        return None
    if not (content_type.startswith("text/") or content_type in ("application/xhtml+xml", "application/xml")):
        return None
    if not charset:
        return None
    if max_length == 0:
        return None
    with open(path, encoding=charset, errors="replace") as f:
        text = f.read()
    total = len(text)
    if content_type == "text/html":
        text = html_to_text(text)
        total = len(text)
    if max_length and len(text) > max_length:
        text = text[:max_length]
    return {"text": text, "indexedChars": len(text), "totalChars": total}


def extract_pdf_text(pdf_path, cache_dir, max_pages, all_pages=False, pdftotext="pdftotext", pdfinfo="pdfinfo"):
    """Run pdfinfo and pdftotext on a PDF (external programs) and keep the output.

    Writes `.zotero-ft-info` and `.zotero-ft-cache` in `cache_dir` (the
    attachment's storage directory, created for linked files too); indexes the
    first `max_pages` pages unless all_pages. Returns {"text", "indexedPages",
    "totalPages"}, or None when max_pages is 0 or no text came out.
    Basis: chrome/content/zotero/xpcom/fulltext.js#indexPDF, #getTotalPagesFromFile,
    #getPDFConverterExecAndArgs.
    """
    if max_pages == 0:
        return None
    os.makedirs(cache_dir, exist_ok=True)
    info_path = os.path.join(cache_dir, PDF_INFO_CACHE_FILE)
    cache_path = os.path.join(cache_dir, PDF_CONVERTER_CACHE_FILE)
    total_pages = None
    try:
        out = subprocess.run([pdfinfo, pdf_path], capture_output=True, check=False)
        with open(info_path, "wb") as f:
            f.write(out.stdout)
        m = re.search(rb"Pages:[^0-9]+([0-9]+)", out.stdout)
        if m:
            total_pages = int(m.group(1))
    except OSError:
        pass
    args = [pdftotext, "-enc", "UTF-8", "-nopgbrk"]
    if all_pages:
        indexed_pages = total_pages
    else:
        args += ["-l", str(max_pages)]
        indexed_pages = min(max_pages, total_pages) if total_pages else max_pages
    args += [pdf_path, cache_path]
    try:
        subprocess.run(args, capture_output=True, check=False)
    except OSError:
        return None
    if not os.path.exists(cache_path):
        return None
    with open(cache_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    return {"text": text, "indexedPages": indexed_pages, "totalPages": total_pages}


def index_words(conn, item_id, words, stats, version=0, synced=SYNC_STATE_UNSYNCED):
    """Write an attachment's index: its zotero.fulltextItemWords rows are replaced
    by `words` (adding new zotero.fulltextWords), and its zotero.fulltextItems row
    is replaced with `stats` (indexedPages/totalPages or indexedChars/totalChars),
    `version` and `synced`. Run inside a transaction.
    Basis: chrome/content/zotero/xpcom/fulltext.js#indexWords, #indexString.
    """
    cur = conn.cursor()
    cur.executemany("INSERT OR IGNORE INTO fulltextWords (word) VALUES (?)", [(w,) for w in words])
    cur.execute("DELETE FROM fulltextItemWords WHERE itemID = ?", (item_id,))
    for w in words:
        cur.execute(
            "INSERT OR IGNORE INTO fulltextItemWords (wordID, itemID) "
            "SELECT wordID, ? FROM fulltextWords WHERE word = ?", (item_id, w))
    cols = ["itemID", "version", "synced"]
    vals = [item_id, int(version or 0), int(synced or 0)]
    for k, v in (stats or {}).items():
        cols.append(k)
        vals.append(int(v) if v else None)
    cur.execute(
        "REPLACE INTO fulltextItems (%s) VALUES (%s)" % (", ".join(cols), ", ".join("?" * len(cols))), vals)


def indexed_state(content_type, stats, synced, has_unprocessed):
    """Indexed state of an attachment.

    `stats` is the zotero.fulltextItems row ({indexedPages, totalPages,
    indexedChars, totalChars}) or None; `synced` its synced value or None.
    Missing row or synced 4 → unindexed; PDFs use pages, others characters; no
    counts → queued when `.zotero-ft-unprocessed` exists, else unavailable;
    indexed 0 → unindexed; indexed < total → partial; else indexed.
    Basis: chrome/content/zotero/xpcom/fulltext.js#getIndexedState.
    """
    if synced is None or synced == SYNC_STATE_MISSING or stats is None:
        return INDEX_STATE_UNINDEXED
    if content_type == "application/pdf":
        indexed, total = stats.get("indexedPages"), stats.get("totalPages")
    else:
        indexed, total = stats.get("indexedChars"), stats.get("totalChars")
    if not total and not indexed:
        return INDEX_STATE_QUEUED if has_unprocessed else INDEX_STATE_UNAVAILABLE
    if not indexed:
        return INDEX_STATE_UNINDEXED
    if total and indexed < total:
        return INDEX_STATE_PARTIAL
    return INDEX_STATE_INDEXED


def find_text_in_string(content, search_text, mode=None):
    """A 50-character snippet where `search_text` occurs, or None.

    Default: case-insensitive substring; modes `regexp`, `regexpCS`,
    `regexpBinary`, `regexpCSBinary`: a multiline regular expression (an
    enclosing /…/ is removed, its flags ignored; case-insensitive unless CS).
    Basis: chrome/content/zotero/xpcom/fulltext.js#findTextInString.
    """
    if mode in ("regexp", "regexpCS", "regexpBinary", "regexpCSBinary"):
        m = re.match(r"^/(.*)/([^/]*)", search_text)
        if m:
            search_text = m.group(1)
        flags = re.M
        if "regexpCS" not in mode:
            flags |= re.I
        try:
            found = re.search(search_text, content, flags)
        except re.error:
            return None
        return content[found.start():found.start() + 50] if found else None
    low = content.lower()
    pos = low.find(search_text.lower())
    return low[pos:pos + 50] if pos != -1 else None


def find_text_in_items(texts, search_text, mode=None):
    """Item ids whose extracted text contains `search_text`.

    `texts` maps itemID → the text the app would scan (the `.zotero-ft-cache`
    text, or for text files the file, HTML converted, first textMaxLength chars).
    Basis: chrome/content/zotero/xpcom/fulltext.js#findTextInItems.
    """
    if not search_text:
        return []
    return [item_id for item_id, content in texts.items()
            if content is not None and find_text_in_string(content, search_text, mode) is not None]
