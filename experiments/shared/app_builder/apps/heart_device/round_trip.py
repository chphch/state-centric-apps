"""The round trip of step 3 on the deployed heart_device test app (research-radar task-tree SP.111.14.4), on
casablanca after `deploy.py app.json up` and `deploy.py app.json client`: alice's agent sends statements to the app's
server, and the client app on the emulator applies the changes of heart.rest, the runtime table its
`rest_notification` follows, before the server commits them. Each check is recorded in round_trip.json of a step-3 run.

    python3 -I round_trip.py

    1 add      a rest ending in 2 minutes: the device shows its notification, then the COMMIT
    2 extend   the paper's Section 5.2 request in one transaction: the rest 30 s longer and a message to the coach; the
               device moves the notification, the COMMIT goes through, and the server worker sends the message
    3 refuse   a rest that has already ended: the device refuses it, the transaction is rolled back with its reason
    4 away     the client app stopped: nobody answers in device_wait seconds, the transaction is rolled back; then the
               app is started again and reconnects
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # app_builder
import deploy  # noqa: E402
import runs  # noqa: E402

USER = "alice"


def at(seconds: float) -> str:
    """ends_at's form: ISO 8601 text in UTC, to the second."""
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=seconds)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Check:
    def __init__(self, app: deploy.App):
        self.app, self.steps, self.failed = app, [], 0

    def sql(self, statement: str, session: str | None = None) -> dict:
        return deploy.run_sql(self.app, USER, statement, session)

    def rest(self) -> list[dict]:
        out = self.sql("SELECT id, ends_at FROM heart.rest WHERE user_id = me()")
        return out["result"] if out["ok"] else []

    def shown(self) -> list[str]:
        return deploy.notifications(self.app.package)

    def step(self, name: str, ok: bool, **seen) -> None:
        self.steps.append({"step": name, "ok": ok, **seen})
        self.failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {json.dumps(seen, ensure_ascii=False)[:600]}", flush=True)


def main() -> int:
    app = deploy.App(HERE / "app.json")
    with runs.Run.open(app.name, app.version, "step3", "round-trip") as run:
        c = Check(app)
        h = deploy.health(app)
        if not h or h.get("devices", 0) < 1:
            raise SystemExit(f"the server or the client app is not up: {h}")
        c.sql("DELETE FROM heart.rest WHERE user_id = me()")  # a rest left by an earlier run (the device withdraws it)

        # 1 add
        ends = at(120)
        out = c.sql(f"INSERT INTO heart.rest (ends_at) VALUES ('{ends}')")
        rows = c.rest()
        c.step("add", out == {"ok": True, "result": {"rows_changed": 1}} and [r["ends_at"] for r in rows] == [ends]
               and any("rest:" in s for s in c.shown()), statement_result=out, rows=rows, notifications=c.shown())

        # 2 extend, the Section 5.2 request
        later = at(150)
        sent = [c.sql("BEGIN", "extend"),
                c.sql(f"UPDATE heart.rest SET ends_at = '{later}' WHERE user_id = me()", "extend"),
                c.sql("INSERT INTO heart.outbox (body) VALUES ('rest extended by 30 s')", "extend"),
                c.sql("COMMIT", "extend")]
        committed = sent[-1] == {"ok": True, "result": {"transaction": "committed", "device": "applied"}}
        status, deadline = None, time.monotonic() + 20
        while time.monotonic() < deadline:
            got = c.sql("SELECT status FROM heart.outbox WHERE body = 'rest extended by 30 s'")
            status = got["result"][0]["status"] if got["ok"] and got["result"] else None
            if status == "sent":
                break
            time.sleep(1)
        # the live server writes in the server/ folder of the deploy run that started it
        inbox = sorted(runs.step_dir(app.name, app.version, "step3").glob("*-deploy/server/coach.jsonl"))
        messages = [json.loads(x) for x in inbox[-1].read_text(encoding="utf-8").splitlines()] if inbox else []
        c.step("extend", committed and [r["ends_at"] for r in c.rest()] == [later] and status == "sent"
               and any(m["body"] == "rest extended by 30 s" for m in messages),
               statements=sent, outbox_status=status, coach=messages[-1:], notifications=c.shown())

        # 3 refuse
        before = c.rest()
        out = c.sql(f"UPDATE heart.rest SET ends_at = '{at(-60)}' WHERE user_id = me()")
        c.step("refuse", not out["ok"] and "the rest has already ended" in out["error"] and c.rest() == before,
               result=out, rows=c.rest())

        # 4 away
        deploy.adb("shell", "am", "force-stop", app.package)
        started = time.monotonic()
        out = c.sql(f"UPDATE heart.rest SET ends_at = '{at(200)}' WHERE user_id = me()")
        waited = round(time.monotonic() - started, 1)
        unchanged = c.rest() == before
        deploy.adb("shell", "am", "start", "-n", f"{app.package}/{deploy.CLIENT_MAIN}")
        back, deadline = False, time.monotonic() + 60
        while not back and time.monotonic() < deadline:
            time.sleep(2)
            back = (deploy.health(app) or {}).get("devices", 0) >= 1
        c.step("away", not out["ok"] and f"did not answer within {app.device_wait:g} s" in out["error"] and unchanged
               and back, result=out, seconds_waited=waited, reconnected=back)

        c.sql("DELETE FROM heart.rest WHERE user_id = me()")
        record = {"user": USER, "device_wait": app.device_wait, "steps": c.steps, "failed": c.failed,
                  "logcat": deploy.logcat(30).splitlines()}
        run.file("round_trip.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
        print(f"{len(c.steps) - c.failed}/{len(c.steps)} steps ok; {run.file('round_trip.json')}")
        return 1 if c.failed else 0


if __name__ == "__main__":
    sys.exit(main())
