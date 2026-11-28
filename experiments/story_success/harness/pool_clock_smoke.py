"""End-to-end check of condition 1's Immich pool clock (pools.py ImmichPool._clock_problem): an instance started with
the run's moment has node's clock at that moment and passes the audit; an instance whose app is started without the
/etc/ld.so.preload libfaketime (node on the wall clock) fails the audit. It runs under a pool key and ports of its
own, never the experiment's pools, and removes everything it made. Run it on casablanca (casa.py sh). Standard library.

    python3 -I harness/pool_clock_smoke.py KEY APP_PORT DB_PORT FIRST_PORT
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pools  # noqa: E402

TEMPLATE = "ssclk_tmpl"
MOMENT = dt.datetime(2024, 6, 5, 9, 30, tzinfo=dt.timezone.utc)  # well before the real date


def call(url: str, headers: dict[str, str], body: object = None) -> dict:
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 headers={**headers, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def main() -> int:
    key, app_port, db_port, first = sys.argv[1], *map(int, sys.argv[2:5])
    assert key not in ("sswg20", "sslb22", "ssim1105"), key

    class SmokePool(pools.ImmichPool):
        KEY, APP_PORT, DB_PORT, FIRST_PORT = key, app_port, db_port, first
        SECRETS = f"~/.cache/{key}-secrets"
        MAX_INSTANCES = 2

    pool = SmokePool("1.105.1")
    insts: list = []
    try:
        pool.stack_up()  # seeds the start photos through this stack's own app
        seeded = pool.psql("SELECT count(*) FROM assets", db=pool.E.DATABASE)
        assert seeded == str(len(pool.E.SEED)), f"{seeded} photos seeded, not {len(pool.E.SEED)}"
        print(f"PASS: {seeded} photos seeded in the pool's own stack")
        pool.snapshot(TEMPLATE)
        insts = pool.up(1, TEMPLATE, MOMENT)
        inst = insts[0]
        headers = pool.headers(inst["db"])
        pool.audit(inst, headers, MOMENT)
        print("PASS: the frozen instance passes the audit; the app's Date header:",
              pool.E.ssh(f"curl -sI {inst['base_url']}{pool.env.health} | grep -i '^date'").strip())
        album = call(inst["base_url"] + "/api/album", headers, {"albumName": "clock"})
        print("album times:", {k: v for k, v in album.items() if k.endswith("At")})
        # the same app started with a preload file naming a library that does not exist: node keeps the wall clock
        real = pool.E.LIBFAKETIME
        pool.E.LIBFAKETIME = "/nonexistent/libfaketime.so.1"
        try:
            pool._start(inst, MOMENT)
        finally:
            pool.E.LIBFAKETIME = real
        problem = pool._clock_problem(inst, MOMENT)
        print("unfrozen:", problem)
        assert problem and "app's own clock" in problem, problem
        pool.E.LIBFAKETIME = "/nonexistent/libfaketime.so.1"
        try:
            pool.audit(inst, headers, MOMENT)  # starts it again, still unfrozen, so it must fail
        except pools.AuditFailed as e:
            print("PASS: the audit fails when the app's clock runs:", e)
        else:
            raise AssertionError("the audit passed with a running clock")
        finally:
            pool.E.LIBFAKETIME = real
        return 0
    finally:
        pool.down(insts, TEMPLATE)
        pool.stack_down()


if __name__ == "__main__":
    raise SystemExit(main())
