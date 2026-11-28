"""Shared helpers for the Grocy v3.1.3 minimal library.

`state` is a dict from table name (as in the state schema, without the
`grocy.` prefix) to a list of row dicts holding stored values. Functions in
this library read and change `state` in place the way the app's PHP services
and SQLite triggers change the database.

Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import time as _time


class GrocyError(Exception):
    """A write the app refuses; the message is the app's error message.

    Basis: every service throws \\Exception with a message that the API
    returns as `error_message` (controllers/BaseApiController.php#GenericErrorResponse).
    """


# Column defaults from the DDL of migrations/0001.sql … 0156.sql (final shape).
DEFAULTS = {
    "products": {"active": 1, "min_stock_amount": 0, "default_best_before_days": 0,
                 "default_best_before_days_after_open": 0,
                 "default_best_before_days_after_freezing": 0,
                 "default_best_before_days_after_thawing": 0,
                 "enable_tare_weight_handling": 0, "tare_weight": 0,
                 "not_check_stock_fulfillment_for_recipes": 0,
                 "cumulate_min_stock_amount_of_sub_products": 0, "due_type": 1,
                 "quick_consume_amount": 1, "hide_on_stock_overview": 0,
                 "default_stock_label_type": 0, "should_not_be_frozen": 0},
    "locations": {"is_freezer": 0},
    "stock": {"open": 0},
    "stock_log": {"spoiled": 0, "undone": 0, "user_id": 1},
    "shopping_list": {"amount": 0, "shopping_list_id": 1, "done": 0},
    "recipes": {"base_servings": 1, "desired_servings": 1, "not_check_shoppinglist": 0,
                "type": "normal"},
    "recipes_pos": {"amount": 0, "only_check_single_unit_in_stock": 0,
                    "not_check_stock_fulfillment": 0, "price_factor": 1},
    "recipes_nestings": {"servings": 1},
    "meal_plan": {"type": "recipe", "recipe_servings": 1, "product_amount": 0, "done": 0,
                  "section_id": -1},
    "chores": {"track_date_only": 0, "rollover": 0, "consume_product_on_execution": 0,
               "period_interval": 1, "active": 1},
    "chores_log": {"undone": 0},
    "batteries": {"charge_interval_days": 0, "active": 1},
    "battery_charge_cycles": {"undone": 0},
    "tasks": {"done": 0},
    "userfields": {"show_as_column_in_tables": 0, "input_required": 0},
    "userentities": {"show_in_sidebar_menu": 1},
    "api_keys": {"key_type": "default"},
}

# Tables whose rows carry row_created_timestamp (datetime('now', 'localtime')).
TIMESTAMPED = {
    "products", "product_barcodes", "product_groups", "locations", "shopping_locations",
    "quantity_units", "quantity_unit_conversions", "stock", "stock_log", "shopping_lists",
    "shopping_list", "recipes", "recipes_pos", "recipes_nestings", "meal_plan",
    "meal_plan_sections", "chores", "chores_log", "batteries", "battery_charge_cycles",
    "tasks", "task_categories", "equipment", "users", "api_keys", "userfields",
    "userentities", "userobjects",
}
# sessions.row_created_timestamp, user_settings.row_created_timestamp/row_updated_timestamp
# and userfield_values.row_created_timestamp are written by the app but never read, and
# are left out of the state schema (see v3.1.3.list.md §5).


def rows(state: dict, table: str) -> list:
    """The list of rows of `table` (created empty when missing)."""
    return state.setdefault(table, [])


def next_id(state: dict, table: str) -> int:
    """Next AUTOINCREMENT id: one above the highest id ever used.

    Basis: every table is `id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT`
    (migrations); SQLite keeps the highest id in sqlite_sequence, mirrored
    here in state["sqlite_sequence"].
    """
    seq = state.setdefault("sqlite_sequence", {})
    ids = [int(r["id"]) for r in rows(state, table) if r.get("id") is not None]
    nxt = max([seq.get(table, 0)] + ids) + 1
    seq[table] = nxt
    return nxt


def insert(state: dict, table: str, row: dict, now: _dt.datetime | None = None) -> dict:
    """Insert `row` into `table` filling id, DDL defaults and row_created_timestamp.

    Basis: DDL defaults of the migrations; `row_created_timestamp DATETIME
    DEFAULT (datetime('now', 'localtime'))`.
    """
    new = dict(DEFAULTS.get(table, {}))
    new.update({k: v for k, v in row.items()})
    if new.get("id") is None:
        new["id"] = next_id(state, table)
    else:
        seq = state.setdefault("sqlite_sequence", {})
        seq[table] = max(seq.get(table, 0), int(new["id"]))
    if table in TIMESTAMPED and new.get("row_created_timestamp") is None:
        new["row_created_timestamp"] = now_text(now)
    rows(state, table).append(new)
    return new


def delete_where(state: dict, table: str, pred) -> list:
    """Delete the rows of `table` for which pred(row) is true; return them."""
    keep, gone = [], []
    for r in rows(state, table):
        (gone if pred(r) else keep).append(r)
    state[table] = keep
    return gone


def find(state: dict, table: str, **where):
    """First row of `table` whose columns equal `where` (loosely, as PHP ==), else None."""
    for r in rows(state, table):
        if all(loose_eq(r.get(k), v) for k, v in where.items()):
            return r
    return None


def by_id(state: dict, table: str, row_id):
    return find(state, table, id=row_id)


def now_text(now: _dt.datetime | None = None) -> str:
    """Local time as SQLite datetime('now','localtime') / PHP date('Y-m-d H:i:s')."""
    now = now or _dt.datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")


def day_text(day: _dt.date | _dt.datetime | None = None) -> str:
    """Local day as PHP date('Y-m-d')."""
    day = day or _dt.date.today()
    return day.strftime("%Y-%m-%d")


def add_days(day: _dt.date, days) -> str:
    """PHP date('Y-m-d', strtotime('+N days')) relative to `day`."""
    return day_text(day + _dt.timedelta(days=int(days)))


def min_amount(decimals) -> float:
    """The minimum amount for a number of decimal places.

    Basis: controllers/BaseController.php#render (DEFAULT_MIN_AMOUNT) and
    services/StockService.php#RemoveProductFromShoppingList:
    1 when decimals <= 0, else 0.0…01 with `decimals` places.
    """
    d = int(decimals)
    if d <= 0:
        return 1.0
    return float("0." + "0" * (d - 1) + "1")


def num(value, default=0.0) -> float:
    """Stored number as float; NULL/empty as `default` (SQLite IFNULL / PHP floatval)."""
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def truthy(value) -> bool:
    """Flag stored as 0/1 (or '0'/'1', true/false) read as the app reads it (`= 1`)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true")
    try:
        return float(value) == 1
    except (TypeError, ValueError):
        return False


def php_empty(value) -> bool:
    """PHP empty(): NULL, '', '0', 0, 0.0, False, empty list."""
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return value in ("", "0")
    if isinstance(value, (int, float)):
        return value == 0
    if isinstance(value, (list, tuple, dict)):
        return len(value) == 0
    return False


def _numeric(value):
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip()) if value.strip() != "" else None
        except ValueError:
            return None
    return None


def loose_eq(a, b) -> bool:
    """PHP 8 `==` for the scalar values the app compares (ids, stock ids, dates)."""
    if a is None or b is None:
        other = b if a is None else a
        return other is None or other == "" or other is False or (
            isinstance(other, (int, float)) and not isinstance(other, bool) and other == 0)
    na, nb = _numeric(a), _numeric(b)
    if na is not None and nb is not None:
        return na == nb
    return str(a) == str(b)


def php_bool(value) -> bool:
    """PHP boolval() for request values: false for NULL, '', '0', 0, false."""
    return not php_empty(value)


def sql_round(value, digits: int = 2):
    """SQLite ROUND(x, n) / PHP round(): halves away from zero; NULL stays NULL."""
    if value is None:
        return None
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(repr(float(value))).quantize(q, rounding=ROUND_HALF_UP))


def text_min(values):
    """SQL MIN over text values, ignoring NULLs; None when all are NULL."""
    vals = [str(v) for v in values if v is not None]
    return min(vals) if vals else None


def text_max(values):
    """SQL MAX over text values, ignoring NULLs; None when all are NULL."""
    vals = [str(v) for v in values if v is not None]
    return max(vals) if vals else None


# Installation settings the library reads, with the defaults of config-dist.php.
CONFIG_DEFAULTS = {
    "MODE": "production",
    "DEFAULT_LOCALE": "en",
    "CURRENCY": "USD",
    "DEFAULT_PERMISSIONS": ["ADMIN"],
    "LABEL_PRINTER_WEBHOOK": "",
    "LABEL_PRINTER_RUN_SERVER": True,
    "LABEL_PRINTER_PARAMS": {"font_family": "Source Sans Pro (Regular)"},
    "LABEL_PRINTER_HOOK_JSON": False,
    "TPRINTER_IS_NETWORK_PRINTER": False,
    "TPRINTER_PRINT_QUANTITY_NAME": True,
    "TPRINTER_PRINT_NOTES": True,
    "TPRINTER_IP": "127.0.0.1",
    "TPRINTER_PORT": 9100,
    "TPRINTER_CONNECTOR": "/dev/usb/lp0",
    "FEATURE_FLAG_STOCK": True,
    "FEATURE_FLAG_SHOPPINGLIST": True,
    "FEATURE_FLAG_RECIPES": True,
    "FEATURE_FLAG_CHORES": True,
    "FEATURE_FLAG_TASKS": True,
    "FEATURE_FLAG_BATTERIES": True,
    "FEATURE_FLAG_EQUIPMENT": True,
    "FEATURE_FLAG_CALENDAR": True,
    "FEATURE_FLAG_LABEL_PRINTER": False,
    "FEATURE_FLAG_STOCK_PRICE_TRACKING": True,
    "FEATURE_FLAG_STOCK_LOCATION_TRACKING": True,
    "FEATURE_FLAG_STOCK_BEST_BEFORE_DATE_TRACKING": True,
    "FEATURE_FLAG_STOCK_PRODUCT_OPENED_TRACKING": True,
    "FEATURE_FLAG_STOCK_PRODUCT_FREEZING": True,
    "FEATURE_FLAG_SHOPPINGLIST_MULTIPLE_LISTS": True,
    "FEATURE_FLAG_CHORES_ASSIGNMENTS": True,
    "FEATURE_FLAG_THERMAL_PRINTER": False,
    "FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT": True,
}


def cfg(config: dict | None, name: str):
    """Value of an installation setting, falling back to config-dist.php.

    Basis: helpers/extensions.php#Setting (data/config.php, settingoverrides,
    environment, then config-dist.php).
    """
    if config and name in config:
        return config[name]
    return CONFIG_DEFAULTS.get(name)


_last_uniqid = [None]


def uniqid(prefix: str = "", now: float | None = None) -> str:
    """PHP uniqid(): prefix + 8 hex digits of the seconds + 5 hex digits of the microseconds.

    Basis: services/StockService.php (stock_id, transaction_id, correlation_id
    use uniqid(), per-unit label stock ids use uniqid('x')). Consecutive calls
    within one microsecond are made distinct by stepping the microseconds,
    as PHP does by sleeping one microsecond.
    """
    t = _time.time() if now is None else now
    sec = int(t)
    usec = int(round((t - sec) * 1_000_000)) % 1_000_000
    if _last_uniqid[0] is not None and (sec, usec) <= _last_uniqid[0]:
        sec, usec = _last_uniqid[0]
        usec += 1
        if usec >= 1_000_000:
            sec, usec = sec + 1, 0
    _last_uniqid[0] = (sec, usec)
    return "%s%08x%05x" % (prefix, sec, usec)
