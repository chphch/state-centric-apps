"""Exercise and ingredient search of wger 1.0.

Both searches use Django's `name__icontains`: the name contains the typed text,
ignoring case.  How case is folded is the database's (SQLite's LIKE folds ASCII
letters only, PostgreSQL's UPPER folds all letters); the release does not set
the engine, so this module folds all letters with str.upper, as PostgreSQL does.

Standard library only.
"""


def name_matches(name, term):
    """Return True when `term` occurs in `name`, ignoring case.

    name: an exercise or ingredient name.  term: the typed text ('' matches all).
    Basis: Django `icontains` lookup used by `exercises/views.py#exercise_search`
    and `nutrition/views.py#ingredient_search`.  Called by the app and the agent.
    """
    return (term or "").upper() in (name or "").upper()


def _as_results(rows):
    rows = sorted(rows, key=lambda r: r[1])  # Exercise/Ingredient Meta ordering: name
    return [{"id": r[0], "name": r[1], "value": r[1]} for r in rows]


def exercise_search(term, exercises, content_language_id):
    """Return the exercises the search and the autocompleter offer.

    term: the typed text.  exercises: exercises_exercise rows as
      (id, name, category_language_id), the last being the language_id of the
      exercise's category.  content_language_id: see language.content_language.
    Returns [{'id', 'name', 'value'}] (value = name, for the jQuery
    autocompleter), name order, for exercises whose name matches and whose
    category is in the content language.

    Basis: `exercises/views.py#exercise_search`.  Called by the app (exercise
    overview search, set forms) and the agent.
    """
    return _as_results(r for r in exercises
                       if r[2] == content_language_id and name_matches(r[1], term))


def ingredient_search(term, ingredients, language_ids):
    """Return the ingredients the search and the autocompleter offer.

    term: the typed text.  ingredients: nutrition_ingredient rows as
      (id, name, language_id).  language_ids: language.ingredient_language_ids(...).
    Returns [{'id', 'name', 'value'}] in name order for ingredients whose name
    matches and whose language is one of language_ids.

    Basis: `nutrition/views.py#ingredient_search`.  Called by the app (meal
    item form) and the agent.
    """
    language_ids = tuple(language_ids)
    return _as_results(r for r in ingredients
                       if r[2] in language_ids and name_matches(r[1], term))
