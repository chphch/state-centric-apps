"""Attachment (resource) computations and file effects of Joplin v2.8.6.

Standard library only. Resources are dicts with the stored columns of
joplin.resources; note_resources rows those of joplin.note_resources.
"""

import os
import shutil

from joplin_ids import new_item_id
from joplin_mime_types import from_file_extension, to_file_extension


def mime_from_extension(ext: str):
    """Return the MIME type of a file extension (without dot), or None.

    Basis: packages/lib/mime-utils.js#fromFileExtension over the app's table
    (library/joplin_mime_types.py, copied from packages/lib/mime-utils-types.js).
    """
    if not ext:
        return None
    return from_file_extension(ext)


def mime_from_filename(name: str):
    """Return the MIME type of a file name from its last extension, or None.

    Basis: packages/lib/mime-utils.js#fromFilename (name trimmed, split on '.',
    no extension -> null).
    """
    if not name:
        return None
    parts = name.strip().split('.')
    if len(parts) <= 1:
        return None
    return mime_from_extension(parts[-1])


def mime_to_extension(mime: str):
    """Return the file extension (without dot) of a MIME type, or None.

    The first 3-character extension of the type, else its first extension.

    Basis: packages/lib/mime-utils.js#toFileExtension (library/joplin_mime_types.py).
    """
    return to_file_extension(mime)


def file_extension(path: str) -> str:
    """Return the text after the last '.' of a path, '' when there is none.

    Basis: packages/lib/path-utils.ts#fileExtension (splits the whole path).
    """
    if not path:
        raise ValueError('Path is empty')
    parts = path.split('.')
    return parts[-1] if len(parts) > 1 else ''


def safe_file_extension(ext: str, max_length: int = 20) -> str:
    """Keep only ``a-zA-Z0-9`` characters of an extension, at most ``max_length``.

    Basis: packages/lib/path-utils.ts#safeFileExtension.
    """
    if not ext:
        return ''
    return ''.join(c for c in ext if c.isascii() and c.isalnum())[:max_length]


def sniff_image_type(path: str):
    """Detect a common image format from the first bytes of a file.

    Returns ``(extension, mime)`` or None. Used only when the file name gives
    no known MIME type.

    Basis: packages/lib/shim-init-node.js#createResourceFromPath (``read-chunk``
    of 64 bytes + ``image-type``); the main signatures of image-type are
    reproduced (jpg, png, gif, webp, tif, bmp, ico, psd).
    """
    with open(path, 'rb') as f:
        b = f.read(64)
    if b[:3] == b'\xff\xd8\xff':
        return ('jpg', 'image/jpeg')
    if b[:8] == b'\x89PNG\r\n\x1a\n':
        return ('png', 'image/png')
    if b[:3] == b'GIF':
        return ('gif', 'image/gif')
    if b[:4] == b'RIFF' and b[8:12] == b'WEBP':
        return ('webp', 'image/webp')
    if b[:4] in (b'II*\x00', b'MM\x00*'):
        return ('tif', 'image/tiff')
    if b[:2] == b'BM':
        return ('bmp', 'image/bmp')
    if b[:4] == b'\x00\x00\x01\x00':
        return ('ico', 'image/x-icon')
    if b[:4] == b'8BPS':
        return ('psd', 'image/vnd.adobe.photoshop')
    return None


def resource_from_file(path: str, props: dict = None, destination_id: str = None) -> dict:
    """Return the joplin.resources columns the app writes for a file.

    New attachment (``destination_id`` None): id = ``props['id']`` or a new id,
    the table defaults, ``title`` = file base name. Replacement
    (``destination_id`` given): only id, mime, file_extension, size (and title
    when given). ``mime`` from the file name, else the sniffed image type
    (which also sets the extension), else ``application/octet-stream``;
    ``file_extension`` = safe extension of the path; ``size`` = file size.
    Raises FileNotFoundError ("Cannot access") when the file is missing.
    Images are not downscaled (out of scope).

    Basis: packages/lib/shim-init-node.js#createResourceFromPath;
    packages/lib/models/Resource.ts#new (table defaults from
    packages/lib/JoplinDatabase.ts).
    """
    if not os.path.exists(path):
        raise FileNotFoundError('Cannot access %s' % path)
    props = props or {}
    is_update = bool(destination_id)
    if is_update:
        resource = {'id': destination_id}
    else:
        resource = {
            'id': props.get('id') or new_item_id(),
            'title': '', 'mime': '', 'filename': '', 'file_extension': '',
            'encryption_cipher_text': '', 'encryption_applied': 0,
            'encryption_blob_encrypted': 0, 'size': -1, 'is_shared': 0,
            'share_id': '', 'master_key_id': '',
        }
    resource['mime'] = mime_from_filename(path)
    if not is_update:
        resource['title'] = os.path.basename(path)
    ext = safe_file_extension(file_extension(path))
    if not resource['mime']:
        detected = sniff_image_type(path)
        if detected:
            ext, resource['mime'] = detected
        else:
            resource['mime'] = 'application/octet-stream'
    resource['file_extension'] = ext
    if 'title' in props:
        resource['title'] = props['title']
    resource['size'] = os.path.getsize(path)
    return resource


def resource_filename(resource: dict, encrypted_blob: bool = False) -> str:
    """Return the attachment's file name in the resources directory.

    ``<id>.<file_extension>``, or with the MIME type's extension when
    ``file_extension`` is '', or ``<id>`` alone; ``<id>.crypted`` for an
    encrypted blob.

    Basis: packages/lib/models/Resource.ts#filename, #fullPath.
    """
    ext = 'crypted' if encrypted_blob else resource.get('file_extension')
    if not ext:
        ext = (mime_to_extension(resource['mime']) or '') if resource.get('mime') else ''
    return resource['id'] + ('.' + ext if ext else '')


def copy_file_to_resources(src_path: str, resource_dir: str, resource: dict) -> int:
    """Copy a file into the resources directory under the attachment's file name
    (overwriting), and return the copied size in bytes (effect outside the app).

    Basis: packages/lib/shim-init-node.js#createResourceFromPath
    (``fs.copy(filePath, targetPath, { overwrite: true })``, then ``stat`` for
    ``size``); packages/lib/models/Resource.ts#updateResourceBlobContent,
    #duplicateResource.
    """
    os.makedirs(resource_dir, exist_ok=True)
    target = os.path.join(resource_dir, resource_filename(resource))
    shutil.copyfile(src_path, target)
    return os.path.getsize(target)


def remove_resource_file(resource_dir: str, resource: dict) -> None:
    """Delete the attachment's file; a missing file is not an error (effect outside the app).

    Basis: packages/lib/models/Resource.ts#batchDelete
    (``fsDriver().remove(Resource.fullPath(resource))``).
    """
    try:
        os.remove(os.path.join(resource_dir, resource_filename(resource)))
    except FileNotFoundError:
        pass


def set_associated_resources(existing_rows: list, note_id: str, resource_ids: list, now_ms: int) -> list:
    """Compute the joplin.note_resources writes for a note's current links.

    ``existing_rows``: the note's rows (``id``, ``resource_id``), in id order;
    ``resource_ids``: the attachment ids the body links. Returns operations:
    ``('update', row_id, {'last_seen_time': now, 'is_associated': 1})`` for a
    still-linked row, ``('update', row_id, {'is_associated': 0})`` for a row no
    longer linked, ``('insert', {note_id, resource_id, is_associated: 1,
    last_seen_time: now})`` for each new link.
    When two rows exist for the same attachment, the second removal from the
    pending list removes its last element, as JavaScript ``splice(-1, 1)`` does.

    Basis: packages/lib/models/NoteResource.ts#setAssociatedResources;
    packages/lib/services/ResourceService.ts#setAssociatedResources.
    """
    not_processed = list(resource_ids)
    ops = []
    for row in existing_rows:
        if row['resource_id'] in resource_ids:
            ops.append(('update', row['id'], {'last_seen_time': now_ms, 'is_associated': 1}))
            try:
                idx = not_processed.index(row['resource_id'])
            except ValueError:
                idx = -1
            if not_processed:
                del not_processed[idx]
        else:
            ops.append(('update', row['id'], {'is_associated': 0}))
    for rid in not_processed:
        ops.append(('insert', {'note_id': note_id, 'resource_id': rid,
                               'is_associated': 1, 'last_seen_time': now_ms}))
    return ops


def orphan_resource_ids(note_resources: list, now_ms: int, expiry_ms: int) -> list:
    """Return the attachments to delete as orphans.

    Rows are grouped by ``resource_id``; a group qualifies when the sum of
    ``is_associated`` is ≤ 0 and its ``last_seen_time`` is non-zero and older
    than now - ``expiry_ms``. The SQL takes ``last_seen_time`` as a bare column;
    SQLite then reads it from the last row of the group in scan order (index on
    resource_id, then rowid), which is reproduced here with the row of highest
    ``id`` (question Q1). The caller still keeps attachments whose id is found
    in a note body (the app searches for the id and re-indexes that note).

    Basis: packages/lib/models/NoteResource.ts#orphanResources;
    packages/lib/services/ResourceService.ts#deleteOrphanResources (expiry =
    setting ``revisionService.ttlDays`` days).
    """
    cutoff = now_ms - expiry_ms
    groups = {}
    for row in note_resources:
        groups.setdefault(row['resource_id'], []).append(row)
    out = []
    for rid, rows in groups.items():
        if sum(int(r.get('is_associated') or 0) for r in rows) > 0:
            continue
        last = max(rows, key=lambda r: r.get('id') or 0)
        lst = last.get('last_seen_time') or 0
        if lst < cutoff and lst != 0:
            out.append(rid)
    return out


def orphaned_resource_rows(resource_ids: list, note_resource_resource_ids: set, synced_ids: set, now_ms: int) -> list:
    """Rows inserted for attachments that have no joplin.note_resources row.

    ``('', id, 0, 0)`` when the attachment has a joplin.sync_items row (synced
    once), else ``('', id, 0, now)``.

    Basis: packages/lib/models/NoteResource.ts#addOrphanedResources;
    packages/lib/models/BaseItem.ts#itemHasBeenSynced.
    """
    out = []
    for rid in resource_ids:
        if rid in note_resource_resource_ids:
            continue
        out.append({'note_id': '', 'resource_id': rid, 'is_associated': 0,
                    'last_seen_time': 0 if rid in synced_ids else now_ms})
    return out
