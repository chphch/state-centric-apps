"""Decimal arithmetic and text checks of Firefly III 5.4.0, over values in their stored form.

Amounts are stored as decimal text (decimal(22,12) columns) and the app computes them with
PHP bcmath after ``bcscale(12)`` (basis: ``bootstrap/app.php``), i.e. every result is cut
(not rounded) to 12 decimals and printed with exactly 12 decimals.
Standard library only.
"""
from decimal import Decimal, ROUND_DOWN, getcontext, InvalidOperation
import re

getcontext().prec = 60
_SCALE = Decimal('0.000000000001')


def bc(value) -> Decimal:
    """Read a decimal text (or number) the way bcmath reads it, cut to 12 decimals.

    bcmath treats '' and non-numeric text as 0. Basis: ``bootstrap/app.php`` (bcscale(12)).
    """
    if value is None:
        return Decimal('0')
    text = str(value).strip()
    if text == '':
        return Decimal('0')
    try:
        number = Decimal(text)
    except InvalidOperation:
        return Decimal('0')
    return number.quantize(_SCALE, rounding=ROUND_DOWN)


def _out(number: Decimal) -> str:
    result = number.quantize(_SCALE, rounding=ROUND_DOWN)
    if result == 0:
        result = Decimal('0').quantize(_SCALE)
    return format(result, 'f')


def bc_add(a, b) -> str:
    """bcadd(a, b) at scale 12. Basis: every amount sum, e.g. ``app/Support/Steam.php#sumTransactions``."""
    return _out(bc(a) + bc(b))


def bc_sub(a, b) -> str:
    """bcsub(a, b) at scale 12. Basis: ``app/Repositories/PiggyBank/ModifiesPiggyBanks.php#removeAmount``."""
    return _out(bc(a) - bc(b))


def bc_mul(a, b) -> str:
    """bcmul(a, b) at scale 12. Basis: ``app/Support/Steam.php#negative/#positive``."""
    return _out(bc(a) * bc(b))


def bc_div(a, b) -> str:
    """bcdiv(a, b) at scale 12; division by zero raises ZeroDivisionError as bcdiv errors.

    Basis: ``app/Repositories/PiggyBank/PiggyBankRepository.php#getSuggestedMonthlyAmount``.
    """
    divisor = bc(b)
    if divisor == 0:
        raise ZeroDivisionError('Division by zero')
    return _out(bc(a) / divisor)


def bc_comp(a, b) -> int:
    """bccomp(a, b) at scale 12: -1, 0 or 1 after both sides are cut to 12 decimals.

    Basis: ``bootstrap/app.php``; used throughout (e.g. ``app/Support/Steam.php#positive``).
    """
    left, right = bc(a), bc(b)
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


def positive(amount: str) -> str:
    """Return the amount made positive (bcmul by -1 when negative, else the text unchanged).

    Basis: ``app/Support/Steam.php#positive``.
    """
    if bc_comp(amount, '0') == -1:
        return bc_mul(amount, '-1')
    return amount


def negative(amount: str) -> str:
    """Return the amount made negative (bcmul by -1 when positive, else the text unchanged).

    Basis: ``app/Support/Steam.php#negative``.
    """
    if bc_comp(amount, '0') == 1:
        return bc_mul(amount, '-1')
    return amount


_WEIRD = [
    '\u0001', '\u0002', '\u0003', '\u0004', '\u0005', '\u0006', '\u0007', '\u0008', '\u000E', '\u000F',
    '\u0010', '\u0011', '\u0012', '\u0013', '\u0014', '\u0015', '\u0016', '\u0017', '\u0018', '\u0019',
    '\u001A', '\u001B', '\u001C', '\u001D', '\u001E', '\u001F', '\u007F', ' ', ' ', '᠎',
    ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' ',
    ' ', '​', ' ', '　', '﻿',
]


def clean_string(text: str) -> str:
    """Replace control and odd space characters, newlines, tabs and CR by a space, then trim.

    Used on a journal description before it is stored. PHP trim() strips " \\t\\n\\r\\0\\x0B".
    Basis: ``app/Support/Steam.php#cleanString``; ``app/Factory/TransactionJournalFactory.php#createJournal``.
    """
    for char in _WEIRD:
        text = text.replace(char, ' ')
    for char in ('\n', '\t', '\r'):
        text = text.replace(char, ' ')
    return text.strip(' \t\n\r\0\x0b')


def nl_clean_string(text: str) -> str:
    """Like clean_string but keeps newlines and tabs and removes CR; used for multi-line notes.

    Basis: ``app/Support/Steam.php#nlCleanString``; ``app/Support/Request/ConvertsDataTypes.php`` (nlString).
    """
    for char in _WEIRD:
        text = text.replace(char, ' ')
    text = text.replace('\r', '')
    return text.strip(' \t\n\r\0\x0b')


_IBAN_STRIP = [' '] + _WEIRD


def is_valid_iban(value: str) -> bool:
    """IBAN check of the app: at least 6 characters, odd spaces removed, upper-cased, the first
    four characters moved to the end, letters replaced by 10..35, and the number mod 97 equals 1.

    Basis: ``app/Validation/FireflyValidator.php#validateIban``.
    """
    if not isinstance(value, str) or len(value) < 6:
        return False
    for char in _IBAN_STRIP:
        value = value.replace(char, '')
    value = value.upper()
    rearranged = value[4:] + value[:4]
    digits = []
    for char in rearranged:
        if 'A' <= char <= 'Z':
            digits.append(str(ord(char) - 55))
        elif char == ' ':
            continue
        else:
            digits.append(char)
    number = ''.join(digits)
    if not number.isdigit():
        # bcmod on a non-numeric string is treated as 0 by bcmath
        return False
    return int(number) % 97 == 1


_BIC = re.compile(r'^[a-z]{6}[0-9a-z]{2}([0-9a-z]{3})?\Z', re.IGNORECASE)


def is_valid_bic(value: str) -> bool:
    """BIC check: six letters, two letters or digits, optionally three more (case-insensitive).

    Basis: ``app/Validation/FireflyValidator.php#validateBic``.
    """
    return isinstance(value, str) and _BIC.match(value) is not None
