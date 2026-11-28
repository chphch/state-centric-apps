"""Uploaded files of Grocy v2.1.0 (commit e69346089472): grocy.files on disk.

Files live at <data path>/storage/<group>/<file name>. The URL carries the
file name base64-encoded. Standard library only. Paths in the docstrings are
relative to the app repository.
"""

import base64
import binascii
import mimetypes
import os
import random
import re

_VALID_NAME = re.compile(r'^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$')


def is_valid_file_name(file_name: str) -> bool:
    """Whether the app accepts a (decoded) file name.

    PHP preg_match('=^[^/?*;:{}\\\\]+\\.[^/?*;:{}\\\\]+$=', name): a dot with at
    least one character before and after it, and none of / ? * ; : { } \\
    anywhere. As in PCRE without the D flag, `$` also matches before a final
    newline.
    basis: helpers/extensions.php#IsValidFileName.
    """
    return isinstance(file_name, str) and _VALID_NAME.match(file_name) is not None


def decode_file_name(encoded: str) -> str:
    """PHP base64_decode (non-strict) of the URL's file name.

    Characters outside the base64 alphabet are skipped and missing padding
    is tolerated, as PHP does; the bytes are read as UTF-8 (undecodable bytes
    kept as surrogates). An undecodable value gives '' (PHP's false), which
    is_valid_file_name refuses.
    basis: controllers/FilesApiController.php#UploadFile.
    """
    cleaned = re.sub(r'[^A-Za-z0-9+/]', '', encoded or '')
    cleaned += '=' * (-len(cleaned) % 4)
    try:
        raw = base64.b64decode(cleaned)
    except (binascii.Error, ValueError):
        return ''
    return raw.decode('utf-8', errors='surrogateescape')


def file_path(data_path: str, group: str, file_name: str) -> str:
    """The file's path, creating data/storage and the group folder when missing.

    The group is not checked (any text, as in the app).
    basis: services/FilesService.php#__construct; services/FilesService.php#GetFilePath.
    """
    storage = os.path.join(data_path, 'storage')
    if not os.path.exists(storage):
        os.mkdir(storage)
    group_path = os.path.join(storage, group)
    if not os.path.exists(group_path):
        os.mkdir(group_path)
    return os.path.join(group_path, file_name)


def upload_file(data_path: str, group: str, encoded_name: str, data: bytes) -> None:
    """PUT /api/files/{group}/{base64 name}: write data as the file (files.C1).

    ValueError('Invalid filename') when the decoded name is not valid; an
    existing file of that group and name is replaced.
    basis: controllers/FilesApiController.php#UploadFile.
    """
    name = decode_file_name(encoded_name)
    if not is_valid_file_name(name):
        raise ValueError('Invalid filename')
    with open(file_path(data_path, group, name), 'wb') as f:
        f.write(data)


def serve_file(data_path: str, group: str, encoded_name: str) -> tuple:
    """GET /api/files/{group}/{base64 name}: (bytes, content type, Content-Disposition).

    ValueError('Invalid filename') for an invalid name, FileNotFoundError
    ('File not found', answered as 404) for a missing file. The app takes the
    content type from PHP mime_content_type, which reads the content; this
    guesses from the extension (application/octet-stream when unknown).
    basis: controllers/FilesApiController.php#ServeFile.
    """
    name = decode_file_name(encoded_name)
    if not is_valid_file_name(name):
        raise ValueError('Invalid filename')
    path = file_path(data_path, group, name)
    if not os.path.exists(path):
        raise FileNotFoundError('File not found')
    with open(path, 'rb') as f:
        content = f.read()
    mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    return content, mime, 'inline; filename="%s"' % name


def delete_file(data_path: str, group: str, encoded_name: str) -> None:
    """DELETE /api/files/{group}/{base64 name}: remove the file if it exists (files.C2).

    ValueError('Invalid filename') for an invalid name; a missing file is
    not an error.
    basis: controllers/FilesApiController.php#DeleteFile.
    """
    name = decode_file_name(encoded_name)
    if not is_valid_file_name(name):
        raise ValueError('Invalid filename')
    path = file_path(data_path, group, name)
    if os.path.exists(path):
        os.remove(path)


def _js_random_base36(rnd) -> str:
    """`Math.random().toString(36).substring(2, 100)`: base36 digits of a random fraction."""
    fraction = rnd.random()
    digits = []
    for _ in range(11):
        fraction *= 36
        digit = int(fraction)
        digits.append('0123456789abcdefghijklmnopqrstuvwxyz'[digit])
        fraction -= digit
        if fraction == 0:
            break
    return ''.join(digits)


def picture_file_name(original_name: str, rnd=None) -> str:
    """The file name the forms give an uploaded picture or manual.

    Two random base36 strings (from Math.random) followed by the original
    file name, so uploads of the same file do not collide. Used for
    products.picture_file_name, recipes.picture_file_name and
    equipment.instruction_manual_file_name.
    basis: public/viewjs/productform.js; public/viewjs/recipeform.js; public/viewjs/equipmentform.js.
    """
    rnd = rnd or random.Random()
    return _js_random_base36(rnd) + _js_random_base36(rnd) + original_name
