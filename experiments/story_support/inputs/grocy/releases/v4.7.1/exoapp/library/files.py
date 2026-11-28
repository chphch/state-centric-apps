"""Stored files of Grocy v4.7.1 (data/storage/<group>/<file>).

Standard library only.
"""

import os

from text import is_valid_file_name

GROUPS = ('equipmentmanuals', 'recipepictures', 'productpictures', 'userfiles', 'userpictures')

_IMAGE_MAGIC = (b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'BM',
                b'II*\x00', b'MM\x00*', b'\x00\x00\x01\x00')


def _is_image(path):
    """Rough stand-in for PHP getimagesize() !== false (PNG, JPEG, GIF, BMP, TIFF, ICO, WebP)."""
    with open(path, 'rb') as f:
        head = f.read(16)
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return True
    return any(head.startswith(m) for m in _IMAGE_MAGIC)


def file_path(root, group, file_name):
    """Path of a stored file; the group folder is created when missing.

    Basis: services/FilesService.php#GetFilePath (root = data/storage, or
    data/storage/<locale> in demo/prerelease mode).
    """
    folder = os.path.join(root, group)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, file_name)


def store_file(root, group, file_name, data):
    """Upload: refused (ValueError) for an unknown group or invalid name, and
    (FileExistsError) when the file already exists; never overwrites.

    Basis: controllers/Api/FilesApiController.php#UploadFile (fopen mode 'xb').
    """
    if group not in GROUPS:
        raise ValueError('Invalid file group')
    if not is_valid_file_name(file_name):
        raise ValueError('Invalid filename')
    with open(file_path(root, group, file_name), 'xb') as f:
        f.write(data)


def delete_file(root, group, file_name):
    """Delete a stored file; for an image also every '<name without ext>__downscaledto*'
    copy in the group; a missing file is not an error.

    Basis: services/FilesService.php#DeleteFile; controllers/Api/FilesApiController.php#DeleteFile.
    """
    if group not in GROUPS:
        raise ValueError('Invalid file group')
    if not is_valid_file_name(file_name):
        raise ValueError('Invalid filename')
    path = file_path(root, group, file_name)
    if not os.path.exists(path):
        return
    if _is_image(path):
        stem = os.path.splitext(file_name)[0]
        for other in os.listdir(os.path.join(root, group)):
            if other.startswith(stem + '__downscaledto'):
                os.unlink(os.path.join(root, group, other))
    os.unlink(path)


def downscaled_file_name(file_name, height=None, width=None):
    """Name of the display copy of a picture: '<stem>__downscaledto<H|auto>x<W|auto>.<ext>'.

    The app creates it with an image library and serves the original when that fails;
    the standard library cannot resize, so callers serve the original (Q20).
    Basis: services/FilesService.php#DownscaleImage.
    """
    stem, ext = os.path.splitext(file_name)
    return f"{stem}__downscaledto{height if height else 'auto'}x{width if width else 'auto'}{ext}"
