"""wger 2.0 — body data: units, BMI, metabolic rate, age, body-weight log helpers.

Rows are dicts keyed by the wger.* column names; decimals are Decimal or
their text; dates are datetime.date.  Standard library only.
"""

import csv
import datetime
import decimal
import io
from decimal import Decimal

TWOPLACES = Decimal("0.01")
FOURPLACES = Decimal("0.0001")
KG_IN_LBS = Decimal(2.20462262)
LB_IN_KG = Decimal(0.45359237)


def _dec(v):
    if v is None or isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def use_metric(weight_unit):
    """True when the profile's weight_unit is 'kg'.

    basis: wger/core/models.py#UserProfile.use_metric
    """
    return weight_unit == "kg"


def convert_weight(value, from_mode, to_mode):
    """Convert a weight between 'kg', 'g', 'lb' and 'oz', quantized to 4 places at each step as the app does.

    basis: wger/utils/units.py#AbstractWeight
    """
    w = Decimal(value).quantize(FOURPLACES)
    if from_mode == "g":
        w /= Decimal(1000)
    elif from_mode == "oz":
        w /= Decimal(16.0)
    is_kg = from_mode in ("kg", "g")

    def kg():
        return (w if is_kg else w * LB_IN_KG).quantize(FOURPLACES)

    def lb():
        return (w * KG_IN_LBS if is_kg else w).quantize(FOURPLACES)

    if to_mode == "kg":
        return kg()
    if to_mode == "g":
        return (kg() * 1000).quantize(FOURPLACES)
    if to_mode == "lb":
        return lb()
    if to_mode == "oz":
        return (lb() * 16).quantize(FOURPLACES)
    raise ValueError(to_mode)


def latest_weight(weight_entries):
    """The weight of the user's latest entry by date, or 0 when there is none.

    basis: wger/core/models.py#UserProfile.weight
    """
    if not weight_entries:
        return 0
    return _dec(max(weight_entries, key=lambda e: e["date"])["weight"])


def bmi(weight, height, weight_unit):
    """Body mass index: kg / (height in m)²; 0 when weight or height is missing or 0.

    `weight` is in the profile's unit (lb is converted to kg).

    basis: wger/core/models.py#UserProfile.calculate_bmi
    """
    if not weight or not height:
        return 0
    w = _dec(weight) if use_metric(weight_unit) else convert_weight(weight, "lb", "kg")
    return w / pow(Decimal(height) / Decimal(100), 2)


def basal_metabolic_rate(weight, height, age, gender, weight_unit):
    """Mifflin–St Jeor: 10·kg + 6.25·cm − 5·years + (5 for gender '1', else −161); 0 when height or age is missing.

    Rounded to 2 places.

    basis: wger/core/models.py#UserProfile.calculate_basal_metabolic_rate
    """
    factor = 5 if gender == "1" else -161
    w = _dec(weight) if use_metric(weight_unit) else convert_weight(weight, "lb", "kg")
    try:
        rate = (10 * w) + (Decimal(6.25) * height) - (5 * age) + factor
    except TypeError:
        rate = 0
    return Decimal(str(rate)).quantize(TWOPLACES)


def activities_factor(profile):
    """Physical activity level from the profile's hours and intensities, rounded to 2 places.

    (sleep·0.95 + work·{1.5, 1.8, 2.2} + sport/7·{4, 6, 10} + free·{1.3, 1.9, 2.4}) / 24,
    the factor chosen by intensity '1', '2', anything else.  Missing hours make
    the app fail (TypeError), as here.

    basis: wger/core/models.py#UserProfile.calculate_activities
    """
    sleep = profile["sleep_hours"] * 0.95
    wf = {"1": 1.5, "2": 1.8}.get(profile["work_intensity"], 2.2)
    sf = {"1": 4, "2": 6}.get(profile["sport_intensity"], 10)
    ff = {"1": 1.3, "2": 1.9}.get(profile["freetime_intensity"], 2.4)
    total = (sleep + profile["work_hours"] * wf + (profile["sport_hours"] / 7.0) * sf
             + profile["freetime_hours"] * ff) / 24.0
    return Decimal(str(total)).quantize(TWOPLACES)


def age_on(birthdate, today):
    """Full years from birthdate to today.

    basis: wger/core/signals.py#set_user_age
    """
    return today.year - birthdate.year - ((today.month, today.day) < (birthdate.month, birthdate.day))


def birthdate_is_valid(birthdate, today):
    """True when today is between the 10th and the 100th birthday (inclusive).

    A 29 February birthdate raises ValueError as in the app (date.replace).

    basis: wger/core/models.py#birthdate_validator
    """
    max_year = birthdate.replace(year=birthdate.year + 100)
    min_year = birthdate.replace(year=birthdate.year + 10)
    return not (today > max_year or today < min_year)


def activity_hours_fit_a_day(sleep_hours, freetime_hours, work_hours):
    """The web form check: when all three are set and non-zero, their sum is at most 24.

    The REST API does not run it.

    basis: wger/core/models.py#UserProfile.clean
    """
    if sleep_hours and freetime_hours and work_hours:
        return sleep_hours + freetime_hours + work_hours <= 24
    return True


def bodyweight_upsert(weight_entries, weight, today):
    """What the BMI and calorie calculators do with the weight typed in.

    Returns ('insert', {'date': today, 'weight': weight}) when the user has no
    entry or the latest entry is more than 3 days before today, otherwise
    ('update', <latest entry id>, weight).  No range check is made.

    basis: wger/core/models.py#UserProfile.user_bodyweight
    """
    if not weight_entries:
        return ("insert", {"date": today, "weight": weight})
    latest = max(weight_entries, key=lambda e: e["date"])
    if today - latest["date"] > datetime.timedelta(days=3):
        return ("insert", {"date": today, "weight": weight})
    return ("update", latest["id"], weight)


def parse_weight_csv(csv_input, date_format, existing_dates):
    """Parse the weight CSV import: returns ([(date, weight)], [rejected rows]).

    The dialect is sniffed (else 'excel'); column 1 is a date in
    `date_format`, column 2 a weight with ',' or '.' as decimal mark.  A row
    is rejected when it does not parse, its date is already in the file or in
    `existing_dates`, or its weight is 0.  At most 1001 rows are read.

    basis: wger/weight/helpers.py#parse_weight_csv
    """
    try:
        dialect = csv.Sniffer().sniff(csv_input)
    except csv.Error:
        dialect = "excel"
    reader = csv.reader(io.StringIO(csv_input), dialect)
    seen = set()
    good, errors = [], []
    count = 0
    existing = set(existing_dates)
    for row in reader:
        try:
            parsed_date = datetime.datetime.strptime(row[0], date_format)
            parsed_weight = decimal.Decimal(row[1].replace(",", "."))
            in_db = parsed_date.date() in existing
            if parsed_date not in seen and not in_db and parsed_weight:
                good.append((parsed_date.date(), parsed_weight))
                seen.add(parsed_date)
            else:
                errors.append(row)
        except (ValueError, IndexError, decimal.InvalidOperation):
            errors.append(row)
        count += 1
        if count > 1000:
            break
    return good, errors


def weight_csv_export(weight_entries, header=("Weight", "Date")):
    """The weight CSV download: a header row then 'weight,date' per entry in date order (excel dialect).

    The app translates the header.

    basis: wger/weight/views.py#export_csv
    """
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(list(header))
    for e in sorted(weight_entries, key=lambda e: e["date"]):
        w.writerow([e["weight"], e["date"]])
    return buf.getvalue()


def last_entries(weight_entries, amount=5):
    """The latest 5 entries, each with (entry, weight change, days) to the next older one of the five.

    basis: wger/weight/helpers.py#get_last_entries
    """
    last = sorted(weight_entries, key=lambda e: e["date"], reverse=True)[:5]
    out = []
    for i, e in enumerate(last):
        prev = last[i + 1] if i + 1 < len(last) else None
        if prev:
            out.append((e, _dec(e["weight"]) - _dec(prev["weight"]), (e["date"] - prev["date"]).days))
        else:
            out.append((e, None, None))
    return out
