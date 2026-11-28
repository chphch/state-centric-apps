"""Profile calculators of wger 1.7 (BMI, basal metabolic rate, activity factor).

Basis: wger/core/models.py#UserProfile (calculate_bmi, calculate_basal_metabolic_rate,
calculate_activities, clean, user_bodyweight, weight). Standard library only.
"""

import datetime
from decimal import Decimal

from units import convert_weight

TWOPLACES = Decimal('0.01')


def calculate_bmi(weight, height, weight_unit):
    """Body mass index: weight in kg / (height in m) squared.

    Basis: wger/core/models.py#UserProfile.calculate_bmi.
    weight: the latest body weight (number or Decimal) or None/0 when there is none.
    height: height in cm (integer) or None.
    weight_unit: 'kg' or 'lb'; with 'lb' the weight is converted to kg first.
    Returns a Decimal (not rounded; the page shows two decimals), 0 when weight or height
    is missing.
    Called by the app (core_userprofile.C4, BMI page).
    """
    if not weight or not height:
        return 0
    w = Decimal(weight) if weight_unit == 'kg' else convert_weight(weight, 'lb', 'kg')
    h = Decimal(height)
    return w / (h / Decimal(100) * h / Decimal(100.0))


def calculate_bmr(weight, height, age, gender, weight_unit):
    """Basal metabolic rate after Mifflin-St Jeor.

    Basis: wger/core/models.py#UserProfile.calculate_basal_metabolic_rate:
    10*kg + 6.25*cm - 5*years + (5 for male '1', -161 otherwise).
    weight: latest body weight or 0/None; height cm; age years; gender '1' or '2' (or None);
    weight_unit 'kg' or 'lb'.
    Returns a Decimal with two decimals; 0.00 when height or age is missing (the app catches
    the TypeError).
    Called by the app (core_userprofile.C5, C6).
    """
    factor = 5 if gender == '1' else -161
    try:
        w = Decimal(weight) if weight_unit == 'kg' else convert_weight(weight, 'lb', 'kg')
    except Exception:
        w = None
    try:
        rate = ((10 * w) + (Decimal(6.25) * height) - (5 * age) + factor)
    except TypeError:
        rate = 0
    return Decimal(str(rate)).quantize(TWOPLACES)


def calculate_activities(sleep_hours, work_hours, work_intensity, sport_hours,
                         sport_intensity, freetime_hours, freetime_intensity):
    """Physical activity level factor.

    Basis: wger/core/models.py#UserProfile.calculate_activities.
    Hours as stored in core_userprofile (sport hours are per week); intensities '1' low,
    '2' medium, '3' high (anything else counts as high, as in the app).
    Returns (0.95*sleep + work*f_work + sport/7*f_sport + free*f_free) / 24 as a Decimal with
    two decimals. Factors: work 1.5/1.8/2.2, sport 4/6/10, free time 1.3/1.9/2.4.
    Called by the app (core_userprofile.C6); the total calories shown are this factor times
    calculate_bmr.
    """
    sleep = sleep_hours * 0.95
    work_factor = 1.5 if work_intensity == '1' else 1.8 if work_intensity == '2' else 2.2
    sport_factor = 4 if sport_intensity == '1' else 6 if sport_intensity == '2' else 10
    free_factor = 1.3 if freetime_intensity == '1' else 1.9 if freetime_intensity == '2' else 2.4
    total = (sleep + work_hours * work_factor + (sport_hours / 7.0) * sport_factor
             + freetime_hours * free_factor) / 24.0
    return Decimal(str(total)).quantize(TWOPLACES)


def hours_within_day(sleep_hours, work_hours, freetime_hours):
    """Check of core_userprofile.R7: sleep + work + free time hours at most 24.

    Basis: wger/core/models.py#UserProfile.clean (only applied when all three are set and
    not 0, as the app tests their truth value).
    Arguments: integers or None.
    Returns True when the write is acceptable.
    Called by SQL (the rule's check on writes from the preferences page and calculators).
    """
    if sleep_hours and freetime_hours and work_hours:
        return (sleep_hours + freetime_hours + work_hours) <= 24
    return True


def bodyweight_write(entries, weight, today=None):
    """Decide how the calculators record an entered body weight.

    Basis: wger/core/models.py#UserProfile.user_bodyweight.
    entries: list of (id, date) of the user's wger.weight_weightentry rows.
    weight: the entered weight.
    today: the current date (default datetime.date.today()).
    Returns ('insert', today, weight) when there is no entry or the latest entry's date is
    more than 3 days before today; otherwise ('update', id_of_latest, weight).
    Called by the app (core_userprofile.C4, C5).
    """
    today = today or datetime.date.today()
    if not entries:
        return ('insert', today, weight)
    latest_id, latest_date = max(entries, key=lambda e: e[1])
    if today - latest_date > datetime.timedelta(days=3):
        return ('insert', today, weight)
    return ('update', latest_id, weight)


def current_body_weight(entries):
    """The user's current body weight: the weight of the latest entry by date.

    Basis: wger/core/models.py#UserProfile.weight.
    entries: list of (date, weight).
    Returns that weight, or 0 when there are no entries.
    Called by the app (BMI, BMR, calculator forms).
    """
    if not entries:
        return 0
    return max(entries, key=lambda e: e[0])[1]
