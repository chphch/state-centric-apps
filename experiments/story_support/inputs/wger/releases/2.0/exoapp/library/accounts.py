"""wger 2.0 — accounts: share tokens, API keys, guest users, demo data, e-mail check.

Rows are dicts keyed by the wger.* column names.  Standard library only.
"""

import base64
import binascii
import datetime
import hashlib
import hmac
import os
import random
import uuid

KEY_SALT = "django.contrib.auth.tokens.PasswordResetTokenGenerator"
PASSWORD_RESET_TIMEOUT = 259200  # Django 3.1 default, seconds (3 days)


def make_uid(pk):
    """URL-safe base64 of the user id without padding, as used in share links.

    basis: wger/utils/helpers.py#make_uid
    """
    return base64.urlsafe_b64encode(str(pk).encode()).rstrip(b"\n=").decode("ascii")


def _int_to_base36(i):
    chars = "0123456789abcdefghijklmnopqrstuvwxyz"
    if i < 36:
        return chars[i]
    out = ""
    while i:
        i, n = divmod(i, 36)
        out = chars[n] + out
    return out


def _num_seconds(dt):
    return int((dt - datetime.datetime(2001, 1, 1)).total_seconds())


def _token_for(user, timestamp, secret_key):
    last_login = user.get("last_login")
    login_ts = "" if last_login is None else last_login.replace(microsecond=0, tzinfo=None)
    value = "{0}{1}{2}{3}{4}".format(user["id"], user["password"], login_ts, timestamp, user.get("email") or "")
    key = hashlib.sha256((KEY_SALT + secret_key).encode()).digest()
    digest = hmac.new(key, msg=value.encode(), digestmod=hashlib.sha256).hexdigest()[::2]
    return "{0}-{1}".format(_int_to_base36(timestamp), digest)


def make_share_token(user, secret_key, now=None):
    """The token in share links (PDF, iCal): Django 3.1's default_token_generator for the owner.

    It hashes the user's id, password hash, last_login (seconds, no tz),
    the timestamp and the e-mail, so it stops working when any of these
    change, or after PASSWORD_RESET_TIMEOUT.  `now` is naive server time.

    basis: wger/utils/helpers.py#make_token; django/contrib/auth/tokens.py (Django 3.1)
    """
    now = now or datetime.datetime.now()
    return _token_for(user, _num_seconds(now), secret_key)


def check_share_token(uidb64, token, users_by_id, secret_key, now=None, timeout=PASSWORD_RESET_TIMEOUT):
    """True when `token` is a valid, unexpired token of the user encoded in `uidb64`.

    The views then load the workout, schedule or plan by id alone, whoever
    owns it.  An unknown user id makes the app fail (User.DoesNotExist); here
    it returns False.  Django 3.1 also accepts legacy sha1/day tokens; they
    are not handled here.

    basis: wger/utils/helpers.py#check_token; wger/manager/views/pdf.py#workout_log
    """
    if uidb64 is None or token is None:
        return False
    try:
        pad = "=" * (-len(uidb64) % 4)
        uid = int(base64.urlsafe_b64decode(uidb64 + pad))
    except (ValueError, binascii.Error):
        return False
    user = users_by_id.get(uid)
    if user is None:
        return False
    try:
        ts_b36, _ = token.split("-")
        ts = int(ts_b36, 36)
    except ValueError:
        return False
    if not hmac.compare_digest(_token_for(user, ts, secret_key), token):
        return False
    now = now or datetime.datetime.now()
    return (_num_seconds(now) - ts) <= timeout


def new_api_token_key():
    """A new REST API key: 40 hex characters from 20 random bytes.

    basis: wger/utils/api_token.py#create_token; rest_framework/authtoken/models.py#Token.generate_key
    """
    return binascii.hexlify(os.urandom(20)).decode()


def temporary_user_credentials():
    """Username and password of a guest user: each uuid4().hex without its last 2 characters.

    basis: wger/core/demo.py#create_temporary_user
    """
    return uuid.uuid4().hex[:-2], uuid.uuid4().hex[:-2]


def email_is_available(email, current_email, users):
    """The web check on an e-mail: True when it is empty, unused, or the one found is the user's own.

    `users` are all wger.users rows.  With two accounts already holding the
    e-mail the app fails (MultipleObjectsReturned); here that is False.
    Comparison is exact (case-sensitive).

    basis: wger/core/forms.py#UserEmailForm.clean_email
    """
    if not email:
        return True
    found = [u for u in users if u.get("email") == email]
    if not found:
        return True
    if len(found) == 1 and found[0]["email"] == current_email:
        return True
    return False


# Exercise and ingredient ids the demo uses, (German, other languages).
_DEMO_EXERCISES = {"curls": (26, 81), "french_press": (25, 84), "squats": (6, 111),
                   "crunches": (4, 91), "leg_raises": (35, 126)}
_DEMO_INGREDIENTS = {"oatmeal": (8197, 2126), "milk": (8198, 154), "protein": (8244, 196),
                     "bread": (8225, 5370), "turkey": (8201, 1643), "cottage": (8222, 17),
                     "tomato": (8217, 3208)}


def demo_entries(user_id, language_id, language_short_name, today, next_id, existing_weight_dates=(),
                 rng=random):
    """Rows the "create demo data" link adds for a guest user, per wger table.

    A workout 'Sample workout' with 'Sample day' (Monday) holding four sets
    (biceps curls, French press, squats, a crunches/leg-raises superset) and
    'Another sample day' (Wednesday); weekly workout logs for the past 7
    weeks; body weights for the past 19 days (skipping dates that already
    have one); a nutrition plan with three meals (07:30, 11:00, 13:00);
    three placeholder workouts; an active loop schedule of four steps started
    4 weeks ago and two inactive one-step schedules.  Exercise and ingredient
    ids depend on whether the UI language is German.  The texts are
    translated by the app.  Note: the curls setting is saved, the other
    settings are bulk inserted; all have the default units.

    basis: wger/core/demo.py#create_demo_entries
    """
    de = 0 if language_short_name == "de" else 1
    ex = {k: v[de] for k, v in _DEMO_EXERCISES.items()}
    ing = {k: v[de] for k, v in _DEMO_INGREDIENTS.items()}
    rows = {t: [] for t in ("workouts", "days", "day_weekdays", "sets", "settings", "workout_logs",
                            "weight_entries", "nutrition_plans", "meals", "meal_items",
                            "schedules", "schedule_steps")}

    def add(table, **values):
        values.setdefault("id", next_id(table))
        rows[table].append(values)
        return values

    def setting(set_id, exercise, reps, order):
        return add("settings", set=set_id, exercise=exercise, repetition_unit=1, reps=reps, weight=None,
                   weight_unit=1, rir=None, order=order, comment="")

    w = add("workouts", user=user_id, comment="Sample workout", creation_date=today)
    d1 = add("days", training=w["id"], description="Sample day")
    add("day_weekdays", day=d1["id"], daysofweek=1)
    d2 = add("days", training=w["id"], description="Another sample day")
    add("day_weekdays", day=d2["id"], daysofweek=3)

    def logs(exercise, reps_list, base, spread):
        for reps in reps_list:
            for i in range(1, 8):
                add("workout_logs", user=user_id, exercise=exercise, workout=w["id"], repetition_unit=1,
                    reps=reps, weight=base - reps + rng.randint(1, spread), weight_unit=1,
                    date=today - datetime.timedelta(weeks=i), rir=None)

    s = add("sets", exerciseday=d1["id"], sets=4, order=2)
    setting(s["id"], ex["curls"], 8, 1)
    logs(ex["curls"], (8, 10, 12), 18, 4)
    s = add("sets", exerciseday=d1["id"], sets=4, order=2)
    setting(s["id"], ex["french_press"], 8, 1)
    logs(ex["french_press"], (7, 10), 30, 4)
    s = add("sets", exerciseday=d1["id"], sets=4, order=3)
    setting(s["id"], ex["squats"], 10, 1)
    logs(ex["squats"], (5, 10, 12), 110, 10)
    s = add("sets", exerciseday=d1["id"], sets=4, order=4)
    for order, reps in ((1, 30), (2, 99), (3, 35)):
        setting(s["id"], ex["crunches"], reps, order)
    for order, reps in ((1, 30), (2, 40), (3, 99)):
        setting(s["id"], ex["leg_raises"], reps, order)
    return _demo_rest(rows, add, user_id, language_id, ing, w, today, set(existing_weight_dates), rng)


def _demo_rest(rows, add, user_id, language_id, ing, w, today, existing, rng):
    for i in range(1, 20):
        day = today - datetime.timedelta(days=i)
        if day not in existing:
            add("weight_entries", user=user_id, date=day, weight=80 + 0.5 * i + rng.randint(1, 3))
    plan = add("nutrition_plans", user=user_id, language=language_id, creation_date=today,
               description="Sample nutrional plan", has_goal_calories=False)
    m1 = add("meals", plan=plan["id"], order=1, time=datetime.time(7, 30))
    for order, key, amount in ((1, "oatmeal", 100), (2, "milk", 100), (3, "protein", 30)):
        add("meal_items", meal=m1["id"], ingredient=ing[key], weight_unit=None, order=order, amount=amount)
    m2 = add("meals", plan=plan["id"], order=2, time=datetime.time(11, 0))
    german = ing["bread"] == 8225
    add("meal_items", meal=m2["id"], ingredient=ing["bread"], weight_unit=None if german else 9874,
        order=1, amount=80 if german else 2)
    add("meal_items", meal=m2["id"], ingredient=ing["turkey"], weight_unit=None, order=2, amount=100)
    add("meal_items", meal=m2["id"], ingredient=ing["cottage"], weight_unit=None, order=3, amount=50)
    add("meal_items", meal=m2["id"], ingredient=ing["tomato"], weight_unit=None if german else 5950,
        order=4, amount=120 if german else 1)
    add("meals", plan=plan["id"], order=3, time=datetime.time(13, 0))
    ph = [add("workouts", user=user_id, comment="Placeholder workout nr {0} for schedule".format(n),
              creation_date=today) for n in (1, 2, 3)]
    sch = add("schedules", user=user_id, name="My cool workout schedule",
              start_date=today - datetime.timedelta(weeks=4), is_active=True, is_loop=True)
    for order, wk, dur in ((1, ph[0], 2), (2, w, 4), (3, ph[1], 1), (4, ph[2], 6)):
        add("schedule_steps", schedule=sch["id"], workout=wk["id"], duration=dur, order=order)
    for weeks, wk in ((15, ph[0]), (30, ph[2])):
        s = add("schedules", user=user_id, name="Empty placeholder schedule",
                start_date=today - datetime.timedelta(weeks=weeks), is_active=False, is_loop=False)
        add("schedule_steps", schedule=s["id"], workout=wk["id"], duration=2, order=1)
    return rows
