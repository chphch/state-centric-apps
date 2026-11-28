"""Uploaded files in wger 2.7: image checks, image dimensions, the EXIF date of a
progress photo, and probing exercise videos (an effect outside the app: it runs
ffprobe).
"""

import datetime
import json
import shutil
import struct
import subprocess

MAX_IMAGE_MB = 20
MAX_VIDEO_MB = 100
VIDEO_TYPES = ('video/mp4', 'video/webm', 'video/ogg')


def image_format(data: bytes) -> str | None:
    """'jpeg', 'png', 'webp', 'avif' or another detected kind, from magic bytes."""
    if data[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data[4:8] == b'ftyp' and data[8:12] in (b'avif', b'avis'):
        return 'avif'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    return None


def _animated(data: bytes, fmt: str) -> bool:
    if fmt == 'webp':
        return data[12:16] == b'VP8X' and bool(data[20] & 0x02) or b'ANIM' in data[:4096]
    if fmt == 'avif':
        return data[8:12] == b'avis'
    return False


def image_error(data: bytes) -> str | None:
    """Rules gallery_image.R1 / exercises_exerciseimage.R2: at most 20 MB, a
    readable JPEG, PNG, WebP or AVIF, and a WebP/AVIF must not be animated.
    Returns the refusal or None. Basis: wger/utils/images.py#validate_image_static_no_animation."""
    if len(data) > 1024 * 1024 * MAX_IMAGE_MB:
        return f'The maximum image file size is {MAX_IMAGE_MB}MB.'
    fmt = image_format(data)
    if fmt is None:
        return 'File is not a valid image.'
    if fmt not in ('jpeg', 'png', 'webp', 'avif'):
        return 'File type is not supported. Allowed formats: jpeg, jpg, png, webp, avif.'
    if _animated(data, fmt):
        return 'Animated images are not supported.'
    return None


def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG, JPEG or WebP, None when not found; stored in the
    width/height columns. Basis: wger/gallery/models/image.py#Image.image (height_field, width_field)."""
    fmt = image_format(data)
    if fmt == 'png':
        return struct.unpack('>II', data[16:24])
    if fmt == 'jpeg':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            length = struct.unpack('>H', data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack('>HH', data[i + 5:i + 9])
                return w, h
            i += 2 + length
        return None
    if fmt == 'webp':
        chunk = data[12:16]
        if chunk == b'VP8X':
            return (int.from_bytes(data[24:27], 'little') + 1, int.from_bytes(data[27:30], 'little') + 1)
        if chunk == b'VP8 ':
            w, h = struct.unpack('<HH', data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b'VP8L':
            b = int.from_bytes(data[21:25], 'little')
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    return None


def exif_original_date(data: bytes) -> datetime.date | None:
    """The EXIF DateTimeOriginal (tag 36867, 'YYYY:MM:DD HH:MM:SS') of a JPEG as a
    date, None when absent or unreadable. Used for a gallery upload without date.
    Basis: wger/gallery/forms.py#ImageForm._get_exif_date."""
    try:
        start = data.find(b'Exif\x00\x00')
        if start < 0:
            return None
        tiff = data[start + 6:]
        endian = '<' if tiff[:2] == b'II' else '>'

        def ifd_entries(offset):
            count = struct.unpack(endian + 'H', tiff[offset:offset + 2])[0]
            for n in range(count):
                e = offset + 2 + 12 * n
                yield struct.unpack(endian + 'HHII', tiff[e:e + 12])

        ifd0 = struct.unpack(endian + 'I', tiff[4:8])[0]
        exif_ifd = None
        for tag, _typ, _cnt, val in ifd_entries(ifd0):
            if tag == 0x8769:
                exif_ifd = val
        if exif_ifd is None:
            return None
        for tag, _typ, cnt, val in ifd_entries(exif_ifd):
            if tag == 36867:
                raw = tiff[val:val + cnt].rstrip(b'\x00').decode()
                return datetime.datetime.strptime(raw, '%Y:%m:%d %H:%M:%S').date()
    except Exception:
        return None
    return None


def gallery_date(given: datetime.date | None, new_file: bytes | None,
                 today: datetime.date) -> datetime.date:
    """The date the web form stores: the given one, else the EXIF date of a newly
    uploaded file, else today. Basis: wger/gallery/forms.py#ImageForm.save."""
    if given:
        return given
    if new_file is not None:
        return exif_original_date(new_file) or today
    return today


def probe_video(path: str) -> dict | None:
    """Run ffprobe on a video file; None when ffprobe is missing, the file does
    not probe as media. Otherwise size, duration, width, height, codec,
    codec_long of the first video stream. Called by the app when a video is
    added. Basis: wger/exercises/models/video.py#ExerciseVideo.save; #validate_video."""
    if shutil.which('ffprobe') is None:
        return None
    try:
        out = subprocess.run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format',
                              '-show_streams', path], capture_output=True, check=True, timeout=60)
        info = json.loads(out.stdout)
    except (subprocess.SubprocessError, ValueError):
        return {'error': 'File is not a valid video'}
    meta = {'size': int(info['format'].get('size', 0)),
            'duration': info['format'].get('duration', '0'),
            'width': 0, 'height': 0, 'codec': '', 'codec_long': ''}
    for stream in info.get('streams', []):
        if stream.get('codec_type') == 'video':
            meta.update(width=stream['width'], height=stream['height'],
                        codec=stream['codec_name'], codec_long=stream['codec_long_name'])
    return meta


def video_error(size: int, content_type: str, probe: dict | None) -> str | None:
    """Rule exercises_exercisevideo.R2 for a new upload: at most 100 MB, type
    mp4/webm/ogg, and a successful probe when ffprobe exists (``probe`` None
    means no ffprobe). Basis: wger/exercises/models/video.py#validate_video."""
    if size > 1024 * 1024 * MAX_VIDEO_MB:
        return f'Maximum file size is {MAX_VIDEO_MB}MB.'
    if content_type not in VIDEO_TYPES:
        return 'File type is not supported'
    if probe is not None and 'error' in probe:
        return probe['error']
    return None
