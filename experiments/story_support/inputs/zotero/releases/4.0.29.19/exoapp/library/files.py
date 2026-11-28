"""Effects on attachment files of Zotero 4.0.29.19 (data directory
storage/<itemKey>/ and linked files).

Standard library only. A Mozilla "persistent descriptor" is taken to be the
absolute path.
"""

import hashlib
import os
import shutil
import time

try:
    from . import text as _text
except ImportError:  # pragma: no cover - flat import
    import text as _text

IMPORTED_FILE, IMPORTED_URL, LINKED_FILE, LINKED_URL = 0, 1, 2, 3
STORAGE_PREFIX = "storage:"
BASE_PATH_PLACEHOLDER = "attachments:"


def storage_dir(data_dir, item_key):
    """<data dir>/storage/<itemKey>.

    basis: chrome/content/zotero/xpcom/attachments.js#getStorageDirectory
    """
    return os.path.join(data_dir, "storage", item_key)


def attachment_path(file_path, link_mode):
    """itemAttachments.path for a file: 'storage:<name>' for imported files
    and snapshots, the absolute path for linked files.

    basis: chrome/content/zotero/xpcom/attachments.js#getPath
    """
    if link_mode in (IMPORTED_FILE, IMPORTED_URL):
        return STORAGE_PREFIX + os.path.basename(file_path)
    return os.path.abspath(file_path)


def path_to_store(path, link_mode, save_relative, base_path):
    """Path written on save: for linked files, 'attachments:<relative>' when
    pref saveRelativeAttachmentPath is on and the file is inside the existing
    base directory (pref baseAttachmentPath); with the pref off an
    'attachments:' path is resolved to absolute; other modes unchanged.

    basis: chrome/content/zotero/xpcom/data/item.js#save (LINK_MODE_LINKED_FILE);
    chrome/content/zotero/xpcom/attachments.js#getBaseDirectoryRelativePath, #resolveRelativePath
    """
    if link_mode != LINKED_FILE or not path:
        return path
    if save_relative:
        if path.startswith(BASE_PATH_PLACEHOLDER) or not base_path or not os.path.isdir(base_path):
            return path
        base, full = os.path.abspath(base_path), os.path.abspath(path)
        if os.path.commonpath([base, full]) == base and full != base:
            return BASE_PATH_PLACEHOLDER + os.path.relpath(full, base).replace(os.sep, "/")
        return path
    resolved = resolve_relative_path(path, base_path)
    return resolved if resolved else path


def resolve_relative_path(path, base_path):
    """Absolute path for an 'attachments:' path, or None.

    basis: chrome/content/zotero/xpcom/attachments.js#resolveRelativePath
    """
    if not path.startswith(BASE_PATH_PLACEHOLDER) or not base_path:
        return None
    return os.path.join(base_path, *path[len(BASE_PATH_PLACEHOLDER):].split("/"))


def attachment_file(data_dir, item_key, link_mode, path, base_path, is_windows=False):
    """The file of an attachment, or None (linked URL, empty path, '.zotero*'
    name, unresolved relative path, missing file).

    basis: chrome/content/zotero/xpcom/data/item.js#getFile, attachmentPath getter
    """
    if link_mode == LINKED_URL or not path or path.startswith(".zotero"):
        return None
    if link_mode in (IMPORTED_FILE, IMPORTED_URL):
        if STORAGE_PREFIX in path:
            name = path[8:]
            if is_windows or "/" in name:
                name = _text.get_valid_file_name(name, True)
            if name.startswith(".zotero"):
                return None
            f = os.path.join(storage_dir(data_dir, item_key), name)
        else:
            f = path
    elif link_mode == LINKED_FILE and path.startswith(BASE_PATH_PLACEHOLDER):
        f = resolve_relative_path(path, base_path)
        if not f:
            return None
    else:
        f = path
    return f if os.path.exists(f) else None


def delete_storage_dir(data_dir, item_key, link_mode):
    """Remove storage/<key> when an attachment item is erased (not for
    linked URLs). Errors are ignored as in the app.

    basis: chrome/content/zotero/xpcom/data/item.js#erase
    """
    if link_mode == LINKED_URL:
        return
    d = storage_dir(data_dir, item_key)
    try:
        if os.path.exists(d):
            shutil.rmtree(d)
    except OSError:
        pass


def _unique(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists("%s-%d%s" % (base, n, ext)):
        n += 1
    return "%s-%d%s" % (base, n, ext)


def import_file(data_dir, item_key, src_path):
    """Copy a file into a new imported-file attachment's folder under a valid,
    unique name; returns the itemAttachments.path to store.

    basis: chrome/content/zotero/xpcom/attachments.js#importFromFile, #createDirectoryForItem;
    chrome/content/zotero/xpcom/file.js#copyToUnique
    """
    if not os.path.isfile(src_path):
        raise ValueError("'%s' must be a file" % os.path.basename(src_path))
    if src_path.endswith(".lnk"):
        raise ValueError("Cannot add Windows shortcut")
    d = storage_dir(data_dir, item_key)
    os.makedirs(d, exist_ok=True)
    dest = _unique(os.path.join(d, _text.get_valid_file_name(os.path.basename(src_path))))
    shutil.copy2(src_path, dest)
    return attachment_path(dest, IMPORTED_FILE)


def rename_attachment_file(file_path, new_name, overwrite=False):
    """Rename an attachment's file in place. Returns the new path, the same
    path when nothing changes, -1 when another file has the name and
    `overwrite` is false, -2 on error. Sets the file's mtime to now; the
    caller then stores the new path, sets storageHash NULL and syncState 0.

    basis: chrome/content/zotero/xpcom/data/item.js#renameAttachmentFile
    """
    orig = os.path.getmtime(file_path)
    try:
        new_name = _text.get_valid_file_name(new_name)
        dest = os.path.join(os.path.dirname(file_path), new_name)
        if os.path.basename(file_path) == new_name:
            return file_path
        if os.path.basename(file_path).lower() != new_name.lower() and not overwrite and os.path.exists(dest):
            return -1
        now = time.time()
        os.utime(file_path, (now, now))
        os.replace(file_path, dest)
        return dest
    except OSError:
        try:
            os.utime(file_path, (orig, orig))
        except OSError:
            pass
        return -2


def md5_file(path):
    """Hex MD5 of a file (compared with itemAttachments.storageHash).

    basis: chrome/content/zotero/xpcom/utilities_internal.js "md5"; xpcom/data/item.js attachmentHash
    """
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def mod_time_ms(path):
    """File mtime in ms, at least 1 (compared with storageModTime).

    basis: chrome/content/zotero/xpcom/data/item.js attachmentModificationTime
    """
    ms = int(os.path.getmtime(path) * 1000)
    return ms if ms >= 1 else 1
