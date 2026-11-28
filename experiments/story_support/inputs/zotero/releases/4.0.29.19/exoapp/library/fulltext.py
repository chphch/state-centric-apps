"""Full-text index words, index state and PDF text extraction of Zotero 4.0.29.19.

Standard library only.
"""

import os
import re
import subprocess

_SPACE, _ALPHA, _PUNCT, _HAN, _KATAKANA, _HIRAGANA, _HW_KATAKANA, _THAI = range(8)

INDEX_STATE_UNAVAILABLE = 0
INDEX_STATE_UNINDEXED = 1
INDEX_STATE_PARTIAL = 2
INDEX_STATE_INDEXED = 3

#: fulltextItems.synced values.
SYNC_STATE_UNSYNCED, SYNC_STATE_IN_SYNC, SYNC_STATE_TO_PROCESS, SYNC_STATE_TO_DOWNLOAD = 0, 1, 2, 3

CACHE_FILE = ".zotero-ft-cache"
INFO_FILE = ".zotero-ft-info"


def _char_class(c, cc):
    """basis: chrome/content/zotero/xpcom/fulltext.js#getClass"""
    if cc < 0x2E80:
        if (cc & 0xFF80) == 0:
            if c in (" ", "\t", "\r", "\n"):
                return _SPACE
            if "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9":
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
        return _HW_KATAKANA
    return _ALPHA


def _utf16(text):
    for ch in text:
        cp = ord(ch)
        if cp > 0xFFFF:
            cp -= 0x10000
            for u in (0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF)):
                yield chr(u), u
        else:
            yield ch, cp


def semantic_splitter(text):
    """Distinct lower-cased words of `text`, in first-seen order, as stored in
    `fulltextWords.word`: runs of same-class characters; each Han character a
    word; curly single quotes read as "'", a quote inside a word is a letter,
    one trailing quote trimmed. Also used to split fulltext search phrases.

    basis: chrome/content/zotero/xpcom/fulltext.js#semanticSplitter
    """
    if not text:
        return []
    words, word, cclass = {}, "", None
    for c, code in _utf16(text):
        cc = None
        if code in (8216, 8217):
            c = "'"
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
    return [w[:-1] if w.endswith("'") else w for w in words]


def index_state(mime_type, row):
    """State shown for an attachment's index: 0 unavailable, 1 unindexed,
    2 partial, 3 indexed. `row` is its fulltextItems row as a dict, or None.
    PDFs are judged by pages, other types by characters.

    basis: chrome/content/zotero/xpcom/fulltext.js#getIndexedState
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
    if total is not None and indexed < total:
        return INDEX_STATE_PARTIAL
    return INDEX_STATE_INDEXED


def index_rows(item_id, text, word_ids):
    """Rows the app writes when it indexes `text` for an attachment:
    (new words for fulltextWords, fulltextItemWords pairs, fulltextItems row).
    `word_ids` maps existing words to wordID; new words get no id here (the
    database assigns them). The item's previous fulltextItemWords rows are
    replaced and its fulltextItems row is replaced with version 0, synced 0.

    basis: chrome/content/zotero/xpcom/fulltext.js#indexString, #indexWords
    """
    words = semantic_splitter(text)
    new_words = [w for w in words if w not in word_ids]
    pairs = [(word_ids.get(w), item_id, w) for w in words]
    return new_words, pairs, {"itemID": item_id, "version": 0, "synced": SYNC_STATE_UNSYNCED}


def pdf_to_text(pdftotext_path, pdf_path, cache_dir, max_pages=None, pdfinfo_path=None):
    """Run the PDF tools as the app does and return (text, indexed_pages,
    total_pages); writes `.zotero-ft-info` (pdfinfo) and `.zotero-ft-cache`
    (pdftotext -enc UTF-8 -nopgbrk [-l max_pages]) into `cache_dir` (the
    attachment's storage folder; for linked files a folder is made for the
    item). Returns None when no text was produced or max_pages is 0.

    basis: chrome/content/zotero/xpcom/fulltext.js#indexPDF, #getTotalPagesFromFile
    """
    if max_pages == 0:
        return None
    os.makedirs(cache_dir, exist_ok=True)
    total = None
    if pdfinfo_path:
        info = os.path.join(cache_dir, INFO_FILE)
        try:
            out = subprocess.run([pdfinfo_path, pdf_path], capture_output=True, check=False).stdout
            with open(info, "wb") as f:
                f.write(out)
            m = re.search(rb"Pages:[^0-9]+([0-9]+)", out)
            total = int(m.group(1)) if m else None
        except OSError:
            total = None
    cache = os.path.join(cache_dir, CACHE_FILE)
    args = [pdftotext_path, "-enc", "UTF-8", "-nopgbrk"]
    if max_pages is not None:
        args += ["-l", str(max_pages)]
        indexed = min(max_pages, total) if total is not None else None
    else:
        indexed = total
    args += [pdf_path, cache]
    try:
        subprocess.run(args, check=False)
    except OSError:
        return None
    if not os.path.exists(cache):
        return None
    with open(cache, encoding="utf-8", errors="replace") as f:
        return f.read(), indexed, total
