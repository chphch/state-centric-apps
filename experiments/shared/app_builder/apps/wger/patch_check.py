"""Whether the three fixes of wger 2.0's image (images/2.0/Dockerfile, the *.patch files beside it) hold in the app
that step 4's twin runs serve: the check REQUIREMENTS.md §평가 principle 7 asks for before a port's measured runs
(fix the original app's bug, confirm it is fixed, record what and why). It is a run of step 4 (../../runs.py) that
writes 2.0.patches.json; the app must be up (2.0/pg_env.py up), as for api_operations.py.

    python3 -I patch_check.py        (on casablanca)

Each fix is exercised inside the app's container, in one transaction that is rolled back, so the served database
keeps nothing of it:

    until-failure.patch         a setting and a workout log saved with repetition_unit_id 2 (Until Failure) and
                                reps 5 are stored with reps 1, as Setting.save and WorkoutLog.save say
    birthdate-leap-day.patch    birthdate_validator judges 29 February 2016 (ten years on is a year without that
                                day) instead of raising ValueError: it passes or raises ValidationError
    nutritional-values-owner.patch   the nutritional_values reads of a plan, a meal and a meal item answer 200 to the
                                row's owner and 404 to another user
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import wger_env  # noqa: E402
from port import Config  # noqa: E402

CHECK = r'''
import datetime, json, os, sys
sys.path.insert(0, "/home/wger/src")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
import django
django.setup()
from django.contrib.auth.models import User
from django.db import transaction
from django.test.utils import override_settings
from rest_framework.test import APIClient
from wger.core.models import DaysOfWeek, Language, birthdate_validator
from wger.exercises.models import Exercise
from wger.manager.models import Day, Set, Setting, Workout, WorkoutLog
from wger.nutrition.models import Ingredient, Meal, MealItem, NutritionPlan

out = {}

class RolledBack(Exception):
    pass

def check(name, body):
    try:
        out[name] = body()
    except Exception as e:  # a check that cannot run is a failed check, with its error
        out[name] = {"error": f"{type(e).__name__}: {e}", "pass": False}

try:
    with transaction.atomic():
        a = User.objects.create_user("patch_check_a", password=os.urandom(8).hex())
        b = User.objects.create_user("patch_check_b", password=os.urandom(8).hex())
        exercise = Exercise.objects.order_by("id").first()
        workout = Workout.objects.create(user=a, comment="patch check")

        def until_failure():
            day = Day.objects.create(training=workout, description="patch check")
            day.day.add(DaysOfWeek.objects.order_by("id").first())
            s = Set.objects.create(exerciseday=day, sets=3)
            setting = Setting.objects.create(set=s, exercise=exercise, repetition_unit_id=2, reps=5, order=1)
            log = WorkoutLog.objects.create(user=a, workout=workout, exercise=exercise, repetition_unit_id=2,
                                            reps=5, weight=0, date=datetime.date.today())
            setting.refresh_from_db()
            log.refresh_from_db()
            return {"setting_reps": setting.reps, "log_reps": log.reps,
                    "pass": setting.reps == 1 and log.reps == 1}

        def birthdate_leap_day():
            try:
                birthdate_validator(datetime.date(2016, 2, 29))
            except Exception as e:
                raised = type(e).__name__
            else:
                raised = None
            return {"today": datetime.date.today().isoformat(), "raised": raised,
                    "pass": raised in (None, "ValidationError")}

        def nutritional_values_owner():
            plan = NutritionPlan.objects.create(user=a, description="patch check",
                                                language=Language.objects.get(short_name="en"))
            meal = Meal.objects.create(plan=plan, order=1)
            item = MealItem.objects.create(meal=meal, ingredient=Ingredient.objects.order_by("id").first(),
                                           amount=100, order=1)
            codes = {}
            with override_settings(ALLOWED_HOSTS=["*"]):
                for who, user in (("owner", a), ("other user", b)):
                    client = APIClient()
                    client.force_authenticate(user=user)
                    for kind, pk in (("nutritionplan", plan.pk), ("meal", meal.pk), ("mealitem", item.pk)):
                        codes[f"{kind} as {who}"] = client.get(f"/api/v2/{kind}/{pk}/nutritional_values/").status_code
            return {"codes": codes,
                    "pass": all(v == (200 if k.endswith("owner") else 404) for k, v in codes.items())}

        check("until-failure.patch", until_failure)
        check("birthdate-leap-day.patch", birthdate_leap_day)
        check("nutritional-values-owner.patch", nutritional_values_owner)
        raise RolledBack
except RolledBack:
    pass
print(json.dumps(out))
'''


def main(argv: list[str]) -> int:
    r = wger_env.release("2.0")
    cfg = Config.load(HERE / r.tag / "app.json")
    found = json.loads(wger_env.ssh(["docker", "exec", "-i", "-w", "/home/wger/src", f"{r.key}-app", "python", "-"],
                                    stdin=CHECK).strip().splitlines()[-1])
    with cfg.open_run("step4", "patches") as run:
        run.file(f"{cfg.version}.patches.json").write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
        for name, result in found.items():
            print(f"{'pass' if result.get('pass') else 'FAIL'} {name}: {json.dumps(result)}")
        print(f"-> {run.folder}")
    return 0 if found and all(x.get("pass") for x in found.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
