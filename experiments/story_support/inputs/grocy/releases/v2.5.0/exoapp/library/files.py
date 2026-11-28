"""Uploaded files of Grocy v2.5.0 (data/storage/<group>/<file name>)."""

import base64
import os
import random as _random
import re

_VALID_NAME = re.compile(r"^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$")
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def is_valid_file_name(name):
    """IsValidFileName(): no / ? * ; : { } \\ and at least one '.' with text on both sides.

    Basis: helpers/extensions.php#IsValidFileName.
    """
    return isinstance(name, str) and _VALID_NAME.match(name) is not None


def decode_file_name(url_segment):
    """The file name of a /api/files/{group}/{fileName} URL: base64 of the name (PHP base64_decode, lenient).

    Raises ValueError('Invalid filename') when the decoded name is not valid.
    Basis: controllers/FilesApiController.php#UploadFile, #ServeFile, #DeleteFile.
    """
    cleaned = re.sub(r"[^A-Za-z0-9+/]", "", url_segment)
    try:
        name = base64.b64decode(cleaned + "=" * (-len(cleaned) % 4)).decode("utf-8", "surrogateescape")
    except Exception:
        name = ""
    if not is_valid_file_name(name):
        raise ValueError("Invalid filename")
    return name


def file_path(data_path, group, name):
    """Where a file lives: <data path>/storage/<group>/<name> (the group folder is created on first use).

    Basis: services/FilesService.php#GetFilePath.
    """
    return os.path.join(data_path, "storage", group, name)


def save_file(data_path, group, name, content):
    """PUT /api/files/{group}/{name}: write (or overwrite) the file with the request body.

    Basis: controllers/FilesApiController.php#UploadFile.
    """
    path = file_path(data_path, group, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(content)
    return path


def delete_file(data_path, group, name):
    """DELETE /api/files/{group}/{name}: remove the file when it exists (no error when it does not).

    Basis: controllers/FilesApiController.php#DeleteFile.
    """
    path = file_path(data_path, group, name)
    if os.path.exists(path):
        os.unlink(path)


def downscaled_file_name(name, best_fit_height=None, best_fit_width=None):
    """Name of the resized copy: <name without extension>__downscaledto<H or auto>x<W or auto>.<extension>.

    Basis: services/FilesService.php#DownscaleImage.
    """
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    return "%s__downscaledto%sx%s.%s" % (stem, best_fit_height or "auto", best_fit_width or "auto", ext)


def downscale_image(data_path, group, name, best_fit_height=None, best_fit_width=None):
    """Serve-as-picture: the path of the file to send.

    The app resizes with the PHP gd extension (Gumlet ImageResize) and caches the copy under
    downscaled_file_name(); when gd is missing or resizing fails it sends the original. The
    standard library cannot resize images, so this returns what the app returns without gd:
    an existing resized copy when there is one, else the original path.
    Note the app's own check `$bestFitHeight !== null && $bestFitHeight !== null` resizes to best
    fit whenever a height is given.
    Basis: services/FilesService.php#DownscaleImage; controllers/FilesApiController.php#ServeFile.
    """
    copy = file_path(data_path, group, downscaled_file_name(name, best_fit_height, best_fit_width))
    if os.path.exists(copy):
        return copy
    return file_path(data_path, group, name)


def upload_file_name(original_name, rng=_random):
    """The name the edit screens give an uploaded picture or manual: two random base-36 runs + the original name.

    Basis: public/viewjs/productform.js; public/viewjs/recipeform.js; public/viewjs/equipmentform.js
    (Math.random().toString(36).substring(2, 100) twice).
    """
    def run():
        return "".join(rng.choice(_B36) for _ in range(rng.randint(10, 12)))
    return run() + run() + original_name
