"""Server settings, user settings and the page's timed behaviour of Grocy v2.5.0."""

import os
import time as _time
from datetime import datetime, timedelta

DEFAULT_SETTINGS = {
    "MODE": "production", "CULTURE": "en", "CALENDAR_FIRST_DAY_OF_WEEK": "", "CALENDAR_SHOW_WEEK_OF_YEAR": True,
    "CURRENCY": "USD", "BASE_URL": "/", "STOCK_BARCODE_LOOKUP_PLUGIN": "DemoBarcodeLookupPlugin",
    "DISABLE_URL_REWRITING": False, "ENTRY_PAGE": "stock", "DISABLE_AUTH": False,
    "DISABLE_BROWSER_BARCODE_CAMERA_SCANNING": False,
    "FEATURE_FLAG_STOCK": True, "FEATURE_FLAG_SHOPPINGLIST": True, "FEATURE_FLAG_RECIPES": True,
    "FEATURE_FLAG_CHORES": True, "FEATURE_FLAG_TASKS": True, "FEATURE_FLAG_BATTERIES": True,
    "FEATURE_FLAG_EQUIPMENT": True, "FEATURE_FLAG_CALENDAR": True,
    "FEATURE_FLAG_STOCK_PRICE_TRACKING": True, "FEATURE_FLAG_STOCK_LOCATION_TRACKING": True,
    "FEATURE_FLAG_STOCK_BEST_BEFORE_DATE_TRACKING": True, "FEATURE_FLAG_STOCK_PRODUCT_OPENED_TRACKING": True,
    "FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT": True,
}
"""Basis: config-dist.php (Setting(...))."""

DEFAULT_USER_SETTINGS = {
    "night_mode_enabled": False, "auto_night_mode_enabled": False,
    "auto_night_mode_time_range_from": "20:00", "auto_night_mode_time_range_to": "07:00",
    "auto_night_mode_time_range_goes_over_midnight": True, "currently_inside_night_mode_range": False,
    "product_presets_location_id": -1, "product_presets_product_group_id": -1, "product_presets_qu_id": -1,
    "stock_expring_soon_days": 5, "stock_default_purchase_amount": 0, "stock_default_consume_amount": 1,
    "chores_due_soon_days": 5, "batteries_due_soon_days": 5, "tasks_due_soon_days": 5,
    "auto_reload_on_db_change": True, "show_clock_in_header": False,
    "shopping_list_to_stock_workflow_auto_submit_when_prefilled": False,
}
"""Basis: config-dist.php (DefaultUserSetting(...))."""

IDLE_SECONDS_BEFORE_RELOAD = 50


def resolve_setting(name, data_path, environ=None, config_php_values=None):
    """Setting(): the first of data/settingoverrides/<NAME>.txt (raw text), env GROCY_<NAME>
    ('true'/'false' in any case become booleans, other text stays text), data/config.php's value,
    and the config-dist.php default.

    A settingoverrides file holding 'false' gives the text 'false', which PHP treats as true.
    Basis: helpers/extensions.php#Setting; app.php; config-dist.php.
    """
    environ = os.environ if environ is None else environ
    path = os.path.join(data_path, "settingoverrides", name + ".txt")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    env = environ.get("GROCY_" + name)
    if env is not None:
        if env.lower() == "true":
            return True
        if env.lower() == "false":
            return False
        return env
    if config_php_values and name in config_php_values:
        return config_php_values[name]
    return DEFAULT_SETTINGS.get(name)


def bool_val(value):
    """The page's BoolVal(): true when the value as lower-case text is 'true', '1' or 'on'.

    Basis: public/js/extensions.js#BoolVal.
    """
    if value is True:
        return True
    return str(value).lower() in ("true", "1", "on")


def user_settings(rows, user_id, defaults=None):
    """UsersService::GetUserSettings: the defaults overlaid with the user's stored key/value rows.

    Basis: services/UsersService.php#GetUserSettings.
    """
    merged = dict(DEFAULT_USER_SETTINGS if defaults is None else defaults)
    for r in rows:
        if str(r.get("user_id")) == str(user_id):
            merged[r.get("key")] = r.get("value")
    return merged


def night_mode_inside(settings, now):
    """CheckNightMode: True inside the auto night mode range, False outside, None when auto night mode is off or the times are unreadable.

    The range is today's 'from' to today's 'to' (+1 day when it goes over midnight), both inclusive.
    Basis: public/js/grocy_nightmode.js#CheckNightMode.
    """
    if not bool_val(settings.get("auto_night_mode_enabled")):
        return None

    def at(text):
        try:
            t = datetime.strptime(str(text), "%H:%M")
        except ValueError:
            return None
        return now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)

    start, end = at(settings.get("auto_night_mode_time_range_from")), at(settings.get("auto_night_mode_time_range_to"))
    if start is None:
        return None
    if end is None:
        return False
    if bool_val(settings.get("auto_night_mode_time_range_goes_over_midnight")):
        end = end + timedelta(days=1)
    return start <= now <= end


def should_reload(seen_changed_time, changed_time, idle_seconds, settings, form_dirty, fullscreen_card):
    """The minute poll of an open page: reload when the DB change time moved, the page idled >= 50 s,
    auto_reload_on_db_change is on, no form is dirty and no card is fullscreen.

    Basis: public/js/grocy_dbchangedhandling.js.
    """
    if changed_time is None or seen_changed_time is None or not changed_time > seen_changed_time:
        return False
    return (idle_seconds >= IDLE_SECONDS_BEFORE_RELOAD and bool_val(settings.get("auto_reload_on_db_change"))
            and not form_dirty and not fullscreen_card)


def db_changed_time(db_path):
    """GET /api/system/db-changed-time: the DB file's modification time, server local 'YYYY-MM-DD HH:MM:SS'.

    Basis: services/DatabaseService.php#GetDbChangedTime.
    """
    return _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(os.path.getmtime(db_path)))


def restore_db_changed_time(db_path, changed_time):
    """Set the DB file's modification time back (after a last_used write by a session or API-key check).

    Basis: services/DatabaseService.php#SetDbChangedTime; services/SessionService.php#IsValidSession;
    services/ApiKeyService.php#IsValidApiKey.
    """
    ts = _time.mktime(_time.strptime(changed_time, "%Y-%m-%d %H:%M:%S"))
    os.utime(db_path, (ts, ts))


def entry_page(settings):
    """SystemController::GetEntryPageRelative: the page '/' redirects to (ENTRY_PAGE when its feature is on, else /about).

    Basis: controllers/SystemController.php#GetEntryPageRelative.
    """
    pages = {"stock": ("FEATURE_FLAG_STOCK", "/stockoverview"), "shoppinglist": ("FEATURE_FLAG_SHOPPINGLIST", "/shoppinglist"),
             "recipes": ("FEATURE_FLAG_RECIPES", "/recipes"), "chores": ("FEATURE_FLAG_CHORES", "/choresoverview"),
             "tasks": ("FEATURE_FLAG_TASKS", "/tasks"), "batteries": ("FEATURE_FLAG_BATTERIES", "/batteriesoverview"),
             "equipment": ("FEATURE_FLAG_EQUIPMENT", "/equipment"), "calendar": ("FEATURE_FLAG_CALENDAR", "/calendar")}
    page = settings.get("ENTRY_PAGE", "stock")
    if page in pages and settings.get(pages[page][0]):
        return pages[page][1]
    return "/about"
