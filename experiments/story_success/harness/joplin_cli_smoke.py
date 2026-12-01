"""End-to-end check of condition 1's second route into Joplin, the terminal app's command line (../README.md §조건 1), for
release v1.4.10 (the API condition's) and v0.10.65 (the first measured release; its container runs only the forwarder,
the release having no server), through the layers the agent's code goes through: worker.py's api_apis (the functions of
inputs/joplin/api_operations.<release>.jsonl, apis.joplin.cli_<command>(...), api_docs) -> HTTP on the instance's
loopback port -> images/proxy.js in the instance's container -> the release's command line over the instance's profile,
the clock standing at the runs' moment -> settle -> capture, in an instance of the pool (pools.py JoplinPool, here under a
key and ports of its own):

  - the commands run, with the person's token and not without it, and a command that is not one of the rows' is refused;
  - a notebook, a note in it (v1.4.10: `use` first, the way a user does; v0.10.65: the release's note commands fail in
    its one-shot mode and stay as the release has them, the judged description says so), a to-do, a tag, a rename and a
    delete change the tables they should and stamp the runs' moment;
  - a command that fails raises with its exit status and messages, one that succeeds returns stdout, stderr and the status;
  - the REST route sees what the command line wrote (v1.4.10), and the rows are in the instance's database after settle;
  - the agent's sockets cannot leave this machine (worker.loopback_only) and nothing but HTTP reaches the container.

It runs under a pool key and ports of its own and removes everything it made. Run it on casablanca. Standard library and
psycopg.

    python3 -I harness/joplin_cli_smoke.py v1.4.10|v0.10.65      (the keys and ports: SMOKES below)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path[:0] = [str(HERE), str(EXP / "scripts")]
import api_functions  # noqa: E402
import capture  # noqa: E402
import joplin_functions  # noqa: E402
import pools  # noqa: E402
import worker  # noqa: E402  (the agent's own function layer)
from apis import Supervisor  # noqa: E402

SMOKES = {"v1.4.10": ("ssjpcli14", 18870, 55541, 18872), "v0.10.65": ("ssjpcli010", 18880, 55542, 18882)}
TEMPLATE = "ssjpcli_tmpl"
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
MS = int(MOMENT.timestamp() * 1000)
OPS_DIR = Path("/data/users/hyunwoojung/work/hwbridge")  # api_operations.py --out <OPS_DIR>/ops-<release>


def pool_class(release: str, key: str, ports: tuple[int, int, int]):
    class SmokePool(pools.JoplinPool):
        RELEASE = release
        KEY, APP_PORT, DB_PORT, FIRST_PORT = key, (ports[0] if release == "v1.4.10" else 0), *ports[1:]  # 0: no server
        SECRETS = f"~/.cache/{key}-secrets"
        MAX_INSTANCES = 1
        CANARY, CANARY_OK = "/folders", "'items' in d"

        def _canary(self, inst, headers):  # v0.10.65 has no REST API: the command line's own route is its canary
            return super()._canary(inst, headers) if self.env.rest else None

        @classmethod
        def bridge_commands(cls):  # the rows of the release (v0.10.65's are made here, not part of the experiment)
            return sorted(f["path"][len(cls.CLI_PATH):] for f in functions_of(release)["functions"]
                          if f["path"].startswith(cls.CLI_PATH))
    return SmokePool


def functions_of(release: str) -> dict:
    if release == "v1.4.10":
        return api_functions.functions(api_functions.load(pools.JoplinPool.OPERATIONS))
    src = [json.loads(x) for x in (EXP.parent / "story_support" / "inputs" / "joplin" / "releases" / release / "api"
                                    / "operations.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    ops = OPS_DIR / f"ops-{release.replace('v', '').replace('.', '')}"
    rows = joplin_functions.with_functions(src, joplin_functions.runnable_commands(ops, release))
    return api_functions.functions(rows)


def main() -> int:
    release = sys.argv[1]
    key, app_port, db_port, first = SMOKES[release]
    cls = pool_class(release, key, (app_port, db_port, first))
    pool = cls(release)
    funcs = functions_of(release)
    cli = [f for f in funcs["functions"] if f["path"].startswith("/__cli/")]
    print(f"{release}: {len(funcs['functions'])} functions, {len(cli)} of them commands; left out: {funcs['left_out']}")
    insts: list = []
    out = Path(tempfile.mkdtemp(prefix="jpcli-"))
    try:
        pool.stack_up()
        pool.snapshot(TEMPLATE)
        hashes = capture.table_hashes(pool.cluster(), TEMPLATE, pool.base_schema)
        insts = pool.up(1, TEMPLATE, MOMENT)
        inst = insts[0]
        headers = pool.headers(inst["db"]) if pool.env.rest else {}
        pool.audit(inst, headers, MOMENT)
        print("PASS: the audit (clock, canary, the command-line route with and without the token)")

        supervisor = Supervisor()
        spec = {"app": "joplin", "app_description": "a note-taking app",
                "api": {"base": inst["base_url"], "headers": headers, "functions": funcs["functions"]}}
        apis, calls, http_log = worker.api_apis(spec, supervisor)
        j = apis.joplin
        doc = apis.api_docs.show_api_doc(app_name="joplin", api_name="cli_ls")
        assert doc["description"].startswith("joplin ls"), doc["description"][:80]
        assert [p["name"] for p in doc["parameters"]] == ["args", "options", "stdin"]
        print("PASS: show_api_doc(cli_ls):", doc["description"].splitlines()[0][:90])

        def raises(fn, *a, **k):
            try:
                fn(*a, **k)
            except Exception as e:  # noqa: BLE001
                return str(e)
            raise AssertionError("expected an error")

        ver = j.cli_version()
        assert ver["exit_status"] == 0 and ver["stdout"].strip(), ver
        print("version:", ver)
        j.cli_mkbook(args=["Inbox"])
        listing = j.cli_ls(args=["/"])
        assert "Inbox" in listing["stdout"], listing
        print("PASS: mkbook then ls /:", listing["stdout"].strip())
        e = raises(j.cli_ren, args=["Nonexistent notebook", "x"])
        assert "HTTP 422" in e and '"exit_status":1' in e, e
        print("PASS: a failing command raises with its status and messages:", e[:160])
        if release == "v0.10.65":
            assert not any(f["name"] in ("cli_mknote", "cli_mktodo", "cli_cat", "cli_set") for f in cli), \
                "the commands on a note do not run headless at this release (one-shot mode has no notebook): no function"
            j.cli_ren(args=["Inbox", "Renamed notebook"])
            assert "Renamed notebook" in j.cli_ls(args=["/"])["stdout"]
            assert j.cli_tag(args=["list"])["exit_status"] == 0
            dumped = json.loads(j.cli_dump()["stdout"])
            assert [x["title"] for x in dumped if x.get("type_") == 2] == ["Renamed notebook"], dumped
            final_title = "Renamed notebook"
            print("PASS: ren, ls /, tag list, dump (the release's notebook commands run; its note commands are not functions)")
        else:
            final_title = "Inbox"
            j.cli_use(args=["Inbox"])
            j.cli_mknote(args=["First note"])
            j.cli_mktodo(args=["A to-do"])
            j.cli_set(args=["First note", "title", "Renamed note"])
            j.cli_tag(args=["add", "smoke", "Renamed note"])
            seen = j.cli_ls(options=["-f", "json"])
            rows = json.loads(seen["stdout"])
            assert {r["title"] for r in rows} == {"Renamed note", "A to-do"}, rows
            assert all(r["user_created_time"] == MS for r in rows), [r["user_created_time"] for r in rows]
            cat = j.cli_cat(args=["Renamed note"])
            assert "Renamed note" in cat["stdout"], cat
            print("PASS: use, mknote, mktodo, set, tag add, ls -f json, cat; the notes carry the runs' moment", MS)
            # the REST route sees what the command line wrote (the server and the commands share the profile)
            http = [x for x in http_log if x["url"].startswith("/__cli/")]
            assert len(http) >= 9 and all(x["method"] == "POST" for x in http), http
            rest = worker.http_function(inst["base_url"], headers, next(f for f in funcs["functions"]
                                                                        if f["name"] == "get_notes"), [])()
            assert {n["id"] for n in rest["items"]}, rest
            print("PASS: the REST route lists the notes the command line made:", len(rest["items"]))
            j.cli_rmnote(args=["A to-do"], options=["-f"])
            answered = j.cli_rmnote(args=["Renamed note"], stdin="y\n")  # without -f the command asks on stdin
            assert answered["exit_status"] == 0, answered
            gone = {r["title"] for r in json.loads(j.cli_ls(options=["-f", "json"])["stdout"] or "[]")}
            assert gone == set(), gone
            print("PASS: rmnote -f and rmnote with the answer on stdin delete the notes")
        # what the route refuses
        import urllib.error
        import urllib.request
        for path, hdrs, want in (("/__cli/edit", headers, 404), ("/__cli/ls", {}, 403 if headers else 200)):
            req = urllib.request.Request(inst["base_url"] + path, data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json", **hdrs})
            try:
                got = urllib.request.urlopen(req, timeout=30).status
            except urllib.error.HTTPError as err:
                got = err.code
            assert got == want, (path, got, want)
        print("PASS: edit (not runnable headless) is refused; without the token the route is closed" if headers
              else "PASS: edit (not runnable headless) is refused")
        # settle, capture
        pool.settle(inst)
        ran = capture.capture(pool.cluster(), inst["db"], pool.base_schema, hashes, out / "run")
        print("tables changed against the template:", ran["changed"])
        assert "folders" in ran["changed"], ran["changed"]
        titles = pool.psql("SELECT string_agg(title, ',' ORDER BY title) FROM folders", db=inst["db"])
        stamped = pool.psql(f"SELECT DISTINCT created_time FROM folders WHERE title = '{final_title}'", db=inst["db"])
        assert titles == final_title, titles
        assert stamped == str(MS), (stamped, MS)
        print(f"PASS: the end state holds the run's changes, stamped {MS}")
        # the sandbox's loopback rule is what keeps the agent's code on this machine
        worker.loopback_only()
        import socket
        try:
            socket.create_connection(("10.0.0.1", 80), timeout=2)
        except PermissionError as err:
            print("PASS: a socket to another machine is refused:", err)
        else:
            raise AssertionError("a connection to another machine was allowed")
        return 0
    finally:
        pool.down(insts, TEMPLATE)
        pool.stack_down()
        print("cleaned up")


if __name__ == "__main__":
    sys.exit(main())
