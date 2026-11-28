"""Workout computations of wger 1.0 that the state schema cannot express.

Standard library only.
"""

REST_DAY = "Rest day"          # _('Rest day'); German "Ruhetag"
ALL_REPS = 99                  # reps value shown as the infinity sign
INFINITY_SIGN = "∞"
MUSCLE_IMAGE = "images/muscles/main/muscle-%s.svg"
FRONT_SILHOUETTE = "images/muscles/muscular_system_front.svg"
BACK_SILHOUETTE = "images/muscles/muscular_system_back.svg"


def week_overview(days_of_week, days):
    """Return the dashboard's line per weekday for the latest workout.

    days_of_week: every manager_daysofweek row as (id, day_of_week), in the
      order the database returns them (usually id order, Monday first).
    days: the latest workout's manager_day rows, each (description,
      [daysofweek_id, ...]) with its manager_day_day weekdays, in the order the
      database returns them.
    Returns a list of (day_of_week, text, is_training_day): for each weekday,
    one entry (day_of_week, description, True) per day that has it; when no day
    has it, one entry (day_of_week, 'Rest day', False).  day_of_week is the
    stored English name; the page shows it translated.

    Basis: `manager/views.py#index` (the loop over DaysOfWeek and
    `current_workout.day_set`; the inner `break` leaves only the weekday loop
    of one day, so two days with the same weekday give two lines).
    Called by the app (dashboard) and the agent.
    """
    result = []
    for week_id, week_name in days_of_week:
        has_workout = False
        for description, weekday_ids in days:
            for weekday_id in weekday_ids:
                if weekday_id == week_id:
                    has_workout = True
                    result.append((week_name, description, True))
                    break
        if not has_workout:
            result.append((week_name, REST_DAY, False))
    return result


def muscle_images(muscles, dedupe, always_silhouette):
    """Return the (front, back) image lists that draw the trained muscles.

    muscles: (muscle_id, is_front) pairs in encounter order — for the workout
      view, the muscles of every exercise of every set of every day of the
      workout; for the exercise page, the exercise's muscles (name order).
    dedupe: True on the workout view (each image once), False on the exercise page.
    always_silhouette: True on the workout view (the body outline is always
      appended); False on the exercise page (appended only to a non-empty list).
    Returns two lists of static paths 'images/muscles/main/muscle-<id>.svg'
    followed by the silhouette image; the page stacks them as CSS backgrounds.

    Basis: `manager/views.py#view_workout`; `exercises/views.py#exercise_view`.
    Called by the app.
    """
    front, back = [], []
    for muscle_id, is_front in muscles:
        image = MUSCLE_IMAGE % muscle_id
        target = front if is_front else back
        if dedupe and image in target:
            continue
        target.append(image)
    if always_silhouette or front:
        front.append(FRONT_SILHOUETTE)
    if always_silhouette or back:
        back.append(BACK_SILHOUETTE)
    return front, back


def reps_value(reps):
    """Return how one reps value is shown: the infinity sign for 99, else the number.

    Basis: `manager/templates/tags/render_day.html`; `manager/views.py#pdf_workout`.
    """
    return INFINITY_SIGN if reps == ALL_REPS else str(reps)


def reps_text(sets, reps, separator):
    """Return the text shown after an exercise in a set.

    sets: the set's manager_set.sets.  reps: the reps of that exercise's
      manager_setting rows in the set, in display order (order, then id).
    separator: ' – ' on the workout view, ', ' in the workout PDF.
    Returns '' when there are no settings, '<sets> × <reps>' for one setting,
    else the reps joined by separator (the number of sets is then left out).

    Basis: `manager/templates/tags/render_day.html`; `manager/views.py#pdf_workout`.
    Called by the app and the agent.
    """
    shown = [reps_value(r) for r in reps]
    if not shown:
        return ""
    if len(shown) == 1:
        return "%s × %s" % (sets, shown[0])
    return separator.join(shown)


def new_setting_slots(sets, existing):
    """Return how many empty reps fields the in-place editor offers.

    sets: manager_set.sets.  existing: the number of manager_setting rows of
    the edited exercise in that set.  Returns sets - existing, or 0 when that
    is not positive.

    Basis: `manager/views.py#api_edit_set` (do=edit_set, `diff`).  The settings
    form (`manager/views.py#edit_setting`) instead shows up to `sets` forms in all.
    Called by the app.
    """
    return max(0, int(sets) - int(existing))


def inplace_new_setting_order(field_names):
    """Return the order the in-place editor gives every setting it adds.

    field_names: the distinct field names of the submitted form, e.g.
      csrfmiddlewaretoken, current_exercise, exercises, exercise_name, sets,
      setting-<id> for each existing setting, new-setting-<uuid1> for each
      offered slot (filled or not).
    Returns 1 + the number of distinct names: the counter starts at 1 and is
    increased once per field name before the new settings are made, and all
    new settings get its final value (ties are then shown in id order).

    Basis: `manager/views.py#api_edit_set` (`order_counter`).  Called by the app
    for manager_setting.C2.
    """
    return 1 + len(set(field_names))


def new_setting_fields_in_order(fields):
    """Return the filled new-setting fields of an in-place submission, in creation order.

    fields: mapping of field name -> submitted text.
    Returns [(name, reps)] for each 'new-setting-*' field whose text is not
    empty, sorted by name (uuid1 names grow with time, so this is the order on
    the page), reps = int(text).  A text that is not an integer raises
    ValueError, as in the release (the request then fails part-way).

    Basis: `manager/views.py#api_edit_set` (`new_settings.sort()`).  Called by the app.
    """
    names = sorted(n for n, v in fields.items() if n.startswith("new-setting") and v)
    return [(n, int(fields[n])) for n in names]
