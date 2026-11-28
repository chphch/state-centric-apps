"""Setting value handling of Joplin v2.8.6: types, stored text form, filters,
limits and option lists.

Standard library only. Setting types: 1 int, 2 string, 3 bool, 4 array,
5 object (packages/lib/models/Setting.ts#SettingItemType).
"""

import json
import math

from joplin_text import SUPPORTED_LOCALES

INT, STRING, BOOL, ARRAY, OBJECT = 1, 2, 3, 4, 5

_INT_KEYS = [
    'sync.target', 'sync.upgradeState', 'sync.startupOperation', 'sync.maxConcurrentConnections',
    'theme', 'preferredLightTheme', 'preferredDarkTheme', 'layoutButtonSequence',
    'keychain.supported', 'db.ftsEnabled', 'db.fuzzySearchEnabled', 'encryption.shouldReencrypt',
    'style.editor.fontSize', 'style.editor.contentMaxWidth', 'sync.interval', 'api.port',
    'resourceService.lastProcessedChangeId', 'searchEngine.lastProcessedChangeId',
    'revisionService.lastProcessedChangeId', 'revisionService.ttlDays',
    'revisionService.intervalBetweenRevisions', 'revisionService.oldNoteInterval',
    'camera.type', 'windowContentZoomFactor', 'layout.folderList.factor',
    'layout.noteList.factor', 'layout.note.factor', 'lastSettingDefaultMigration',
]
_MARKDOWN_PLUGINS = [
    'softbreaks', 'typographer', 'linkify', 'katex', 'fountain', 'mermaid', 'audioPlayer',
    'videoPlayer', 'pdfViewer', 'mark', 'footnote', 'toc', 'sub', 'sup', 'deflist', 'abbr',
    'emoji', 'insert', 'multitable',
]
_BOOL_KEYS = [
    'editor.codeView', 'sync.8.forcePathStyle', 'richTextBannerDismissed', 'firstStart',
    'themeAutoDetect', 'showNoteCounts', 'uncompletedTodosOnTop', 'showCompletedTodos',
    'editor.autoMatchingBraces', 'notes.sortOrder.reverse', 'notes.sortOrder.buttonsVisible',
    'notes.perFieldReversalEnabled', 'notes.perFolderSortOrderEnabled', 'folders.sortOrder.reverse',
    'trackLocation', 'editor.beta', 'showTrayIcon', 'startMinimized', 'sync.mobileWifiOnly',
    'sync.wipeOutFailSafe', 'net.ignoreTlsErrors', 'autoUpdateEnabled',
    'autoUpdate.includePreReleases', 'clipperServer.autoStart', 'tagHeaderIsExpanded',
    'folderHeaderIsExpanded', 'editor.spellcheckBeta', 'searchEngine.initialIndexingDone',
    'revisionService.enabled', 'welcome.wasBuilt', 'welcome.enabled', 'spellChecker.enabled',
    'isSafeMode', 'wasClosedSuccessfully',
] + ['markdown.plugin.%s' % p for p in _MARKDOWN_PLUGINS]
_ARRAY_KEYS = ['collapsedFolderIds', 'noteVisiblePanes']
_OBJECT_KEYS = ['notes.perFieldReverse', 'notes.perFolderSortOrders', 'notes.sharedSortOrder',
                'plugins.states', 'encryption.passwordCache', 'ui.layout']

KEY_TYPES = {}
for _k in _INT_KEYS:
    KEY_TYPES[_k] = INT
for _k in _BOOL_KEYS:
    KEY_TYPES[_k] = BOOL
for _k in _ARRAY_KEYS:
    KEY_TYPES[_k] = ARRAY
for _k in _OBJECT_KEYS:
    KEY_TYPES[_k] = OBJECT


def key_type(key: str) -> int:
    """Return the setting type of a key (keys not listed as int/bool/array/object are strings).

    Basis: packages/lib/models/Setting.ts#metadata.
    """
    return KEY_TYPES.get(key, STRING)


def _js_number(value):
    """JavaScript Number(value) for the values settings receive."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s == '':
            return 0
        try:
            if s.lower().startswith(('0x', '-0x', '+0x')):
                return int(s, 16)
            return float(s)
        except ValueError:
            return float('nan')
    return float('nan')


def _js_string(value) -> str:
    """JavaScript template-string conversion of a value."""
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return str(value)


def format_value(setting_type: int, value):
    """Convert a value to the setting's type, as the app does on every read and write.

    int: falsy -> 0, else floor(Number(value)); bool: strings 'true'/'false'
    (any case) or a number, else truthiness; array/object: falsy -> []/{},
    JSON text parsed, other non-matching values -> []/{}; string: falsy -> '',
    else the value as text.

    Basis: packages/lib/models/Setting.ts#formatValue.
    """
    if setting_type == INT:
        if not value:
            return 0
        n = _js_number(value)
        return n if isinstance(n, float) and math.isnan(n) else int(math.floor(n))
    if setting_type == BOOL:
        if isinstance(value, str):
            v = value.lower()
            if v == 'true':
                return True
            if v == 'false':
                return False
            n = _js_number(v)
            return not (n == 0 or (isinstance(n, float) and math.isnan(n)))
        return bool(value)
    if setting_type == ARRAY:
        if not value:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return []
    if setting_type == OBJECT:
        if not value:
            return {}
        if isinstance(value, (dict, list)):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return {}
    if not value:
        return ''
    return _js_string(value)


def value_to_string(setting_type: int, value) -> str:
    """Return the text the app stores in the database ``settings.value`` column.

    int -> digits, bool -> '1'/'0', array/object -> JSON ('[]'/'{}' when
    empty), string -> the text. (``settings.json`` keeps the typed JSON value
    instead.)

    Basis: packages/lib/models/Setting.ts#valueToString, #saveAll.
    """
    value = format_value(setting_type, value)
    if setting_type == INT:
        return '%d' % value
    if setting_type == BOOL:
        return '1' if value else '0'
    if setting_type == ARRAY:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':')) if value is not None else '[]'
    if setting_type == OBJECT:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':')) if value is not None else '{}'
    return _js_string(value) if value else ''


def filter_value(key: str, value):
    """Apply a key's filter: trailing slashes removed from ``sync.2.path`` and
    ``sync.8.path``; ``sync.8.url`` and ``sync.8.region`` trimmed.

    Basis: packages/lib/models/Setting.ts#metadata (``filter`` of those keys),
    #filterValue; packages/lib/path-utils.ts#rtrimSlashes.
    """
    if key in ('sync.2.path', 'sync.8.path'):
        return value.rstrip('/\\') if value else ''
    if key in ('sync.8.url', 'sync.8.region'):
        return value.strip() if value else ''
    return value


LIMITS = {
    'sync.maxConcurrentConnections': (1, 20),
    'style.editor.fontSize': (4, 50),
    'revisionService.ttlDays': (1, 730),
    'windowContentZoomFactor': (30, 300),
}


def clamp_value(key: str, value):
    """Clamp a number to the key's minimum and maximum (only keys that have them).

    The app applies this only when the key already has a value (question Q5).

    Basis: packages/lib/models/Setting.ts#setValue (``minimum``/``maximum`` of
    the key's metadata).
    """
    if key not in LIMITS or not isinstance(value, (int, float)) or isinstance(value, bool):
        return value
    lo, hi = LIMITS[key]
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def sync_target_ids(platform: str) -> list:
    """Return the sync target ids offered on a platform, ascending.

    Registered targets: 0 none, 2 file system, 3 OneDrive, 5 Nextcloud,
    6 WebDAV, 7 Dropbox, 8 S3, 9 Joplin Server, 10 Joplin Cloud; the file
    system target is not offered on iOS.

    Basis: packages/lib/BaseApplication.ts#start (``SyncTargetRegistry.addClass``),
    packages/lib/SyncTargetRegistry.ts#idAndLabelPlainObject,
    packages/lib/SyncTargetFilesystem.js#unsupportedPlatforms.
    """
    ids = [0, 2, 3, 5, 6, 7, 8, 9, 10]
    if platform == 'ios':
        ids.remove(2)
    return ids


def enum_options(key: str, platform: str = 'darwin'):
    """Return the allowed stored values (as text) of an enum key, or None when the key has no option list.

    ``platform``: 'darwin', 'win32', 'linux' (desktop/terminal), 'ios' or
    'android' (mobile).

    Basis: packages/lib/models/Setting.ts#metadata (``isEnum`` keys and their
    ``options``), #isAllowedEnumOption.
    """
    mobile = platform in ('ios', 'android')
    options = {
        'sync.target': [str(i) for i in sync_target_ids(platform)],
        'sync.resourceDownloadMode': ['always', 'manual', 'auto'],
        'locale': list(SUPPORTED_LOCALES),
        'dateFormat': ['DD/MM/YYYY', 'DD/MM/YY', 'MM/DD/YYYY', 'MM/DD/YY', 'YYYY-MM-DD',
                       'DD.MM.YYYY', 'YYYY.MM.DD', 'YYMMDD', 'YYYY/MM/DD'],
        'timeFormat': ['HH:mm', 'h:mm A', 'HH.mm'],
        'theme': ['1', '2', '3', '4', '5', '6', '7', '22'],
        'preferredLightTheme': ['1', '2', '3', '4', '5', '6', '7', '22'],
        'preferredDarkTheme': ['1', '2', '3', '4', '5', '6', '7', '22'],
        'layoutButtonSequence': ['0', '1', '2', '3'],
        'notes.sortOrder.field': ['user_updated_time', 'user_created_time', 'title', 'order'],
        'folders.sortOrder.field': ['title', 'last_note_user_updated_time'],
        'newTodoFocus': ['title', 'body'],
        'newNoteFocus': ['title', 'body'],
        'sync.interval': ['0', '300', '600', '1800', '3600', '43200', '86400'],
        'export.pdfPageSize': ['A4', 'Letter', 'A3', 'A5', 'Tabloid', 'Legal'],
        'export.pdfPageOrientation': ['portrait', 'landscape'],
        'editor.keyboardMode': ['', 'emacs', 'vim'],
    }
    if mobile:
        options['style.editor.fontFamily'] = ['0', '1', '2', '3'] if platform == 'ios' else ['0', '4']
    return options.get(key)


def is_allowed_enum_option(key: str, value, platform: str = 'darwin') -> bool:
    """True when ``value`` (after type conversion) is one of the key's options.

    Basis: packages/lib/models/Setting.ts#isAllowedEnumOption (``!!options[value]``).
    """
    opts = enum_options(key, platform)
    if opts is None:
        return True
    return _js_string(format_value(key_type(key), value)) in opts
