"""export_weight_csv · server (the state spec's App code): follows wger.exports; a pending `weight_csv` row becomes a
CSV of the user's weigh-ins in wger.weight_weightentry, oldest first, under the header `Weight,Date`, named
`weightdata-<username>.csv` (as the app's weight/views.py export_csv writes it). Nothing leaves the server: the file
is written back to the row."""
from __future__ import annotations

import csv
import io

PENDING = "kind = 'weight_csv' AND status = 'pending'"


def run(row: dict, db) -> dict:
    users = db.query(f"SELECT username FROM {db.rel('auth_user')} WHERE id = %s", [row["user_id"]])
    if not users:
        raise ValueError(f"no user {row['user_id']}")
    entries = db.query(f"SELECT weight, creation_date FROM {db.rel('weight_weightentry')} WHERE user_id = %s "
                       "ORDER BY creation_date, id", [row["user_id"]])
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["Weight", "Date"])
    for e in entries:
        w.writerow([e["weight"], e["creation_date"].isoformat() if e["creation_date"] else ""])
    return {"file": out.getvalue().encode("utf-8"), "file_name": f"weightdata-{users[0]['username']}.csv",
            "status": "done", "error": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
