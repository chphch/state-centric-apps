"""Attachment files of Zotero 3.0.8 in the data directory (outside the database).

Imported attachments (linkMode 0 imported file, 1 imported URL/snapshot) keep their files in
<dataDir>/storage/<item key>/ and itemAttachments.path is 'storage:<file name>'. Linked files
(linkMode 2) keep an absolute path (the platform's persistent descriptor). Links (linkMode 3)
have no file.

Standard library only.
"""
import hashlib as _hashlib
import os as _os
import shutil as _shutil
import time as _time

try:
    from . import text as _text
except ImportError:
    import text as _text

LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL, LINK_MODE_LINKED_FILE, LINK_MODE_LINKED_URL = 0, 1, 2, 3
SYNC_STATE_TO_UPLOAD, SYNC_STATE_TO_DOWNLOAD, SYNC_STATE_IN_SYNC, SYNC_STATE_FORCE_UPLOAD, \
    SYNC_STATE_FORCE_DOWNLOAD = 0, 1, 2, 3, 4  # basis: xpcom/storage.js


def storage_dir(data_dir, item_key):
    """basis: xpcom/attachments.js#getStorageDirectory, #getStorageDirectoryByKey"""
    return _os.path.join(data_dir, "storage", item_key)


def attachment_path(file_path, link_mode):
    """Value of itemAttachments.path for a file: 'storage:<name>' for imported modes, the absolute
    path otherwise.

    basis: xpcom/attachments.js#getPath
    """
    if link_mode in (LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL):
        return "storage:" + _os.path.basename(file_path)
    return _os.path.abspath(file_path)


def attachment_file(data_dir, item_key, link_mode, path, check_exists=True):
    """File of an attachment, or None (links, empty path, missing file).

    basis: data/item.js#getFile
    """
    if link_mode == LINK_MODE_LINKED_URL or not path:
        return None
    if link_mode in (LINK_MODE_IMPORTED_FILE, LINK_MODE_IMPORTED_URL):
        if path.startswith("storage:"):
            f = _os.path.join(storage_dir(data_dir, item_key), path[8:])
        else:
            f = path  # deprecated absolute descriptor; the app rewrites it to 'storage:<name>' if it exists
    else:
        f = path
    if check_exists and not _os.path.exists(f):
        return None
    return f


def move_orphaned_directory(data_dir, item_key):
    """Before a new attachment directory is created: an empty (or only hidden files) existing
    directory is deleted; a non-empty one is moved to <dataDir>/orphaned-files/ under a unique name.

    basis: xpcom/attachments.js#_moveOrphanedDirectory
    """
    d = storage_dir(data_dir, item_key)
    if not _os.path.exists(d):
        return None
    if all(n.startswith(".") for n in _os.listdir(d)):
        _shutil.rmtree(d)
        return None
    orphaned = _os.path.join(data_dir, "orphaned-files")
    _os.makedirs(orphaned, exist_ok=True)
    target = _os.path.join(orphaned, item_key)
    n = 1
    while _os.path.exists(target):
        target = _os.path.join(orphaned, "%s-%d" % (item_key, n))
        n += 1
    _shutil.move(d, target)
    return target


def import_file(data_dir, item_key, source_path):
    """Copy a user's file into a new imported-file attachment's directory and return the stored path.

    The file name is URI-decoded when possible and passed through valid_file_name.
    basis: xpcom/attachments.js#importFromFile, #createDirectoryForItem
    """
    from urllib.parse import unquote
    name = _os.path.basename(source_path)
    try:
        name = unquote(name, errors="strict")
    except Exception:
        pass
    name = _text.valid_file_name(name)
    move_orphaned_directory(data_dir, item_key)
    d = storage_dir(data_dir, item_key)
    _os.makedirs(d, exist_ok=True)
    _shutil.copy2(source_path, _os.path.join(d, name))
    return attachment_path(_os.path.join(d, name), LINK_MODE_IMPORTED_FILE)


def delete_attachment_files(data_dir, item_key, link_mode):
    """When an attachment item is erased its storage directory is removed (all modes but links).

    basis: data/item.js#erase (Delete associated files)
    """
    if link_mode == LINK_MODE_LINKED_URL:
        return False
    d = storage_dir(data_dir, item_key)
    if _os.path.exists(d):
        _shutil.rmtree(d)
        return True
    return False


def rename_attachment_file(data_dir, item_key, link_mode, path, new_name, overwrite=False):
    """Rename an attachment's file. Returns (result, new_path): result True on success (also when
    the name is unchanged), -1 when another file has the target name, -2 on error, False when the
    file is missing. On success the file's modification time is set to now and the caller stores
    new_path in itemAttachments.path, storageHash NULL and syncState 0 (to upload).

    basis: data/item.js#renameAttachmentFile, #relinkAttachmentFile
    """
    f = attachment_file(data_dir, item_key, link_mode, path)
    if not f:
        return False, path
    try:
        new_name = _text.valid_file_name(new_name)
        dest = _os.path.join(_os.path.dirname(f), new_name)
        if _os.path.basename(f) == new_name:
            return True, path
        if _os.path.basename(f).lower() != new_name.lower():
            if overwrite and _os.path.exists(dest):
                _os.remove(dest)
            elif _os.path.exists(dest):
                return -1, path
        _os.rename(f, dest)
        now = _time.time()
        _os.utime(dest, (now, now))
        return True, attachment_path(dest, link_mode)
    except OSError:
        return -2, path


def file_modification_time_ms(file_path):
    """Attachment file mod time in ms; values < 1 read as 1. basis: data/item.js#attachmentModificationTime"""
    t = int(_os.path.getmtime(file_path) * 1000)
    return t if t >= 1 else 1


def file_md5(file_path):
    """MD5 hex of a file (32 chars), as stored in itemAttachments.storageHash after a file sync.

    basis: data/item.js#attachmentHash; xpcom/utilities_internal.js#md5
    """
    h = _hashlib.md5()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_valid_storage_hash(value):
    """basis: xpcom/storage.js#setSyncedHash"""
    return value is None or len(value) == 32


def clamp_storage_mod_time(mtime_ms):
    """basis: xpcom/storage.js#setSyncedModificationTime (negative -> 0)"""
    return 0 if mtime_ms < 0 else mtime_ms
