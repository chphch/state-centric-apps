"""Full-text indexing of Zotero 1.0.1 (zotero.fulltextItems / fulltextWords / fulltextItemWords).

Basis: chrome/content/zotero/xpcom/fulltext.js. Standard library only.
"""

import html.parser
import os
import re
import subprocess

FULLTEXT_VERSION = 1
PDF_CONVERTER_CACHE_FILE = ".zotero-ft-cache"
PDF_INFO_CACHE_FILE = ".zotero-ft-info"

INDEX_STATE_UNAVAILABLE = 0
INDEX_STATE_UNINDEXED = 1
INDEX_STATE_PARTIAL = 2
INDEX_STATE_INDEXED = 3


class _TextExtractor(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(text):
    """Fulltext.HTMLToText: plain text of HTML. The app first inserts a space after every '>'
    so that elements do not run together, then uses Mozilla's nsIFormatConverter
    (text/html → text/unicode); html.parser is used here, which keeps the same words but may
    differ in whitespace. Basis: fulltext.js#indexDocument, #indexFile, #HTMLToText."""
    text = re.sub(r"(>)", r"\1 ", text)
    p = _TextExtractor()
    p.feed(text)
    p.close()
    return "".join(p.parts)


def semantic_split(text):
    """Fulltext.semanticSplitter: the distinct lower-cased words of a text, as stored in
    fulltextWords.word.

    The app uses Mozilla's nsISemanticUnitScanner and keeps every unit that is not a space or
    no-break space, lower-cased. Only the first apostrophe of the whole text is protected (JS
    String.replace with a string replaces once: "'" → "zoteroapostrophe", restored per word), so
    only that one word keeps its apostrophe. Here a unit is a run of word characters; for Latin
    text this gives the same words, for scripts the Mozilla scanner splits differently (e.g.
    CJK) the result may differ.
    Basis: fulltext.js#semanticSplitter, #_markTroubleChars, #_restoreTroubleChars.
    """
    if not text:
        return []
    text = text.replace("'", "zoteroapostrophe", 1)
    seen = {}
    for m in re.finditer(r"\w+", text):
        w = m.group(0).lower().replace("zoteroapostrophe", "'", 1)
        seen.setdefault(w, True)
    return list(seen)


def index_state(mime_type, row):
    """Fulltext.getIndexedState for an attachment, from its fulltextItems row (dict with
    indexedPages, totalPages, indexedChars, totalChars) or None.
    PDFs use pages, other types chars: neither indexed nor total → UNAVAILABLE (0); no indexed →
    UNINDEXED (1); indexed < total → PARTIAL (2); else INDEXED (3); no row → UNINDEXED.
    Basis: fulltext.js#getIndexedState."""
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


def can_reindex(is_attachment, link_mode, state):
    """Fulltext.canReindex: a non-linked-URL attachment not fully indexed (shows the reindex
    button). Basis: fulltext.js#canReindex."""
    return bool(is_attachment) and link_mode != 3 and state in (
        INDEX_STATE_UNAVAILABLE, INDEX_STATE_UNINDEXED, INDEX_STATE_PARTIAL)


def chars_counts(text_length, max_length):
    """(indexedChars, totalChars) the indexer records for a text file / page: indexed is
    min(maxLength, total) (all when maxLength is false). Basis: fulltext.js#indexFile,
    #indexDocument, #setChars (0 is stored as NULL)."""
    indexed = min(max_length, text_length) if max_length else text_length
    return (indexed or None, text_length or None)


def pdf_tool_file_name(tool, platform, is_windows=False):
    """File name the PDF tools must have in the data directory:
    'pdftotext-<platform>' / 'pdfinfo-<platform>' (spaces → '-'), '.exe' on Windows; the
    version is read from '<name>.version'. Basis: fulltext.js#init, #registerPDFTool."""
    name = {"converter": "pdftotext", "info": "pdfinfo"}[tool] + "-" + platform.replace(" ", "-", 1)
    return name + (".exe" if is_windows else "")


def registered_pdf_tool(data_dir, tool, platform, is_windows=False):
    """(path, version) of a PDF tool in the data directory, or None when missing; version is
    the first word of '<name>.version' or 'UNKNOWN'. Basis: fulltext.js#registerPDFTool."""
    name = pdf_tool_file_name(tool, platform, is_windows)
    path = os.path.join(data_dir, name)
    if not os.path.exists(path):
        return None
    version = None
    vfile = path + ".version"
    if os.path.exists(vfile):
        with open(vfile, encoding="utf-8", errors="replace") as f:
            version = (re.split(r"[\r\n\s]", f.read(128)) or [""])[0]
    return path, version or "UNKNOWN"


def run_pdfinfo(pdfinfo_path, pdf_path, cache_dir):
    """Outside effect: run pdfinfo <pdf> <cache_dir>/.zotero-ft-info and return totalPages
    parsed from 'Pages: N', or None. Basis: fulltext.js#indexPDF, #getTotalPagesFromFile.
    (The Zotero build of pdfinfo writes to the file named as its second argument.)"""
    info = os.path.join(cache_dir, PDF_INFO_CACHE_FILE)
    subprocess.run([pdfinfo_path, pdf_path, info], check=False)
    if not os.path.exists(info):
        return None
    with open(info, encoding="utf-8", errors="replace") as f:
        m = re.search(r"Pages:[^0-9]+([0-9]+)", f.read())
    return int(m.group(1)) if m else None


def run_pdftotext(pdftotext_path, pdf_path, cache_dir, max_pages=None):
    """Outside effect: run pdftotext -nopgbrk [-l max_pages] <pdf> <cache_dir>/.zotero-ft-cache;
    returns the cache file path or None when it was not produced. The cache folder is
    storage/<itemID> (created for linked PDFs). Basis: fulltext.js#indexPDF."""
    cache = os.path.join(cache_dir, PDF_CONVERTER_CACHE_FILE)
    args = [pdftotext_path, "-nopgbrk"]
    if max_pages:
        args += ["-l", str(max_pages)]
    args += [pdf_path, cache]
    subprocess.run(args, check=False)
    return cache if os.path.exists(cache) else None


def pages_counts(total_pages, max_pages, all_pages):
    """(indexedPages, totalPages) recorded after pdftotext: all pages → total; otherwise
    min(pdfMaxPages, total) (JS Math.min with an unknown total gives NaN, stored as NULL).
    Basis: fulltext.js#indexPDF, #setPages."""
    if all_pages:
        indexed = total_pages if total_pages else None
    else:
        indexed = min(max_pages, total_pages) if total_pages else None
    return (indexed or None, total_pages or None)
