"""Active language and content language of wger 1.0.

wger 1.0 has no language setting of its own: Django's LocaleMiddleware
(`workout_manager/settings.sample.py#MIDDLEWARE_CLASSES`) picks the active
language from the browser's Accept-Language header on every request (the app
has no `set_language` URL, so the session and cookie language are never set),
falling back to LANGUAGE_CODE 'en-us'.  `manager/utils.py#load_language` then
maps it to a row of exercises_language (the "content language"), and
`manager/utils.py#load_ingredient_languages` adds English ingredients.

Standard library only.
"""

import re

LANGUAGE_CODE = "en-us"  # workout_manager/settings.sample.py#LANGUAGE_CODE
ENGLISH_LANGUAGE_ID = 2  # constant in manager/utils.py#load_ingredient_languages

_ACCEPT_LANGUAGE_RE = re.compile(
    r"""([A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*|\*)(?:\s*;\s*q=(0(?:\.\d{0,3})?|1(?:\.0{0,3})?))?\s*(?:,|$)""")


def _parse_accept_language(header):
    """Return [(language, q)] from an Accept-Language header, highest q first."""
    result = []
    for match in _ACCEPT_LANGUAGE_RE.finditer(header or ""):
        lang, q = match.group(1), match.group(2)
        if not lang:
            continue
        result.append((lang, float(q) if q else 1.0))
    result.sort(key=lambda item: item[1], reverse=True)  # stable, like Django
    return result


def active_language_code(accept_language, supported):
    """Return the language code the request runs in (wger.session.language_code).

    accept_language: the browser's Accept-Language header text, or None.
    supported: the lower-case language codes Django can activate (the codes of
    settings.LANGUAGES that have a translation catalogue), e.g.
    ("de", "en", "en-gb", "fr", ...).
    Returns, for the first accepted language in q order, its lower-cased code
    when supported, else its first part when supported; stops at '*'; returns
    'en-us' when nothing fits.

    Basis: Django 1.4 `django.utils.translation.trans_real.get_language_from_request`
    as called by `django.middleware.locale.LocaleMiddleware`, without the
    session/cookie step (never written by wger 1.0) and without the check that
    a .mo file exists (folded into `supported`).  Called by the app on each request.
    """
    supported = {code.lower() for code in supported}
    for lang, _q in _parse_accept_language(accept_language):
        if lang == "*":
            break
        for candidate in (lang.lower(), lang.split("-")[0].lower()):
            if candidate in supported:
                return candidate
    return LANGUAGE_CODE


def content_language(language_code, languages):
    """Return the id of the exercises_language row the app uses as content language.

    language_code: wger.session.language_code, e.g. 'de-at' or 'en-us'.
    languages: the exercises_language rows as (id, short_name) pairs.
    Returns the id of the row whose short_name equals the part before the first
    '-'; else the id of the row with short_name 'en'.  Raises LookupError when
    neither exists (the release then fails with an error page).

    Basis: `manager/utils.py#load_language`.  Called by the app (exercise and
    ingredient lists, new categories, saved ingredients, new plans) and by SQL
    for exercises_exercise.R2.
    """
    first = (language_code or "").split("-")[0]
    by_short = {short: lid for lid, short in languages}
    if first in by_short:
        return by_short[first]
    if "en" in by_short:
        return by_short["en"]
    raise LookupError("no exercises_language row with short_name 'en'")


def ingredient_language_ids(content_language_id, content_short_name, signed_in, show_english):
    """Return the tuple of exercises_language ids whose ingredients are listed and searched.

    content_language_id, content_short_name: the content language (see
    content_language) and its short_name.  signed_in: True when
    wger.session.user_id is set.  show_english: the signed-in user's
    manager_userprofile.show_english_ingredients (0/1 or bool).
    Returns (content_language_id,) or, when signed in, show_english is set and
    the content language is not 'en', (content_language_id, 2) — 2 is the
    English row's id, a constant in the release's code.

    Basis: `manager/utils.py#load_ingredient_languages`.  Called by the app
    (`nutrition/views.py#ingredient_overview`, `#ingredient_search`).
    """
    if signed_in and show_english and content_short_name != "en":
        return (content_language_id, ENGLISH_LANGUAGE_ID)
    return (content_language_id,)
