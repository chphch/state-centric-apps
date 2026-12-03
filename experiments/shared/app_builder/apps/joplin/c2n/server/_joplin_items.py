"""The app's own computations over stored values — Joplin v0.10.65.

Every function works on values in their stored form (rows as dicts with the
column names of the state schema, times as epoch milliseconds). Basis paths are
in the app repository; `lib/` is `ReactNativeClient/lib/`.
"""

import datetime
import functools
import math
import re
import uuid

from _joplin_mime import mime_to_file_extension

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

#: Basis: lib/models/folder.js#conflictFolderId
CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"

#: Basis: lib/base-model.js (TYPE_*), lib/models/base-item.js#syncItemDefinitions_
TYPE_NOTE, TYPE_FOLDER, TYPE_SETTING, TYPE_RESOURCE, TYPE_TAG, TYPE_NOTE_TAG, TYPE_SEARCH = 1, 2, 3, 4, 5, 6, 7

#: item type -> table, in the order the sync run walks them
#: Basis: lib/models/base-item.js#syncItemDefinitions_
ITEM_TABLES = [
    (TYPE_NOTE, "notes"),
    (TYPE_FOLDER, "folders"),
    (TYPE_RESOURCE, "resources"),
    (TYPE_TAG, "tags"),
    (TYPE_NOTE_TAG, "note_tags"),
]

#: Column order of each item table (CREATE TABLE order, then the v5 columns);
#: this is the order of `fieldNames()` and so of the serialised properties.
#: Basis: lib/joplin-database.js#structureSql, #upgradeDatabase (v5), #refreshTableFields
FIELD_NAMES = {
    TYPE_FOLDER: ["id", "title", "created_time", "updated_time", "user_created_time", "user_updated_time"],
    TYPE_NOTE: ["id", "parent_id", "title", "body", "created_time", "updated_time", "is_conflict",
                "latitude", "longitude", "altitude", "author", "source_url", "is_todo", "todo_due",
                "todo_completed", "source", "source_application", "application_data", "order",
                "user_created_time", "user_updated_time"],
    TYPE_TAG: ["id", "title", "created_time", "updated_time", "user_created_time", "user_updated_time"],
    TYPE_NOTE_TAG: ["id", "note_id", "tag_id", "created_time", "updated_time", "user_created_time", "user_updated_time"],
    TYPE_RESOURCE: ["id", "title", "mime", "filename", "created_time", "updated_time", "user_created_time", "user_updated_time"],
}

_INT, _TEXT, _NUMERIC = "INT", "TEXT", "NUMERIC"

#: Column types as the app records them in table_fields.
#: Basis: lib/joplin-database.js#structureSql; lib/database.js#enumId
FIELD_TYPES = {
    TYPE_FOLDER: {"id": _TEXT, "title": _TEXT, "created_time": _INT, "updated_time": _INT,
                  "user_created_time": _INT, "user_updated_time": _INT},
    TYPE_NOTE: {"id": _TEXT, "parent_id": _TEXT, "title": _TEXT, "body": _TEXT, "created_time": _INT,
                "updated_time": _INT, "is_conflict": _INT, "latitude": _NUMERIC, "longitude": _NUMERIC,
                "altitude": _NUMERIC, "author": _TEXT, "source_url": _TEXT, "is_todo": _INT,
                "todo_due": _INT, "todo_completed": _INT, "source": _TEXT, "source_application": _TEXT,
                "application_data": _TEXT, "order": _INT, "user_created_time": _INT, "user_updated_time": _INT},
    TYPE_TAG: {"id": _TEXT, "title": _TEXT, "created_time": _INT, "updated_time": _INT,
               "user_created_time": _INT, "user_updated_time": _INT},
    TYPE_NOTE_TAG: {"id": _TEXT, "note_id": _TEXT, "tag_id": _TEXT, "created_time": _INT, "updated_time": _INT,
                    "user_created_time": _INT, "user_updated_time": _INT},
    TYPE_RESOURCE: {"id": _TEXT, "title": _TEXT, "mime": _TEXT, "filename": _TEXT, "created_time": _INT,
                    "updated_time": _INT, "user_created_time": _INT, "user_updated_time": _INT},
}

_TIME_FIELDS = ("created_time", "updated_time", "sync_time", "user_updated_time", "user_created_time")

#: Translations used by the computations below.
#: Basis: lib/locale.js#_; CliClient/locales/fr_FR.po
_STRINGS = {
    "fr_FR": {"Untitled": "Sans titre", "Conflicts": "Conflits"},
}

#: Basis: CliClient/app/build-translation.js#main (locales en_GB, fr_FR); see questions Q14
SUPPORTED_LOCALES = ["en_GB", "fr_FR"]
DEFAULT_LOCALE = "en_GB"


def _(s, locale):
    """Translate an app string. Basis: lib/locale.js#_ (empty or missing translation -> source)."""
    return _STRINGS.get(locale, {}).get(s) or s


# --------------------------------------------------------------------------
# JS value helpers
# --------------------------------------------------------------------------

def _js_number(value):
    """JavaScript Number(value). Basis: the app's `Number(...)` calls."""
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if s == "":
        return 0.0
    try:
        if s.lower().startswith(("0x", "-0x", "+0x")):
            return float(int(s, 16))
        if s in ("Infinity", "+Infinity"):
            return math.inf
        if s == "-Infinity":
            return -math.inf
        return float(s)
    except ValueError:
        return math.nan


def _js_str(value):
    """String concatenation of a JS value ('' for None as the app formats it)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if value == int(value) and abs(value) < 1e21:
            return str(int(value))
        return repr(value)
    return str(value)


def _js_truthy(value):
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


def _to_fixed(value, digits):
    """Number(!v ? 0 : v).toFixed(digits). Basis: lib/models/note.js#filter."""
    n = _js_number(value) if _js_truthy(value) else 0.0
    if math.isnan(n):
        return "NaN"
    return "%.*f" % (digits, n)


def now_ms():
    """Current time in epoch milliseconds. Basis: lib/time-utils.js#unixMs."""
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def ms_to_iso(ms):
    """Epoch ms -> 'YYYY-MM-DDTHH:mm:ss.SSSZ' (UTC). Basis: lib/time-utils.js#unixMsToIso."""
    dt = datetime.datetime.fromtimestamp(ms / 1000.0, tz=datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03d" % (int(ms) % 1000) + "Z"


def iso_to_ms(s):
    """Parse 'YYYY-MM-DDTHH:mm:ss.SSSZ' (moment, format 'x') -> epoch ms.

    Basis: lib/models/base-item.js#unserialize_format. Offsets other than Z are
    honoured like moment's `Z` token; a missing fraction reads as 0 ms.
    """
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?(Z|[+-]\d{2}:?\d{2})?", s.strip())
    if not m:
        raise ValueError("Invalid date: " + s)
    y, mo, d, h, mi, se, frac, tz = m.groups()
    ms = int((frac or "0").ljust(3, "0"))
    offset = datetime.timedelta(0)
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        hh, mm = int(tz[1:3]), int(tz[-2:])
        offset = sign * datetime.timedelta(hours=hh, minutes=mm)
    dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), tzinfo=datetime.timezone.utc) - offset
    return int(dt.timestamp()) * 1000 + ms


# --------------------------------------------------------------------------
# Ids, titles, bodies
# --------------------------------------------------------------------------

def new_id():
    """A new item id: uuid v4 without dashes (32 lowercase hex digits).

    Basis: lib/uuid.js#create; lib/base-model.js#saveQuery (useUuid).
    """
    return uuid.uuid4().hex


def default_title(title, body, locale=DEFAULT_LOCALE):
    """Title given to a new mobile note when the user typed none.

    Basis: lib/models/note.js#defaultTitle; lib/components/screens/note.js#saveNoteButton_press.
    The title itself when non-empty; else the first line of the trimmed body,
    trimmed, cut to 80 characters and trimmed again; else "Untitled" translated.
    (JS counts UTF-16 code units; this counts code points.)
    """
    if title:
        return title
    if body:
        lines = body.strip().split("\n")
        return lines[0].strip()[:80].strip()
    return _("Untitled", locale)


def strip_left_slashes(title):
    """Remove every leading '/' and '\\' from a notebook title.

    Basis: lib/models/folder.js#save (stripLeftSlashes, with userSideValidation).
    """
    if not title:
        return title
    while title and title[0] in ("/", "\\"):
        title = title[1:]
    return title


def conflict_folder_title(locale=DEFAULT_LOCALE):
    """The reserved notebook title (the virtual Conflicts notebook's name).

    Basis: lib/models/folder.js#conflictFolderTitle; CliClient/locales/fr_FR.po.
    """
    return _("Conflicts", locale)


def toggle_tick_at(body, index):
    """Body after the index-th markdown checkbox ('- [ ]' / '- [X]') is flipped.

    Basis: lib/components/note-body-viewer.js#toggleTickAt (checkboxes counted
    from 0 in order of appearance; only '- [ ]' and upper-case '- [X]' count).
    """
    pattern = re.compile(r"- \[(X| )\]")
    counter = -1
    while "- [ ]" in body or "- [X]" in body:
        counter += 1

        def repl(m, counter=counter):
            s = "NOTICK" if m.group(1) == " " else "TICK"
            if index == counter:
                s = "TICK" if s == "NOTICK" else "NOTICK"
            return "°°JOP°CHECKBOX°" + s + "°°"

        body = pattern.sub(repl, body, count=1)
    body = body.replace("°°JOP°CHECKBOX°NOTICK°°", "- [ ]")
    body = body.replace("°°JOP°CHECKBOX°TICK°°", "- [X]")
    return body


def toggle_is_todo(note):
    """Note after converting between regular note and to-do.

    Basis: lib/models/note.js#toggleIsTodo — is_todo flipped, todo_due and
    todo_completed set to 0. Raises when the note has no is_todo.
    """
    if "is_todo" not in note:
        raise ValueError('Missing "is_todo" property')
    out = dict(note)
    out["is_todo"] = 0 if _js_truthy(out["is_todo"]) else 1
    out["todo_due"] = 0
    out["todo_completed"] = 0
    return out


# --------------------------------------------------------------------------
# Resources
# --------------------------------------------------------------------------

_IMAGE_MIMES = ["image/jpg", "image/jpeg", "image/png", "image/gif"]


def is_supported_image_mime(mime):
    """Whether a resource is linked as an image. Basis: lib/models/resource.js#isSupportedImageMimeType."""
    return mime.lower() in _IMAGE_MIMES


def escape_link_text(text):
    """Replace [ ] ( ) by '_' in link text. Basis: lib/markdown-utils.js#escapeLinkText."""
    return re.sub(r"(\[|\]|\(|\))", "_", text)


def resource_markdown_tag(resource_id, mime, title, alt=None):
    """Markdown link the app puts in a note body for an attached resource.

    Basis: lib/models/resource.js#markdownTag — alt text is `alt`, else the
    title, else ''; `![alt](:/<id>)` for jpg/jpeg/png/gif, `[alt](:/<id>)` otherwise.
    """
    tag_alt = alt if alt else title
    if not tag_alt:
        tag_alt = ""
    if is_supported_image_mime(mime):
        return "![" + escape_link_text(tag_alt) + "](:/" + resource_id + ")"
    return "[" + escape_link_text(tag_alt) + "](:/" + resource_id + ")"


def linked_resource_ids(body):
    """Ids of the resources a note body links to (`(:/<32 chars>)`).

    Basis: lib/models/note.js#linkedResourceIds (used by export).
    """
    if not body or len(body) <= 32:
        return []
    return [m[3:35] for m in re.findall(r"\(:/.{32}\)", body)]


def resource_file_name(resource_id, mime):
    """File name of a resource in the resource directory.

    Basis: lib/models/resource.js#fullPath — `<id>.<ext>` with the MIME
    type's extension, or `<id>` when the type has none.
    """
    ext = mime_to_file_extension(mime)
    return resource_id + ("." + ext if ext else "")


def is_resource_url(url):
    """Basis: lib/models/resource.js#isResourceUrl."""
    return len(url) == 34 and url[0] == ":" and url[1] == "/"


# --------------------------------------------------------------------------
# Geolocation
# --------------------------------------------------------------------------

def round_coordinates(latitude, longitude, altitude):
    """Coordinates as the app writes them: 8, 8 and 4 decimals (text).

    Basis: lib/models/note.js#filter (toFixed); SQLite stores them as numbers.
    """
    return _to_fixed(latitude, 8), _to_fixed(longitude, 8), _to_fixed(altitude, 4)


def geolocation_url(latitude, longitude):
    """OpenStreetMap URL of a note's position (CLI `geoloc`, mobile map).

    Basis: lib/models/note.js#geolocationUrl — refused when both are 0.
    """
    if not _js_truthy(_js_number(latitude)) and not _js_truthy(_js_number(longitude)):
        raise ValueError("This note does not have geolocation information.")
    lat, lon, _alt = round_coordinates(latitude, longitude, 0)
    return "https://www.openstreetmap.org/?lat=%s&lon=%s&zoom=20" % (lat, lon)


# --------------------------------------------------------------------------
# Note lists
# --------------------------------------------------------------------------

#: Basis: lib/models/note.js#previewFields
PREVIEW_FIELDS = ["id", "title", "body", "is_todo", "todo_completed", "parent_id", "updated_time", "user_updated_time"]

#: Basis: lib/models/note.js#previews (default order)
DEFAULT_ORDER = [
    {"by": "user_updated_time", "dir": "DESC"},
    {"by": "user_created_time", "dir": "DESC"},
    {"by": "title", "dir": "DESC"},
    {"by": "id", "dir": "DESC"},
]

#: Basis: lib/reducer.js#defaultState (notesOrder)
STATE_NOTES_ORDER = [{"by": "user_updated_time", "dir": "DESC"}]


def sort_notes(notes, orders, uncompleted_todos_on_top):
    """Order of an already loaded note list (after a note changes).

    Basis: lib/models/note.js#sortNotes — uncompleted to-dos first when asked;
    then each order key (DESC by default, ASC reverses); ties broken by
    user_updated_time, user_created_time, lower-case title and id, ascending.
    """
    def on_top(n):
        return bool(uncompleted_todos_on_top) and _js_truthy(n.get("is_todo")) and not _js_truthy(n.get("todo_completed"))

    def lt(a, b):
        # JS `<`: false when either side is undefined/null or not comparable
        if a is None or b is None:
            return False
        try:
            return a < b
        except TypeError:
            return _js_number(a) < _js_number(b)

    def comp(a, b):
        if a == b:
            return 0
        return -1 if lt(a, b) else 1

    def identical(a, b):
        r = comp(a.get("user_updated_time"), b.get("user_updated_time"))
        if r:
            return r
        r = comp(a.get("user_created_time"), b.get("user_created_time"))
        if r:
            return r
        r = comp((a.get("title") or "").lower(), (b.get("title") or "").lower())
        if r:
            return r
        return comp(a.get("id"), b.get("id"))

    def cmp(a, b):
        if on_top(a) and not on_top(b):
            return -1
        if not on_top(a) and on_top(b):
            return 1
        r = 0
        for o in orders:
            av, bv = a.get(o["by"]), b.get(o["by"])
            if lt(av, bv):
                r = 1
            if lt(bv, av):
                r = -1
            if o.get("dir") == "ASC":
                r = -r
            if r != 0:
                return r
        return identical(a, b)

    return sorted(notes, key=functools.cmp_to_key(cmp))


def _search(conn, table, fields, conditions, params, order, limit):
    """Basis: lib/base-model.js#search, #applySqlOptions."""
    if limit is not None and limit <= 0:
        return []
    field_sql = "*" if fields == "*" else ", ".join("`%s`" % f for f in fields)
    sql = "SELECT " + field_sql + " FROM `" + table + "`"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    if order:
        sql += " ORDER BY " + ", ".join("`%s`%s" % (o["by"], (" " + o["dir"]) if o.get("dir") else "") for o in order)
    if limit:
        sql += " LIMIT %d" % int(limit)
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def note_previews(conn, parent_id, order=None, uncompleted_todos_on_top=False, title_pattern=None,
                  anywhere_pattern=None, item_types=None, fields=None, limit=None,
                  conditions=None, conditions_params=None, table="notes"):
    """Rows of a note list, in the app's order.

    Basis: lib/models/note.js#previews; lib/base-model.js#search.
    - parent_id = the conflict folder id: notes with is_conflict = 1;
      otherwise is_conflict = 0 and, when parent_id is given, that parent.
    - title_pattern / anywhere_pattern: SQL LIKE with '*' turned into '%'
      (title, or title OR body).
    - item_types: subset of ['note', 'todo'].
    - uncompleted_todos_on_top: uncompleted to-dos (is_todo = 1 and
      todo_completed <= 0 or NULL) first, each part in `order`.
    `conn` is a DB-API connection with the notes table as `table`.
    """
    order = DEFAULT_ORDER if not order else order
    conditions = list(conditions or [])
    params = list(conditions_params or [])
    fields = fields or PREVIEW_FIELDS

    if parent_id == CONFLICT_FOLDER_ID:
        conditions.append("is_conflict = 1")
    else:
        conditions.append("is_conflict = 0")
        if parent_id:
            conditions.append("parent_id = ?")
            params.append(parent_id)

    if title_pattern:
        conditions.append("title LIKE ?")
        params.append(title_pattern.replace("*", "%"))

    if anywhere_pattern:
        pattern = anywhere_pattern.replace("*", "%")
        conditions.append("(title LIKE ? OR body LIKE ?)")
        params.extend([pattern, pattern])

    has_notes, has_todos = True, True
    if item_types:
        if "note" not in item_types:
            has_notes = False
        elif "todo" not in item_types:
            has_todos = False

    if uncompleted_todos_on_top and has_todos:
        cond = conditions + ["is_todo = 1", "(todo_completed <= 0 OR todo_completed IS NULL)"]
        uncompleted = _search(conn, table, fields, cond, params, order, limit)
        cond = list(conditions)
        if has_notes and has_todos:
            cond.append("(is_todo = 0 OR (is_todo = 1 AND todo_completed > 0))")
        else:
            cond.append("(is_todo = 1 AND todo_completed > 0)")
        rest_limit = (limit - len(uncompleted)) if limit is not None else None
        rest = _search(conn, table, fields, cond, params, order, rest_limit)
        return uncompleted + rest

    if has_notes and has_todos:
        pass
    elif has_notes:
        conditions.append("is_todo = 0")
    elif has_todos:
        conditions.append("is_todo = 1")

    return _search(conn, table, fields, conditions, params, order, limit)


def mobile_search_pattern(query):
    """Search pattern of the mobile search screen, or None for no search.

    Basis: lib/components/screens/search.js#refreshSearch — words split on
    spaces, empty ones dropped, joined with '*' and wrapped in '*'.
    """
    query = (query or "").strip()
    if not query:
        return None
    words = [w.strip() for w in query.split(" ") if w.strip()]
    return "*" + "*".join(words) + "*"


def cli_search_pattern(query_pattern):
    """Basis: CliClient/app/app.js#refreshNotes ('*' + query_pattern + '*', every notebook)."""
    return "*" + query_pattern + "*"


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

S_INT, S_STRING, S_BOOL = 1, 2, 3

#: key -> (type, default, options or None)
#: Basis: lib/models/setting.js#metadata_; lib/locale.js#supportedLocalesToLanguages
SETTINGS = {
    "activeFolderId": (S_STRING, "", None),
    "firstStart": (S_BOOL, True, None),
    "sync.2.path": (S_STRING, "", None),
    "sync.3.auth": (S_STRING, "", None),
    "sync.target": (S_INT, 3, {"1": "Memory", "2": "File system", "3": "OneDrive"}),
    "sync.1.context": (S_STRING, "", None),
    "sync.2.context": (S_STRING, "", None),
    "sync.3.context": (S_STRING, "", None),
    "sync.4.context": (S_STRING, "", None),
    "sync.5.context": (S_STRING, "", None),
    "sync.6.context": (S_STRING, "", None),
    "editor": (S_STRING, "", None),
    "locale": (S_STRING, DEFAULT_LOCALE, {"en_GB": "English", "fr_FR": "Français"}),
    "uncompletedTodosOnTop": (S_BOOL, True, None),
    "showAdvancedOptions": (S_BOOL, False, None),
    "trackLocation": (S_BOOL, True, None),
    "sync.interval": (S_INT, 300, {"0": "Disabled", "300": "5 minutes", "600": "10 minutes",
                                   "1800": "30 minutes", "3600": "1 hour", "43200": "12 hours",
                                   "86400": "24 hours"}),
    "theme": (S_INT, 1, {"1": "Light", "2": "Dark"}),
}


def setting_format_value(key, value):
    """Value of a setting in memory after a write (the key's form).

    Basis: lib/models/setting.js#formatValue — int: floor(Number(v)) (NaN for
    non-numbers); bool: 'true'/'false' in any case, else Number(v) != 0; text
    as given. Raises KeyError("Unknown key") for an unknown key (settings.R1).
    """
    if key not in SETTINGS:
        raise KeyError("Unknown key: " + key)
    t = SETTINGS[key][0]
    if t == S_INT:
        n = _js_number(value)
        return n if math.isnan(n) or math.isinf(n) else int(math.floor(n))
    if t == S_BOOL:
        if isinstance(value, str):
            v = value.lower()
            if v == "true":
                return True
            if v == "false":
                return False
            return _js_truthy(_js_number(v))
        return _js_truthy(value)
    return value


def setting_value_to_string(key, value):
    """Stored text of a setting value (settings.value).

    Basis: lib/models/setting.js#valueToString — int as integer text ('NaN'
    when not a number), bool '1'/'0', text as is (None stays NULL).
    """
    t = SETTINGS[key][0]
    value = setting_format_value(key, value)
    if t == S_INT:
        return "NaN" if isinstance(value, float) and math.isnan(value) else str(value)
    if t == S_BOOL:
        return "1" if value else "0"
    return value


def setting_read(key, stored, has_row=True):
    """Value read for a key: the stored text formatted, or the default when no row.

    Basis: lib/models/setting.js#value, #load (a stored NULL of a text key,
    e.g. `sync.3.auth` after a failed refresh, reads as NULL).
    """
    if key not in SETTINGS:
        raise KeyError("Unknown key: " + key)
    if not has_row:
        return SETTINGS[key][1]
    return setting_format_value(key, stored)


def setting_is_allowed(key, value, has_row):
    """Whether Setting.setValue accepts this write (settings.R1, settings.R2).

    Basis: lib/models/setting.js#setValue, #isAllowedEnumOption — the key must
    be known; an enum key that already has a row only takes one of its option
    keys (compared as text after formatting); the first write is not checked.
    """
    if key not in SETTINGS:
        return False
    options = SETTINGS[key][2]
    if options is None or not has_row:
        return True
    v = setting_format_value(key, value)
    if isinstance(v, bool):
        v = "true" if v else "false"
    return _js_str(v) in options and bool(options[_js_str(v)])


def closest_supported_locale(name, default_to_english=True):
    """Locale the app picks for an environment locale name.

    Basis: lib/locale.js#closestSupportedLocale — exact match, else the first
    supported locale with the same 2-letter language, else en_GB.
    """
    if name in SUPPORTED_LOCALES:
        return name
    lang = (name if len(name) < 2 else name[:2]).lower()
    for loc in SUPPORTED_LOCALES:
        if loc.split("_")[0] == lang:
            return loc
    return "en_GB" if default_to_english else None


def environment_locale(lang_env):
    """CLI first-start locale from $LANG ('fr_FR.UTF-8' -> 'fr_FR').

    Basis: CliClient/app/app.js#start.
    """
    locale = lang_env or DEFAULT_LOCALE
    return closest_supported_locale(locale.split(".")[0])


# --------------------------------------------------------------------------
# Item file format (sync and export)
# --------------------------------------------------------------------------

def _serialize_format(name, value):
    """Basis: lib/models/base-item.js#serialize_format."""
    if name in _TIME_FIELDS:
        if not _js_truthy(value):
            return ""
        return ms_to_iso(int(_js_number(value)))
    if value is None:
        return ""
    return _js_str(value)


def _filter_item(item, item_type):
    """Basis: lib/base-model.js#filter (true/false -> 1/0) and lib/models/note.js#filter."""
    out = {}
    for k, v in item.items():
        if v is True:
            v = 1
        elif v is False:
            v = 0
        out[k] = v
    if item_type == TYPE_NOTE:
        if "longitude" in out:
            out["longitude"] = _to_fixed(out["longitude"], 8)
        if "latitude" in out:
            out["latitude"] = _to_fixed(out["latitude"], 8)
        if "altitude" in out:
            out["altitude"] = _to_fixed(out["altitude"], 4)
    return out


def serialize_item(item, item_type, field_names=None):
    """Text of `<id>.md` as written to the sync target and by export.

    Basis: lib/models/base-item.js#serialize and the subclasses' serialize
    (lib/models/note.js, folder.js, tag.js, note-tag.js, resource.js): the
    title (when non-empty), a blank line, the body (when non-empty), a blank
    line, then `key: value` lines for every other column in table order and
    finally `type_: <item type>`; times as UTC ISO text ('' when 0); note
    coordinates with 8/8/4 decimals. An empty title or body is left out.
    """
    if field_names is None:
        field_names = list(FIELD_NAMES[item_type]) + ["type_"]
    item = _filter_item(item, item_type)
    item.setdefault("type_", item_type)
    parts = []
    title = item.get("title") if "title" in field_names and "title" in item else None
    body = item.get("body") if "body" in field_names and "body" in item else None
    props = []
    for key in field_names:
        if key in ("title", "body"):
            continue
        props.append(key + ": " + _serialize_format(key, item.get(key)))
    if title:
        parts.append(title)
    if body:
        parts.append(body)
    if props:
        parts.append("\n".join(props))
    return "\n\n".join(parts)


def _unserialize_value(item_type, name, value):
    """Basis: lib/models/base-item.js#unserialize_format; lib/database.js#formatValue."""
    if name.endswith("_"):
        return value
    if name in ("created_time", "updated_time", "user_created_time", "user_updated_time"):
        if not value:
            return 0
        return iso_to_ms(value)
    types = FIELD_TYPES[item_type]
    if name not in types:
        raise KeyError("Unknown field: " + name)
    t = types[name]
    if value is None:
        return None
    if t in (_INT, _NUMERIC):
        n = _js_number(value)
        return int(n) if not math.isnan(n) and not math.isinf(n) and n == int(n) else n
    return value


def unserialize_item(content):
    """Row read back from an `<id>.md` text (sync pull).

    Basis: lib/models/base-item.js#unserialize — properties are read from the
    last line up to the first blank line; what is above is the body, whose
    first line is the title and whose lines after the next one are the body
    (so a note saved with an empty title loses its first two body lines, and
    an empty body is absent). Raises on a property line without ':' or a
    missing `type_`.
    """
    lines = content.split("\n")
    output = {}
    state = "readingProps"
    body = []
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        if state == "readingProps":
            line = line.strip()
            if line == "":
                state = "readingBody"
                continue
            p = line.find(":")
            if p < 0:
                raise ValueError("Invalid property format: " + line + ": " + content)
            output[line[:p].strip()] = line[p + 1:].strip()
        else:
            body.insert(0, line)
    if not output.get("type_"):
        raise ValueError("Missing required property: type_: " + content)
    output["type_"] = int(_js_number(output["type_"]))
    if body:
        title = body[:2]
        body = body[2:]
        output["title"] = title[0]
    if body:
        output["body"] = "\n".join(body)
    item_type = output["type_"]
    for k in list(output.keys()):
        output[k] = _unserialize_value(item_type, k, output[k])
    return output


def serialize_for_edit(title, body):
    """Text of the CLI edit file. Basis: lib/models/note.js#serializeForEdit."""
    return serialize_item({"title": title, "body": body}, TYPE_NOTE, ["title", "body"])


def unserialize_for_edit(content):
    """Title and body read back from the CLI edit file.

    Basis: lib/models/note.js#unserializeForEdit (the text plus
    '\\n\\ntype_: 1' read with `unserialize_item`; missing title/body -> '').
    """
    out = unserialize_item(content + "\n\ntype_: %d" % TYPE_NOTE)
    return {"title": out.get("title") or "", "body": out.get("body") or ""}
