"""Body calculators and profile checks of wger 1.9.

Basis: app/wger/core/models.py (UserProfile.calculate_bmi,
calculate_basal_metabolic_rate, calculate_activities, user_bodyweight, clean,
birthdate_validator), app/wger/core/signals.py#set_user_age,
app/wger/nutrition/views/bmi.py#chart_data. Dates are 'YYYY-MM-DD' text,
decimals are text.
"""
import datetime
from decimal import Decimal

from units import convert_weight

TWOPLACES = Decimal('0.01')


def _d(value):
    return Decimal(str(value))


def latest_weight(entries):
    """Current body weight of a user.

    entries: list of dicts {'id', 'date', 'weight'} (weight_weightentry rows).
    Returns the weight (text) of the entry with the latest date, or '0' when
    there is none. Basis: UserProfile.weight. Called by the app (calculators).
    """
    if not entries:
        return '0'
    return str(max(entries, key=lambda e: e['date'])['weight'])


def bmi(weight, height, weight_unit):
    """Body mass index.

    weight: body weight as stored (text, in the user's unit); height: cm
    (integer or None); weight_unit: core_userprofile.weight_unit ('kg'/'lb').
    Returns the BMI as Decimal text, or '0' when weight or height is missing/0.
    Basis: UserProfile.calculate_bmi. Called by the app (BMI calculator).
    """
    if not weight or not _d(weight) or not height:
        return '0'
    kg = _d(weight) if weight_unit == 'kg' else _d(convert_weight(weight, 'lb', 'kg'))
    h = _d(height)
    return str(kg / (h / Decimal(100) * h / Decimal(100.0)))


def basal_metabolic_rate(weight, height, age, gender, weight_unit):
    """Basal metabolic rate (Mifflin-St Jeor).

    weight: as stored (text) in the user's unit; height: cm; age: years;
    gender: '1' male (adds 5), anything else subtracts 161;
    weight_unit: 'kg' or 'lb'.
    Returns kcal as decimal text with 2 places; '0.00' when height or age is
    missing (the app catches the TypeError).
    Basis: UserProfile.calculate_basal_metabolic_rate. Called by the app.
    """
    factor = 5 if gender == '1' else -161
    kg = _d(weight) if weight_unit == 'kg' else _d(convert_weight(weight, 'lb', 'kg'))
    if height is None or age is None:
        return '0.00'
    rate = (10 * kg) + (Decimal(6.25) * _d(height)) - (5 * _d(age)) + factor
    return str(_d(rate).quantize(TWOPLACES))


def activities_factor(sleep_hours, work_hours, work_intensity, sport_hours,
                      sport_intensity, freetime_hours, freetime_intensity):
    """Physical activity level factor.

    Hours as integers, intensities '1' low, '2' medium, '3' high (anything
    else counts as high), sport hours per week.
    Returns the factor as decimal text with 2 places; the app shows
    factor * basal_metabolic_rate as the total calories.
    Basis: UserProfile.calculate_activities. Called by the app.
    """
    sleep = sleep_hours * 0.95
    work = work_hours * {'1': 1.5, '2': 1.8}.get(work_intensity, 2.2)
    sport = (sport_hours / 7.0) * {'1': 4, '2': 6}.get(sport_intensity, 10)
    freetime = freetime_hours * {'1': 1.3, '2': 1.9}.get(freetime_intensity, 2.4)
    total = (sleep + work + sport + freetime) / 24.0
    return str(Decimal(str(total)).quantize(TWOPLACES))


def bodyweight_write(entries, weight, today):
    """Which weight row the BMI and calorie calculators write.

    entries: the user's weight_weightentry rows as dicts {'id','date','weight'}.
    weight: the weight typed in the calculator (text).
    today: 'YYYY-MM-DD'.
    Returns ('insert', {'date': today, 'weight': weight}) when there is no
    entry or the latest entry's date is more than 3 days before today, else
    ('update', latest_id, weight) to replace the latest entry's weight.
    Basis: UserProfile.user_bodyweight (no range check is made). Called by
    the app.
    """
    if entries:
        latest = max(entries, key=lambda e: e['date'])
        delta = datetime.date.fromisoformat(today) - datetime.date.fromisoformat(latest['date'])
        if delta <= datetime.timedelta(days=3):
            return ('update', latest['id'], str(weight))
    return ('insert', {'date': today, 'weight': str(weight)})


def age_from_birthdate(birthdate, today):
    """Whole years from birthdate to today.

    birthdate, today: 'YYYY-MM-DD'. Returns an integer.
    Basis: wger/core/signals.py#set_user_age (used when age is NULL).
    Called by SQL (change core_userprofile.C5) and the app.
    """
    b = datetime.date.fromisoformat(birthdate)
    t = datetime.date.fromisoformat(today)
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def birthdate_ok(birthdate, today):
    """Check of core_userprofile.R5.

    birthdate, today: 'YYYY-MM-DD'. Returns True when today is not after the
    100th birthday and not before the 10th birthday. A 29 February birthdate
    whose 10th or 100th anniversary year is not a leap year makes the app fail
    with an error (date.replace raises); this function then returns None.
    Basis: wger/core/models.py#birthdate_validator. Called by SQL and the app.
    """
    b = datetime.date.fromisoformat(birthdate)
    t = datetime.date.fromisoformat(today)
    try:
        max_year = b.replace(year=b.year + 100)
        min_year = b.replace(year=b.year + 10)
    except ValueError:
        return None
    return not (t > max_year or t < min_year)


def hours_ok(sleep_hours, freetime_hours, work_hours):
    """Check of core_userprofile.R6.

    Integers or None. Returns False only when all three are set and non-zero
    and their sum is above 24. Basis: UserProfile.clean. Called by SQL.
    """
    if sleep_hours and freetime_hours and work_hours:
        return sleep_hours + freetime_hours + work_hours <= 24
    return True


def bmi_chart_data(weight_unit):
    """Background bands of the BMI chart.

    weight_unit: 'kg' or 'lb'. Returns the list of {'key', 'height', 'weight'}
    points the app sends. Basis: wger/nutrition/views/bmi.py#chart_data.
    Called by the app.
    """
    metric = [('filler', 30, 30), ('severe_thinness', 35.978, 63.960),
              ('moderate_thinness', 38.228, 67.960), ('mild_thinness', 41.603, 73.960),
              ('normal_range', 56.228, 99.960), ('pre_obese', 67.478, 119.960),
              ('obese_class_1', 78.728, 139.960), ('obese_class_2', 89.978, 159.960),
              ('obese_class_3', 90, 190)]
    imperial = [('filler', 66.139, 66.139), ('severe_thinness', 79.317, 141.008),
                ('moderate_thinness', 84.277, 149.826), ('mild_thinness', 91.718, 163.054),
                ('normal_range', 123.960, 220.374), ('pre_obese', 148.762, 264.467),
                ('obese_class_1', 173.564, 308.559), ('obese_class_2', 198.366, 352.651),
                ('obese_class_3', 198.416, 352.740)]
    rows = metric if weight_unit == 'kg' else imperial
    out = []
    for key, w150, w200 in rows:
        out.append({'key': key, 'height': 150, 'weight': w150})
        out.append({'key': key, 'height': 200, 'weight': w200})
    return out
