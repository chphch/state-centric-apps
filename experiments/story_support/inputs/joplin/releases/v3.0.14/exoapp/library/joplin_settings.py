"""Setting values of Joplin v3.0.14.

A setting is stored as text in the `value` column of joplin.settings (and as a
JSON value in settings.json on desktop, or in the OS keychain for secure keys).
Setting types: 1 int, 2 string, 3 bool, 4 array, 5 object.
"""

import json
import math

INT, STRING, BOOL, ARRAY, OBJECT = 1, 2, 3, 4, 5


def format_value(setting_type: int, value):
    """Convert a raw value to the setting's type, as the app does on every
    read and write.

    int: empty/false → 0, else floor of the number; bool: "true"/"false"
    (any case), else the truthiness of the number; array/object: parsed from
    JSON text, empty → [] / {}; string: empty → "", else the text.

    Basis: packages/lib/models/Setting.ts#formatValue.
    """
    if setting_type == INT:
        return 0 if not value else math.floor(float(value))
    if setting_type == BOOL:
        if isinstance(value, str):
            v = value.lower()
            if v == "true":
                return True
            if v == "false":
                return False
            try:
                value = float(v) if v.strip() else 0
            except ValueError:
                return False  # Number('abc') is NaN, which is falsy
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
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return json.loads(value)
        return {}
    if setting_type == STRING:
        return "" if not value else f"{value}"
    raise ValueError(f"Unhandled value type: {setting_type}")


def value_to_string(setting_type: int, value) -> str:
    """Text written to the `value` column of the settings table.

    int → digits (toFixed(0)); bool → "1"/"0"; array → JSON ("[]" when
    empty); object → JSON ("{}" when empty); string → text ("" when empty).

    Basis: packages/lib/models/Setting.ts#valueToString.
    """
    value = format_value(setting_type, value)
    if setting_type == INT:
        return str(int(round(value)))
    if setting_type == BOOL:
        return "1" if value else "0"
    if setting_type == ARRAY:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")) if value is not None else "[]"
    if setting_type == OBJECT:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")) if value is not None else "{}"
    if setting_type == STRING:
        return f"{value}" if value else ""
    raise ValueError(f"Unhandled value type: {setting_type}")


def clamp(value, minimum=None, maximum=None):
    """Bring a numeric setting into its [minimum, maximum] range.

    Basis: packages/lib/models/Setting.ts#setValue (`if ('minimum' in md &&
    value < md.minimum) value = md.minimum`, same for maximum). The clamp is
    applied only when the key already has a value in the cache.
    """
    if minimum is not None and value < minimum:
        value = minimum
    if maximum is not None and value > maximum:
        value = maximum
    return value


def rtrim_slashes(path: str) -> str:
    """Filter of the sync directory/bucket paths: trailing '/' and '\\' removed.

    Basis: packages/lib/models/Setting.ts#metadata ('sync.2.path',
    'sync.8.path' filter → path-utils rtrimSlashes).
    """
    return path.rstrip("/\\") if path else ""


def notes_order(field: str, reverse: bool):
    """Order of the note list for the settings notes.sortOrder.field and
    notes.sortOrder.reverse: "order" → order DESC then user_created_time DESC;
    any other field → that field, DESC when reverse else ASC.

    Basis: packages/lib/reducer.ts#notesOrder.
    """
    if field == "order":
        return [{"by": "order", "dir": "DESC"}, {"by": "user_created_time", "dir": "DESC"}]
    return [{"by": field, "dir": "DESC" if reverse else "ASC"}]


def notes_parent_value(notes_parent_type: str, selected_item_id: str) -> str:
    """Text of the setting notesParent: JSON {"type": ..., "selectedItemId": ...}.
    A notes parent type other than Folder, Tag or SmartFilter is saved as
    Folder with the selected folder id.

    Basis: packages/lib/reducer.ts#getNotesParent, #serializeNotesParent;
    packages/lib/BaseApplication.ts#generalMiddleware.
    """
    return json.dumps({"type": notes_parent_type, "selectedItemId": selected_item_id},
                      ensure_ascii=False, separators=(",", ":"))
