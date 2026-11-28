"""Attachment (resource) logic of Joplin v3.0.14 that the state schema cannot express.

Values are in their stored form: rows of joplin.resources /
joplin.resource_local_states as dicts.
"""

import mimetypes
import re

# Entries copied from packages/lib/mime-utils-types.js (same order inside each
# entry). The app's table has 770 entries; load_mime_table() reads the full
# table from that file when it is available.
_EMBEDDED_MIME_TABLE = [
    {'t': 'application/octet-stream', 'e': ['bin', 'dms', 'lrf', 'mar', 'so', 'dist', 'distz', 'pkg', 'bpk', 'dump', 'elc', 'deploy']},
    {'t': 'application/pdf', 'e': ['pdf']},
    {'t': 'application/zip', 'e': ['zip']},
    {'t': 'audio/mpeg', 'e': ['mpga', 'mp2', 'mp2a', 'mp3', 'm2a', 'm3a']},
    {'t': 'image/gif', 'e': ['gif']},
    {'t': 'image/jpeg', 'e': ['jpeg', 'jpg', 'jpe']},
    {'t': 'image/png', 'e': ['png']},
    {'t': 'image/svg+xml', 'e': ['svg', 'svgz']},
    {'t': 'image/webp', 'e': ['webp']},
    {'t': 'text/html', 'e': ['html', 'htm']},
    {'t': 'text/plain', 'e': ['txt', 'text', 'conf', 'def', 'list', 'log', 'in']},
    {'t': 'video/mp4', 'e': ['mp4', 'mp4v', 'mpg4']},
    {'t': 'text/markdown', 'e': ['md', 'markdown']},
    {'t': 'image/avif', 'e': ['avif']},
]

_mime_table = None

FETCH_STATUS_IDLE = 0
FETCH_STATUS_STARTED = 1
FETCH_STATUS_DONE = 2
FETCH_STATUS_ERROR = 3
IMAGE_MAX_DIMENSION = 1920


def load_mime_table(js_text: str) -> list:
    """Parse the app's ``mime-utils-types.js`` text into ``[{'t', 'e'}]`` and
    use it for the functions below.

    Basis: packages/lib/mime-utils-types.js (array literal plus ``push`` lines).
    """
    global _mime_table
    entries = []
    for m in re.finditer(r"\{\s*t:\s*'([^']+)',\s*e:\s*\[([^\]]*)\]\s*\}", js_text):
        exts = re.findall(r"'([^']*)'", m.group(2))
        entries.append({'t': m.group(1), 'e': exts})
    _mime_table = entries
    return entries


def _table():
    return _mime_table if _mime_table is not None else _EMBEDDED_MIME_TABLE


def mime_from_file_extension(ext: str):
    """MIME type of a file extension (case-insensitive), or None.

    Basis: packages/lib/mime-utils.ts#fromFileExtension. Without the app table
    (load_mime_table) unknown extensions fall back to Python's ``mimetypes``
    (see questions file, 7).
    """
    ext = (ext or '').lower()
    for t in _table():
        if ext in t['e']:
            return t['t']
    if _mime_table is None and ext:
        return mimetypes.types_map.get('.' + ext)
    return None


def mime_from_filename(name: str):
    """MIME type from the last ``.``-separated part of a file name, or None.

    Basis: packages/lib/mime-utils.ts#fromFilename (used by
    shim-init-node.ts#createResourceFromPath; the app then sniffs image types
    and otherwise stores ``application/octet-stream``).
    """
    if not name:
        return None
    parts = name.strip().split('.')
    if len(parts) <= 1:
        return None
    return mime_from_file_extension(parts[-1])


def mime_to_extension(mime: str):
    """First 3-letter extension of a MIME type (else its first one), or None.

    Basis: packages/lib/mime-utils.ts#toFileExtension.
    """
    mime = (mime or '').lower()
    for t in _table():
        if t['t'] == mime:
            for e in t['e']:
                if len(e) == 3:
                    return e
            return t['e'][0] if t['e'] else None
    if _mime_table is None:
        ext = mimetypes.guess_extension(mime)
        return ext[1:] if ext else None
    return None


def safe_file_extension(ext: str, max_length: int = 20) -> str:
    """File extension with every non-alphanumeric character removed, at most
    20 characters.

    Basis: packages/utils/path.ts#safeFileExtension.
    """
    if not ext:
        return ''
    return re.sub(r'[^a-zA-Z0-9]', '', ext)[:max_length]


def file_extension(path: str) -> str:
    """Text after the last ``.`` of a path, or ''.

    Basis: packages/utils/path.ts#fileExtension.
    """
    parts = path.split('.')
    return parts[-1] if len(parts) > 1 else ''


def resource_filename(resource: dict, encrypted_blob: bool = False) -> str:
    """Name of the attachment file in the resource folder: ``<id>.<ext>`` where
    ext is ``file_extension``, else the extension of ``mime``, else none;
    ``<id>.crypted`` for an encrypted blob.

    Basis: packages/lib/models/utils/resourceUtils.ts#resourceFilename.
    """
    ext = 'crypted' if encrypted_blob else resource.get('file_extension')
    if not ext:
        ext = mime_to_extension(resource['mime']) if resource.get('mime') else ''
    return resource['id'] + (f'.{ext}' if ext else '')


def resource_full_path(resource: dict, resource_dir: str, encrypted_blob: bool = False) -> str:
    """Absolute path of the attachment file: ``<resourceDir>/<filename>``.

    Basis: packages/lib/models/utils/resourceUtils.ts#resourceFullPath.
    """
    return f'{resource_dir}/{resource_filename(resource, encrypted_blob)}'


def is_supported_image_mime(mime: str) -> bool:
    """Image types the app embeds as images.

    Basis: packages/lib/models/utils/resourceUtils.ts#isSupportedImageMimeType.
    """
    return (mime or '').lower() in ('image/jpg', 'image/jpeg', 'image/png', 'image/gif',
                                    'image/svg+xml', 'image/webp', 'image/avif')


def escape_title_text(text: str) -> str:
    """Escape ``[`` and ``]`` for a Markdown link text.

    Basis: packages/lib/markdownUtils.ts#escapeTitleText.
    """
    return re.sub(r'(\[|\])', r'\\\1', text)


def html_entities_encode(text: str) -> str:
    """Encode like html-entities ``AllHtmlEntities.encode``: every character
    that has a named HTML entity becomes ``&name;`` (``&amp;``, ``&lt;``,
    ``&gt;``, ``&quot;``, ``&apos;``, ``&eacute;``…); others are kept.

    Basis: packages/utils/html.ts#htmlentities (html-entities AllHtmlEntities).
    """
    from html.entities import codepoint2name
    out = []
    for ch in text:
        if ch == "'":
            out.append('&apos;')
            continue
        name = codepoint2name.get(ord(ch))
        out.append(f'&{name};' if name else ch)
    return ''.join(out)


def markup_tag(resource: dict, markup_language: int = 1) -> str:
    """Link the app inserts in a note body for an attachment.

    Markdown (1): ``![title](:/id)`` for supported images, ``[title](:/id)``
    otherwise. HTML (2): ``<img src=":/id" alt="..."/>`` or ``<a href=":/id"
    alt="...">title</a>``. The alt text is ``alt`` else ``title``.

    Basis: packages/lib/models/Resource.ts#markupTag;
    packages/lib/shim-init-node.ts#attachFileToNoteBody (joined to the body
    with blank lines).
    """
    alt = resource.get('alt') or resource.get('title') or ''
    rid = resource['id']
    if is_supported_image_mime(resource.get('mime', '')):
        if markup_language == 1:
            return f'![{escape_title_text(alt)}](:/{rid})'
        alt_html = f'alt="{html_entities_encode(alt)}"' if alt else ''
        return f'<img src=":/{rid}" {alt_html}/>'
    if markup_language == 1:
        return f'[{escape_title_text(alt)}](:/{rid})'
    alt_html = f'alt="{html_entities_encode(alt)}"' if alt else ''
    return f'<a href=":/{rid}" {alt_html}>{html_entities_encode(alt if alt else rid)}</a>'


def attach_to_body(body: str, tag: str, position: int = None) -> str:
    """Note body after inserting an attachment link at ``position`` (default:
    end), separated by blank lines.

    Basis: packages/lib/shim-init-node.ts#attachFileToNoteBody.
    """
    if position is None:
        position = len(body) if body else 0
    parts = []
    if body and position:
        parts.append(body[:position])
    parts.append(tag)
    if body:
        parts.append(body[position:])
    return '\n\n'.join(parts)


def local_state(resource_id: str, rows: list) -> dict:
    """The local state the app reads for a resource: its
    joplin.resource_local_states row, or the default row (fetch_status 2 =
    downloaded, fetch_error '') when there is none.

    Basis: packages/lib/models/ResourceLocalState.ts#byResourceId.
    """
    for r in rows:
        if r.get('resource_id') == resource_id:
            return r
    return {'resource_id': resource_id, 'fetch_status': FETCH_STATUS_DONE, 'fetch_error': ''}


def ready_status(resource: dict, state: dict) -> str:
    """'notFound', 'notDownloaded', 'encrypted' or 'ok' — whether the blob can be
    read or replaced.

    Basis: packages/lib/models/Resource.ts#readyStatus, #requireIsReady.
    """
    if not resource:
        return 'notFound'
    if state.get('fetch_status') != FETCH_STATUS_DONE:
        return 'notDownloaded'
    if resource.get('encryption_blob_encrypted'):
        return 'encrypted'
    return 'ok'


def orphan_resource_ids(note_resources: list, expiry_ms: int, now_ms: int) -> list:
    """Resources the app deletes as orphans: grouped by resource, no row with
    ``is_associated`` 1, and the group's ``last_seen_time`` (SQLite takes it from
    an arbitrary row of the group) non-zero and older than ``expiry_ms``
    (``revisionService.ttlDays`` days).

    Basis: packages/lib/models/NoteResource.ts#orphanResources;
    packages/lib/services/ResourceService.ts#deleteOrphanResources (which also
    keeps a resource whose id is still found by the search engine). This
    function takes the largest last_seen_time of the group.
    """
    cut = now_ms - expiry_ms
    groups = {}
    for r in note_resources:
        groups.setdefault(r['resource_id'], []).append(r)
    out = []
    for rid, rows in groups.items():
        if sum(int(r.get('is_associated') or 0) for r in rows) > 0:
            continue
        last = max(int(r.get('last_seen_time') or 0) for r in rows)
        if last != 0 and last < cut:
            out.append(rid)
    return out
