"""Texts and value checks of Grocy v2.1.0 (commit e69346089472).

Localization of texts the app stores or shows, pluralization, the page's
boolean reading, and the API's date checks. Standard library only. Paths are
relative to the app repository.
"""

from datetime import datetime


def localize(text: str, strings: dict, *placeholder_values) -> str:
    """The text in config CULTURE, with #1, #2, ... filled in.

    strings is localization/en merged with localization/<culture> (the
    culture's entries win). A text without an entry stays as it is. Each #n
    is replaced everywhere by the n-th value (PHP str_replace, so '#1' also
    hits the start of '#10'); None becomes '', True '1', False ''.
    Stored results: recipes.C2 ('New recipe'), shopping_list.C4 ('Added for
    recipe #1'), locations.C2 and quantity_units.C2 (Fridge, Piece, ...).
    basis: services/LocalizationService.php#Localize.
    """
    result = strings.get(text, text)
    for i, value in enumerate(placeholder_values):
        if value is None or value is False:
            value = ''
        elif value is True:
            value = '1'
        result = result.replace('#%d' % (i + 1), str(value))
    return result


def pluralize(number, singular: str, plural) -> str:
    """The unit name for an amount: plural when number != 1 and plural is non-empty.

    PHP empty() makes None, '' and '0' count as no plural.
    basis: helpers/extensions.php#Pluralize; public/js/grocy.js#Pluralize.
    """
    try:
        is_one = float(number) == 1.0
    except (TypeError, ValueError):
        is_one = False
    if not is_one and plural is not None and plural not in ('', '0'):
        return plural
    return singular


def bool_val(value) -> bool:
    """How the pages read a boolean setting (BoolVal).

    True for 'true', '1' and 'on' in any case, and for True; False for
    everything else, including empty text. (The page would fail on None.)
    basis: public/js/extensions.js#BoolVal.
    """
    if value is None:
        return False
    if value is True:
        return True
    return str(value).lower() in ('true', '1', 'on')


def is_iso_date(value) -> bool:
    """Whether the API takes a value as a date (else it uses today).

    True for text 'YYYY-MM-DD' naming a real day (the app's round trip
    through DateTime::createFromFormat drops '2019-02-30').
    basis: helpers/extensions.php#IsIsoDate.
    """
    if not isinstance(value, str):
        return False
    try:
        return datetime.strptime(value, '%Y-%m-%d').strftime('%Y-%m-%d') == value
    except ValueError:
        return False


def is_iso_datetime(value) -> bool:
    """Whether the API takes a value as a moment (else it uses now).

    True for text 'YYYY-MM-DD HH:MM:SS' naming a real moment. Used for
    tracked_time and done_time.
    basis: helpers/extensions.php#IsIsoDateTime.
    """
    if not isinstance(value, str):
        return False
    try:
        return datetime.strptime(value, '%Y-%m-%d %H:%M:%S').strftime('%Y-%m-%d %H:%M:%S') == value
    except ValueError:
        return False
