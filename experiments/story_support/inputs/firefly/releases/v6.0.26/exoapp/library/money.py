"""Decimal helpers with Firefly III v6.0.26's bcmath semantics.

Firefly III stores every amount as ``decimal(32,12)`` text and does all
arithmetic with PHP bcmath at scale 12 (``bootstrap/app.php``: ``bcscale(12)``).
bcmath truncates (never rounds) results to the scale and returns strings with
exactly ``scale`` fraction digits (``"3.000000000000"``). These helpers take and
return amounts in that stored text form.

Standard library only.
"""

from decimal import Decimal, ROUND_DOWN, InvalidOperation, getcontext

SCALE = 12
getcontext().prec = 80


def _d(value) -> Decimal:
    """Parse a stored amount (text, int, float or Decimal) into a Decimal.

    PHP's bcmath rejects non-numeric strings; the app guards with ``'' -> '0'``
    in most places, so an empty value counts as 0 here.
    """
    if value is None:
        return Decimal(0)
    if isinstance(value, Decimal):
        return value
    text = str(value).strip()
    if text == "":
        return Decimal(0)
    try:
        return Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - mirrors bcmath ValueError
        raise ValueError(f"not a number: {value!r}") from exc


def _fmt(value: Decimal, scale: int = SCALE) -> str:
    """Truncate to ``scale`` digits and format like bcmath does."""
    quant = Decimal(1).scaleb(-scale)
    truncated = value.quantize(quant, rounding=ROUND_DOWN)
    if truncated == 0:
        truncated = abs(truncated)  # bcmath never prints "-0"
    return format(truncated, "f")


def bcadd(a, b, scale: int = SCALE) -> str:
    """``bcadd($a, $b)`` at scale 12. Basis: PHP bcmath, ``bootstrap/app.php`` bcscale(12)."""
    return _fmt(_d(a) + _d(b), scale)


def bcsub(a, b, scale: int = SCALE) -> str:
    """``bcsub($a, $b)`` at scale 12. Basis: PHP bcmath."""
    return _fmt(_d(a) - _d(b), scale)


def bcmul(a, b, scale: int = SCALE) -> str:
    """``bcmul($a, $b)`` at scale 12. Basis: PHP bcmath."""
    return _fmt(_d(a) * _d(b), scale)


def bcdiv(a, b, scale: int = SCALE) -> str:
    """``bcdiv($a, $b)`` at scale 12 (raises ZeroDivisionError like bcmath's DivisionByZeroError)."""
    divisor = _d(b)
    if divisor == 0:
        raise ZeroDivisionError("Division by zero")
    return _fmt(_d(a) / divisor, scale)


def bccomp(a, b, scale: int = SCALE) -> int:
    """``bccomp($a, $b)``: -1, 0 or 1 after truncating both to scale 12."""
    quant = Decimal(1).scaleb(-scale)
    x = _d(a).quantize(quant, rounding=ROUND_DOWN)
    y = _d(b).quantize(quant, rounding=ROUND_DOWN)
    return (x > y) - (x < y)


def positive(amount) -> str:
    """Make an amount positive, as ``Steam::positive``.

    '' becomes '0'; a negative amount is multiplied by -1 (so it comes back with
    12 fraction digits); a zero or positive amount is returned unchanged.
    Basis: ``app/Support/Steam.php#positive``.
    """
    if amount is None or str(amount) == "":
        return "0"
    text = str(amount)
    try:
        if bccomp(text, "0") == -1:
            return bcmul(text, "-1")
    except ValueError:
        return "0"
    return text


def negative(amount) -> str:
    """Make an amount negative, as ``Steam::negative``.

    '' becomes '0'; scientific notation is expanded; a positive amount is
    multiplied by -1; zero or negative amounts are returned unchanged.
    Basis: ``app/Support/Steam.php#negative``; ``#floatalize``.
    """
    if amount is None or str(amount) == "":
        return "0"
    text = str(amount)
    if "e" in text.lower():
        text = format(_d(text), "f")
    if bccomp(text, "0") == 1:
        return bcmul(text, "-1")
    return text


def bcround(number, precision: int = 0) -> str:
    """Round half away from zero to ``precision`` digits, as ``Steam::bcround``.

    NULL or '' gives '0'; numbers without a '.' are returned as they are;
    otherwise 0.5 at the next digit is added (or subtracted for negatives) and
    the result truncated. Basis: ``app/Support/Steam.php#bcround``.
    """
    if number is None:
        return "0"
    text = str(number)
    if text.strip() == "":
        return "0"
    if "e" in text.lower():
        text = "%.12f" % float(text)
    if "." in text:
        half = "0." + ("0" * precision) + "5"
        if text[0] != "-":
            return bcadd(text, half, precision)
        return bcsub(text, half, precision)
    return text


def is_zero(amount) -> bool:
    """True when ``bccomp('0', amount) === 0`` (used for 'amount is zero' checks)."""
    return bccomp("0", amount) == 0
