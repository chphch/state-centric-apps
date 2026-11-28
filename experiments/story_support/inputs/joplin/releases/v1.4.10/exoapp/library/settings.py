"""Settings of Joplin v1.4.10: value forms, write checks and stored text.

Basis: packages/lib/models/Setting.ts (metadata, setValue, formatValue,
filterValue, valueToString). Standard library only.
"""

import json
import math
from typing import Any, Dict, Optional

INT, STRING, BOOL, ARRAY, OBJECT = 1, 2, 3, 4, 5

THEMES = [1, 2, 3, 4, 5, 6, 7, 22]
DATE_FORMATS = ["DD/MM/YYYY", "DD/MM/YY", "MM/DD/YYYY", "MM/DD/YY", "YYYY-MM-DD", "DD.MM.YYYY", "YYYY.MM.DD"]
TIME_FORMATS = ["HH:mm", "h:mm A"]
LOCALES = ["en_GB", "ar", "bg_BG", "bs_BA", "ca", "cs_CZ", "da_DK", "de_DE", "el_GR", "en_US", "eo", "es_ES",
           "et_EE", "eu", "fa", "fr_FR", "gl_ES", "hr_HR", "id_ID", "it_IT", "ja_JP", "ko", "nb_NO", "nl_BE",
           "nl_NL", "pl_PL", "pt_BR", "pt_PT", "ro", "ru_RU", "sl_SI", "sr_RS", "sv", "th_TH", "tr_TR", "vi",
           "zh_CN", "zh_TW"]


def sync_target_options(platform: str):
    """Basis: SyncTargetRegistry.idAndLabelPlainObject - targets registered by the apps
    (filesystem 2, onedrive 3, nextcloud 5, webdav 6, dropbox 7, amazon_s3 8);
    filesystem is unsupported on iOS (SyncTargetFilesystem.unsupportedPlatforms)."""
    ids = [2, 3, 5, 6, 7, 8]
    return [i for i in ids if not (platform == "ios" and i == 2)]


def _rtrim_slashes(v):
    return v.rstrip("/\\") if v else ""


def metadata(platform: str = "darwin", mobile_platform: str = "") -> Dict[str, dict]:
    """Return the setting definitions this release stores (key -> definition).

    Each definition: type, default, and when present options (allowed values),
    minimum, maximum, filter, secure. Keys excluded as no longer read
    (markdown.softbreaks, markdown.typographer, style.zoom, editor.beta,
    db.fuzzySearchEnabled) and the two Button items are left out.
    Basis: packages/lib/models/Setting.ts#metadata.
    """
    md: Dict[str, dict] = {
        "clientId": {"type": STRING, "default": ""},
        "editor.codeView": {"type": BOOL, "default": True},
        "sync.target": {"type": INT, "default": 7, "options": sync_target_options(mobile_platform or platform)},
        "sync.upgradeState": {"type": INT, "default": 0},
        "sync.2.path": {"type": STRING, "default": "", "filter": _rtrim_slashes},
        "sync.5.path": {"type": STRING, "default": ""},
        "sync.5.username": {"type": STRING, "default": ""},
        "sync.5.password": {"type": STRING, "default": "", "secure": True},
        "sync.6.path": {"type": STRING, "default": ""},
        "sync.6.username": {"type": STRING, "default": ""},
        "sync.6.password": {"type": STRING, "default": "", "secure": True},
        "sync.8.path": {"type": STRING, "default": "", "filter": _rtrim_slashes},
        "sync.8.url": {"type": STRING, "default": "https://s3.amazonaws.com/"},
        "sync.8.username": {"type": STRING, "default": ""},
        "sync.8.password": {"type": STRING, "default": "", "secure": True},
        "sync.5.syncTargets": {"type": OBJECT, "default": {}},
        "sync.resourceDownloadMode": {"type": STRING, "default": "always", "options": ["always", "manual", "auto"]},
        "sync.3.auth": {"type": STRING, "default": ""},
        "sync.4.auth": {"type": STRING, "default": ""},
        "sync.7.auth": {"type": STRING, "default": ""},
        "sync.maxConcurrentConnections": {"type": INT, "default": 5, "minimum": 1, "maximum": 20},
        "activeFolderId": {"type": STRING, "default": ""},
        "firstStart": {"type": BOOL, "default": True},
        "locale": {"type": STRING, "default": "en_GB", "options": LOCALES},
        "dateFormat": {"type": STRING, "default": "DD/MM/YYYY", "options": DATE_FORMATS},
        "timeFormat": {"type": STRING, "default": "HH:mm", "options": TIME_FORMATS},
        "theme": {"type": INT, "default": 1, "options": THEMES},
        "themeAutoDetect": {"type": BOOL, "default": False},
        "preferredLightTheme": {"type": INT, "default": 1, "options": THEMES},
        "preferredDarkTheme": {"type": INT, "default": 2, "options": THEMES},
        "showNoteCounts": {"type": BOOL, "default": True},
        "layoutButtonSequence": {"type": INT, "default": 0, "options": [0, 1, 2, 3]},
        "uncompletedTodosOnTop": {"type": BOOL, "default": True},
        "showCompletedTodos": {"type": BOOL, "default": True},
        "notes.sortOrder.field": {"type": STRING, "default": "user_updated_time",
                                  "options": ["user_updated_time", "user_created_time", "title", "order"]},
        "editor.autoMatchingBraces": {"type": BOOL, "default": True},
        "notes.sortOrder.reverse": {"type": BOOL, "default": True},
        "folders.sortOrder.field": {"type": STRING, "default": "title", "options": ["title", "last_note_user_updated_time"]},
        "folders.sortOrder.reverse": {"type": BOOL, "default": False},
        "trackLocation": {"type": BOOL, "default": True},
        "newTodoFocus": {"type": STRING, "default": "title", "options": ["title", "body"]},
        "newNoteFocus": {"type": STRING, "default": "body", "options": ["title", "body"]},
        "plugins.devPluginPaths": {"type": STRING, "default": ""},
        "showTrayIcon": {"type": BOOL, "default": platform != "linux"},
        "startMinimized": {"type": BOOL, "default": False},
        "collapsedFolderIds": {"type": ARRAY, "default": []},
        "keychain.supported": {"type": INT, "default": -1},
        "db.ftsEnabled": {"type": INT, "default": -1},
        "encryption.enabled": {"type": BOOL, "default": False},
        "encryption.activeMasterKeyId": {"type": STRING, "default": ""},
        "encryption.passwordCache": {"type": OBJECT, "default": {}, "secure": True},
        "encryption.shouldReencrypt": {"type": INT, "default": -1},
        "style.editor.fontSize": {"type": INT, "default": 13, "minimum": 4, "maximum": 50},
        "ui.layout": {"type": OBJECT, "default": {}},
        "autoUpdateEnabled": {"type": BOOL, "default": False},
        "autoUpdate.includePreReleases": {"type": BOOL, "default": False},
        "clipperServer.autoStart": {"type": BOOL, "default": False},
        "sync.interval": {"type": INT, "default": 300, "options": [0, 300, 600, 1800, 3600, 43200, 86400]},
        "noteVisiblePanes": {"type": ARRAY, "default": ["editor", "viewer"]},
        "tagHeaderIsExpanded": {"type": BOOL, "default": True},
        "folderHeaderIsExpanded": {"type": BOOL, "default": True},
        "editor": {"type": STRING, "default": ""},
        "export.pdfPageSize": {"type": STRING, "default": "A4", "options": ["A4", "Letter", "A3", "A5", "Tabloid", "Legal"]},
        "export.pdfPageOrientation": {"type": STRING, "default": "portrait", "options": ["portrait", "landscape"]},
        "editor.keyboardMode": {"type": STRING, "default": "", "options": ["", "emacs", "vim"]},
        "net.customCertificates": {"type": STRING, "default": ""},
        "net.ignoreTlsErrors": {"type": BOOL, "default": False},
        "sync.wipeOutFailSafe": {"type": BOOL, "default": True},
        "api.token": {"type": STRING, "default": None},
        "api.port": {"type": INT, "default": None},
        "resourceService.lastProcessedChangeId": {"type": INT, "default": 0},
        "searchEngine.lastProcessedChangeId": {"type": INT, "default": 0},
        "revisionService.lastProcessedChangeId": {"type": INT, "default": 0},
        "searchEngine.initialIndexingDone": {"type": BOOL, "default": False},
        "revisionService.enabled": {"type": BOOL, "default": True},
        "revisionService.ttlDays": {"type": INT, "default": 90, "minimum": 1, "maximum": 730},
        "revisionService.intervalBetweenRevisions": {"type": INT, "default": 600000},
        "revisionService.oldNoteInterval": {"type": INT, "default": 604800000},
        "welcome.wasBuilt": {"type": BOOL, "default": False},
        "welcome.enabled": {"type": BOOL, "default": True},
        "camera.type": {"type": INT, "default": 0},
        "camera.ratio": {"type": STRING, "default": "4:3"},
        "spellChecker.enabled": {"type": BOOL, "default": True},
        "spellChecker.language": {"type": STRING, "default": ""},
        "windowContentZoomFactor": {"type": INT, "default": 100, "minimum": 30, "maximum": 300},
        "layout.folderList.factor": {"type": INT, "default": 1},
        "layout.noteList.factor": {"type": INT, "default": 1},
        "layout.note.factor": {"type": INT, "default": 2},
    }
    for n in (1, 2, 3, 4, 5, 6, 7, 8):
        md[f"sync.{n}.context"] = {"type": STRING, "default": ""}
    for name, default in [("softbreaks", True), ("typographer", False), ("katex", True), ("fountain", False),
                          ("mermaid", True), ("mark", True), ("footnote", True), ("toc", True), ("sub", False),
                          ("sup", False), ("deflist", False), ("abbr", False), ("emoji", False), ("insert", False),
                          ("multitable", False)]:
        md[f"markdown.plugin.{name}"] = {"type": BOOL, "default": default}
    if mobile_platform:
        opts = ["0", "1", "2", "3"] if mobile_platform == "ios" else ["0", "4"]
        md["style.editor.fontFamily"] = {"type": STRING, "default": "0", "options": opts}
    else:
        md["style.editor.fontFamily"] = {"type": STRING, "default": ""}
    return md


def format_value(definition: dict, value: Any) -> Any:
    """Return a value in the in-memory form of its type.

    Basis: Setting.ts#formatValue - Int: falsy -> 0 else floor(Number(v));
    Bool: 'true'/'false' strings, else Number then truthiness; Array/Object:
    falsy -> []/{}, strings JSON-parsed; String: falsy -> '' else String(v).
    """
    t = definition["type"]
    if t == INT:
        if not value:
            return 0
        try:
            n = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Not a number: {value!r} (the app would store NaN)")
        return int(math.floor(n)) if not math.isnan(n) else 0
    if t == BOOL:
        if isinstance(value, str):
            low = value.lower()
            if low == "true":
                return True
            if low == "false":
                return False
            try:
                value = float(low) if low.strip() else 0
            except ValueError:
                return False
            if isinstance(value, float) and math.isnan(value):
                return False
        return bool(value)
    if t == ARRAY:
        if not value:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return []
    if t == OBJECT:
        if not value:
            return {}
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return {}
    if not value:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def value_to_string(definition: dict, value: Any) -> str:
    """Return the text stored in settings.value.

    Basis: Setting.ts#valueToString - Int: toFixed(0); Bool: '1'/'0'; Array:
    JSON (or '[]'); Object: JSON (or '{}'); String as is ('' when empty).
    """
    value = format_value(definition, value)
    t = definition["type"]
    if t == INT:
        return str(int(value))
    if t == BOOL:
        return "1" if value else "0"
    if t == ARRAY:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False) if value else "[]"
    if t == OBJECT:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False) if value else "{}"
    return f"{value}" if value else ""


def write_setting(definition: dict, value: Any, has_value: bool, current: Any = None):
    """Apply Setting.setValue to one key and return (changed, new value).

    Basis: Setting.ts#setValue: the value is formatted then filtered. When the
    key already has a value (a stored row or an earlier write this run):
    an enum key refuses a value outside its options ("Invalid option value"),
    an unchanged value is a no-op, and the value is clamped to minimum/maximum.
    When the key has no value yet it is taken as formatted, without the enum
    check or the clamp.
    """
    value = format_value(definition, value)
    if definition.get("filter"):
        value = definition["filter"](value)
    if not has_value:
        return True, value
    opts = definition.get("options")
    if opts is not None:
        allowed = [str(o) for o in opts]
        if str(value) not in allowed:
            raise ValueError(f'Invalid option value: "{value}". Possible values are: {", ".join(allowed)}.')
    if current == value:
        return False, current
    if "minimum" in definition and value < definition["minimum"]:
        value = definition["minimum"]
    if "maximum" in definition and value > definition["maximum"]:
        value = definition["maximum"]
    return True, value


def is_valid_registered_key(key: str) -> bool:
    """Basis: Setting.ts#validateKey (non-empty, at most 128, [a-zA-Z0-9_-.] only)."""
    import re
    return bool(key) and len(key) <= 128 and bool(re.match(r"^[a-zA-Z0-9_\-.]+$", key))
