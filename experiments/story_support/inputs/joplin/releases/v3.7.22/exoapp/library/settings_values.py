"""Setting values of Joplin v3.7.22 (`settings` rows, settings.json, keychain).

Types: 1 Int, 2 String, 3 Bool, 4 Array, 5 Object, 6 Button (never stored).
"""

import json
import math
import re

INT, STRING, BOOL, ARRAY, OBJECT, BUTTON = 1, 2, 3, 4, 5, 6

_KEY_RE = re.compile(r"^[a-zA-Z0-9_\-.]+$")


def is_valid_custom_key(key: str) -> bool:
    """A key a plugin may register: non-empty, ≤128 chars, only a-z A-Z 0-9 _ - .

    Basis: lib/models/Setting.ts#validateKey.
    """
    return bool(key) and len(key) <= 128 and bool(_KEY_RE.match(key))


def format_value(setting_type: int, value):
    """Value in memory form after `Setting.formatValue`.

    Int: falsy → 0, else floor(Number(value)) (a non-number stays NaN);
    Bool: 'true'/'false' strings, else truthiness of Number(value);
    Array/Object: JSON-decoded strings, falsy → []/{}; String: falsy → ''.

    Basis: lib/models/Setting.ts#formatValue.
    """
    if setting_type == INT:
        if not value:
            return 0
        try:
            return math.floor(float(value))
        except (TypeError, ValueError):
            return float("nan")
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
        if not value:
            return ""
        return str(value)
    raise ValueError(f"Unhandled value type: {setting_type}")


def value_to_string(setting_type: int, value) -> str:
    """Text stored in `settings.value`: Int as integer, Bool '1'/'0', Array/Object JSON, String as is.

    Basis: lib/models/Setting.ts#valueToString.
    """
    v = format_value(setting_type, value)
    if setting_type == INT:
        return str(int(v)) if not (isinstance(v, float) and math.isnan(v)) else "NaN"
    if setting_type == BOOL:
        return "1" if v else "0"
    if setting_type == ARRAY:
        return json.dumps(v, ensure_ascii=False, separators=(",", ":")) if v else "[]"
    if setting_type == OBJECT:
        return json.dumps(v, ensure_ascii=False, separators=(",", ":")) if v else "{}"
    if setting_type == STRING:
        return f"{v}" if v else ""
    raise ValueError(f"Unhandled value type: {setting_type}")


def _rtrim_slashes(s: str) -> str:
    return re.sub(r"[/\\]+$", "", s)


SETTING_FILTERS = {
    "sync.2.path": lambda v: _rtrim_slashes(v) if v else "",
    "sync.8.path": lambda v: _rtrim_slashes(v) if v else "",
    "sync.8.url": lambda v: v.strip() if v else "",
    "sync.8.region": lambda v: v.strip() if v else "",
}
"""Per-key filters applied on every write and load. Basis: lib/models/settings/builtInMetadata.ts (`filter`)."""


def prepare_setting_write(key: str, setting_type: int, value, minimum=None, maximum=None):
    """Value a setting write stores: formatted, filtered, then clamped to [minimum, maximum].

    Clamping replaces an out-of-range number by the bound; it does not refuse
    the write. Enum checks are separate (`is_allowed_enum_value`).

    Basis: lib/models/Setting.ts#setValue (processValue).
    """
    v = format_value(setting_type, value)
    f = SETTING_FILTERS.get(key)
    if f:
        v = f(v)
    if minimum is not None and v < minimum:
        v = minimum
    if maximum is not None and v > maximum:
        v = maximum
    return v


def is_allowed_enum_value(options: dict, value) -> bool:
    """An enum setting accepts a value only if it is a key of its options with a non-empty label.

    Options keys are strings; the app looks up `options[value]`, so 300 and
    '300' both match '300'.

    Basis: lib/models/Setting.ts#isAllowedEnumOption, #setValue.
    """
    if isinstance(value, bool):
        key = "true" if value else "false"
    elif isinstance(value, float) and value == int(value):
        key = str(int(value))
    else:
        key = str(value)
    return bool(options.get(key))


CONFLICTING_SETTINGS = [
    ("plugin-io.github.personalizedrefrigerator.codemirror6-settings.hideMarkdown", "some", "none", "editor.inlineRendering", True, False),
    ("plugin-plugin.calebjohn.rich-markdown.inlineImages", True, False, "editor.imageRendering", True, False),
]
"""(key1, value1, alternate1, key2, value2, alternate2). Basis: lib/models/Setting.ts#conflictingSettings."""


def conflicting_setting_changes(key: str, value, existing_keys) -> dict:
    """Other settings changed together with a write so two settings do not both turn on the same thing.

    Setting key1 to value1 sets key2 to alternate2, and the reverse; only for
    keys that exist (plugin keys exist only when the plugin registered them).

    Basis: lib/models/Setting.ts#setValue (conflictingSettings loop).
    """
    out = {}
    for k1, v1, a1, k2, v2, a2 in CONFLICTING_SETTINGS:
        if k1 == key and v1 == value and k2 in existing_keys:
            out[k2] = a2
        elif k2 == key and v2 == value and k1 in existing_keys:
            out[k1] = a1
    return out


def sync_target_change_refusal(old_target: int, new_target: int, idle_unencrypted_resource_count: int,
                               fetch_error_count: int, disabled_unignored_sync_item_count: int) -> str:
    """Message refusing a change of `sync.target`, or '' when the change is allowed.

    Only a change between two non-zero targets is checked. It is refused while
    an unencrypted attachment waits for download (fetch_status 0), while an
    attachment has a download error (fetch_status 3), or while items of the
    current target are sync-disabled and not ignored.

    Basis: lib/models/settings/settingValidations.ts ('sync.target');
    lib/models/Resource.ts#needToBeFetched, #downloadStatusCounts;
    lib/models/BaseItem.ts#syncDisabledItemsCount.
    """
    if old_target == new_target or old_target == 0 or new_target == 0:
        return ""
    reason = ""
    if idle_unencrypted_resource_count:
        reason = 'Some attachments need to be downloaded. Set the attachment download mode to "always" and try again.'
    elif fetch_error_count > 0:
        reason = "Some attachments could not be downloaded. Please try to download them again."
    elif disabled_unignored_sync_item_count > 0:
        reason = "Some items could not be synchronised. Please try to synchronise them first."
    if not reason:
        return ""
    return f"The sync target cannot be changed for the following reason: {reason}"
