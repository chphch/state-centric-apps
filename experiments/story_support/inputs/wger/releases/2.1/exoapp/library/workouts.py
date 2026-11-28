"""Workout display computations of wger 2.1 over wger.manager_set / wger.manager_setting rows.

Standard library only. A setting is a dict with the stored columns
'id', 'order', 'reps', 'repetition_unit_id', 'weight' (decimal text or None),
'weight_unit_id', 'rir' (text or None).
"""

import decimal


def normalize_decimal(value):
    """Return a decimal text without trailing zeros and without exponent ('15.00' -> '15', '100' -> '100').

    Basis: ``wger/utils/helpers.py#normalize_decimal``. Called by the app.
    """
    d = decimal.Decimal(str(value)).normalize()
    sign, digits, exponent = d.as_tuple()
    if exponent > 0:
        d = decimal.Decimal((sign, digits + (0,) * exponent, 0))
    return str(d)


def _ordered(settings):
    return sorted(settings, key=lambda s: (s.get('order') or 0, s.get('id') or 0))


def reps_smart_text(sets, settings, weight_unit_names, repetition_unit_names):
    """Return the text of one exercise in a set, e.g. "4 × 10 (50 kg, 2 RiR)" or "10 – 8 – ∞".

    sets: wger.manager_set.sets. settings: that exercise's wger.manager_setting
    rows in the set. weight_unit_names: {wger.core_weightunit.id: name}.
    repetition_unit_names: {wger.core_repetitionunit.id: name}.

    One setting: "<sets> × <reps>" plus " (<weight> <unit>[, <rir> RiR])" when it
    has a weight, else " (<rir> RiR)" when it has a rir. Several settings: each
    "<reps>" with the same suffixes, joined by " – ". Reps of unit 2 (Until
    Failure) are "∞"; units other than 1 and 2 follow the number by name. The
    weight unit name is always the first setting's. No settings: ''.

    Basis: ``wger/manager/models/set.py#Set.reps_smart_text``. Called by the app
    (workout view, canonical form, API ``smart_text``). Unit names are shown translated by the app.
    """
    ordered = _ordered(settings)
    if not ordered:
        return ''
    first_unit = weight_unit_names.get(ordered[0]['weight_unit_id'], '')

    def text(cur, multi):
        unit_id = cur['repetition_unit_id']
        rep_unit = repetition_unit_names.get(unit_id, '') if unit_id not in (1, 2) else ''
        reps = ('%s %s' % (cur['reps'], rep_unit)).strip() if unit_id != 2 else '∞'
        weight = cur.get('weight')
        weight = normalize_decimal(weight) if weight not in (None, '') and decimal.Decimal(str(weight)) else None
        rir = '%s RiR' % cur['rir'] if cur.get('rir') else ''
        out = ('%s × %s' % (sets, reps)).strip() if not multi else reps
        if weight:
            out += ' (%s %s%s)' % (weight, first_unit, (', ' + rir) if rir else '')
        elif rir:
            out += ' (%s)' % rir
        return out

    if len(ordered) == 1:
        return text(ordered[0], False)
    return ' – '.join(text(s, True) for s in ordered)


def computed_settings(sets, settings_by_exercise):
    """Return the list of settings to do in a set, interleaving supersets.

    sets: wger.manager_set.sets. settings_by_exercise: one list of
    wger.manager_setting rows per exercise of the set, exercises in the order
    of their first setting. An exercise with one setting contributes it
    ``sets`` times, with several settings contributes them in order, with none
    nothing. The lists are interleaved round by round and cut to the shortest.

    Basis: ``wger/manager/models/set.py#Set.compute_settings`` and
    ``#Set.computed_settings_exercise``. Called by the app (API ``computed_settings``).
    """
    lists = []
    for settings in settings_by_exercise:
        ordered = _ordered(settings)
        if not ordered:
            lists.append([])
        elif len(ordered) == 1:
            lists.append([ordered[0]] * int(sets))
        else:
            lists.append(ordered)
    return [item for round_ in zip(*lists) for item in round_]


def exercises_of_set(settings):
    """Return the exercise_base_id values of a set in order of first appearance.

    settings: all wger.manager_setting rows of the set.
    Basis: ``wger/manager/models/set.py#Set.exercise_bases`` (``dict.fromkeys`` over
    the set's settings in their order). Called by the app.
    """
    return list(dict.fromkeys(s['exercise_base_id'] for s in _ordered(settings)))
