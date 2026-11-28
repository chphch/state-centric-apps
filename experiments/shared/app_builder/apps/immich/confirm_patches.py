"""Confirm on the running app that the three patches of Immich v1.6.0_10-dev (images/1.6.0_10-dev/PATCHES.md) fixed
what they fix: each check runs the write that showed the bug on a copy of the served database and reads back the rows.

    python3 -I confirm_patches.py        on casablanca, with the release up (its pg_env.py up)

Prints one JSON line per check and exits 1 when any fails. Calls no model.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import immich_env  # noqa: E402
import twin_smoke as ts  # noqa: E402
from adapter import ImmichAPI  # noqa: E402

OTHER_USER = "00000000-0000-4000-8000-000000000099"  # a user id the person is not


def main() -> int:
    import psycopg  # noqa: PLC0415 - on casablanca's python3
    r = immich_env.release("1.6.0_10-dev")
    template, db = f"{r.key}_confirm_tpl", f"{r.key}_confirm"
    drop = lambda name: immich_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",  # noqa: E731
                                        f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
    drop(template)
    immich_env.snapshot(r, template)
    api, results = ImmichAPI(r.tag), []

    def refused(op: str, arguments: dict) -> str | None:
        try:
            api.call(op, arguments)
        except RuntimeError as e:
            return str(e)[:200]
        return None

    try:
        with ts.tunnel(r):
            with psycopg.connect(ts.admin(r), autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
            api.start(db, ts.MOMENT)
            with psycopg.connect(ts.admin(r, db), autocommit=True) as c:
                device = lambda: c.execute(  # noqa: E731
                    'SELECT "userId"::text, "deviceType", "isAutoBackup", "notificationToken" FROM device_info '
                    "WHERE \"deviceId\" = 'confirm-device'").fetchall()
                # 1: a new device keeps the isAutoBackup it is given
                api.call("POST /device-info", {"deviceId": "confirm-device", "deviceType": "ANDROID",
                                               "isAutoBackup": True})
                rows = device()
                results.append({"patch": 1, "ok": len(rows) == 1 and rows[0][2] is True, "device": rows})
                owner = rows[0][0] if rows else None
                # 2: an update writes only the DTO's fields, and one without a deviceId is refused
                api.call("PATCH /device-info", {"deviceId": "confirm-device", "deviceType": "IOS",
                                                "userId": OTHER_USER, "notificationToken": "planted"})
                rows = device()
                results.append({"patch": 2, "ok": len(rows) == 1 and rows[0][0] == owner and rows[0][1] == "IOS"
                                and rows[0][3] is None, "device": rows})
                why = refused("PATCH /device-info", {"deviceType": "WEB"})
                results.append({"patch": 2, "ok": why is not None and device()[0][1] == "IOS",
                                "no deviceId": why})
                # 3: a second upload of the same asset is refused instead of answered ok
                op, body = ts.upload_160("confirm-dup")
                api.call(op, body)
                api.settle()
                why = refused(op, body)
                api.settle()
                n = c.execute("SELECT count(*) FROM assets WHERE \"deviceAssetId\" = 'confirm-dup'").fetchone()[0]
                results.append({"patch": 3, "ok": why is not None and n == 1, "second upload": why, "assets": n})
    finally:
        api.stop()
        immich_env.serve(r, immich_env.DATABASE)
        drop(db)
        drop(template)
    for line in results:
        print(json.dumps(line, default=str))
    bad = [x for x in results if not x["ok"]]
    print(f"{len(results) - len(bad)} of {len(results)} checks pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
