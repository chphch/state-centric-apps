"""Attachment files, MIME types and HTTP effects of Zotero 1.0.1.

Paths: `data_dir` is the Zotero data directory (<profile>/zotero or pref dataDir); imported
attachments live in <data_dir>/storage/<itemID>/; itemAttachments.path holds, for imported
files (linkMode 0, 1), the path relative to <data_dir>/storage (e.g. '1234/paper.pdf'), and for
linked files (linkMode 2) the file's persistent descriptor (an absolute path here).
Standard library only.
"""

import os
import shutil
import urllib.parse
import urllib.request

LINK_MODE_IMPORTED_FILE = 0
LINK_MODE_IMPORTED_URL = 1
LINK_MODE_LINKED_FILE = 2
LINK_MODE_LINKED_URL = 3

# --- MIME (xpcom/mime.js) -------------------------------------------------------------------

# [magic, mime, offset]; entries with an offset must start the sample (the JS uses
# str.substr(i[2]) where i is the loop key, i.e. substr(undefined) = the whole sample).
_SNIFFER = [
    ("%PDF-", "application/pdf", 0),
    ("%!PS-Adobe-", "application/postscript", 0),
    ("%! PS-Adobe-", "application/postscript", 0),
    ("From", "text/plain", 0),
    (">From", "text/plain", 0),
    ("#!", "text/plain", 0),
    ("<?xml", "text/xml", 0),
    ("<!DOCTYPE html", "text/html", 0),
    ("<html", "text/html", 0),
    (chr(0xFFFD) * 2, "image/jpeg", 0),
    ("JFIF", "image/jpeg", None),
    ("GIF8", "image/gif", 0),
    (chr(0xFFFD) + "PNG", "image/png", 0),
]
_TEXT_TYPES = {"application/xhtml+xml", "application/xml", "application/x-javascript"}
_NATIVE_TYPES = {"text/html", "text/css", "image/jpeg", "image/gif", "text/xml",
                 "application/xhtml+xml", "application/xml", "text/plain",
                 "application/x-javascript"}


def sniff_for_mime_type(sample):
    """Zotero.MIME.sniffForMIMEType: MIME type from magic numbers in a 128-char sample, or False.
    Basis: xpcom/mime.js#sniffForMIMEType."""
    for magic, mime, offset in _SNIFFER:
        if offset is not None:
            if sample.startswith(magic):
                return mime
        elif magic in sample:
            return mime
    return False


def sniff_for_binary(sample):
    """Zotero.MIME.sniffForBinary: 'application/octet-stream' if a control char other than
    \\t\\n\\v\\f\\r and ESC occurs, else 'text/plain'. Basis: xpcom/mime.js#sniffForBinary."""
    for ch in sample:
        c = ord(ch)
        if not (c > 31 or 9 <= c <= 13 or c == 27):
            return "application/octet-stream"
    return "text/plain"


def file_sample(path):
    """Zotero.File.getSample: the first 128 characters of the file read as UTF-8 with
    replacement characters. Basis: xpcom/file.js#getSample."""
    with open(path, "rb") as f:
        data = f.read(512)
    return data.decode("utf-8", errors="replace")[:128]


def file_extension(name):
    """Zotero.File.getExtension: text after the last '.', or ''. Basis: xpcom/file.js."""
    pos = name.rfind(".")
    return "" if pos == -1 else name[pos + 1:]


def mime_type_from_data(sample, ext, type_from_extension=None):
    """Zotero.MIME.getMIMETypeFromData: magic number, else the platform's type for the
    extension (`type_from_extension(ext)`, Firefox's nsIMIMEService — the stdlib
    `mimetypes` table is used when not given), else text/plain or octet-stream.
    Basis: xpcom/mime.js#getMIMETypeFromData, #getMIMETypeFromFile."""
    mime = sniff_for_mime_type(sample)
    if mime:
        return mime
    if ext:
        if type_from_extension is None:
            import mimetypes
            guess = mimetypes.types_map.get("." + ext.lower())
        else:
            guess = type_from_extension(ext)
        if guess:
            return guess
    return sniff_for_binary(sample)


def mime_type_from_file(path, type_from_extension=None):
    """Zotero.MIME.getMIMETypeFromFile (sample + extension). Basis: xpcom/mime.js."""
    return mime_type_from_data(file_sample(path), file_extension(os.path.basename(path)),
                               type_from_extension)


def is_text_type(mime):
    """Zotero.MIME.isTextType. Basis: xpcom/mime.js#isTextType."""
    return mime[:5] == "text/" or mime in _TEXT_TYPES


def has_native_handler(mime, ext=None):
    """Zotero.MIME.hasNativeHandler: True for types Firefox shows itself, None when unknown
    (isExternalTextExtension always returns false in this release: it tests the literal key
    'ext'). Basis: xpcom/mime.js#hasNativeHandler, #isExternalTextExtension."""
    if mime == "text/plain":
        return True
    if mime in _NATIVE_TYPES:
        return True
    return None


def primary_extension(mime, ext, platform_extension=None):
    """Zotero.MIME.getPrimaryExtension: 'html' for text/html, 'pdf' for application/pdf, else
    the platform's primary extension (`platform_extension(mime, ext)`), else `ext` or ''.
    Basis: xpcom/mime.js#getPrimaryExtension."""
    if mime == "text/html":
        return "html"
    if mime == "application/pdf":
        return "pdf"
    if platform_extension:
        e = platform_extension(mime, ext)
        if e:
            return e
    return ext or ""


def file_name_from_url(url, mime, platform_extension=None):
    """File name a downloaded/snapshotted attachment gets in storage/<itemID>/.

    The URL's file name; without one, the last directory segment, else the host (keeping the
    TLD); the extension replaced by the MIME type's primary extension when that differs.
    Basis: xpcom/attachments.js#_getFileNameFromURL (nsIURL semantics approximated with
    urllib.parse).
    """
    u = urllib.parse.urlsplit(url)
    path = u.path or "/"
    directory, _, file_name = path.rpartition("/")
    url_ext = file_extension(file_name) if "." in file_name else ""
    ext = primary_extension(mime, url_ext, platform_extension)
    tld = None
    if not file_name:
        segs = [s for s in path.split("/") if s]
        if segs:
            file_name = segs[-1]
        else:
            file_name = u.hostname or ""
            tld = file_extension(file_name) if "." in file_name else ""
    base, dot, cur_ext = file_name.rpartition(".")
    if not dot:
        base, cur_ext = file_name, ""
    if ext and (not cur_ext or cur_ext != ext):
        cur_ext = ext
    if tld and tld != cur_ext:
        base = base + "." + tld
    return base + ("." + cur_ext if cur_ext else "")


def extension_from_url(url, mime=None, platform_extension=None):
    """attachments.js#_getExtensionFromURL: primary extension for the MIME type and URL."""
    name = urllib.parse.urlsplit(url).path.rpartition("/")[2]
    url_ext = file_extension(name) if "." in name else ""
    return primary_extension(mime, url_ext, platform_extension)


# --- storage folder ------------------------------------------------------------------------

def storage_dir(data_dir, item_id):
    """<data_dir>/storage/<itemID>. Basis: attachments.js#getStorageDirectory."""
    return os.path.join(data_dir, "storage", str(item_id))


def stored_path(data_dir, file_path, link_mode):
    """itemAttachments.path for a file: relative to <data_dir>/storage for imported files,
    absolute (persistent descriptor) for linked files. Basis: attachments.js#getPath."""
    if link_mode in (LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL):
        return os.path.relpath(file_path, os.path.join(data_dir, "storage")).replace(os.sep, "/")
    return os.path.abspath(file_path)


def resolve_path(data_dir, path, link_mode):
    """The file an attachment row points to, or None for linked URLs.
    Basis: data_access.js#Zotero.Item.prototype.getFile."""
    if link_mode == LINK_MODE_LINKED_URL or not path:
        return None
    if link_mode in (LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL):
        return os.path.join(data_dir, "storage", *path.split("/"))
    return path


def import_file_into_storage(data_dir, item_id, source_path):
    """Outside effect of Attachments.importFromFile: create storage/<itemID>/ and copy the file
    there under its own name; returns the new file's path.
    Basis: attachments.js#importFromFile, #createDirectoryForItem."""
    dest = storage_dir(data_dir, item_id)
    os.makedirs(dest, exist_ok=True)
    target = os.path.join(dest, os.path.basename(source_path))
    shutil.copy2(source_path, target)
    return target


def copy_snapshot_folder_into_storage(data_dir, item_id, source_file):
    """Outside effect of Attachments.importSnapshotFromFile: copy the folder that holds the
    snapshot file to storage/<itemID>; returns the snapshot's new path.
    Basis: attachments.js#importSnapshotFromFile."""
    dest = storage_dir(data_dir, item_id)
    shutil.copytree(os.path.dirname(source_file), dest)
    return os.path.join(dest, os.path.basename(source_file))


def delete_storage_dir(data_dir, item_id):
    """Outside effect of Item.erase for every attachment except linked URLs, and of failed
    imports: remove storage/<itemID> with its content when it exists.
    Basis: data_access.js#Zotero.Item.prototype.erase; attachments.js (clean-up branches)."""
    d = storage_dir(data_dir, item_id)
    if os.path.isdir(d):
        shutil.rmtree(d)


def rename_attachment_file(current_path, new_name, overwrite=False):
    """Item.renameAttachmentFile: rename within the same folder.

    Returns (result, new_path): result True (renamed or same name), -1 when the target exists
    and overwrite is false, -2 on error, False when the file is missing.
    Basis: data_access.js#Zotero.Item.prototype.renameAttachmentFile."""
    if not current_path or not os.path.exists(current_path):
        return False, current_path
    try:
        if os.path.basename(current_path) == new_name:
            return True, current_path
        dest = os.path.join(os.path.dirname(current_path), new_name)
        if overwrite:
            if os.path.exists(dest):
                os.remove(dest)
        elif os.path.exists(dest):
            return -1, current_path
        os.rename(current_path, dest)
        return True, dest
    except OSError:
        return -2, current_path


# --- EZProxy ---------------------------------------------------------------------------------

def ezproxy_mapping(request_url, status, server_header, location):
    """(proxiedHostPort, properHostPort) learned from one HTTP response, or None.

    A 302 from a server answering 'Server: EZproxy' whose request URL carries url= or qurl=
    (qurl unescaped) and whose Location is the same host on another port, or a host ending
    with the request's host:port, maps the Location's host:port to the real site's host:port.
    Basis: xpcom/ingester.js#Zotero.Ingester.ProxyMonitor.observe.
    """
    import re as _re
    if server_header != "EZproxy" or str(status) != "302" or not location:
        return None
    m = _re.search(r"\?(?:.+&)?(url|qurl)=([^&]+)", request_url, _re.I)
    if not m:
        return None
    proper = m.group(2)
    if m.group(1).lower() == "qurl":
        proper = urllib.parse.unquote(proper)
    try:
        req, new, prop = (urllib.parse.urlsplit(u) for u in (request_url, location, proper))
    except ValueError:
        return None
    if not prop.netloc or not new.netloc:
        return None
    if (req.hostname == new.hostname and req.port != new.port) or \
            (new.hostname != req.hostname and new.netloc.endswith(req.netloc)):
        return new.netloc, prop.netloc
    return None


def proper_to_proxy(url, to_proxy):
    """Rewrite a URL's host:port to its proxied host:port when known (`to_proxy`: properHostPort
    → proxiedHostPort); used for the url of items and attachments saved from a proxied page.
    Basis: xpcom/ingester.js#Zotero.Ingester.ProxyMonitor.properToProxy;
    xpcom/translate.js#Zotero.Translate.prototype._itemDone."""
    try:
        host_port = urllib.parse.urlsplit(url).netloc
    except ValueError:
        return url
    if host_port and host_port in to_proxy:
        return url.replace(host_port, to_proxy[host_port], 1)
    return url


# --- HTTP ------------------------------------------------------------------------------------

def http_head_content_type(url, timeout=30):
    """Outside effect: HEAD request; returns the response's MIME type (without parameters) or
    None. Used by Attachments.linkFromURL (then itemAttachments.mimeType is updated) and
    importFromURL. Basis: attachments.js#linkFromURL, #importFromURL;
    xpcom/utilities.js#Zotero.Utilities.HTTP.doHead."""
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type")
    except OSError:
        return None
    return ctype.split(";")[0].strip() if ctype else None


def download_to_storage(data_dir, item_id, url, file_name, timeout=60):
    """Outside effect of Attachments.importFromURL for types Firefox cannot show: save the URL
    to storage/<itemID>/<file_name>; returns the path. The caller then erases the attachment
    whenever the file's sample does not sniff as application/pdf (whatever type was expected).
    Basis: attachments.js#importFromURL (nsIWebBrowserPersist.saveURI)."""
    dest = storage_dir(data_dir, item_id)
    os.makedirs(dest, exist_ok=True)
    target = os.path.join(dest, file_name)
    with urllib.request.urlopen(url, timeout=timeout) as resp, open(target, "wb") as out:
        shutil.copyfileobj(resp, out)
    return target


def open_attachment(path_or_url):
    """Outside effect of ZoteroPane.viewAttachment / loadURI: show the file or URL to the user
    (Firefox tab, or the system's handler for types Firefox cannot show).
    Basis: overlay.js#viewAttachment, #loadURI."""
    import webbrowser
    if os.path.exists(path_or_url):
        path_or_url = "file://" + urllib.request.pathname2url(os.path.abspath(path_or_url))
    return webbrowser.open(path_or_url)


def backup_database(data_dir, db_name="zotero", suffix=None):
    """Outside effect of Zotero.DB.backupDatabase (on shutdown; before a userdata upgrade with
    suffix = old version): copy zotero.sqlite to zotero.sqlite[.<suffix>].bak via a .tmp file,
    unless the corrupt marker zotero.sqlite.is.corrupt exists. Basis: xpcom/db.js#backupDatabase."""
    db = os.path.join(data_dir, db_name + ".sqlite")
    if os.path.exists(db + ".is.corrupt"):
        return False
    tmp = db + ".tmp"
    bak = db + "." + (str(suffix) + "." if suffix else "") + "bak"
    shutil.copyfile(db, tmp)
    if os.path.exists(bak):
        os.remove(bak)
    os.replace(tmp, bak)
    return True
