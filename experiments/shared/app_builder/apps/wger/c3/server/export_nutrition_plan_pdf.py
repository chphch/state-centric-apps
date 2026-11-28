"""export_nutrition_plan_pdf · server (the state spec's App code): follows wger.exports; a pending
`nutrition_plan_pdf` row becomes an A4 PDF of the plan target_id, as the app's nutrition/views.py export_pdf lays it
out: the plan's description as title; for each meal a heading with its number (1, 2, … in id order) and its time when
set, then one row per item with `<amount_gramm>g` and the ingredient's name; the footer `Created on the <dd.mm.yyyy>
- Workout Manager v1.0`. Written back to the row as `nutritional-plan.pdf`; nothing leaves the server."""
from __future__ import annotations

import _pdf

PENDING = "kind = 'nutrition_plan_pdf' AND status = 'pending'"
LEFT, TOP, BOTTOM = 40.0, 800.0, 60.0


def run(row: dict, db) -> dict:
    found = db.query(f"SELECT id, description, creation_date FROM {db.rel('nutrition_nutritionplan')} WHERE id = %s",
                     [row["target_id"]])
    if not found:
        raise ValueError(f"no nutrition plan {row['target_id']}")
    plan = found[0]
    doc = _pdf.Document()
    page, y = doc.page(), TOP

    def need(height: float) -> None:
        nonlocal page, y
        if y - height < BOTTOM:
            page, y = doc.page(), TOP

    if plan["description"]:
        page.text(LEFT, y, plan["description"], size=16, bold=True)
        y -= 30
    meals = db.query(f'SELECT id, "time" FROM {db.rel("nutrition_meal")} WHERE plan_id = %s ORDER BY id',
                     [plan["id"]])
    for n, meal in enumerate(meals, 1):
        need(40)
        when = f" – {meal['time']:%H:%M}" if meal["time"] is not None else ""
        page.text(LEFT, y, f"Meal {n}{when}", size=12, bold=True)
        y -= 18
        items = db.query(f"SELECT i.amount_gramm, g.name FROM {db.rel('nutrition_mealitem')} i JOIN "
                         f"{db.rel('nutrition_ingredient')} g ON g.id = i.ingredient_id WHERE i.meal_id = %s "
                         "ORDER BY i.id", [meal["id"]])
        for item in items:
            need(14)
            page.text(LEFT + 10, y, f"{item['amount_gramm']}g")
            page.text(LEFT + 70, y, item["name"][:70])
            y -= 14
        y -= 10
    page.text(LEFT, BOTTOM - 20, f"Created on the {plan['creation_date']:%d.%m.%Y} - Workout Manager v1.0", size=8)
    return {"file": doc.bytes(), "file_name": "nutritional-plan.pdf", "status": "done", "error": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
