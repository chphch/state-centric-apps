"""Data-directory and attachment-file operations of Zotero 1.0.0.

The data directory holds zotero.sqlite, the storage/ folder with one folder
per attachment (storage/<itemID>/), the PDF tools and backups.  Standard
library only.  Paths in the docstrings are relative to app/.

Descriptors: the app stores imported attachments as the platform's relative
descriptor against storage/ and linked files as the persistent descriptor.
They are taken here as a '/'-separated relative path and an absolute path
(see the questions file for the exact platform text).
"""

import mimetypes
import os
import re
import shutil
import sqlite3
import urllib.parse

LINK_MODE_IMPORTED_FILE = 0
LINK_MODE_IMPORTED_URL = 1
LINK_MODE_LINKED_FILE = 2
LINK_MODE_LINKED_URL = 3


# ---------------------------------------------------------------------------
# directories
# ---------------------------------------------------------------------------

def data_directory(profile_dir, use_data_dir, data_dir):
    """The data directory: prefs dataDir when useDataDir, else
    <profile>/zotero (created).  Raises FileNotFoundError when the custom
    directory is missing (Zotero then does not start).

    basis: chrome/content/zotero/xpcom/zotero.js#getZoteroDirectory
    """
    if use_data_dir:
        if not data_dir or not os.path.exists(data_dir):
            raise FileNotFoundError(data_dir)
        return data_dir
    path = os.path.join(profile_dir, 'zotero')
    if not os.path.isdir(path):
        os.makedirs(path, 0o755)
    return path


def storage_directory(data_dir):
    """<data dir>/storage, created when missing.
    basis: chrome/content/zotero/xpcom/zotero.js#getStorageDirectory"""
    path = os.path.join(data_dir, 'storage')
    if not os.path.isdir(path):
        os.makedirs(path, 0o755)
    return path


def item_directory(data_dir, item_id):
    """storage/<itemID> (not created).
    basis: chrome/content/zotero/xpcom/attachments.js#getStorageDirectory"""
    return os.path.join(storage_directory(data_dir), str(item_id))


def relative_descriptor(data_dir, path):
    """Stored path of an imported attachment: relative to storage/, '/'-separated.
    basis: chrome/content/zotero/xpcom/attachments.js#getPath"""
    rel = os.path.relpath(os.path.abspath(path), storage_directory(data_dir))
    return rel.replace(os.sep, '/')


def persistent_descriptor(path):
    """Stored path of a linked file (absolute path).
    basis: chrome/content/zotero/xpcom/attachments.js#getPath"""
    return os.path.abspath(path)


def resolve_attachment_path(data_dir, link_mode, stored_path):
    """(absolute path of the existing file or None, new stored path or None).

    The second value is set when the app would rewrite itemAttachments.path
    while opening the attachment (itemAttachments.C8).

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.getFile
    -- linked URLs have no file; imported files are resolved against storage/,
    falling back to an absolute (old persistent) path that is then rewritten
    as relative; linked files are taken as absolute, falling back to an old
    relative path, resolved (as the code effectively does, through
    this.LINK_MODE_LINKED_FILE being undefined on the item) against storage/
    and then rewritten as absolute.
    """
    if link_mode == LINK_MODE_LINKED_URL or not stored_path:
        return None, None
    storage = storage_directory(data_dir)
    if link_mode in (LINK_MODE_IMPORTED_URL, LINK_MODE_IMPORTED_FILE):
        if not os.path.isabs(stored_path):
            candidate = os.path.join(storage, *stored_path.split('/'))
            if os.path.exists(candidate):
                return candidate, None
        if os.path.isabs(stored_path) and os.path.exists(stored_path):
            return stored_path, relative_descriptor(data_dir, stored_path)
        return None, None
    if os.path.isabs(stored_path):
        return (stored_path, None) if os.path.exists(stored_path) else (None, None)
    candidate = os.path.join(storage, *stored_path.split('/'))
    if os.path.exists(candidate):
        return candidate, persistent_descriptor(candidate)
    return None, None


# ---------------------------------------------------------------------------
# attachment files
# ---------------------------------------------------------------------------

def import_file(data_dir, item_id, src_path):
    """Copy a file into storage/<itemID>/ and return its stored path.

    basis: chrome/content/zotero/xpcom/attachments.js#importFromFile and
    #createDirectoryForItem (folder created 0755; the file keeps its name).
    """
    dest_dir = item_directory(data_dir, item_id)
    os.makedirs(dest_dir, 0o755, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(src_path))
    shutil.copy2(src_path, dest)
    return relative_descriptor(data_dir, dest)


def delete_item_storage(data_dir, item_id):
    """Remove storage/<itemID> with everything in it (errors are reported by
    the app, not raised).

    basis: chrome/content/zotero/xpcom/data_access.js#Zotero.Item.prototype.erase
    """
    path = item_directory(data_dir, item_id)
    try:
        if os.path.exists(path):
            shutil.rmtree(path)
    except OSError:
        pass


def rename_attachment_file(path, new_name, overwrite=False):
    """Rename an attachment's file in its folder.

    Returns True (renamed or already so named), -1 (a file of that name exists
    and overwrite is False), -2 (rename failed), False (no file).  The caller
    then stores the new path (relinkAttachmentFile).

    basis: chrome/content/zotero/xpcom/data_access.js#renameAttachmentFile
    """
    if not path or not os.path.exists(path):
        return False
    try:
        if os.path.basename(path) == new_name:
            return True
        dest = os.path.join(os.path.dirname(path), new_name)
        if overwrite:
            os.remove(dest)
        elif os.path.exists(dest):
            return -1
        os.rename(path, dest)
        return True
    except OSError:
        return -2


# ---------------------------------------------------------------------------
# MIME types
# ---------------------------------------------------------------------------

# (magic, type, from start?)  basis: chrome/content/zotero/xpcom/mime.js#_snifferEntries
_SNIFFER = [
    ('%PDF-', 'application/pdf', True),
    ('%!PS-Adobe-', 'application/postscript', True),
    ('%! PS-Adobe-', 'application/postscript', True),
    ('From', 'text/plain', True),
    ('>From', 'text/plain', True),
    ('#!', 'text/plain', True),
    ('<?xml', 'text/xml', True),
    ('<!DOCTYPE html', 'text/html', True),
    ('<html', 'text/html', True),
    ('��', 'image/jpeg', True),
    ('JFIF', 'image/jpeg', False),
    ('GIF8', 'image/gif', True),
    ('�PNG', 'image/png', True),
]
_NATIVE = {'text/html', 'text/css', 'image/jpeg', 'image/gif', 'text/xml',
           'application/xhtml+xml', 'application/xml', 'text/plain',
           'application/x-javascript'}


def get_sample(path):
    """First 128 characters of a file read as UTF-8 (bad bytes → U+FFFD).
    basis: chrome/content/zotero/xpcom/file.js#getSample"""
    with open(path, 'rb') as fh:
        data = fh.read(512)
    return data.decode('utf-8', errors='replace')[:128]


def sniff_mime_type(sample):
    """MIME type from magic numbers, or None.

    basis: chrome/content/zotero/xpcom/mime.js#sniffForMIMEType (entries with
    an offset must start the sample; 'JFIF' may be anywhere).
    """
    for magic, mime, at_start in _SNIFFER:
        if (sample.startswith(magic) if at_start else magic in sample):
            return mime
    return None


def _sniff_for_binary(sample):
    """basis: chrome/content/zotero/xpcom/mime.js#sniffForBinary / #_isTextCharacter"""
    for ch in sample:
        c = ord(ch)
        if not (c > 31 or 9 <= c <= 13 or c == 27):
            return 'application/octet-stream'
    return 'text/plain'


def mime_type_from_data(sample, ext=''):
    """basis: chrome/content/zotero/xpcom/mime.js#getMIMETypeFromData -- magic
    numbers, else the type of the extension (Python's table stands in for
    Mozilla's MIME service), else text/plain or application/octet-stream."""
    mime = sniff_mime_type(sample)
    if mime:
        return mime
    if ext:
        guess = mimetypes.guess_type('x.' + ext, strict=False)[0]
        if guess:
            return guess
    return _sniff_for_binary(sample)


def mime_type_from_file(path):
    """basis: chrome/content/zotero/xpcom/mime.js#getMIMETypeFromFile"""
    name = os.path.basename(path)
    pos = name.rfind('.')
    ext = name[pos + 1:] if pos != -1 else ''
    return mime_type_from_data(get_sample(path), ext)


def has_native_handler(mime_type, ext=''):
    """True when the browser shows the type itself, None when unknown.

    basis: chrome/content/zotero/xpcom/mime.js#hasNativeHandler (text/plain is
    always native: isExternalTextExtension tests the literal key 'ext').
    """
    if mime_type == 'text/plain':
        return True
    if mime_type in _NATIVE:
        return True
    return None


def primary_extension(mime_type, ext=''):
    """basis: chrome/content/zotero/xpcom/mime.js#getPrimaryExtension
    ('html' for text/html, 'pdf' for application/pdf, else the type's usual
    extension, else the given one)."""
    if mime_type == 'text/html':
        return 'html'
    if mime_type == 'application/pdf':
        return 'pdf'
    if mime_type:
        if ext and mimetypes.guess_type('x.' + ext, strict=False)[0] == mime_type:
            return ext
        guess = mimetypes.guess_extension(mime_type, strict=False)
        if guess:
            return guess.lstrip('.')
    return ext or ''


def _split_ext(name):
    pos = name.rfind('.')
    if pos <= 0:
        return name, ''
    return name[:pos], name[pos + 1:]


def file_name_from_url(url, mime_type):
    """File name a downloaded page or file is saved under.

    basis: chrome/content/zotero/xpcom/attachments.js#_getFileNameFromURL --
    the URL's file name; without one, the last folder of the path, else the
    host (whose last label is kept as a suffix); the extension is replaced by
    the MIME type's primary extension when that differs.
    """
    parts = urllib.parse.urlsplit(url)
    path = parts.path or '/'
    directory, file_name = path.rsplit('/', 1)
    directory += '/'
    base, ext = _split_ext(file_name)
    new_ext = primary_extension(mime_type, ext)
    tld = None
    if not file_name:
        m = re.search(r'/([^/]+)/$', directory)
        if m:
            file_name = m.group(1)
        else:
            file_name = parts.hostname or ''
            base, tld = _split_ext(file_name)
            tld = tld or None
        base, ext = _split_ext(file_name)
    if new_ext and (not ext or ext != new_ext):
        ext = new_ext
    if tld and tld != ext:
        base = base + '.' + tld
    return base + ('.' + ext if ext else '')


# ---------------------------------------------------------------------------
# database backup
# ---------------------------------------------------------------------------

def backup_database(data_dir, suffix=None):
    """Copy zotero.sqlite to zotero.sqlite[.<suffix>].bak through a .tmp copy
    that must open; skipped when zotero.sqlite.is.corrupt exists.

    basis: chrome/content/zotero/xpcom/db.js#backupDatabase (called at shutdown
    and with the old version number before a user-data upgrade)
    """
    db = os.path.join(data_dir, 'zotero.sqlite')
    if os.path.exists(db + '.is.corrupt') or not os.path.exists(db):
        return False
    backup = db + '.' + ((suffix + '.') if suffix else '') + 'bak'
    tmp = db + '.tmp'
    if os.path.exists(tmp):
        os.remove(tmp)
    shutil.copyfile(db, tmp)
    try:
        conn = sqlite3.connect(tmp)
        conn.execute('PRAGMA schema_version').fetchone()
        conn.close()
    except sqlite3.DatabaseError:
        os.remove(tmp)
        return False
    if os.path.exists(backup):
        os.remove(backup)
    os.rename(tmp, backup)
    return True
