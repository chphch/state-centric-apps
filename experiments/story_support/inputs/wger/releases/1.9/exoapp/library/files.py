"""Media files of wger 1.9: exercise images and gym member documents.

Basis: app/wger/exercises/models.py#exercise_image_upload_dir,
app/wger/gym/models.py#gym_document_upload_dir, app/wger/exercises/signals.py,
app/wger/gym/signals.py, app/wger/settings_global.py#THUMBNAIL_ALIASES.
Files live under the installation's MEDIA_ROOT (or the S3 bucket when USE_S3).
"""
import os
import uuid

THUMBNAIL_ALIASES = {
    'micro': {'size': (30, 30)},
    'micro_cropped': {'size': (30, 30), 'crop': 'smart'},
    'thumbnail': {'size': (80, 80)},
    'thumbnail_cropped': {'size': (80, 80), 'crop': 'smart'},
    'small': {'size': (200, 200)},
    'small_cropped': {'size': (200, 200), 'crop': 'smart'},
    'medium': {'size': (400, 400)},
    'medium_cropped': {'size': (400, 400), 'crop': 'smart'},
    'large': {'size': (800, 800), 'quality': 90},
    'large_cropped': {'size': (800, 800), 'crop': 'smart', 'quality': 90},
}


def exercise_image_path(exercise_id, filename):
    """Storage path of an uploaded exercise image.

    Returns 'exercise-images/<exercise_id>/<filename>' (the storage adds a
    random suffix when the name is taken). Basis: exercise_image_upload_dir.
    Called by the app when exercises_exerciseimage.image is written.
    """
    return 'exercise-images/{0}/{1}'.format(exercise_id, filename)


def document_path(gym_id, member_id):
    """Storage path of a gym member document.

    gym_id: the member's core_userprofile.gym_id; member_id: auth_user.id.
    Returns 'gym/documents/<gym_id>/<member_id>/<uuid4>' (the original file
    name is kept in gym_userdocument.original_name). Basis:
    gym_document_upload_dir. Called by the app.
    """
    return 'gym/documents/{0}/{1}/{2}'.format(gym_id, member_id, uuid.uuid4())


def store_file(media_root, path, data):
    """Write uploaded bytes under the media root; returns the stored path.

    When the path exists, '_<7 random chars>' is added before the extension,
    like Django's storage. Basis: FileField/ImageField save. Called by the app.
    """
    full = os.path.join(media_root, path)
    base, ext = os.path.splitext(full)
    while os.path.exists(full):
        full = '{0}_{1}{2}'.format(base, uuid.uuid4().hex[:7], ext)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'wb') as f:
        f.write(data)
    return os.path.relpath(full, media_root)


def delete_file(media_root, path):
    """Delete a stored file and, for images, its thumbnails.

    Basis: delete_exercise_image_on_delete (file + thumbnails),
    delete_exercise_image_on_update (file + thumbnails of the new value
    when an image's file is replaced; the old file is kept),
    delete_user_document_on_delete (file). Called by the app.
    """
    full = os.path.join(media_root, path)
    if os.path.exists(full):
        os.remove(full)
    for target in thumbnail_targets(path):
        t = os.path.join(media_root, target['path'])
        if os.path.exists(t):
            os.remove(t)


def thumbnail_targets(path):
    """The thumbnails the app makes for an exercise image.

    Returns one dict per alias {'alias', 'size', 'crop', 'quality', 'path'}
    with the easy-thumbnails file name '<path>.<w>x<h>_q<quality>[_crop-smart].<ext>'.
    The pixel work (resize, smart crop) is done by an image library outside
    the standard library, as the app's easy-thumbnails/Pillow does; the search
    shows 'micro_cropped', the REST API lists all.
    Basis: THUMBNAIL_ALIASES, saved_file.connect(generate_aliases).
    Called by the app.
    """
    ext = os.path.splitext(path)[1].lstrip('.').lower() or 'jpg'
    out = []
    for alias, spec in THUMBNAIL_ALIASES.items():
        w, h = spec['size']
        q = spec.get('quality', 85)
        name = '{0}.{1}x{2}_q{3}{4}.{5}'.format(path, w, h, q,
                                                '_crop-smart' if spec.get('crop') else '', ext)
        out.append({'alias': alias, 'size': (w, h), 'crop': spec.get('crop'),
                    'quality': q, 'path': name})
    return out


def is_supported_image(data):
    """Check of exercises_exerciseimage.R1: the bytes are an image file.

    Returns True for PNG, JPEG, GIF, BMP, TIFF and WebP signatures (formats
    Pillow opens; the form's help text names only PNG and JPEG).
    Basis: ImageField validation (Pillow). Called by the app.
    """
    sigs = (b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'BM',
            b'II*\x00', b'MM\x00*')
    if any(data.startswith(s) for s in sigs):
        return True
    return data[:4] == b'RIFF' and data[8:12] == b'WEBP'
