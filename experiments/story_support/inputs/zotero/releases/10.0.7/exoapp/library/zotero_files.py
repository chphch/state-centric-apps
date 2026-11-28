"""File effects of Zotero 10.0.7 on the data directory and linked files.

Stored attachment files live in `<data directory>/storage/<attachment key>/`.
Standard library only.
"""

import hashlib
import mimetypes
import os
import posixpath
import re
import shutil
import unicodedata
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

BASE_PATH_PLACEHOLDER = "attachments:"


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

def valid_file_name(name: str, skip_xml: bool = False) -> str:
    """Clean a file name the way the app does before writing a file.

    Removes / \\ ? * : | " < >; turns runs of CR, LF, TAB into one space;
    U+2000–U+200A into spaces; removes U+200B–U+200E; U+2028–U+2029 into
    spaces; unless `skip_xml`, removes characters invalid in XML and applies
    NFC; removes U+2068/U+2069; drops one leading '.'; an empty name, '.' or
    '..' becomes '_'.

    Basis: `chrome/content/zotero/xpcom/file.js#getValidFileName`.
    """
    name = re.sub(r'[/\\?*:|"<>]', "", name)
    name = re.sub(r"[\r\n\t]+", " ", name)
    name = re.sub("[ - ]", " ", name)
    name = re.sub("[​-‎]", "", name)
    name = re.sub("[ - ]", " ", name)
    if not skip_xml:
        name = re.sub("[\u0000-\u0008\u000b\u000c\u000e-\u001f\ud800-\udfff￾￿]", "", name)
        name = unicodedata.normalize("NFC", name)
    name = re.sub("[⁨⁩]", "", name)
    name = re.sub(r"^\.", "", name)
    if not name or name in (".", ".."):
        name = "_"
    return name


def file_extension(path: str) -> str:
    """Text after the last '.' of the file name, or ''.

    Basis: `chrome/content/zotero/xpcom/file.js#getExtension`.
    """
    leaf = os.path.basename(path)
    pos = leaf.rfind(".")
    return "" if pos == -1 else leaf[pos + 1:]


# ---------------------------------------------------------------------------
# Storage folder operations
# ---------------------------------------------------------------------------

def storage_directory(data_dir: str, key: str) -> str:
    """`<data_dir>/storage/<key>`; the key must be 8 characters A–Z/0–9.

    Basis: `chrome/content/zotero/xpcom/attachments.js#getStorageDirectoryByLibraryAndKey`
    (the library is not part of the path).
    """
    if not isinstance(key, str) or not re.match(r"^[A-Z0-9]{8}$", key):
        raise ValueError("key must be an 8-character string")
    return os.path.join(data_dir, "storage", key)


def create_storage_directory(storage_dir: str) -> str:
    """Remove the folder if present and create it empty.

    Basis: `chrome/content/zotero/xpcom/attachments.js#createDirectoryForItem`.
    """
    shutil.rmtree(storage_dir, ignore_errors=True)
    os.makedirs(storage_dir, exist_ok=True)
    return storage_dir


def _unique_path(path: str) -> str:
    # nsIFile.createUnique: keep the name when free, else add "-1", "-2", …
    # before the extension
    if not os.path.exists(path):
        return path
    d, leaf = os.path.split(path)
    root, ext = os.path.splitext(leaf)
    for n in range(1, 10000):
        cand = os.path.join(d, "%s-%d%s" % (root, n, ext))
        if not os.path.exists(cand):
            return cand
    raise FileExistsError(path)


def copy_into_storage(source_path: str, storage_dir: str, new_name: str) -> str:
    """Copy a file into an attachment's storage folder under a free name.

    Refuses Windows shortcuts (`.lnk`). Returns the new file's path. The
    caller creates the folder first (create_storage_directory) for a new
    attachment and cleans `new_name` with valid_file_name, or, when the
    import is given a base name (already cleaned), builds it as the base
    name + '.' + file_extension(source_path) without cleaning the extension.

    Basis: `chrome/content/zotero/xpcom/attachments.js#importFromFile`;
    `chrome/content/zotero/xpcom/file.js#copyToUnique`.
    """
    if os.path.basename(source_path).endswith(".lnk"):
        raise ValueError("Cannot add Windows shortcut")
    dest = _unique_path(os.path.join(storage_dir, new_name))
    if os.path.abspath(dest).startswith(os.path.abspath(source_path) + os.sep):
        raise ValueError("Can't copy file into itself")
    shutil.copy2(source_path, dest)
    return dest


def rename_file(path: str, new_name: str, overwrite: bool = False, unique: bool = False):
    """Rename a file within its folder; return the new name, or None.

    The name is cleaned with valid_file_name; an unchanged name returns it
    unchanged; a change of case only overwrites; when the target exists, with
    `unique` the root gets " 2", " 3", … before the extension, without
    `overwrite`/`unique` nothing happens and None is returned.

    Basis: `chrome/content/zotero/xpcom/file.js#rename`; used by
    `chrome/content/zotero/xpcom/data/item.js#renameAttachmentFile`.
    """
    orig_name = os.path.basename(path)
    new_name = valid_file_name(new_name)
    if orig_name == new_name:
        return orig_name
    if orig_name.lower() == new_name.lower():
        overwrite = True
    parent = os.path.dirname(path)
    pos = new_name.rfind(".")
    root, ext = (new_name[:pos], new_name[pos + 1:]) if pos > 0 else (new_name, None)
    incr = 0
    dest_name = new_name
    while True:
        if incr:
            dest_name = "%s %d.%s" % (root, incr + 1, ext) if ext else "%s %d" % (root, incr + 1)
        dest = os.path.join(parent, dest_name)
        if os.path.exists(dest) and not overwrite and dest_name.lower() != orig_name.lower():
            if unique:
                incr += 1
                continue
            return None
        os.replace(path, dest)
        return dest_name


def remove_storage_directory(storage_dir: str) -> None:
    """Delete an attachment's storage folder and everything in it.

    Basis: `chrome/content/zotero/xpcom/data/item.js#_eraseData` ("Delete
    associated attachment files"); `chrome/content/zotero/xpcom/data/library.js#_eraseData`.
    """
    shutil.rmtree(storage_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# File facts
# ---------------------------------------------------------------------------

_SNIFFERS = [
    ("%PDF-", "application/pdf", 0),
    ("%!PS-Adobe-", "application/postscript", 0),
    ("%! PS-Adobe-", "application/postscript", 0),
    ("From", "text/plain", 0),
    (">From", "text/plain", 0),
    ("#!", "text/plain", 0),
    ("<?xml", "text/xml", 0),
    ("<!DOCTYPE html", "text/html", 0),
    ("<html", "text/html", 0),
    ("GIF8", "image/gif", 0),
    ("\u0089PNG", "image/png", 0),
    ("ÿØÿÛ", "image/jpeg", 0),
    ("ÿØÿà\u0000\u0010JFIF\u0000\u0001", "image/jpeg", 0),
    ("ÿØÿî", "image/jpeg", 0),
    ("ÿØÿá", "image/jpeg", 0),
    ("ÿØÿà", "image/jpeg", 0),
    ("FLV", "video/x-flv", 0),
    ("\u0000\u0000\u0001\u0000", "image/vnd.microsoft.icon", 0),
    ("SQLite format 3\u0000", "application/x-sqlite3", 0),
    ("mimetypeapplication/epub+zip", "application/epub+zip", 30),
    # The app writes these as "\U00FF\U00FB" etc.; "\U" is not an escape in
    # JavaScript, so they are the literal letters below
    ("U00FFU00FB", "audio/mpeg", 0),
    ("U00FFU00F3", "audio/mpeg", 0),
    ("U00FFU00F2", "audio/mpeg", 0),
    ("ID3", "audio/mpeg", 0),
]

_EXTENSIONS = {
    "doc": "application/msword", "dot": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "dotx": "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
    "docm": "application/vnd.ms-word.document.macroEnabled.12",
    "dotm": "application/vnd.ms-word.template.macroEnabled.12",
    "xls": "application/vnd.ms-excel", "xlt": "application/vnd.ms-excel",
    "xla": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xltx": "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
    "xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    "xltm": "application/vnd.ms-excel.template.macroEnabled.12",
    "xlam": "application/vnd.ms-excel.addin.macroEnabled.12",
    "xlsb": "application/vnd.ms-excel.sheet.binary.macroEnabled.12",
    "ppt": "application/vnd.ms-powerpoint", "pot": "application/vnd.ms-powerpoint",
    "pps": "application/vnd.ms-powerpoint", "ppa": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "potx": "application/vnd.openxmlformats-officedocument.presentationml.template",
    "ppsx": "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
    "ppam": "application/vnd.ms-powerpoint.addin.macroEnabled.12",
    "pptm": "application/vnd.ms-powerpoint.presentation.macroEnabled.12",
    "potm": "application/vnd.ms-powerpoint.template.macroEnabled.12",
    "ppsm": "application/vnd.ms-powerpoint.slideshow.macroEnabled.12",
    "odt": "application/vnd.oasis.opendocument.text",
    "pdf": "application/pdf", "epub": "application/epub+zip",
    "mp3": "audio/mpeg", "aac": "audio/aac", "mp4": "video/mp4", "mpeg": "video/mpeg",
}

_TEXT_TYPES = {"application/xhtml+xml", "application/xml", "application/x-javascript"}


def is_text_type(mime_type: str) -> bool:
    """`text/…`, `application/xhtml+xml`, `application/xml`, `application/x-javascript`.

    Basis: `chrome/content/zotero/xpcom/mime.js#isTextType`.
    """
    return mime_type[:5] == "text/" or mime_type in _TEXT_TYPES


def mime_type_of_file(path: str) -> str:
    """MIME type of a file: magic number, else extension, else text/binary.

    Reads the first 200 bytes as a byte string; a magic number at its offset
    decides; otherwise the extension (the app's own table, then the platform's
    MIME service — here Python's `mimetypes`); otherwise `text/plain` when the
    sample has only characters > 31, TAB–CR or ESC, else
    `application/octet-stream`.

    Basis: `chrome/content/zotero/xpcom/mime.js#getMIMETypeFromFile`,
    `#getMIMETypeFromData`, `#sniffForMIMEType`, `#getMIMETypeFromExtension`,
    `#sniffForBinary`; `chrome/content/zotero/xpcom/file.js#getSample` (200
    bytes). The platform MIME service fallback is approximated by `mimetypes`.
    """
    with open(path, "rb") as f:
        sample = f.read(200).decode("latin-1")
    for magic, mime, offset in _SNIFFERS:
        if sample[offset:].startswith(magic):
            return mime
    ext = file_extension(path)
    if ext:
        if ext in _EXTENSIONS:
            return _EXTENSIONS[ext]
        guess = mimetypes.types_map.get("." + ext)
        if guess:
            return guess
    for ch in sample:
        c = ord(ch)
        if not (c > 31 or 9 <= c <= 13 or c == 27):
            return "application/octet-stream"
    return "text/plain"


def file_md5(path: str) -> str:
    """MD5 of the file as 32 lower-case hex characters.

    Basis: `chrome/content/zotero/xpcom/data/item.js#attachmentHash`
    (`Zotero.Utilities.Internal.md5Async`); compared with
    `itemAttachments.storageHash` and used by `mergeItems.mjs#hashItem`.
    """
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def file_mod_time_ms(path: str) -> int:
    """File modification time in epoch milliseconds, at least 1.

    Basis: `chrome/content/zotero/xpcom/data/item.js#attachmentModificationTime`
    ("File mod time … is less than 1 -- interpreting as 1").
    """
    t = int(os.stat(path).st_mtime * 1000)
    return t if t >= 1 else 1


# ---------------------------------------------------------------------------
# Linked-file paths
# ---------------------------------------------------------------------------

def _directory_contains(base: str, path: str) -> bool:
    base = os.path.normpath(base)
    path = os.path.normpath(path)
    return path.startswith(base.rstrip(os.sep) + os.sep)


def base_directory_relative_path(path: str, base_path: str) -> str:
    """`attachments:<relative path>` when `path` is inside `base_path`, else `path`.

    Relative paths use forward slashes. An empty path, a path already starting
    with `attachments:`, or an empty base path is returned unchanged.

    Basis: `chrome/content/zotero/xpcom/attachments.js#getBaseDirectoryRelativePath`
    (zotero.prefs `baseAttachmentPath`).
    """
    if not path or path.startswith(BASE_PATH_PLACEHOLDER) or not base_path:
        return path
    if _directory_contains(base_path, path):
        b = os.path.normpath(base_path).replace("\\", "/")
        p = os.path.normpath(path).replace("\\", "/")
        if not b.endswith("/"):
            b += "/"
        return BASE_PATH_PLACEHOLDER + p[len(b):]
    return path


def resolve_relative_path(path: str, base_path: str):
    """Absolute path of an `attachments:` path under `base_path`, else None.

    Basis: `chrome/content/zotero/xpcom/attachments.js#resolveRelativePath`,
    `#fixPathSlashes`.
    """
    if not path.startswith(BASE_PATH_PLACEHOLDER) or not base_path:
        return None
    rel = path[len(BASE_PATH_PLACEHOLDER):].replace("\\" if os.sep == "/" else "/", os.sep)
    return os.path.join(os.path.normpath(base_path), rel)


# ---------------------------------------------------------------------------
# Full-text extraction
# ---------------------------------------------------------------------------

class _TextParser(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
              "section", "article", "blockquote", "pre", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0
        self.charset = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self._skip += 1
        if tag == "meta":
            a = dict(attrs)
            if a.get("charset"):
                self.charset = a["charset"]
        if tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title") and self._skip:
            self._skip -= 1
        if tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _html_inner_text(html: str) -> str:
    p = _TextParser()
    p.feed(html)
    p.close()
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _epub_sections(path: str):
    with zipfile.ZipFile(path) as z:
        container = ElementTree.fromstring(z.read("META-INF/container.xml"))
        ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
        rootfile = container.find(".//c:rootfile", ns).get("full-path")
        opf = ElementTree.fromstring(z.read(rootfile))
        opf_ns = {"o": "http://www.idpf.org/2007/opf"}
        manifest = {i.get("id"): i.get("href") for i in opf.findall(".//o:manifest/o:item", opf_ns)}
        base = posixpath.dirname(rootfile)
        for ref in opf.findall(".//o:spine/o:itemref", opf_ns):
            href = manifest.get(ref.get("idref"))
            if not href:
                continue
            name = posixpath.normpath(posixpath.join(base, href))
            try:
                yield href, z.read(name).decode("utf-8", errors="replace")
            except KeyError:
                continue


def extract_text(path: str, content_type: str, max_chars: int, max_pages: int,
                 complete: bool = False, charset: str = None):
    """Text to index for an attachment file, with its counts; None when none.

    - `max_chars` (zotero.prefs `fulltext.textMaxLength`) 0 → None.
    - PDF: `max_pages` (zotero.prefs `fulltext.pdfMaxPages`) 0 → None; otherwise
      the app asks the PDF worker for the text of the first `max_pages` pages
      (all with `complete`) and stores {indexedPages, totalPages}; the PDF
      worker is in the absent `document-worker` submodule, so this raises
      NotImplementedError.
    - EPUB: the body text of each spine section in order, cut so the total is at
      most `max_chars` unless `complete`; {indexedChars, totalChars}; the text
      goes to `.zotero-ft-cache`.
    - other text types (`is_text_type`): `text/plain` with a known `charset` is
      read as is; anything else is rendered as a page and its body text taken;
      cut to `max_chars` unless `complete`; `text/html` text goes to
      `.zotero-ft-cache`; the detected charset (default utf-8) is returned so
      the caller can fill an empty `charsetID` in an editable library.
    - other types → None.
    Returns {'text', 'indexedChars', 'totalChars', 'charset', 'writeCache'} or,
    for PDFs, {'text', 'indexedPages', 'totalPages', 'writeCache'}.

    Basis: `chrome/content/zotero/xpcom/fulltext.js#indexItems`, `#indexItem`,
    `#indexPDF`, `#indexEPUB`, `#indexDocument`; `chrome/content/zotero/EPUB.mjs`.
    The page rendering of the hidden browser is approximated by an HTML-to-text
    pass (block elements become line breaks; script and style are dropped).
    """
    if not content_type or not max_chars:
        return None
    if not os.path.exists(path):
        return None
    if content_type == "application/pdf":
        if not max_pages:
            return None
        raise NotImplementedError(
            "PDF text extraction is done by the PDF worker (document-worker submodule), "
            "not in this checkout")
    if content_type == "application/epub+zip":
        text = ""
        total = 0
        for _href, html in _epub_sections(path):
            body = _html_inner_text(html)
            total += len(body)
            if not complete:
                body = body[:max(0, max_chars - len(text))]
            text += body
        return {"text": text, "indexedChars": len(text), "totalChars": total,
                "charset": None, "writeCache": True}
    if not is_text_type(content_type):
        return None
    with open(path, "rb") as f:
        raw = f.read()
    if content_type == "text/plain" and charset:
        text = raw.decode(charset, errors="replace")
        detected = charset
    else:
        sniff = raw[:2048].decode("latin-1")
        m = re.search(r'charset=["\']?([A-Za-z0-9_\-]+)', sniff, re.I)
        detected = m.group(1).lower() if m else (charset or None)
        try:
            decoded = raw.decode(detected or "utf-8", errors="replace")
        except LookupError:
            decoded = raw.decode("utf-8", errors="replace")
        text = _html_inner_text(decoded) if content_type in ("text/html", "application/xhtml+xml") else decoded
        if not detected:
            detected = "utf-8"
    total = len(text)
    if not complete:
        text = text[:max_chars]
    return {"text": text, "indexedChars": len(text), "totalChars": total,
            "charset": detected, "writeCache": content_type == "text/html"}
