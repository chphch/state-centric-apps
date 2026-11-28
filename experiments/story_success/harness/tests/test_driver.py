"""Offline tests of the measured phase's driver (../driver.py): what needs no GPU, no Docker, no PostgreSQL and no b200.
The order and its blocks, a request set's rows in the runners' shape, the manifests, the endpoint a run first goes to,
a run's record and a failed attempt moved aside, the units a rerun finds missing, and the serve jobs read from hcs
status.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -p 'test_driver.py' -v
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]
import driver  # noqa: E402
import pooled_model  # noqa: E402


class OrderTest(unittest.TestCase):
    CIDS = {"wger": ["U1-001", "U1-002", "U1-003"], "immich": ["U1-001", "U1-007"]}

    def test_blocks_hold_one_request_and_seed_in_every_condition(self):
        units = driver.order(self.CIDS, ["c1", "c2", "c3"], [100, 101, 102], 2026)
        self.assertEqual(len(units), 5 * 3 * 3)
        self.assertEqual(len(set(units)), len(units))
        for k in range(0, len(units), 3):
            block = units[k:k + 3]
            self.assertEqual({(u.app, u.cid, u.seed) for u in block}, {(block[0].app, block[0].cid, block[0].seed)})
            self.assertEqual(sorted(u.cond for u in block), ["c1", "c2", "c3"])

    def test_the_order_is_seeded_and_a_subset_keeps_it(self):
        a = driver.order(self.CIDS, ["c1", "c2", "c3"], [100, 101, 102], 2026)
        self.assertEqual(a, driver.order(self.CIDS, ["c1", "c2", "c3"], [100, 101, 102], 2026))
        self.assertNotEqual(a, driver.order(self.CIDS, ["c1", "c2", "c3"], [100, 101, 102], 7))
        sub = driver.order({"wger": self.CIDS["wger"]}, ["c1", "c3"], [100, 101], 2026)
        self.assertEqual(sub, [u for u in a if u.app == "wger" and u.cond in ("c1", "c3") and u.seed in (100, 101)])
        conds = {u.cond for u in a[:3]}
        self.assertEqual(conds, {"c1", "c2", "c3"})

    def test_an_added_app_keeps_the_first_apps_order(self):
        wger = driver.order({"wger": self.CIDS["wger"]}, ["c1", "c2", "c3"], [100], 2026)
        both = driver.order(self.CIDS, ["c1", "c2", "c3"], [100], 2026)
        self.assertEqual([u for u in both if u.app == "wger"], wger)

    def test_one_seed_keeps_the_three_seeds_order_restricted_to_it(self):
        full = driver.order(self.CIDS, ["c1", "c2", "c3"], [100, 101, 102], 2026)
        one = driver.order(self.CIDS, ["c1", "c2", "c3"], [100], 2026)
        self.assertEqual(one, [u for u in full if u.seed == 100])
        self.assertEqual(len(one), 5 * 3)
        self.assertEqual(driver.SEEDS, (100,))

    def test_a_request_goes_to_one_endpoint_in_every_condition_as_the_model_picks(self):
        units = driver.order(self.CIDS, ["c1", "c2", "c3"], [100], 2026)
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            eps = [{"url": f"http://127.0.0.1:{18900 + k}/v1", "stamp": f"s{k}", "healthy": True} for k in range(3)]
            state.write_text(json.dumps({"endpoints": eps}))
            for u in units:
                m = pooled_model.PooledModel(state, "m", u.seed, u.run_id)
                self.assertEqual(m._pick()["stamp"], f"s{driver.endpoint_of(u, 3)}")
        for k in range(0, len(units), 3):
            self.assertEqual(len({driver.endpoint_of(u, 4) for u in units[k:k + 3]}), 1)


class RowsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("STORY_SUCCESS_OUT")
        os.environ["STORY_SUCCESS_OUT"] = self.tmp.name
        facts = Path(self.tmp.name) / "wger" / "facts"
        facts.mkdir(parents=True)
        (facts / "table.json").write_text(json.dumps({"app": "wger", "today": "2026-10-19", "time": "09:30",
                                                      "zone": "America/Los_Angeles", "rows": []}))

    def tearDown(self):
        if self.old is None:
            os.environ.pop("STORY_SUCCESS_OUT", None)
        else:
            os.environ["STORY_SUCCESS_OUT"] = self.old
        self.tmp.cleanup()

    def write(self, rows):
        path = Path(self.tmp.name) / "set.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return path

    def test_a_request_set_row_gets_its_moment_zone_and_the_manifests_person(self):
        path = self.write([
            {"cid": "U1-001", "request": "How many?", "today": "2026-10-19", "scene": {"id": 0, "time": "09:30"},
             "excluded": False},
            {"cid": "U1-002", "request": "Sync my phone.", "today": "2026-10-19", "scene": {"id": 0, "time": "09:30"},
             "excluded": True}])
        rows = driver.runner_rows("wger", path, "Ana Reyes")
        self.assertEqual(rows, [{"cid": "U1-001", "request": "How many?", "now": "2026-10-19T09:30:00-07:00",
                                 "zone": "America/Los_Angeles", "zone_text": "US Pacific time", "name": "Ana Reyes"}])

    def test_a_runner_shaped_row_is_taken_as_it_is(self):
        row = {"cid": "smoke-1", "request": "Log 80.5 kg.", "now": "2026-10-19T09:30:00-07:00",
               "zone": "America/Los_Angeles", "zone_text": "US Pacific time", "name": "Sam"}
        self.assertEqual(driver.runner_rows("wger", self.write([row]), "Sam"), [row])
        with self.assertRaises(SystemExit):
            driver.runner_rows("wger", self.write([row]), "Somebody Else")

    def test_the_app_filter_keeps_one_apps_units_in_the_full_orders_relative_order(self):
        rows = [{"cid": f"U1-00{k}", "request": "x", "today": "2026-10-19", "scene": {"time": "09:30"}}
                for k in (1, 2, 3)]
        sets = {app: self.write(rows) for app in ("wger", "immich")}
        (Path(self.tmp.name) / "immich" / "facts").mkdir(parents=True)
        (Path(self.tmp.name) / "immich" / "facts" / "table.json").write_text(
            (Path(self.tmp.name) / "wger" / "facts" / "table.json").read_text())
        manifests = Path(self.tmp.name) / "manifests"
        for app in ("wger", "immich"):
            for c in ("c1", "c3"):
                src = HERE / "frozen" / "wger" / c / "frozen" / "manifest.json"
                dst = manifests / app / c / "frozen" / "manifest.json"
                dst.parent.mkdir(parents=True)
                dst.write_text(src.read_text())
        base = dict(conditions=["c1", "c3"], seeds=[100, 101, 102], order_seed=driver.ORDER_SEED,
                    frozen=str(manifests), limit=None)
        both = driver.Plan(argparse.Namespace(apps=["wger", "immich"],
                                              requests=[f"{a}={p}" for a, p in sets.items()], **base), True)
        one = driver.Plan(argparse.Namespace(apps=["wger"], requests=[f"wger={sets['wger']}"], **base), True)
        self.assertEqual({u.app for u in one.units}, {"wger"})
        self.assertEqual(len(one.units), 3 * 3 * 2)
        self.assertEqual(one.units, [u for u in both.units if u.app == "wger"])

    def test_a_cid_twice_is_refused(self):
        row = {"cid": "U1-001", "request": "x", "today": "2026-10-19", "scene": {"time": "09:30"}}
        with self.assertRaises(SystemExit):
            driver.runner_rows("wger", self.write([row, row]), None)


class ManifestTest(unittest.TestCase):
    def test_kind_condition_and_fields_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            frozen = Path(tmp)

            def put(cond, m):
                path = driver.manifest_path(frozen, "wger", cond)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(m))

            self.assertIsNone(driver.read_manifest(frozen, "wger", "c1"))
            good = {"condition": "c3", "kind": "state", "app_json": "a.json", "three": "/x", "start": "db",
                    "person": "Sam"}
            put("c3", good)
            self.assertEqual(driver.read_manifest(frozen, "wger", "c3")["start"], "db")
            put("c1", {**good, "condition": "c1"})
            with self.assertRaises(SystemExit):  # c1 is the API condition
                driver.read_manifest(frozen, "wger", "c1")
            del good["start"]
            put("c2", {**good, "condition": "c2"})
            with self.assertRaises(SystemExit):
                driver.read_manifest(frozen, "wger", "c2")

    def test_the_test_manifests_are_well_formed(self):
        frozen = HERE / "frozen"
        paths = sorted(frozen.glob("*/*/frozen/manifest.json"))
        self.assertTrue(paths)
        for path in paths:
            app, cond = path.parts[-4], path.parts[-3]
            self.assertEqual(driver.read_manifest(frozen, app, cond)["condition"], cond)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("STORY_SUCCESS_OUT")
        os.environ["STORY_SUCCESS_OUT"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("STORY_SUCCESS_OUT", None)
        else:
            os.environ["STORY_SUCCESS_OUT"] = self.old
        self.tmp.cleanup()

    @staticmethod
    def finish(folder: Path, steps=2):
        (folder / "end").mkdir(parents=True)
        (folder / "end" / "tables.json").write_text("{}")
        (folder / "harness.json").write_text("{}")
        steps_ = [{"stamp": "s1", "gpu": "0"}, {"stamp": "s1", "gpu": "0", "failed": "HTTP 500"},
                  {"stamp": "s2", "gpu": "3"}]
        (folder / "run.json").write_text(json.dumps({"steps": steps, "completed": True, "model_steps": steps_}))

    def test_a_finished_run_gets_its_record_and_a_rerun_adopts_one_left_without(self):
        p = argparse.Namespace(tag="t1")
        d = driver.Driver(p)
        units = [driver.Unit("wger", "c1", "U1-001", 100), driver.Unit("wger", "c3", "U1-001", 100),
                 driver.Unit("wger", "c1", "U1-002", 100)]
        plan = argparse.Namespace(units=units)
        a, b, c = (driver.run_dir(d.folder, u) for u in units)
        self.finish(a)
        rec = driver.write_record(a, units[0], 0, **{"pass": 1})
        self.assertEqual(rec["endpoints"], {"s1 (GPU 0)": 1, "s2 (GPU 3)": 1})
        self.assertEqual(rec["failed_model_calls"], 1)
        self.finish(b)  # the runner finished it; the driver stopped before its record
        c.mkdir(parents=True)
        (c / "spec.json").write_text("{}")  # a stopped attempt: no run.json
        missing = d.missing(plan)
        self.assertEqual(missing, [(2, units[2])])
        self.assertTrue(json.loads((b / "record.json").read_text())["adopted"])
        (c / "end").mkdir()
        (c / "end" / "tables.json").write_text("{}")
        (c / "harness.json").write_text("{}")
        (c / "run.json").write_text('{"steps": 3, "comple')  # cut short by a stop
        self.assertFalse(driver.complete(c))
        moved = driver.move_aside(c, units[2])
        self.assertFalse(c.exists())
        self.assertEqual(moved.parent, d.folder / "wger" / "c1" / ".failed" / "U1-002")
        self.assertTrue((moved / "spec.json").exists())


class SeedSubsetTest(unittest.TestCase):
    """A tag planned with three seeds runs on with one, keeping its serves (stop --handover)."""
    setUp, tearDown = RecordTest.setUp, RecordTest.tearDown

    def plan(self, seeds, **extra):
        ident = {"apps": ["wger"], "conditions": ["c1", "c2", "c3"], "seeds": seeds, "order_seed": 2026,
                 "units": 5 * len(seeds), "requests": {"wger": {"path": "r", "sha256": "x"}}, "manifests": {},
                 "prompts": {"api": "a", "state": "s"}}
        ident.update(extra)
        return argparse.Namespace(identity=lambda: ident)

    def test_fewer_seeds_than_the_plan_are_taken_and_logged_and_nothing_else(self):
        d = driver.Driver(argparse.Namespace(tag="t2", new_commit_ok=True))
        d.check_identity(self.plan([100, 101, 102]))
        d.check_identity(self.plan([100]))
        d.check_identity(self.plan([100]))  # a rerun with the one seed
        lines = (d.folder / "seeds.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(x)["seeds"] for x in lines], [[100], [100]])
        self.assertEqual(json.loads((d.folder / "plan.json").read_text())["seeds"], [100, 101, 102])
        more = self.plan([100], apps=["wger", "listenbrainz"],
                         requests={"wger": {"path": "r", "sha256": "x"}, "listenbrainz": {"path": "l", "sha256": "y"}},
                         manifests={"listenbrainz/c1": {"path": "m", "sha256": "z"}})
        d.check_identity(more)  # another app on the same tag
        self.assertEqual(json.loads((d.folder / "seeds.jsonl").read_text().splitlines()[-1])["apps"],
                         ["wger", "listenbrainz"])
        for bad in (self.plan([100, 103]), self.plan([100], order_seed=7), self.plan([100], prompts={}),
                    self.plan([100], requests={"wger": {"path": "r", "sha256": "changed"}}),
                    self.plan([100], apps=["listenbrainz"], requests={"listenbrainz": {"path": "l", "sha256": "y"}})):
            with self.assertRaises(SystemExit):
                d.check_identity(bad)
        same = self.plan([100]).identity()
        self.assertFalse(driver.continues(same, same))

    def test_a_handover_stop_leaves_the_serves_and_pools(self):
        d = driver.Driver(argparse.Namespace(tag="t3", keep_pools=False))
        (d.folder / "STOP").write_text("now handover\n")
        self.assertEqual(d.stop_wanted(), "now")
        self.assertTrue(d.handover)
        (d.folder / "STOP").write_text("graceful handover\n")
        self.assertEqual(d.stop_wanted(), "graceful")
        calls = []

        class Serves:
            def down(self):
                calls.append("down")

            def manager_down(self):
                calls.append("manager_down")

            def live(self):
                return {"552": "running", "554": "queued"}

        class Pool:
            app = "wger"

            def pool_down(self):
                calls.append("pool_down")

        d.serves = Serves()
        d.teardown({("wger", "c1"): Pool()}, [], False)
        self.assertEqual(calls, ["manager_down"])
        self.assertIn("serve jobs left for the next driver: 552 running, 554 queued",
                      (d.folder / "workload.log").read_text())
        d.handover = False
        calls.clear()
        d.teardown({("wger", "c1"): Pool()}, [], False)
        self.assertEqual(calls, ["down", "pool_down"])

    def test_stop_handover_writes_its_word(self):
        d = driver.Driver(argparse.Namespace(tag="t4"))
        with open(d.folder / "driver.lock", "a+") as lock:  # a driver runs the tag
            fcntl.flock(lock, fcntl.LOCK_EX)
            pid = os.fork()
            if pid == 0:  # the stop command runs in another process, as it would
                os._exit(driver.stop_cmd(argparse.Namespace(tag="t4", now=False, handover=True, wait=None)))
            os.waitpid(pid, 0)
        self.assertEqual((d.folder / "STOP").read_text(), "graceful handover\n")


class EndpointChoiceTest(unittest.TestCase):
    STAMPS = ["s3", "s1", "s0"]

    def test_a_new_run_goes_to_the_least_loaded_endpoint_and_none_past_the_cap(self):
        self.assertEqual(driver.choose_endpoint("wger/U1-001/seed100", self.STAMPS, {"s3": 2, "s1": 32, "s0": 1}, 16),
                         "s0")
        self.assertIsNone(driver.choose_endpoint("r", self.STAMPS, {"s3": 16, "s1": 16, "s0": 16}, 16))
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 16, "s1": 3, "s0": 16}, 16), "s1")
        # a request's later condition goes where its first went while that endpoint has room
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 9, "s1": 1}, 16, home="s3"), "s3")
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 16, "s1": 1, "s0": 4}, 16, home="s3"), "s1")
        self.assertNotEqual(driver.choose_endpoint("r", self.STAMPS, {}, 16, home="gone"), "gone")
        # ties are spread by the run's id
        picks = {driver.choose_endpoint(f"wger/U1-{k:03d}/seed100", self.STAMPS, {}, 16) for k in range(30)}
        self.assertEqual(picks, set(self.STAMPS))

    def test_with_free_call_capacity_the_most_free_endpoint_wins(self):
        free = {"s3": 7, "s1": -2, "s0": 3}
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 5}, 12, home="s1", free=free), "s3")
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 12}, 12, free=free), "s0")
        self.assertIsNone(driver.choose_endpoint("r", self.STAMPS, {"s3": 12, "s1": 12, "s0": 12}, 12, free=free))

    def test_calls_wait_for_a_slot_on_their_own_endpoint(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            state.write_text(json.dumps({"endpoints": [{"url": "http://127.0.0.1:1/v1", "stamp": "s0", "healthy": True}]}))
            (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps({"call_cap": 2}))
            (Path(tmp) / "slots").mkdir()
            os.environ["POOLED_SLOTS"] = str(Path(tmp) / "slots")
            try:
                models = [pooled_model.PooledModel(state, "m", 100, f"r{k}") for k in range(3)]
            finally:
                del os.environ["POOLED_SLOTS"]
            e = {"stamp": "s0"}
            held = [models[0]._slot(e), models[1]._slot(e)]
            got = []
            t = threading.Thread(target=lambda: got.append(models[2]._slot(e)), daemon=True)
            t.start()
            t.join(1.5)
            self.assertTrue(t.is_alive())  # both slots held: the third call waits
            held[0].close()
            t.join(5)
            self.assertFalse(t.is_alive())
            self.assertEqual(len(got), 1)
            got[0].close()
            held[1].close()

    def test_the_model_takes_the_driver_endpoint_then_the_least_loaded_on_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            eps = [{"url": f"http://127.0.0.1:{18900 + k}/v1", "stamp": f"s{k}", "healthy": True} for k in range(3)]
            state.write_text(json.dumps({"endpoints": eps}))
            (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps(
                {"runs": {"/runs/t/wger/c2/U1-001/seed100": "s2", "/runs/t/wger/c3/U1-001/seed100": "s0"},
                 "load": {"s0": 5, "s1": 1, "s2": 9}}))
            report = Path(tmp) / "model_endpoint.json"
            os.environ.update(POOLED_REPORT=str(report), POOLED_UNIT="/runs/t/wger/c2/U1-001/seed100")
            try:
                m = pooled_model.PooledModel(state, "m", 100, "wger/U1-001/seed100")
                os.environ["POOLED_UNIT"] = "/runs/t/wger/c3/U1-001/seed100"  # the same request in condition 3
                c3 = pooled_model.PooledModel(state, "m", 100, "wger/U1-001/seed100")
            finally:
                del os.environ["POOLED_REPORT"], os.environ["POOLED_UNIT"]
            self.assertEqual(c3._pick()["stamp"], "s0")
            self.assertEqual(m._pick()["stamp"], "s2")
            self.assertEqual(json.loads(report.read_text())["stamp"], "s2")
            m.bad.add(m._key(m.current))  # its endpoint failed: the least-loaded of the others
            self.assertEqual(m._pick()["stamp"], "s1")
            self.assertEqual(json.loads(report.read_text())["stamp"], "s1")
            other = pooled_model.PooledModel(state, "m", 100, "wger/U1-002/seed100")  # no driver endpoint for it
            self.assertEqual(other._pick()["stamp"], "s1")


class SuccessorTest(unittest.TestCase):
    setUp, tearDown = RecordTest.setUp, RecordTest.tearDown

    def test_the_old_driver_runs_stay_its_own_and_its_end_hands_over_the_tag(self):
        d = driver.Driver(argparse.Namespace(tag="t5"))
        units = [driver.Unit("wger", "c2", f"U1-00{k}", 100) for k in range(3)]
        mine = driver.run_dir(d.folder, units[0])
        RecordTest.finish(mine)  # the old driver's, finished just now and not yet recorded by it
        d.old_busy = {units[0].key: units[0], units[1].key: units[1]}
        d.old_where = {units[0].key: "s1", units[1].key: "s1"}
        self.assertEqual([u for _, u in d.missing(argparse.Namespace(units=units))], units)
        self.assertFalse((mine / "record.json").exists())  # not adopted: the old driver writes it
        d.where = {units[2].key: "s0"}
        self.assertEqual(d.loads(), {"s1": 2, "s0": 1})
        d.a.call_cap, d._calls = 8, {"s1": 30, "s0": 1, "s3": 0}  # with a call cap: the old driver's calls, from vLLM
        self.assertEqual(d.loads(), {"s1": 30, "s0": 1})
        d.a.call_cap = 0
        d.lock = open(d.folder / "driver.lock", "a+")
        d.next_lock = open(d.folder / "driver.next.lock", "a+")
        d.old_pid = os.getpid()  # alive and running this file? the test's own process is not driver.py
        (d.folder / "STOP").write_text("graceful handover wait=86400\n")
        d.stop_ignore = (d.folder / "STOP").stat().st_mtime
        self.assertIsNone(d.stop_wanted())  # the old driver's STOP is not this driver's
        driver.write_record(mine, units[0], 0)  # the old driver records it
        d.follow_old()  # this process is not a driver: the old one counts as ended
        self.assertIsNone(d.old_pid)
        self.assertEqual(d.old_busy, {})
        self.assertFalse((d.folder / "STOP").exists())
        self.assertEqual((d.folder / "driver.pid").read_text().strip(), str(os.getpid()))


class ServesTest(unittest.TestCase):
    STATUS = """== GPUs [0 1 2 3]  (flock ledger · dummy-fill=all) ==
  GPU 0: BUSY  off someone
== hyunwoo's jobs ==
  ID    STATE      GPUS       TITLE                    ETA        ETA vs now
  612   finished   1          ss-e1.1                  2h         1h over
  640   running    1          ss-e1.2                  3h10m      2h left
  641   queued     1          ss-e1.3                  3h10m      2h left
  642   running    1 on 3     ss-e10.1                 1h         10m left
  650   running    1          ss-other.1               1h         10m left
"""

    def test_the_tags_queued_and_running_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = driver.Serves("e1", Path(tmp), driver.Log(Path(tmp) / "log"))
            s.hcs = lambda *a, **k: subprocess.CompletedProcess(a, 0, self.STATUS, "")
            self.assertEqual(s.live(), {"640": "running", "641": "queued"})

    def test_durations(self):
        self.assertEqual(driver.fmt_duration(3 * 3600 + 61), "3h2m")
        self.assertEqual(driver.fmt_duration(30), "10m")


if __name__ == "__main__":
    unittest.main()
