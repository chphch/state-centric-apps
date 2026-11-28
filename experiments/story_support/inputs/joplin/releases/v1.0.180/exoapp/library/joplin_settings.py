"""Setting registry and value forms of Joplin v1.0.180 (joplin.settings).

A setting row is ``(key, value)`` where ``value`` is text: integers as decimal
digits, booleans "1"/"0", arrays and objects as JSON, strings as is.

Basis for the whole module: ReactNativeClient/lib/models/Setting.js
(#metadata, #setValue, #formatValue, #valueToString, #filterValue,
#isAllowedEnumOption). Standard library only.
"""

from __future__ import annotations

import json
import math
import platform as _platform

__all__ = [
    "TYPE_INT", "TYPE_STRING", "TYPE_BOOL", "TYPE_ARRAY", "TYPE_OBJECT", "SETTINGS",
    "SUPPORTED_LOCALES", "setting_metadata", "format_setting_value",
    "setting_value_to_text", "setting_text_to_value", "prepare_setting_write",
    "secure_keys", "setting_value",
]

TYPE_INT = 1
TYPE_STRING = 2
TYPE_BOOL = 3
TYPE_ARRAY = 4
TYPE_OBJECT = 5

# ElectronClient/app/locales/index.js (the locales shipped with the release).
SUPPORTED_LOCALES = [
    "en_GB", "ar", "bg_BG", "bs_BA", "ca", "cs_CZ", "da_DK", "de_DE", "el_GR", "en_US",
    "eo", "es_ES", "eu", "fa", "fr_FR", "gl_ES", "hr_HR", "it_IT", "ja_JP", "ko", "nb_NO",
    "nl_BE", "nl_NL", "pl_PL", "pt_BR", "pt_PT", "ro", "ru_RU", "sl_SI", "sr_RS", "sv",
    "tr_TR", "zh_CN", "zh_TW",
]


def _s(value="", **kw):
    return dict(type=TYPE_STRING, value=value, **kw)


def _i(value=0, **kw):
    return dict(type=TYPE_INT, value=value, **kw)


def _b(value=False, **kw):
    return dict(type=TYPE_BOOL, value=value, **kw)


_SYNC_TARGETS = ["2", "3", "4", "5", "6", "7"]  # registered in BaseApplication.js / root.js

SETTINGS = {
    "clientId": _s(""),
    "editor.keyboardMode": _s("default", options=["default", "emacs", "vim"]),
    "sync.target": _i(7, options=_SYNC_TARGETS),
    "sync.2.path": _s("", filter="rtrim_slashes"),
    "sync.5.path": _s(""),
    "sync.5.username": _s(""),
    "sync.5.password": _s("", secure=True),
    "sync.6.path": _s(""),
    "sync.6.username": _s(""),
    "sync.6.password": _s("", secure=True),
    "sync.3.auth": _s(""),
    "sync.4.auth": _s(""),
    "sync.7.auth": _s(""),
    "sync.1.context": _s(""),
    "sync.2.context": _s(""),
    "sync.3.context": _s(""),
    "sync.4.context": _s(""),
    "sync.5.context": _s(""),
    "sync.6.context": _s(""),
    "sync.7.context": _s(""),
    "sync.5.syncTargets": dict(type=TYPE_OBJECT, value={}),
    "sync.resourceDownloadMode": _s("always", options=["always", "manual", "auto"]),
    "sync.maxConcurrentConnections": _i(5, minimum=1, maximum=20),
    "activeFolderId": _s(""),
    "firstStart": _b(True),
    "locale": _s("en_GB", options=SUPPORTED_LOCALES),
    "dateFormat": _s("DD/MM/YYYY", options=["DD/MM/YYYY", "DD/MM/YY", "MM/DD/YYYY", "MM/DD/YY", "YYYY-MM-DD", "DD.MM.YYYY", "YYYY.MM.DD"]),
    "timeFormat": _s("HH:mm", options=["HH:mm", "h:mm A"]),
    "theme": _i(1, options=["1", "2", "3", "4", "5", "6"]),
    "showNoteCounts": _b(True),
    "layoutButtonSequence": _i(0, options=["0", "1", "2", "3"]),
    "uncompletedTodosOnTop": _b(True),
    "showCompletedTodos": _b(True),
    "notes.sortOrder.field": _s("user_updated_time", options=["user_updated_time", "user_created_time", "title"]),
    "editor.autoMatchingBraces": _b(True),
    "notes.sortOrder.reverse": _b(True),
    "folders.sortOrder.field": _s("title", options=["title", "last_note_user_updated_time"]),
    "folders.sortOrder.reverse": _b(False),
    "trackLocation": _b(True),
    "newTodoFocus": _s("title", options=["title", "body"]),
    "newNoteFocus": _s("body", options=["title", "body"]),
    "markdown.softbreaks": _b(False),
    "markdown.typographer": _b(False),
    "markdown.plugin.softbreaks": _b(False),
    "markdown.plugin.typographer": _b(False),
    "markdown.plugin.katex": _b(True),
    "markdown.plugin.mark": _b(True),
    "markdown.plugin.footnote": _b(True),
    "markdown.plugin.toc": _b(True),
    "markdown.plugin.sub": _b(False),
    "markdown.plugin.sup": _b(False),
    "markdown.plugin.deflist": _b(False),
    "markdown.plugin.abbr": _b(False),
    "markdown.plugin.emoji": _b(False),
    "markdown.plugin.insert": _b(False),
    "markdown.plugin.multitable": _b(False),
    "markdown.plugin.fountain": _b(False),
    "showTrayIcon": _b(_platform.system().lower() != "linux"),
    "startMinimized": _b(False),
    "collapsedFolderIds": dict(type=TYPE_ARRAY, value=[]),
    "db.ftsEnabled": _i(-1),
    "encryption.enabled": _b(False),
    "encryption.activeMasterKeyId": _s(""),
    "encryption.passwordCache": dict(type=TYPE_OBJECT, value={}, secure=True),
    "style.zoom": _i(100, minimum=50, maximum=500),
    "style.editor.fontSize": _i(13, minimum=4, maximum=50),
    # Desktop form (free text). On mobile the key is an enum of "0".."4" with
    # default 0 (see the questions file).
    "style.editor.fontFamily": _s(""),
    "style.sidebar.width": _i(150, minimum=80, maximum=400),
    "style.noteList.width": _i(150, minimum=80, maximum=400),
    "autoUpdateEnabled": _b(True),
    "autoUpdate.includePreReleases": _b(False),
    "clipperServer.autoStart": _b(False),
    "sync.interval": _i(300, options=["0", "300", "600", "1800", "3600", "43200", "86400"]),
    "noteVisiblePanes": dict(type=TYPE_ARRAY, value=["editor", "viewer"]),
    "sidebarVisibility": _b(True),
    "noteListVisibility": _b(True),
    "tagHeaderIsExpanded": _b(True),
    "folderHeaderIsExpanded": _b(True),
    "editor": _s(""),
    "export.pdfPageSize": _s("A4", options=["A4", "Letter", "A3", "A5", "Tabloid", "Legal"]),
    "export.pdfPageOrientation": _s("portrait", options=["portrait", "landscape"]),
    "net.customCertificates": _s(""),
    "net.ignoreTlsErrors": _b(False),
    "sync.wipeOutFailSafe": _b(True),
    "api.token": _s(None),
    "api.port": _i(None),
    "resourceService.lastProcessedChangeId": _i(0),
    "searchEngine.lastProcessedChangeId": _i(0),
    "revisionService.lastProcessedChangeId": _i(0),
    "searchEngine.initialIndexingDone": _b(False),
    "revisionService.enabled": _b(True),
    "revisionService.ttlDays": _i(90, minimum=1, maximum=365 * 2),
    "revisionService.intervalBetweenRevisions": _i(1000 * 60 * 10),
    "revisionService.oldNoteInterval": _i(1000 * 60 * 60 * 24 * 7),
    "welcome.wasBuilt": _b(False),
    "welcome.enabled": _b(True),
    "camera.type": _i(0),
    "camera.ratio": _s("4:3"),
}


def secure_keys() -> list:
    """Keys whose value the app hides (shown as ********).

    Basis: Setting.js#metadata (``secure: true``); CliClient/app/command-config.js#action.
    """
    return [k for k, md in SETTINGS.items() if md.get("secure")]


def setting_metadata(key: str) -> dict:
    """Metadata of a key; raises KeyError ("Unknown key") for keys the release
    does not know (settings.R1).

    Basis: Setting.js#settingMetadata.
    """
    if key not in SETTINGS:
        raise KeyError("Unknown key: %s" % key)
    md = dict(SETTINGS[key])
    md["key"] = key
    return md


def _js_number(value):
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return 0.0
    s = str(value).strip()
    if s == "":
        return 0.0
    try:
        return float(int(s, 0)) if s.lower().startswith(("0x", "0o", "0b")) else float(s)
    except ValueError:
        return float("nan")


def format_setting_value(key: str, value):
    """Value in memory form for its key's type: int = floor(Number(v)) (0 when
    falsy), bool from "true"/"false"/numbers, array/object parsed from JSON,
    string as text ("" when falsy). Raises ValueError for invalid JSON.

    Basis: Setting.js#formatValue.
    """
    md = setting_metadata(key)
    t = md["type"]
    if t == TYPE_INT:
        if not value:
            return 0
        n = _js_number(value)
        if math.isnan(n) or math.isinf(n):
            return n  # Math.floor(Number('abc')) is NaN in the app; it is stored as "NaN"
        return int(math.floor(n))
    if t == TYPE_BOOL:
        if isinstance(value, str):
            v = value.lower()
            if v == "true":
                return True
            if v == "false":
                return False
            n = _js_number(v)
            return bool(n) and not math.isnan(n)
        return bool(value)
    if t == TYPE_ARRAY:
        if not value:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return []
    if t == TYPE_OBJECT:
        if not value:
            return {}
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return {}
    if t == TYPE_STRING:
        if not value:
            return ""
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    raise ValueError("Unhandled value type: %s" % t)


def _filter_value(key: str, value):
    md = SETTINGS[key]
    if md.get("filter") == "rtrim_slashes":
        return value.rstrip("/\\") if value else ""
    return value


def setting_value_to_text(key: str, value) -> str:
    """Stored text of a value (settings.value column).

    Basis: Setting.js#valueToString.
    """
    md = setting_metadata(key)
    value = format_setting_value(key, value)
    t = md["type"]
    if t == TYPE_INT:
        if isinstance(value, float) and math.isnan(value):
            return "NaN"
        if isinstance(value, float) and math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return str(int(value))
    if t == TYPE_BOOL:
        return "1" if value else "0"
    if t == TYPE_ARRAY:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False) if value is not None else "[]"
    if t == TYPE_OBJECT:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False) if value is not None else "{}"
    return str(value) if value else ""


def setting_text_to_value(key: str, text):
    """Value read from a stored row, or the key's default when there is no
    row (``text`` None).

    Basis: Setting.js#load; Setting.js#value.
    """
    md = setting_metadata(key)
    if text is None:
        default = md["value"]
        if isinstance(default, (list, dict)):
            return json.loads(json.dumps(default))
        return default
    return _filter_value(key, format_setting_value(key, text))


def setting_value(rows: dict, key: str):
    """Value of ``key`` given the stored rows ``{key: text}``.

    Basis: Setting.js#value.
    """
    return setting_text_to_value(key, rows.get(key))


def _is_allowed_option(md: dict, value) -> bool:
    options = md.get("options")
    if options is None:
        return True
    if isinstance(value, bool):
        value = int(value)
    return str(value) in options


def prepare_setting_write(key: str, value, has_row: bool, current_text: str | None = None):
    """Text to store for a write of ``value`` to ``key``, following setValue.

    - Unknown key: KeyError (settings.R1). Invalid JSON for a list or
      object key: ValueError (settings.R2). Other values are converted
      (settings.C1; non-numeric text for an integer key becomes "NaN").
    - When the key already has a row (``has_row``): a value outside the
      listed options raises ValueError "Invalid option value" (settings.R3);
      an integer below the minimum / above the maximum becomes that bound
      (settings.C1); a value equal to the stored one returns None (no write).
    - A key without a row is stored without these checks.
    - ``sync.2.path`` loses trailing slashes.

    Basis: Setting.js#setValue; Setting.js#filterValue; Setting.js#isAllowedEnumOption.
    """
    md = setting_metadata(key)
    value = format_setting_value(key, value)
    value = _filter_value(key, value)
    if has_row:
        if md.get("options") is not None and not _is_allowed_option(md, value):
            raise ValueError('Invalid option value: "%s". Possible values are: %s.' % (value, ", ".join(md["options"])))
        if current_text is not None:
            try:
                current = setting_text_to_value(key, current_text)
            except ValueError:
                current = None
            if current == value and not isinstance(value, (list, dict)):
                return None
        if "minimum" in md and isinstance(value, int) and value < md["minimum"]:
            value = md["minimum"]
        if "maximum" in md and isinstance(value, int) and value > md["maximum"]:
            value = md["maximum"]
    return setting_value_to_text(key, value)
