"""Which language a request uses and which catalogue languages it shows (wger 1.9).

Basis: app/wger/utils/language.py (load_language, load_item_languages,
load_ingredient_languages), app/wger/config/signals.py#init_language_config.
"""


def load_language(ui_code, languages):
    """The core_language row of the UI language.

    ui_code: the URL language prefix (e.g. 'de', 'de-at' uses 'de');
    languages: the core_language rows (dicts 'id','short_name','full_name').
    Returns the row whose short_name equals the code, else the 'en' row.
    Called by the app (new exercises, ingredients, plans, units; lists).
    """
    code = ui_code.split('-')[0]
    for lang in languages:
        if lang['short_name'] == code:
            return lang
    return next(lang for lang in languages if lang['short_name'] == 'en')


def item_languages(language_id, item, configs, languages):
    """Language ids whose exercises (item '1') or ingredients (item '2') are
    shown for a UI language.

    configs: config_languageconfig rows (dicts 'language_id',
    'language_target_id', 'item', 'show'). Returns the target ids of the rows
    of that language and item with show 1, in the table's order
    (item, language_target_id); when there is none, only English.
    Called by the app (exercise overview/search, mobile set form,
    muscle and equipment overviews, ingredient lists).
    """
    out = [c['language_target_id'] for c in configs
           if c['language_id'] == language_id and c['item'] == item and c['show']]
    if not out:
        return [next(l['id'] for l in languages if l['short_name'] == 'en')]
    return out


def ingredient_languages(language, configs, languages, show_english_ingredients):
    """Language ids of the ingredients shown to a user.

    language: the UI core_language row; show_english_ingredients: the
    profile column, or None for anonymous visitors. Adds English (id 2) to
    item_languages(..., '2', ...) when the setting is 1 and the UI language is
    not English. Called by the app (ingredient list and search).
    """
    ids = item_languages(language['id'], '2', configs, languages)
    if show_english_ingredients and language['short_name'] != 'en':
        ids = list(set(ids + [2]))
    return ids


def new_language_configs(languages, existing_pairs):
    """config_languageconfig rows added when a language is saved.

    languages: all core_language rows; existing_pairs: set of
    (language_id, language_target_id) that already have rows.
    Returns rows {'language_id','language_target_id','item','show'}: two per
    missing pair (items '1' and '2'), show 1 only for a language with itself.
    Called by the app (core_language.C2).
    """
    out = []
    for src in languages:
        for tgt in languages:
            if (src['id'], tgt['id']) in existing_pairs:
                continue
            for item in ('1', '2'):
                out.append({'language_id': src['id'], 'language_target_id': tgt['id'],
                            'item': item, 'show': 1 if src['id'] == tgt['id'] else 0})
    return out
