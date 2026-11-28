"""PHP 7 and SQLite value semantics that Grocy's logic depends on.

These helpers are used by the other modules; each one copies what PHP 7.2+
(composer.json requires php >= 7.2) or SQLite does with a stored value.
"""

import math
import re

_NUM_RE = re.compile(r"^[ \t\n\r\v\f]*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
_LEADING_NUM_RE = re.compile(r"^[ \t\n\r\v\f]*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


def php_is_numeric(value):
    """PHP 7 is_numeric(): ints, floats and numeric strings (leading whitespace allowed, trailing not).

    Basis: used by controllers/StockApiController.php (price, location_id, list_id, product_id checks).
    """
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return True
    return isinstance(value, str) and bool(_NUM_RE.match(value))


def php_empty(value):
    """PHP empty(): None, False, 0, 0.0, '', '0' and empty containers are empty.

    Basis: helpers/extensions.php#GetUserDisplayName; controllers/*ApiController.php (!empty checks).
    """
    if value is None or value is False:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 0
    if isinstance(value, str):
        return value == "" or value == "0"
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def php_to_number(value):
    """PHP 7 numeric conversion of a value (leading numeric prefix of a string, else 0)."""
    if value is None or value is False:
        return 0
    if value is True:
        return 1
    if isinstance(value, (int, float)):
        return value
    m = _LEADING_NUM_RE.match(str(value))
    if not m:
        return 0
    text = m.group(0).strip()
    num = float(text)
    return int(num) if num.is_integer() and "." not in text and "e" not in text.lower() else num


def php_intval(value):
    """PHP intval(): truncates toward zero; non-numeric text gives 0.

    Basis: controllers/StockApiController.php#AddItemToShoppingList (product_amount, list_id).
    """
    num = php_to_number(value)
    if isinstance(num, float):
        if math.isnan(num) or math.isinf(num):
            return 0
        return int(num)
    return int(num)


def php_int_param(value):
    """Coercion of a value passed to a PHP 7 `int` typed parameter (non-strict mode).

    ints pass; floats and numeric strings are truncated toward zero; anything else
    raises TypeError (PHP throws TypeError, which the API controllers do not catch,
    so the request fails with HTTP 500 and nothing is written).

    Basis: services/StockService.php#InventoryProduct (int $newAmount).
    """
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and php_is_numeric(value):
        return int(float(value))
    raise TypeError("must be of the type int")


def php_float_param(value):
    """Coercion of a value passed to a PHP 7 `float` typed parameter (non-strict mode).

    Basis: services/StockService.php#AddProduct, #ConsumeProduct, #OpenProduct (float $amount).
    """
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and php_is_numeric(value):
        return float(value)
    raise TypeError("must be of the type float")


def php_loose_eq(a, b):
    """PHP 7 `==` between scalars (the cases Grocy hits: int/float/str/None).

    Basis: helpers/extensions.php#FindObjectInArrayByPropertyValue; in_array() in
    services/ChoresService.php#CalculateNextExecutionAssignment.
    """
    if a is None and b is None:
        return True
    if a is None or b is None:
        other = b if a is None else a
        if isinstance(other, bool):
            return other is False
        if isinstance(other, (int, float)):
            return other == 0
        return str(other) == ""
    if isinstance(a, str) and isinstance(b, str):
        if php_is_numeric(a) and php_is_numeric(b):
            return float(a) == float(b)
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str):
        a, b = b, a
    # a is a number, b a string: PHP 7 converts the string to a number
    return a == php_to_number(b)


def php_lt(a, b):
    """PHP 7 `<` between two values of a stored row (None compares as '' against a string).

    Basis: helpers/extensions.php#FindAllObjectsInArrayByPropertyValue (operator '<').
    """
    if a is None and isinstance(b, str):
        return "" < b
    if b is None and isinstance(a, str):
        return a < ""
    if isinstance(a, str) and isinstance(b, str):
        if php_is_numeric(a) and php_is_numeric(b):
            return float(a) < float(b)
        return a < b
    return php_to_number(a) < php_to_number(b)


def php_gt(a, b):
    """PHP 7 `>` (see php_lt)."""
    return php_lt(b, a)


def sql_num(value):
    """What SQLite's INTEGER/REAL/NUMERIC affinity makes of a written value.

    Numeric text becomes a number; other text stays text; None stays None.
    """
    if value is None or isinstance(value, bool):
        return None if value is None else int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and _NUM_RE.match(value) and value == value.strip():
        num = float(value)
        if num.is_integer() and re.match(r"^[+-]?\d+$", value):
            return int(value)
        return num
    return value


def sql_sum(values):
    """SQLite SUM(): None when every value is NULL (or there are none), else the sum of the rest."""
    nums = [sql_num(v) for v in values if v is not None]
    nums = [v for v in nums if isinstance(v, (int, float))]
    if not nums:
        return None
    return sum(nums)


def sql_div(a, b):
    """SQLite '/' for the REAL operands Grocy's views use: NULL on NULL operand or zero divisor."""
    if a is None or b is None:
        return None
    a, b = sql_num(a), sql_num(b)
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or b == 0:
        return None
    if isinstance(a, int) and isinstance(b, int):
        q = abs(a) // abs(b)
        return q if (a >= 0) == (b >= 0) else -q
    return a / b


def sql_mul(*values):
    """SQLite '*': NULL when any operand is NULL."""
    result = 1
    for v in values:
        if v is None:
            return None
        v = sql_num(v)
        if not isinstance(v, (int, float)):
            v = 0
        result = result * v
    return result


def sql_like(text, pattern):
    """SQLite LIKE (default: case-insensitive for ASCII letters, '%' any run, '_' one character, no escape).

    Basis: services/StockService.php#GetProductIdFromBarcode; migrations/0065.sql weekly LIKE '%sunday%'.
    """
    if text is None or pattern is None:
        return False
    regex = "".join(".*" if ch == "%" else "." if ch == "_" else re.escape(ch) for ch in pattern)
    return re.match("^" + regex + "$", text, re.IGNORECASE | re.DOTALL) is not None


def php_ceil(value):
    """PHP ceil() of a float (returns a float in PHP; stored as a number)."""
    return float(math.ceil(value))
