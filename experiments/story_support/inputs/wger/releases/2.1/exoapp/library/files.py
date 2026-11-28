"""Media files of wger 2.1: upload paths, storing, deleting, image size, video checks.

Standard library only. Paths are relative to the media folder (MEDIA_ROOT),
as stored in wger.gallery_image.image, wger.exercises_exerciseimage.image and
wger.exercises_exercisevideo.video.
"""

import json
import os
import pathlib
import shutil
import struct
import subprocess
import uuid

MAX_VIDEO_MB = 100
VIDEO_TYPES = ('video/mp4', 'video/webm', 'video/ogg')

# easy-thumbnails aliases, wger/settings_global.py#THUMBNAIL_ALIASES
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


def gallery_upload_path(user_id, filename):
    """Return ``gallery/<user_id>/<uuid4><suffix of filename>``.

    Basis: ``wger/gallery/models/image.py#gallery_upload_dir``. Called by the app (gallery_image.C1).
    """
    return 'gallery/{0}/{1}{2}'.format(user_id, uuid.uuid4(), pathlib.Path(filename).suffix)


def exercise_image_upload_path(base_id, image_uuid, filename):
    """Return ``exercise-images/<base_id>/<image uuid><suffix>``.

    Basis: ``wger/exercises/models/image.py#exercise_image_upload_dir``. Called by the app.
    """
    return f'exercise-images/{base_id}/{image_uuid}{pathlib.Path(filename).suffix}'


def exercise_video_upload_path(base_id, video_uuid, filename):
    """Return ``exercise-video/<base_id>/<video uuid><suffix>``.

    Basis: ``wger/exercises/models/video.py#exercise_video_upload_dir``. Called by the app.
    """
    return f'exercise-video/{base_id}/{video_uuid}{pathlib.Path(filename).suffix}'


def store_file(media_root, path, data):
    """Write ``data`` at ``media_root/path`` and return the stored path.

    When the name is taken, Django's storage adds ``_<7 random chars>`` before
    the suffix; the same is done here. Basis: Django FileSystemStorage.save as
    used by the ImageField/FileField of the gallery and exercise media models.
    Called by the app.
    """
    target = pathlib.Path(media_root) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    while target.exists():
        stem = target.stem + '_' + uuid.uuid4().hex[:7]
        target = target.with_name(stem + target.suffix)
    target.write_bytes(data)
    return str(target.relative_to(media_root))


def delete_file(media_root, path):
    """Delete ``media_root/path`` when it exists; nothing otherwise.

    Basis: ``wger/gallery/models/image.py#auto_delete_file_on_delete`` and
    ``#auto_delete_file_on_change``; ``wger/exercises/signals.py`` (images with
    their thumbnails, videos). Called by the app.
    """
    target = pathlib.Path(media_root) / path
    if target.is_file():
        target.unlink()


def image_size(data):
    """Return (width, height) of a PNG, JPEG, GIF, BMP or WebP image, None when not an image.

    data: the file's bytes. The app stores width and height of gallery images
    from the file (ImageField width_field/height_field, via Pillow) and refuses
    files Pillow cannot open.
    Basis: ``wger/gallery/models/image.py#Image.image``; ``wger/exercises/models/image.py#ExerciseImage.image``.
    Called by the app and by SQL (rules gallery_image.R1, exercises_exerciseimage.R1).
    """
    if len(data) >= 24 and data[:8] == b'\x89PNG\r\n\x1a\n':
        w, h = struct.unpack('>II', data[16:24])
        return w, h
    if len(data) >= 10 and data[:6] in (b'GIF87a', b'GIF89a'):
        w, h = struct.unpack('<HH', data[6:10])
        return w, h
    if len(data) >= 26 and data[:2] == b'BM':
        w, h = struct.unpack('<ii', data[18:26])
        return abs(w), abs(h)
    if len(data) >= 30 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        chunk = data[12:16]
        if chunk == b'VP8 ':
            w, h = struct.unpack('<HH', data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b'VP8L':
            b = data[21:25]
            w = 1 + (((b[1] & 0x3F) << 8) | b[0])
            h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            return w, h
        if chunk == b'VP8X':
            w = 1 + int.from_bytes(data[24:27], 'little')
            h = 1 + int.from_bytes(data[27:30], 'little')
            return w, h
        return None
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack('>H', data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack('>HH', data[i + 5:i + 9])
                return w, h
            i += 2 + length
        return None
    return None


def make_thumbnails(media_root, path):
    """Return the thumbnail aliases to make for a new exercise image, as (alias, options).

    The app (easy-thumbnails, ``saved_file`` → ``generate_aliases``) writes one
    resized copy per alias of ``THUMBNAIL_ALIASES`` next to the image and
    deletes them with it. Resizing needs an image library outside the standard
    library, so this returns the work list for the caller's image tool.
    Basis: ``wger/exercises/signals.py``; ``wger/settings_global.py#THUMBNAIL_ALIASES``. Called by the app.
    """
    return sorted(THUMBNAIL_ALIASES.items())


def validate_video(size, content_type, new_upload=True, ffmpeg_installed=None, probe_ok=True):
    """Return the error messages for an exercise video upload; empty means accepted.

    size: file size in bytes (over 100 MB refused). content_type: the upload's
    content type; for a new upload it must be video/mp4, video/webm or
    video/ogg. new_upload: False when the existing file is kept (only the size
    is checked). ffmpeg_installed: whether ffprobe exists (default: looked up).
    probe_ok: whether ``probe_video`` could read the file.
    Basis: ``wger/exercises/models/video.py#validate_video``. Called by the app (exercises_exercisevideo.R1).
    """
    errors = []
    if size > 1024 * 1024 * MAX_VIDEO_MB:
        errors.append('Maximum file size is %sMB.' % MAX_VIDEO_MB)
    if not new_upload:
        return errors
    if content_type not in VIDEO_TYPES:
        errors.append('File type is not supported')
    if ffmpeg_installed is None:
        ffmpeg_installed = shutil.which('ffprobe') is not None
    if ffmpeg_installed and not probe_ok:
        errors.append('File is not a valid video')
    return errors


def probe_video(file_path):
    """Return the video's metadata, or None when ffprobe is not installed.

    Returns {'size', 'duration', 'width', 'height', 'codec', 'codec_long'} from
    the format and the first video stream (0/'' when absent); raises
    ValueError when ffprobe cannot read the file.
    Basis: ``wger/exercises/models/video.py#ExerciseVideo.save`` (ffmpeg.probe). Called by the app.
    """
    exe = shutil.which('ffprobe')
    if exe is None:
        return None
    proc = subprocess.run([exe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', file_path],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise ValueError('File is not a valid video')
    info = json.loads(proc.stdout)
    out = {'size': int(info['format'].get('size', 0)), 'duration': info['format'].get('duration', '0'),
           'width': 0, 'height': 0, 'codec': '', 'codec_long': ''}
    for stream in info.get('streams', []):
        if stream.get('codec_type') != 'video':
            continue
        out.update(width=stream.get('width', 0), height=stream.get('height', 0),
                   codec=stream.get('codec_name', ''), codec_long=stream.get('codec_long_name', ''))
    return out
