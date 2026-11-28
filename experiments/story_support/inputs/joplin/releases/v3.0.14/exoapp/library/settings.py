"""Setting value logic of Joplin v3.0.14 (joplin.settings).

Setting types: 1 int, 2 string, 3 bool, 4 array, 5 object, 6 button.
Stored form in the ``settings`` table and the keychain: the text from
``value_to_string``; in ``settings.json``: the JSON value itself.
"""

import json
import math

INT, STRING, BOOL, ARRAY, OBJECT, BUTTON = 1, 2, 3, 4, 5, 6


def format_value(setting_type: int, value):
    """Value of the given type from any input, as the app normalizes it.

    int: 0 for falsy, else ``floor(Number(value))``; bool: 'true'/'false'
    strings, else truthiness of the number; array/object: [] / {} for falsy,
    JSON text parsed; string: '' for falsy else text.

    Basis: packages/lib/models/Setting.ts#formatValue.
    """
    if setting_type == INT:
        if not value:
            return 0
        return math.floor(float(value))
    if setting_type == BOOL:
        if isinstance(value, str):
            v = value.lower()
            if v == 'true':
                return True
            if v == 'false':
                return False
            try:
                value = float(v)
            except ValueError:
                value = float('nan')
            return bool(value) and not math.isnan(value)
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
        if not value:
            return ''
        return f'{value}'
    raise ValueError(f'Unhandled value type: {setting_type}')


def value_to_string(setting_type: int, value) -> str:
    """Text written to the ``settings.value`` column (and the keychain).

    int: integer digits; bool: '1'/'0'; array/object: compact JSON ('[]'/'{}'
    when empty); string: the text.

    Basis: packages/lib/models/Setting.ts#valueToString.
    """
    value = format_value(setting_type, value)
    if setting_type == INT:
        return str(int(round(value)))
    if setting_type == BOOL:
        return '1' if value else '0'
    if setting_type == ARRAY:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':')) if value else '[]'
    if setting_type == OBJECT:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':')) if value else '{}'
    if setting_type == STRING:
        return f'{value}' if value else ''
    raise ValueError(f'Unhandled value type: {setting_type}')


def filter_value(key: str, value):
    """Per-key filter applied before storing.

    ``sync.2.path``, ``sync.8.path``: trailing slashes removed ('' when empty);
    ``sync.8.url``, ``sync.8.region``: trimmed.

    Basis: packages/lib/models/Setting.ts#filterValue and the ``filter``
    entries of the metadata; packages/lib/path-utils.ts#rtrimSlashes.
    """
    if key in ('sync.2.path', 'sync.8.path'):
        return value.rstrip('/\\') if value else ''
    if key in ('sync.8.url', 'sync.8.region'):
        return value.strip() if value else ''
    return value


def set_value(key: str, setting_type: int, value, current_exists: bool,
              options=None, minimum=None, maximum=None):
    """Value the app keeps after ``Setting.setValue``.

    The value is formatted and filtered. When the key already has a value
    (``current_exists``): an enum key (``options`` given) refuses a value that
    is not one of the option keys (ValueError "Invalid option value"), and a
    number is clamped to ``minimum``/``maximum``. A key set for the first time
    is stored without these two checks, as in the app.

    Basis: packages/lib/models/Setting.ts#setValue, #isAllowedEnumOption.
    """
    value = format_value(setting_type, value)
    value = filter_value(key, value)
    if current_exists:
        if options is not None:
            labels = {str(k): v for k, v in options.items()}
            if not labels.get(str(value)):
                raise ValueError(f'Invalid option value: "{value}". Possible values are: '
                                 + ', '.join(f'{k}: {v}' for k, v in labels.items()) + '.')
        if minimum is not None and value < minimum:
            value = minimum
        if maximum is not None and value > maximum:
            value = maximum
    return value


def plugin_setting_key(plugin_id: str, name: str) -> str:
    """Key of a setting registered by a plugin: ``plugin-<pluginId>.<name>``.

    Basis: packages/lib/services/plugins/utils/getPluginSettingKeyPrefix.ts.
    """
    return f'plugin-{plugin_id}.{name}'


def validate_registered_key(key: str) -> None:
    """Checks the app makes when a plugin registers a setting key: not empty,
    at most 128 characters, only ``a-zA-Z0-9_-.``.

    Basis: packages/lib/models/Setting.ts#validateKey.
    """
    import re
    if not key:
        raise ValueError('Cannot register empty key')
    if len(key) > 128:
        raise ValueError(f'Key length cannot be longer than 128 characters: {key}')
    if not re.match(r'^[a-zA-Z0-9_\-.]+$', key):
        raise ValueError(f'Key must only contain characters /a-zA-Z0-9_-./ : {key}')


def serialize_notes_parent(parent_type: str, selected_item_id: str) -> str:
    """Stored form of setting ``notesParent``: JSON ``{"type", "selectedItemId"}``
    with type Folder, Tag or SmartFilter.

    Basis: packages/lib/reducer.ts#serializeNotesParent, #getNotesParent.
    """
    return json.dumps({'type': parent_type, 'selectedItemId': selected_item_id},
                      separators=(',', ':'))
