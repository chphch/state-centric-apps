"""export_workout_pdf · server (the state spec's App code): follows wger.exports; a pending `workout_pdf` row becomes
an A4 PDF log sheet of the workout target_id, as the app's manager/views.py pdf_workout lays it out: the workout's
comment as title; for each training day, in the days' order, a heading with its week days and description, a Date
row, the header Nr., Exercise, Reps and seven Weight columns, then for each set (numbered from 1 in set order) one
row per exercise, in the set's order, with its name and reps (`<sets> × <reps>` for one setting, the reps joined by
`, ` for several, 99 shown as ∞, empty for none) and seven empty log cells; the footer `Created on the <dd.mm.yyyy> -
Workout Manager v1.0`. Written back to the row as `Workout.pdf`; nothing leaves the server. The layout is plain rows
(_pdf.py), not reportlab's table styles."""
from __future__ import annotations

import _pdf

PENDING = "kind = 'workout_pdf' AND status = 'pending'"
LEFT, RIGHT, TOP, BOTTOM = 40.0, 555.0, 800.0, 60.0
COLUMNS = (LEFT, LEFT + 30, LEFT + 230)  # Nr., Exercise, Reps; then seven Weight cells
WEIGHT_X, WEIGHT_W = LEFT + 300, (RIGHT - (LEFT + 300)) / 7


def reps_text(sets: int, reps: list[int]) -> str:
    shown = ["∞" if r == 99 else str(r) for r in reps]
    if not shown:
        return ""
    return f"{sets} × {shown[0]}" if len(shown) == 1 else ", ".join(shown)


def run(row: dict, db) -> dict:
    found = db.query(f"SELECT id, comment, creation_date FROM {db.rel('manager_trainingschedule')} WHERE id = %s",
                     [row["target_id"]])
    if not found:
        raise ValueError(f"no workout {row['target_id']}")
    workout = found[0]
    doc = _pdf.Document()
    page, y = doc.page(), TOP

    def need(height: float) -> None:
        nonlocal page, y
        if y - height < BOTTOM:
            page, y = doc.page(), TOP

    if workout["comment"]:
        page.text(LEFT, y, workout["comment"], size=16, bold=True)
        y -= 30
    days = db.query(f'SELECT id, description FROM {db.rel("manager_day")} WHERE training_id = %s '
                    'ORDER BY "order" NULLS LAST, id', [workout["id"]])
    for day in days:
        weekdays = db.query(f"SELECT w.day_of_week FROM {db.rel('manager_day_day')} d JOIN "
                            f"{db.rel('manager_daysofweek')} w ON w.id = d.daysofweek_id WHERE d.day_id = %s "
                            "ORDER BY w.id", [day["id"]])
        need(60)
        heading = ", ".join(w["day_of_week"] for w in weekdays)
        page.text(LEFT, y, f"{heading} – {day['description']}" if heading else day["description"], size=12,
                  bold=True)
        y -= 18
        page.text(LEFT, y, "Date", bold=True)
        y -= 14
        for x, label in zip(COLUMNS, ("Nr.", "Exercise", "Reps")):
            page.text(x, y, label, bold=True)
        for k in range(7):
            page.text(WEIGHT_X + k * WEIGHT_W, y, "Weight", size=7, bold=True)
        page.line(LEFT, y - 4, RIGHT, y - 4)
        y -= 16
        sets = db.query(f'SELECT id, sets FROM {db.rel("manager_set")} WHERE exerciseday_id = %s '
                        'ORDER BY "order" NULLS LAST, id', [day["id"]])
        for n, s in enumerate(sets, 1):
            exercises = db.query(f"SELECT e.id, e.name FROM {db.rel('manager_set_exercises')} se JOIN "
                                 f"{db.rel('exercises_exercise')} e ON e.id = se.exercise_id WHERE se.set_id = %s "
                                 'ORDER BY se."order" NULLS LAST, se.id', [s["id"]])
            for e in exercises:
                reps = [r["reps"] for r in db.query(
                    f'SELECT reps FROM {db.rel("manager_setting")} WHERE set_id = %s AND exercise_id = %s '
                    'ORDER BY "order", id', [s["id"], e["id"]])]
                need(16)
                page.text(COLUMNS[0], y, str(n))
                page.text(COLUMNS[1], y, e["name"][:40])
                page.text(COLUMNS[2], y, reps_text(s["sets"], reps))
                page.line(LEFT, y - 4, RIGHT, y - 4, width=0.25)
                y -= 16
        y -= 14
    made = workout["creation_date"]
    need(20)
    page.text(LEFT, BOTTOM - 20, f"Created on the {made:%d.%m.%Y} - Workout Manager v1.0", size=8)
    return {"file": doc.bytes(), "file_name": "Workout.pdf", "status": "done", "error": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
