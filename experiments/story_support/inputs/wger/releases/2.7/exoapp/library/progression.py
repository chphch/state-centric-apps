"""Progression of a slot entry across iterations in wger 2.7: how the ten config
tables and the logs of the previous iteration give the prescription shown for
an iteration.

A config row is a dict in stored form: {'iteration': int, 'value': Decimal|str,
'operation': '+'|'-'|'r', 'step': 'na'|'abs'|'percent', 'repeat': bool,
'requirements': None | {'rules': [...]}}. A log row is
{'iteration': int, 'weight', 'repetitions', 'rir', 'rest'} (stored values or None).
"""

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

MAX_COMPOUND_VALUE = Decimal('9999.99')
MAX_COMPOUND_RIR = Decimal('9.5')
RULE_KEYS = ['weight', 'repetitions', 'rir', 'rest']
FIELDS = ['weight', 'maxweight', 'repetitions', 'maxrepetitions', 'rir', 'maxrir',
          'rest', 'maxrest', 'sets', 'maxsets']
BASE_FIELD = {'maxweight': 'weight', 'maxrepetitions': 'repetitions', 'maxrir': 'rir',
              'maxrest': 'rest', 'maxsets': 'sets'}
FIELD_CAPS = {f: MAX_COMPOUND_RIR if f in ('rir', 'maxrir') else MAX_COMPOUND_VALUE for f in FIELDS}
RIR_OPTIONS = [None, 0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5]


def round_value(x, base=None) -> Decimal | None:
    """Round ``x`` to the nearest multiple of ``base`` (no rounding when base is
    None or 0); whole results lose their decimals. Basis: wger/manager/dataclasses.py#round_value."""
    if x is None:
        return None
    result = Decimal(x) if base is None or base == 0 else Decimal(
        Decimal(base) * round(Decimal(x) / Decimal(base)))
    if result == result.to_integral_value():
        result = result.quantize(1, ROUND_DOWN)
    return result


def stored_operation_and_step(iteration: int, operation: str, step: str) -> tuple[str, str]:
    """What a config write stores: iteration 1 forces 'r'; 'r' forces step 'na'.
    Basis: wger/manager/models/abstract_config.py#AbstractChangeConfig.save."""
    if iteration == 1:
        operation = 'r'
    if operation == 'r':
        step = 'na'
    return operation, step


def requirements_ok(value) -> bool:
    """Rule *.R5 of the config tables: NULL, or an object with 'rules' a list of
    names from weight, repetitions, rir, rest. Basis: wger/manager/api/validators.py#validate_requirements."""
    if value is None:
        return True
    if not isinstance(value, dict) or 'rules' not in value or not isinstance(value['rules'], list):
        return False
    return all(rule in RULE_KEYS for rule in value['rules'])


def _apply(value, config, cap) -> Decimal:
    out = Decimal(value) if value is not None else Decimal(0)
    cval = Decimal(config['value'])
    if config['operation'] == 'r':
        out = cval
    else:
        step = cval if config['step'] == 'abs' else out * cval / 100
        out = out + step if config['operation'] == '+' else out - step
    return min(out, cap)


@dataclass
class _Walk:
    value: Decimal | None = None
    active: dict | None = None
    armed: dict | None = None

    def advance(self, config):
        if config is not None:
            self.active, self.armed = config, None
            return config
        if self.active is not None and self.active.get('repeat'):
            return self.active
        return self.armed

    def apply(self, candidate, is_open, cap):
        if is_open:
            self.value = _apply(self.value, candidate, cap)
            self.armed = None
        elif not candidate.get('repeat'):
            self.armed = candidate


def config_data(configs: dict[str, list[dict]], logs: list[dict], iteration: int,
                weight_rounding=None, repetition_rounding=None) -> dict:
    """The prescription of a slot entry for ``iteration``.

    ``configs`` maps each field name of FIELDS to its config rows. Every field
    is walked iteration by iteration: a config owns its iteration, a repeating
    one also the following ones until another takes over; a config with
    requirements applies only on an iteration where some log of the previous
    iteration is at least the displayed (rounded) value of every named field
    (iteration 1 always applies); a non-repeating gated config waits for the
    next qualifying iteration. Max fields are gated by their base field's
    config. Results are capped (9999.99; RiR 9.5) and rounded: weight and
    repetitions by the entry's rounding, RiR to 0.5, rest to 1. A max value is
    shown only when greater than its base. Sets default to 1.

    Basis: wger/manager/models/slot_entry.py#SlotEntry.get_config_data.
    """
    target = max(iteration, 1)
    by_field = {f: {c['iteration']: c for c in configs.get(f, []) if c['iteration'] <= target}
                for f in FIELDS}
    states = {f: _Walk() for f in FIELDS}
    logs_by_it = {}
    for log in logs:
        logs_by_it.setdefault(log.get('iteration'), []).append(log)
    display_round = {'weight': weight_rounding, 'repetitions': repetition_rounding,
                     'rir': Decimal('0.5'), 'rest': 1}

    def met(rules, log_data, thresholds):
        def one(log, rule):
            lv, th = log.get(rule), thresholds.get(rule)
            return lv is not None and th is not None and Decimal(lv) >= th
        return any(all(one(log, r) for r in rules) for log in log_data)

    for i in range(1, target + 1):
        thresholds = {r: round_value(states[r].value, display_round[r]) for r in RULE_KEYS}
        log_data = logs_by_it.get(i - 1, [])
        candidates = {f: states[f].advance(by_field[f].get(i)) for f in FIELDS}
        for f in FIELDS:
            cand = candidates[f]
            if cand is None:
                continue
            gate = cand
            base = BASE_FIELD.get(f)
            if base and by_field[base]:
                gate = candidates[base] or states[base].active or cand
            rules = (gate.get('requirements') or {}).get('rules') or []
            is_open = i == 1 or not rules or met(rules, log_data, thresholds)
            states[f].apply(cand, is_open, FIELD_CAPS[f])

    v = {f: states[f].value for f in FIELDS}

    def bounded(maxv, base, rnd):
        return round_value(maxv, rnd) if maxv and base and maxv > base else None

    return {
        'sets': v['sets'] if v['sets'] is not None else 1,
        'max_sets': round_value(v['maxsets'], 1),
        'weight': round_value(v['weight'], weight_rounding),
        'max_weight': bounded(v['maxweight'], v['weight'], weight_rounding),
        'repetitions': round_value(v['repetitions'], repetition_rounding),
        'max_repetitions': bounded(v['maxrepetitions'], v['repetitions'], repetition_rounding),
        'rir': round_value(v['rir'], Decimal('0.5')),
        'max_rir': bounded(v['maxrir'], v['rir'], Decimal('0.5')),
        'rest': round_value(v['rest'], 1),
        'max_rest': bounded(v['maxrest'], v['rest'], 1),
    }


def rpe(rir) -> Decimal | None:
    """RPE shown for a RiR: None for None, 4 above RiR 5, else 10 - RiR.
    Basis: wger/manager/dataclasses.py#SetConfigData.rpe."""
    if rir is None:
        return None
    rir = Decimal(rir)
    return Decimal(4) if rir > 5 else Decimal(10) - rir


def gym_mode_sets(entries: list[dict]) -> list[dict]:
    """Sets of a slot in the order they are done: a single entry repeated
    ``sets`` times; a superset interleaved round by round until each entry's
    sets are used up. ``entries`` are config_data results (with the entry id).
    Basis: wger/manager/models/slot.py#Slot.set_data_gym."""
    if len(entries) == 1:
        one = dict(entries[0], sets=1)
        return [one] * int(entries[0]['sets'])
    remaining = [int(e['sets']) for e in entries]
    out = []
    while any(r > 0 for r in remaining):
        for i, e in enumerate(entries):
            if remaining[i] > 0:
                out.append(dict(e, sets=1))
                remaining[i] -= 1
    return out


def default_roundings(given_weight, given_reps, profile_weight, profile_reps) -> tuple:
    """Roundings stored on a new slot entry: a given value that is NULL or 0 is
    replaced by the profile's. Basis: wger/manager/models/slot_entry.py#SlotEntry.save."""
    return (given_weight or profile_weight, given_reps or profile_reps)


def next_entry_order(existing_orders: list[int]) -> int:
    """Order of a new slot entry without one: largest order + 1, 1 when empty.
    Basis: wger/manager/models/slot_entry.py#SlotEntry.save."""
    return (max([o for o in existing_orders if o is not None], default=0) or 0) + 1


def rir_ok(value) -> bool:
    """Rules on RiR columns: NULL or one of 0, 0.5 … 4.5.
    Basis: wger/manager/validators.py#validate_rir."""
    if value is None:
        return True
    return Decimal(value) in [Decimal(str(o)) for o in RIR_OPTIONS if o is not None]
