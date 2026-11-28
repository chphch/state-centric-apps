"""Settings, page and configuration logic of Grocy v2.1.0 (commit e69346089472).

The settings merge, the page's night-mode and auto-reload decisions, the
database change time, and how installation settings are read. Rows are dicts
keyed by the state schema's column names. Standard library only. Paths are
relative to the app repository.
"""

import os
import time
from datetime import datetime, timedelta


def _bool_val(value):
    if value is None:
        return False
    if value is True:
        return True
    return str(value).lower() in ('true', '1', 'on')


def user_settings_with_defaults(setting_rows: list, user_id: int, defaults: dict) -> dict:
    """A user's settings as every page gets them (Grocy.UserSettings).

    The config defaults (config-dist.php DefaultUserSetting: booleans,
    'HH:mm' texts, -1) overlaid by the user's stored rows (key -> value
    text), as PHP array_merge does for text keys.
    basis: services/UsersService.php#GetUserSettings; config-dist.php.
    """
    merged = dict(defaults)
    for row in setting_rows:
        try:
            same = float(row.get('user_id')) == float(user_id)
        except (TypeError, ValueError):
            same = str(row.get('user_id')) == str(user_id)
        if same:
            merged[row.get('key')] = row.get('value')
    return merged


def night_mode_inside_range(time_from: str, time_to: str, goes_over_midnight: bool, now: datetime):
    """The page's night-mode check: True inside the range, False outside, None to skip.

    Both times are read strictly as 'HH:mm' on today's date. When the start
    is invalid the check is skipped (None); an invalid end is not caught
    (the code tests `!end.isValid` without calling it) and so reads as
    outside. With goes_over_midnight the end moves to tomorrow. Inside
    means start <= now <= end, so with an over-midnight range the hours
    after midnight count as outside, as in the app. The caller writes
    currently_inside_night_mode_range when the result differs from what the
    page shows (user_settings.C2).
    basis: public/js/grocy_nightmode.js#CheckNightMode.
    """
    def parse(text):
        try:
            if not isinstance(text, str) or len(text) != 5 or text[2] != ':':
                return None
            t = datetime.strptime(text, '%H:%M')
            return now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
        except ValueError:
            return None

    start, end = parse(time_from), parse(time_to)
    if start is None:
        return None
    if end is None:
        return False
    if _bool_val(goes_over_midnight):
        end = end + timedelta(days=1)
    return start <= now <= end


def should_reload(new_changed_time: str, page: dict, auto_reload_setting, fullscreen: bool = False) -> bool:
    """Whether the page reloads after a database-change poll (page_state.C1).

    True when new_changed_time is later than page['db_changed_time'] and
    idle_seconds >= 50, the user setting auto_reload_on_db_change reads as
    on, no form on the page is dirty and no card is fullscreen. Whatever the
    answer, the page then stores new_changed_time when it was later.
    basis: public/js/grocy_dbchangedhandling.js.
    """
    seen = page.get('db_changed_time')
    if seen is None:
        seen = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    if not str(new_changed_time) > str(seen):
        return False
    return (int(page.get('idle_seconds') or 0) >= 50 and _bool_val(auto_reload_setting)
            and not page.get('form_dirty') and not fullscreen)


def db_changed_time(db_path: str) -> str:
    """GET /api/system/db-changed-time: the database file's mtime in server local time.

    basis: services/DatabaseService.php#GetDbChangedTime.
    """
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(db_path)))


def read_setting(name: str, data_path: str, file_values: dict, default):
    """An installation setting's value (grocy.config).

    The content of <data path>/settingoverrides/<name>.txt when that file
    exists, else the environment variable GROCY_<name>, else the value
    data/config.php gives (file_values), else the config-dist.php default.
    Values from the file or environment are text, so 'false' there is a
    true value for PHP `if` tests and is never `=== false` (DISABLE_URL_REWRITING).
    basis: helpers/extensions.php#Setting; app.php.
    """
    override = os.path.join(data_path, 'settingoverrides', name + '.txt')
    if os.path.exists(override):
        with open(override, 'r', encoding='utf-8', errors='surrogateescape') as f:
            return f.read()
    env = os.environ.get('GROCY_' + name)
    if env is not None:
        return env
    if name in file_values:
        return file_values[name]
    return default
