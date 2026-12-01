"""Offline tests of condition 1's Joplin pool (../pools.py JoplinPool) and of the API agent's functions made from Joplin
v1.4.10's API description (what needs no Docker, no PostgreSQL and no casablanca): the pool's stack names and ports
(apart from the other pools' and from the environments'), the credential read from the database, the clock audit, the
start and settle commands, and the functions the unchanged api_functions.py makes from the release's operations.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -v
"""
from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
EXP = HARNESS.parent
REPO = EXP.parents[1]
sys.path[:0] = [str(HARNESS), str(REPO / "experiments" / "shared" / "eval")]
import api_functions  # noqa: E402
import pools  # noqa: E402

OPS = REPO / "experiments" / "story_support" / "inputs" / "joplin" / "releases" / "v1.4.10" / "api" / "operations.jsonl"
NOW = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)


class JoplinPool(unittest.TestCase):
    def pool(self) -> pools.JoplinPool:
        return pools.pool_for("joplin", "v1.4.10")

    def test_own_stack(self):
        p = self.pool()
        base = p.E.release("v1.4.10")
        self.assertEqual((p.env.key, p.env.db_port, p.env.secrets), ("ssjp14", 55513, "~/.cache/ss-joplin-v1.4.10"))
        self.assertNotEqual((p.env.db_port, p.env.secrets, p.env.app_port),
                            (base.db_port, base.secrets, base.app_port), "the pool never shares the port runs' stack")
        self.assertEqual(p.env.image, base.image, "the same image of the release")
        self.assertEqual((p.prefix, p.base_schema, p.owner), ("joplin", "public", "joplin_owner"))
        self.assertEqual(p.instance(2)["port"], pools.JoplinPool.FIRST_PORT + 2)
        self.assertEqual(p.instance(31)["port"], pools.JoplinPool.MORE_PORT + 1)
        self.assertEqual(p.instance(1)["profile"], "~/.cache/ss-joplin-v1.4.10/profiles/ssjp14-p1")
        with self.assertRaises(SystemExit):
            pools.pool_for("joplin", "v0.10.65")  # the first release is the port's, not the API condition's

    def test_ports_do_not_overlap_the_other_pools_or_environments(self):
        used: dict[int, str] = {}
        for app, release in (("wger", "2.0"), ("immich", "1.105.1"), ("listenbrainz", "v-2022-03-16.0"),
                             ("joplin", "v1.4.10")):
            p = pools.pool_for(app, release)
            ports = [p.APP_PORT, p.DB_PORT] + [p.instance(i)["port"] for i in range(p.MAX_INSTANCES)]
            self.assertEqual(len(set(ports)), len(ports))
            for port in ports:
                self.assertNotIn(port, used, f"{app}'s port {port} is {used.get(port)}'s")
                used[port] = app
        for tag in ("v0.10.65", "v1.4.10"):
            r = pools.pool_for("joplin", "v1.4.10").E.release(tag)
            self.assertNotIn(r.app_port, used)
            self.assertNotIn(r.db_port, used)

    def test_the_credential_is_the_token_in_the_database(self):
        p = self.pool()
        p.psql = lambda sql, db="postgres": "tok123" if "api.token" in sql and db == "sspool0" else ""
        self.assertEqual(p.headers("sspool0"), {"Authorization": "Token tok123", "Accept": "application/json"})
        with self.assertRaises(SystemExit):
            p.headers("sspool9")

    def test_the_apps_clock_is_audited(self):
        """The audit reads node's Date.now() in the instance's container: a clock on the wall fails it."""
        p = self.pool()
        inst = {"name": "ssjp14-p0"}
        for read, ok in ((f"{NOW.timestamp()}", True), (f"{NOW.timestamp() + 1.0}", True),
                         ("1795990455.1", False), ("", False), ("x", False)):
            with mock.patch.object(p.E, "ssh", return_value=read + "\n"):
                problem = p._clock_problem(inst, NOW)
            self.assertEqual(problem is None, ok, (read, problem))

    def test_the_database_clock_is_left_running(self):
        p = self.pool()
        sent = []
        p.sh = lambda script, timeout=0: sent.append(script)
        p.set_db_clock(NOW)
        p.set_db_clock(None)
        self.assertEqual(sent, [], "nothing in the mirror's PostgreSQL stamps a time")

    def test_start_pushes_the_rows_then_starts_the_app_with_the_clock_stopped(self):
        p = self.pool()
        sent = []
        p.sh = lambda script, timeout=0: sent.append(script)
        p.psql = lambda sql, db="postgres": "tok123" if "api.token" in sql and db == "sspool0" else ""
        inst = {**p.instance(0), "moment": p.E.moment_text(NOW)}
        with mock.patch.object(p.E, "push") as push:
            p._start(inst)
        push.assert_called_once_with(p.env, "sspool0", "~/.cache/ss-joplin-v1.4.10/profiles/ssjp14-p0")
        self.assertIn("docker rm -f ssjp14-p0", sent[0])
        start = sent[1]
        self.assertIn("-e \"FAKETIME=2026-11-20 10:00:00\"", start)
        self.assertIn("-p 127.0.0.1:18440:8000", start)
        self.assertIn(pools.FAIL_CLOSED, start, "the app resolves no name: a call out fails closed")

    def test_start_turns_on_the_command_line_route_for_the_persons_token(self):
        """The container gets the commands of the API agent's functions and the person's token (through the script's
        environment: the token is on no command line); the token is the database's, as the REST route's."""
        p = self.pool()
        sent = []
        p.sh = lambda script, timeout=0: sent.append(script)
        p.psql = lambda sql, db="postgres": "tok123" if "api.token" in sql and db == "sspool0" else ""
        inst = {**p.instance(0), "moment": p.E.moment_text(NOW)}
        with mock.patch.object(p.E, "push"):
            p._start(inst)
        start = sent[1]
        self.assertIn("BRIDGE_TOKEN=tok123 docker run", start)
        self.assertIn("-e BRIDGE_TOKEN ", start)
        self.assertNotIn("-e BRIDGE_TOKEN=", start)
        self.assertIn("-e CLI_COMMANDS=apidoc,attach,cat,config,", start)
        self.assertNotIn("edit", start.split("CLI_COMMANDS=")[1].split(" ")[0].split(","))
        self.assertNotIn("NO_SERVER", start, "v1.4.10 runs its server too")

    def test_the_command_line_route_is_audited(self):
        p = self.pool()
        inst = p.instance(0)
        headers = {"Authorization": "Token t"}
        for answer, ok in (("200 403", True), ("404 404", False), ("200 200", False), ("URLError 403", False)):
            with mock.patch.object(p.E, "ssh", return_value=answer + "\n"):
                problem = p._bridge_problem(inst, headers)
            self.assertEqual(problem is None, ok, (answer, problem))

    def test_settle_writes_the_profile_into_the_instances_database(self):
        p = self.pool()
        inst = p.instance(3)
        with mock.patch.object(p.E, "pull") as pull:
            p.settle(inst)
        pull.assert_called_once_with(p.env, "sspool3", inst["profile"])
        with mock.patch.object(p.E, "pull", side_effect=SystemExit("mirror.py failed")):
            with self.assertRaises(RuntimeError):  # api_runner keeps a RuntimeError as the run's settle_error
                p.settle(inst)

    def test_nothing_is_kept_outside_the_instances_database(self):
        self.assertEqual(self.pool().extra_tables({"db": "x"}, NOW), {})


class Functions(unittest.TestCase):
    """The unchanged api_functions.py on the release's description: the Data REST API's routes are functions; the
    command line and the interfaces of the desktop and mobile apps are not HTTP requests, so they are left out and
    counted by interface (README §정할 것 1)."""

    def test_v1_4_10(self):
        f = api_functions.functions(api_functions.load(OPS))
        names = [x["name"] for x in f["functions"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), 39)
        for want in ("post_notes", "put_notes_by_id", "delete_notes_by_id", "get_folders", "post_tags_by_id_notes",
                     "delete_tags_by_id_notes_by_noteId", "get_resources_by_id_file", "get_search"):
            self.assertIn(want, names)
        post = next(x for x in f["functions"] if x["name"] == "post_tags_by_id_notes")
        self.assertEqual((post["method"], post["path"], post["path_params"]), ("POST", "/tags/{id}/notes", ["id"]))
        self.assertEqual(sum(f["left_out"].values()), 123)
        self.assertEqual(f["left_out"]["Terminal CLI command-line API (joplin <command>)"], 29)
        self.assertEqual(f["left_out"]["Terminal app command-line interface (joplin CLI)"], 30)
        self.assertEqual(f["left_out"]["Plugin API (joplin.* for desktop plugins)"], 35)
        self.assertEqual(f["left_out"]["Electron remote debugging port (desktop runtime)"], 1)


if __name__ == "__main__":
    unittest.main()
