"""Zotero's API condition (../README.md §조건 1) at the half-way release 3.0.8: the original app is a Firefox extension on the
user's computer, so an instance of the pool is a container with Firefox, Zotero 3.0.8 and the bridge extension over a profile
folder (apps/zotero/zotero_env.py), and the API the agent's functions call is the internal objects Zotero hands to extensions:
a JavaScript call run on the Zotero object (the bridge, behind the door's token), and the release's connector HTTP server.
Run it on casablanca. pools.py's pool_for("zotero", "3.0.8") returns it. The pool is JoplinPool's (pools.py docstring) with these
differences:

  - the state is the app's SQLite file `zotero/zotero.sqlite`; the stack's PostgreSQL holds its mirror (apps/zotero/mirror.py).
    up and reset make an instance's database a copy of the template and push its rows into a new profile folder (the blank
    profile of the stack, with its extensions registered); settle writes the profile's SQLite rows back into the instance's
    database, so the run's end state is read from it as for every other app;
  - the credential is the door's token, a file in the stack's secrets folder (the app has none of its own); headers(db) reads it
    there. The agent's code reaches the app only through the door on the instance's port, over HTTP on this machine's loopback;
  - the app's clock stands still (libfaketime) at the runs' moment; nothing in the mirror's PostgreSQL stamps a time, so its clock
    runs, and the audit reads the app's clock through the bridge (Date.now() in the app, which libfaketime stops);
  - the canary is a bridge call that reads the library's item count; the audit also checks that the storage folder is empty at a
    start (the attachments' files are not in the database, mirror.py header).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pools  # noqa: E402

sys.path.insert(0, str(pools.APPS / "zotero"))
import zotero_env  # noqa: E402


class ZoteroPool(pools.Pool):
    """Zotero 3.0.8's bridge and connector API (the door's token)."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "sszt30", 18500, 25514, 18510, 18540
    SECRETS = "~/.cache/ss-zotero-3.0.8"
    CLOCK_TOLERANCE = 2.0  # seconds
    RELEASE = "3.0.8"  # the half-way release
    LIMITS = "--memory 2g --pids-limit 512"

    def __init__(self, release: str):
        if release != self.RELEASE:
            raise SystemExit(f"pools.py: the API condition uses Zotero's half-way release 3.0.8, not {release}")
        self.E = zotero_env
        self.env = pools.pool_release(zotero_env.release(release), {}, key=self.KEY, app_port=self.APP_PORT,
                                      pool_db_port=self.DB_PORT, pool_secrets=self.SECRETS)
        self.prefix, self.base_schema, self.owner = "zotero", "public", zotero_env.OWNER

    def instance(self, i: int) -> dict[str, Any]:
        inst = super().instance(i)
        inst["profile"] = f"{self.SECRETS}/profiles/{inst['name']}"
        return inst

    # ── the stack ──────────────────────────────────────────────────────────────────────────────────────────────
    def stack_up(self) -> None:
        """zotero_env's up under the pool's key: PostgreSQL 16 with the mirror of the blank profile as the database
        `zotero` (the baseline a template is a snapshot of), the blank profile itself and the door's token."""
        self.E.up(self.env)

    def snapshot(self, name: str) -> None:
        self.E.snapshot(self.env, name)

    def stack_down(self) -> None:
        self.sh(f"""
for c in $(docker ps -a --format '{{{{.Names}}}}' | grep -E '^{self.KEY}-p[0-9]+$' || true); do
  docker rm -f "$c" >/dev/null
done
""")
        self.E.down(self.env)

    def set_db_clock(self, now: dt.datetime | None) -> None:
        """Nothing in the mirror's PostgreSQL stamps a time (every time is the app's, from the app's clock), so its clock
        runs."""

    # ── instances ──────────────────────────────────────────────────────────────────────────────────────────────
    def _start(self, inst: dict[str, Any], now: dt.datetime | None = None) -> None:
        """The instance's profile made again from its database (mirror.py push) and the app started over it, the clock
        standing at the instance's moment; it answers when the bridge does."""
        self.sh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true")
        self.E.push(self.env, inst["db"], inst["profile"])
        self.sh(self.E.container_script(self.env, inst["name"], inst["profile"], inst["port"], inst["moment"],
                                        limits=self.LIMITS, dns=pools.FAIL_CLOSED), timeout=900)

    def up(self, n: int, template: str, now: dt.datetime, first: int = 0) -> list[dict[str, Any]]:
        self.check_size(n)
        instances = []
        for i in range(first, n):  # the copies one at a time (PostgreSQL copies a template for one at a time)
            inst = self.instance(i)
            inst["moment"] = self.E.moment_text(now)
            self._make_db(inst, template)
            instances.append(inst)

        def start(inst: dict[str, Any]) -> None:
            self._start(inst)
            print(f"[pool] {inst['name']} serves {inst['db']} on {inst['base_url']}", flush=True)
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(start, instances))
        return instances

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        self.sh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true")
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self._start(inst)

    def token(self) -> str:
        """The door's token: a file of the stack's secrets folder."""
        return self.E.ssh(f"cat {self.SECRETS}/bridge_token").strip()

    def headers(self, db: str) -> dict[str, str]:
        """The person's credential: the door's token (the app has none of its own; `db` is not read)."""
        return {"Authorization": f"Token {self.token()}", "Accept": "application/json"}

    def _bridge(self, inst: dict[str, Any], headers: dict[str, str], code: str) -> dict[str, Any]:
        """A bridge call through the instance's door (the headers on stdin, not in a command line)."""
        script = ("import json,sys,urllib.request\n"
                  "h = json.load(sys.stdin)\n"
                  f"req = urllib.request.Request({inst['base_url'] + '/bridge'!r}, data=json.dumps({{'code': {code!r}}}).encode(),"
                  " method='POST', headers={'Content-Type': 'application/json', **h})\n"
                  "try:\n    print(urllib.request.urlopen(req, timeout=120).read().decode())\n"
                  "except Exception as e:\n    print(json.dumps({'ok': False, 'error': type(e).__name__ + ' ' + str(e)[:200]}))\n")
        out = self.E.ssh(["python3", "-c", script], stdin=json.dumps(headers)).strip()
        try:
            return json.loads(out.splitlines()[-1])
        except (ValueError, IndexError):
            return {"ok": False, "error": out[:200]}

    def _canary(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        answer = self._bridge(inst, headers, "return Zotero.DB.valueQuery('SELECT count(*) FROM items')")
        if answer.get("ok") and isinstance(answer.get("value"), int):
            return None
        return f"the canary read answered {json.dumps(answer)[:200]!r}"

    def _clock_problem(self, inst: dict[str, Any], now: dt.datetime) -> str | None:
        """Whether the app's clock (Date.now() in the instance's Firefox, under libfaketime) reads the runs' moment: the only
        clock the app stamps from."""
        answer = self._bridge(inst, self.headers(inst["db"]), "return Date.now() / 1000")
        value = answer.get("value")
        if not answer.get("ok") or not isinstance(value, (int, float)):
            return f"the app's clock read answered {json.dumps(answer)[:200]!r}"
        if abs(value - now.timestamp()) > self.CLOCK_TOLERANCE:
            return f"the app's clock reads {value:.0f}, not the runs' moment {now.isoformat()} ({now.timestamp():.0f})"
        return None

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        problem = self._canary(inst, headers)
        if problem:
            return problem
        held = self.E.ssh(f"docker exec {inst['name']} sh -c 'ls -A /profile/zotero/storage | wc -l'").strip()
        if held != "0":
            return f"its storage folder holds {held} entr(ies) at a start"
        return None

    def settle(self, inst: dict[str, Any]) -> None:
        """The run's calls are done when they answer (Zotero's database calls are synchronous): the profile's SQLite rows
        are written into the instance's database, the run's end state."""
        try:
            self.E.pull(self.env, inst["db"], inst["profile"])
        except SystemExit as e:
            raise RuntimeError(f"{inst['name']}'s rows could not be written to {inst['db']}: {e}") from None

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        copies = sorted({i["template"] for i in instances if i.get("template")})
        for inst in instances:
            self.E.ssh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true; rm -rf {inst['profile']}")
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        for name in copies:
            try:
                self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")
