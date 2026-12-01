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

    def test_the_old_runs_take_room_only_on_their_own_endpoint(self):
        stamps = ["s1", "s0", "s3"]
        self.assertEqual(driver.start_limit(24, 8, stamps, {"s1": 5, "s0": 11, "s3": 8}), 3)  # only s1 has room
        self.assertEqual(driver.start_limit(24, 8, stamps, {}), 24)
        self.assertEqual(driver.start_limit(24, 8, stamps, {"s0": 30, "gone": 4}), 16)
        self.assertEqual(driver.start_limit(24, 8, stamps, {"s1": 9, "s0": 9, "s3": 9}), 0)

    def test_with_free_call_capacity_the_most_free_endpoint_wins(self):
        free = {"s3": 7, "s1": -2, "s0": 3}
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 5}, 12, home="s1", free=free), "s3")
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s3": 12}, 12, free=free), "s0")
        self.assertIsNone(driver.choose_endpoint("r", self.STAMPS, {"s3": 12, "s1": 12, "s0": 12}, 12, free=free))

    def test_a_run_starts_only_where_its_context_fits_the_most_room_first(self):
        room = {"s3": 20000, "s1": 300000, "s0": 120000}
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {}, 12, context_room=room, need=30000), "s1")
        self.assertEqual(driver.choose_endpoint("r", self.STAMPS, {"s1": 12}, 12, context_room=room, need=30000), "s0")
        self.assertIsNone(driver.choose_endpoint("r", self.STAMPS, {}, 12, context_room={"s3": 1, "s1": 2, "s0": 3},
                                                 need=30000))

    def test_a_call_waits_while_its_endpoint_is_over_budget_and_another_call_is_open(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            state.write_text(json.dumps({"endpoints": [{"url": "http://127.0.0.1:1/v1", "stamp": "s0", "healthy": True}]}))
            assign = Path(tmp) / pooled_model.ASSIGN
            assign.write_text(json.dumps({"call_cap": 2, "context_budget": 800000, "context": {"s0": 790000}}))
            (Path(tmp) / "slots").mkdir()
            os.environ["POOLED_SLOTS"] = str(Path(tmp) / "slots")
            try:
                other, me = (pooled_model.PooledModel(state, "m", 100, f"r{k}") for k in range(2))
            finally:
                del os.environ["POOLED_SLOTS"]
            e = {"stamp": "s0"}
            me.context = 40000
            me._wait_for_room(e, 4 * 30000)  # fits: 790k - 40k + 40k
            held = other._slot(e)  # another call is open there
            t = threading.Thread(target=me._wait_for_room, args=(e, 4 * 90000), daemon=True)
            t.start()  # 790k - 40k + 90k is past the budget: it waits
            t.join(1.5)
            self.assertTrue(t.is_alive())
            held.close()  # no call open: the endpoint takes it
            t.join(10)
            self.assertFalse(t.is_alive())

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
        self.assertEqual(d.loads(), {"s1": 1, "s0": 1})  # the finished one waits for its record on no GPU
        d.a.call_cap, d._old_calls = 8, {"s1": 0, "s0": 0, "s3": 0}  # its runs count between calls too
        self.assertEqual(d.loads(), {"s1": 1, "s0": 1})
        (driver.run_dir(d.folder, units[1]) / "model_endpoint.json").parent.mkdir(parents=True, exist_ok=True)
        (driver.run_dir(d.folder, units[1]) / "model_endpoint.json").write_text(json.dumps({"stamp": "s3"}))
        self.assertEqual(d.loads(), {"s3": 1, "s0": 1})  # where it told it is
        d.a.call_cap = 0
        ended = driver.Unit("wger", "c2", "U1-009", 100)  # an old run its driver ended: moved aside, no folder
        d.old_busy[ended.key] = ended
        d.old_where[ended.key] = "s0"
        d.old_pids = [os.getpid()]
        d.old_pid = os.getpid()
        alive, driver.alive = driver.alive, lambda pid: True  # the old driver still runs
        try:
            d.follow_old()
        finally:
            driver.alive = alive
        self.assertNotIn(ended.key, d.old_busy)
        self.assertEqual(d.loads(), {"s3": 1, "s0": 1})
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


class SuccessorChainTest(unittest.TestCase):
    setUp, tearDown = RecordTest.setUp, RecordTest.tearDown

    def test_a_successor_of_a_waiting_successor_follows_both_once_stop_hands_both_over(self):
        import time
        d = driver.Driver(argparse.Namespace(tag="t7", successor=True))
        f = d.folder
        f.mkdir(parents=True, exist_ok=True)
        held = open(f / "driver.lock", "a+")
        fcntl.flock(held, fcntl.LOCK_EX)
        nxt = open(f / "driver.next.lock", "a+")
        fcntl.flock(nxt, fcntl.LOCK_EX)
        try:
            (f / "driver.pid").write_text("111\n")
            (f / "STOP").write_text("graceful handover wait=86400\n")
            time.sleep(0.05)
            (f / "driver.next.pid").write_text("222\n")  # started after that STOP: not yet handed over
            with self.assertRaises(SystemExit):
                driver.Driver(argparse.Namespace(tag="t7", successor=True)).run()
            time.sleep(0.05)
            (f / "STOP").write_text("graceful handover wait=86400\n")  # stop --handover again: both
            e = driver.Driver(argparse.Namespace(tag="t7", successor=True))
            try:
                e.run()
            except Exception:  # noqa: BLE001 - it goes on to the plan, which this test has none of
                pass
            self.assertEqual(e.old_pids, [111, 222])
            self.assertEqual((f / "driver.next2.pid").read_text().strip(), str(os.getpid()))
        finally:
            held.close()
            nxt.close()


class RefreshTest(unittest.TestCase):
    def test_a_call_is_followed_by_its_request_again_with_one_token_logged_apart(self):
        import http.server
        import threading
        bodies = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                bodies.append(body)
                out = json.dumps({"choices": [{"message": {"content": "ok"}}],
                                  "usage": {"prompt_tokens": 100, "completion_tokens": body["max_tokens"] == 1 and 1 or 7,
                                            "prompt_tokens_details": {"cached_tokens": 96}}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "endpoints.json"
                state.write_text(json.dumps({"endpoints": [{"url": f"http://127.0.0.1:{server.server_port}/v1",
                                                            "stamp": "s0", "healthy": True}]}))
                (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps({"refresh": True}))
                os.environ["POOLED_REPORT"] = str(Path(tmp) / "model_endpoint.json")
                try:
                    m = pooled_model.PooledModel(state, "m", 100, "r")
                finally:
                    del os.environ["POOLED_REPORT"]
                msgs = [{"role": "user", "content": "hi"}]
                m(msgs)
                m(msgs + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}])
                m.keeper.join()  # without keep-warm, it ends after the refresh
                self.assertEqual([b["max_tokens"] for b in bodies], [8192, 1, 8192, 1])
                self.assertEqual(bodies[1]["messages"], bodies[0]["messages"])  # the same prompt again
                self.assertEqual(len(m.steps), 2)  # refreshes are not steps
                rows = [json.loads(x) for x in (Path(tmp) / "model_refreshes.jsonl").read_text().splitlines()]
                self.assertEqual([(r["cached_tokens"], r["step"]) for r in rows], [(96, 1), (96, 2)])
        finally:
            server.shutdown()

    def test_a_big_conversation_waits_for_the_one_ahead_of_it(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            assign = Path(tmp) / pooled_model.ASSIGN
            assign.write_text(json.dumps({"big_tokens": 120000, "big": {"s0": ["/r/a", "/r/b"]}}))
            os.environ["POOLED_UNIT"] = "/r/b"
            try:
                m = pooled_model.PooledModel(state, "m", 100, "r")
            finally:
                del os.environ["POOLED_UNIT"]
            m.context = 150000
            t = threading.Thread(target=m._wait_if_big, args=({"stamp": "s0"},), daemon=True)
            t.start()
            t.join(1.5)
            self.assertTrue(t.is_alive())  # /r/a is ahead of it
            assign.write_text(json.dumps({"big_tokens": 120000, "big": {"s0": ["/r/b"]}}))
            t.join(10)
            self.assertFalse(t.is_alive())


class Condition4Test(unittest.TestCase):
    def test_condition_4_is_a_state_condition_with_its_own_prompt_and_not_a_default(self):
        self.assertEqual(driver.KIND["c4"], "state")
        self.assertEqual(driver.prompt_for("c4").name, "state_c4.txt")
        self.assertEqual(driver.prompt_for("c2"), driver.PROMPTS["state"])
        self.assertEqual(driver.prompt_for("c1"), driver.PROMPTS["api"])
        self.assertEqual(driver.DEFAULT_CONDITIONS, ("c1", "c2", "c3"))

    def test_its_prompt_differs_from_the_api_prompt_only_in_the_interface(self):
        import prompt_check
        self.assertEqual(prompt_check.check(driver.prompt_for("c4"), driver.PROMPTS["api"]), [])

    def test_experiment_1s_plan_identity_has_no_condition_4_prompt(self):
        one = argparse.Namespace(conditions=["c1", "c2", "c3"])
        four = argparse.Namespace(conditions=["c4"])
        p = driver.Plan.__new__(driver.Plan)
        p.apps, p.seeds, p.order_seed, p.units, p.paths, p.manifests = [], [100], 2026, [], {}, {}
        p.conditions = one.conditions
        self.assertEqual(set(p.identity()["prompts"]), {"api", "state"})
        p.conditions = four.conditions
        self.assertEqual(set(p.identity()["prompts"]), {"api", "state", "state_c4"})

    def test_the_first_k_requests_of_each_app_in_the_order(self):
        units = driver.order({"immich": [f"U1-{k:03d}" for k in range(9)], "wger": ["U1-1", "U1-2", "U1-3"]},
                             ["c4"], [100], 2026)
        kept = driver.first_requests(units, 2)
        self.assertEqual(len(kept), 4)
        ranked = list(dict.fromkeys(u.cid for u in units if u.app == "immich"))
        self.assertEqual({u.cid for u in kept if u.app == "immich"}, set(ranked[:2]))
        self.assertEqual([u.key for u in kept], [u.key for u in units if u in kept])  # the order kept

    def test_condition_4s_registration_uses_its_own_files_and_puts_story_prereg_back(self):
        import story_prereg
        import condition4_prereg
        before = (story_prereg.GROUPS, story_prereg.CONDS, story_prereg.manifest_path("wger"))
        with condition4_prereg.condition4():
            self.assertEqual(story_prereg.manifest_path("wger").name, "prereg_c4.wger.json")
            self.assertEqual(story_prereg.amend_path("wger").name, "prereg_c4.wger.amend.json")
            self.assertIn("reference_end_states", {n for n, _, _ in story_prereg.GROUPS})
        self.assertEqual((story_prereg.GROUPS, story_prereg.CONDS, story_prereg.manifest_path("wger")), before)
        self.assertEqual(story_prereg.manifest_path("wger").name, "prereg.wger.json")


class StoryLimitTest(unittest.TestCase):
    setUp, tearDown = RecordTest.setUp, RecordTest.tearDown

    def test_the_first_k_requests_in_the_plans_order_are_kept_and_the_choice_is_written_on_each_change(self):
        d = driver.Driver(argparse.Namespace(tag="t8"))
        d.folder.mkdir(parents=True, exist_ok=True)
        units = driver.order({"immich": [f"U1-{k:03d}" for k in range(10)], "wger": ["U1-900"]},
                             ["c1", "c2", "c3"], [100], 2026)
        p = argparse.Namespace(units=units, apps=["immich", "wger"])
        ranked = list(dict.fromkeys(u.cid for u in units if u.app == "immich"))
        self.assertEqual(d.story_limit(p, {}), {})  # no setting: nothing held
        (d.folder / "settings.json").write_text(json.dumps({"story_limit": {"immich": 4}}))
        kept = d.story_limit(p, {})
        self.assertEqual(kept, {"immich": set(ranked[:4])})
        self.assertEqual(json.loads((d.folder / "story_limit.immich.json").read_text())["cids"], ranked[:4])
        self.assertTrue(all(d.kept(u, kept) == (u.app == "wger" or u.cid in ranked[:4]) for u in units))
        self.assertIs(d.story_limit(p, {}), kept)  # unchanged: read again, nothing written
        (d.folder / "settings.json").write_text(json.dumps({"story_limit": {"immich": 0}}))
        self.assertEqual(d.story_limit(p, {}), {})  # 0: no limit again
        lines = (d.folder / "story_limit.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(x)["k"] for x in lines], [4, 0])
        log = (d.folder / "workload.log").read_text()
        self.assertIn("story_limit immich: k 4 of 10 requests; units held 18; in flight past k 0", log)


class KeepWarmTest(unittest.TestCase):
    def test_an_open_call_is_resent_with_one_token_one_at_a_time_until_it_returns(self):
        import http.server
        import threading
        import time
        bodies, open_resends, most = [], [0], [0]
        lock = threading.Lock()

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with lock:
                    bodies.append(body)
                    if body["max_tokens"] == 1:
                        open_resends[0] += 1
                        most[0] = max(most[0], open_resends[0])
                time.sleep(2.6 if body["max_tokens"] != 1 else 0.3)
                with lock:
                    if body["max_tokens"] == 1:
                        open_resends[0] -= 1
                out = json.dumps({"choices": [{"message": {"content": "ok"}}],
                                  "usage": {"prompt_tokens": 100, "completion_tokens": 1,
                                            "prompt_tokens_details": {"cached_tokens": 96}}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "endpoints.json"
                state.write_text(json.dumps({"endpoints": [{"url": f"http://127.0.0.1:{server.server_port}/v1",
                                                            "stamp": "s0", "healthy": True}]}))
                (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps(
                    {"refresh": True, "keep_warm": {"start": 0.5, "every": 0.5}}))
                os.environ["POOLED_REPORT"] = str(Path(tmp) / "model_endpoint.json")
                try:
                    m = pooled_model.PooledModel(state, "m", 100, "r")
                finally:
                    del os.environ["POOLED_REPORT"]
                msgs = [{"role": "user", "content": "hi"}]
                m(msgs)
                time.sleep(2.2)  # the agent's tool time: resends go on
                m(msgs + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}])
                sent_second = [i for i, b in enumerate(bodies) if b["max_tokens"] != 1][1]
                m._end_keeper()
                calls = [b for b in bodies if b["max_tokens"] != 1][:1]
                bodies[:] = bodies[:sent_second]
                resends = [b for b in bodies if b["max_tokens"] == 1]
                self.assertEqual(len(calls), 1)
                self.assertTrue(all(b["messages"] == calls[0]["messages"] and b["temperature"] == 0.0
                                    and b["chat_template_kwargs"] == calls[0]["chat_template_kwargs"]
                                    for b in resends))
                self.assertEqual(most[0], 1)  # one resend of the run in flight at most
                self.assertEqual(len(m.steps), 2)  # resends are not steps
                rows = [json.loads(x) for x in (Path(tmp) / "model_refreshes.jsonl").read_text().splitlines()]
                first = [r for r in rows if r.get("during_call") == 0 or r.get("after_call") == 0 or r.get("step") == 1]
                kinds = [("during" if "during_call" in r else "refresh" if "step" in r else "between") for r in first]
                self.assertTrue(3 <= kinds.count("during") <= 4, rows)  # at 0.5 s, then every 0.5 s (+0.3 s each)
                self.assertEqual(kinds.count("refresh"), 1)
                self.assertGreaterEqual(kinds.count("between"), 1)  # through the tool time
                self.assertEqual(kinds, sorted(kinds, key=["during", "refresh", "between"].index))
                self.assertTrue(all("step" not in r for r in rows if r.get("kind") == "keep_warm"))
                ends = sorted((r["at"] + r["seconds"]) for r in first)
                self.assertLessEqual(ends[-1], time.time())
        finally:
            server.shutdown()

    def test_resends_wait_out_the_prefill_stop_after_a_cold_one_and_take_a_free_call_slot(self):
        import threading
        import time
        m = pooled_model.PooledModel.__new__(pooled_model.PooledModel)
        m.slots = None
        m.last = ("s0", 4000, 1000)  # 4 bytes a token
        warm = {"prefill_rate": 1000, "margin": 500}
        self.assertAlmostEqual(m._prefill_seconds({"stamp": "s0"}, 8000, warm), 1.5)  # 1,000 new tokens + 500
        self.assertAlmostEqual(m._prefill_seconds({"stamp": "s1"}, 8000, warm), 2.5)  # a new endpoint: all 2,000
        sent = []

        def resend(e, body, extra, per_endpoint=0):
            sent.append(dict(extra, at=time.time()))
            return {"prompt_tokens": 100, "cached_tokens": 50 if len(sent) == 2 else 99}

        m._resend = resend
        tmp_state = tempfile.TemporaryDirectory()
        m.state = Path(tmp_state.name) / "endpoints.json"
        (Path(tmp_state.name) / pooled_model.ASSIGN).write_text(json.dumps({"keep_warm": {"every": 0.2}}))
        k = pooled_model._Keeper(m, {"stamp": "s0"}, b"{}", 0, 0.3, 0.2, False)
        t0 = time.time()
        k.start()
        time.sleep(1.5)
        k.returned(100, 1)
        k.stop.set()
        k.join(5)
        self.assertEqual(len(sent), 2)  # the second found half its prompt: none after it
        self.assertGreaterEqual(sent[0]["at"] - t0, 0.29)
        sent.clear()  # keep_warm_every set to 0 while a call is open: its resends stop at once
        k = pooled_model._Keeper(m, {"stamp": "s0"}, b"{}", 0, 0.1, 0.2, False)
        k.start()
        time.sleep(0.45)
        (Path(tmp_state.name) / pooled_model.ASSIGN).write_text(json.dumps({"keep_warm": None}))
        time.sleep(0.6)
        n = len(sent)
        time.sleep(0.6)
        self.assertEqual(len(sent), n)
        self.assertGreaterEqual(n, 1)
        k.stop.set()
        k.back.set()
        k.join(5)
        tmp_state.cleanup()
        with tempfile.TemporaryDirectory() as tmp:
            m.slots, m.report = Path(tmp), None
            m.state = Path(tmp) / "endpoints.json"
            import fcntl as f2
            held = [open(Path(tmp) / f"s0.resend.{k}.lock", "a") for k in range(2)]
            for h in held:
                f2.flock(h, f2.LOCK_EX)
            row = pooled_model.PooledModel._resend(m, {"stamp": "s0", "url": "http://127.0.0.1:9/v1"}, b"{}",
                                                   {"kind": "keep_warm"}, 2)
            self.assertIn("skipped", row)  # the endpoint's two resends are in flight: no third
            for h in held:
                h.close()

    def test_the_refresh_runs_in_the_calls_own_slot(self):
        import http.server
        import threading
        import fcntl as f2
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                lock = open(slots / "s0.0.lock", "a")  # held by the call, and by its refresh after it
                try:
                    f2.flock(lock, f2.LOCK_EX | f2.LOCK_NB)
                    seen.append((body["max_tokens"], "free"))
                except BlockingIOError:
                    seen.append((body["max_tokens"], "held"))
                lock.close()
                out = json.dumps({"choices": [{"message": {"content": "ok"}}],
                                  "usage": {"prompt_tokens": 100, "completion_tokens": 1,
                                            "prompt_tokens_details": {"cached_tokens": 96}}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                slots = Path(tmp) / "slots"
                slots.mkdir()
                state = Path(tmp) / "endpoints.json"
                state.write_text(json.dumps({"endpoints": [{"url": f"http://127.0.0.1:{server.server_port}/v1",
                                                            "stamp": "s0", "healthy": True}]}))
                (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps({"refresh": True, "call_cap": 1}))
                os.environ["POOLED_REPORT"] = str(Path(tmp) / "model_endpoint.json")
                os.environ["POOLED_SLOTS"] = str(slots)
                try:
                    m = pooled_model.PooledModel(state, "m", 100, "r")
                finally:
                    del os.environ["POOLED_REPORT"], os.environ["POOLED_SLOTS"]
                msgs = [{"role": "user", "content": "hi"}]
                m(msgs)
                m(msgs + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}])
                m.keeper.join(5)
                self.assertEqual(seen, [(8192, "held"), (1, "held"), (8192, "held"), (1, "held")])
                lock = open(slots / "s0.0.lock", "a")
                f2.flock(lock, f2.LOCK_EX | f2.LOCK_NB)  # let go after the last refresh
                lock.close()
        finally:
            server.shutdown()

    def test_an_endpoint_whose_resends_recompute_too_much_pauses_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = pooled_model.PooledModel.__new__(pooled_model.PooledModel)
            m.slots = Path(tmp)
            warm = {"guard_share": 0.1, "guard_window": 600, "guard_pause": 600}
            m._ledger("s0", "call", 90000)
            m._ledger("s0", "resend", 5000)
            self.assertIsNone(m._guard("s0", warm))  # 5% of the endpoint's prompt tokens
            m._ledger("s0", "resend", 20000)
            why = m._guard("s0", warm)
            self.assertIn("paused", why)  # 22%
            m._ledger("s1", "call", 1000)
            self.assertIsNone(m._guard("s1", warm))  # another endpoint
            self.assertEqual(m._guard("s0", warm), why)  # the pause holds for its 600 s
            self.assertIsNone(m._guard("s0", {"guard_share": 0}))  # 0 turns the guard off

    def test_no_resend_of_a_big_prompt_right_after_the_runs_last_attempt_on_one_missed(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = pooled_model.PooledModel.__new__(pooled_model.PooledModel)
            m.slots, m.report, m.big_missed = None, None, False
            m.state = Path(tmp) / "endpoints.json"
            (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps({"keep_warm": {"every": 10,
                                                                                   "big_tokens": 120000}}))
            m.last = ("s0", 600000, 200000)  # 3 bytes a token
            m._attempt(200000, 4000)  # a big prompt that missed
            self.assertTrue(m.big_missed)
            row = m._resend({"stamp": "s0", "url": "http://127.0.0.1:9/v1"}, b"x" * 600000, {"kind": "keep_warm"})
            self.assertIn("skipped", row)
            small = m._resend({"stamp": "s0", "url": "http://127.0.0.1:9/v1"}, b"x" * 3000, {"kind": "keep_warm"})
            self.assertNotIn("skipped", small)  # a small prompt goes (and fails here: no server)
            m._attempt(200000, 199000)  # the run's next call found it cached
            self.assertFalse(m.big_missed)

    def test_a_big_conversation_moves_to_the_big_lane_when_a_place_is_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "endpoints.json"
            eps = [{"url": "http://a/v1", "stamp": "s0", "healthy": True, "gpu": "0"},
                   {"url": "http://b/v1", "stamp": "s1", "healthy": True, "gpu": "1"}]
            state.write_text(json.dumps({"endpoints": eps}))
            (Path(tmp) / pooled_model.ASSIGN).write_text(json.dumps(
                {"load": {"s0": 0, "s1": 5}, "big_lane": {"stamp": "s0", "tokens": 120000, "cap": 1}}))
            (Path(tmp) / "slots").mkdir()
            os.environ["POOLED_SLOTS"] = str(Path(tmp) / "slots")
            try:
                small = pooled_model.PooledModel(state, "m", 100, "r1")
                big = pooled_model.PooledModel(state, "m", 100, "r2")
                third = pooled_model.PooledModel(state, "m", 100, "r3")
            finally:
                del os.environ["POOLED_SLOTS"]
            self.assertEqual(small._pick()["stamp"], "s1")  # the lane takes no small run, even with fewer runs
            big.current, big.context = eps[1], 150000
            self.assertEqual(big._pick()["stamp"], "s0")  # past 120k: to the lane
            third.current, third.context = eps[1], 200000
            self.assertEqual(third._pick()["stamp"], "s1")  # the lane's one place is taken: it stays
            small.context = 90000
            self.assertEqual(small._pick()["stamp"], "s1")

    def test_the_driver_names_the_lane_from_settings_and_starts_nothing_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = driver.Driver.__new__(driver.Driver)
            d.folder = Path(tmp)
            healthy = [{"stamp": "s0", "gpu": "0"}, {"stamp": "s3", "gpu": "3"}]
            self.assertIsNone(d.big_lane(healthy))
            (Path(tmp) / "settings.json").write_text(json.dumps({"big_lane_gpu": 3, "big_lane_cap": 2}))
            self.assertEqual(d.big_lane(healthy), {"stamp": "s3", "tokens": 120000, "cap": 2})
            self.assertIsNone(d.big_lane(healthy[:1]))  # one endpoint: no lane

    def test_a_call_that_times_out_is_sent_again_to_the_same_endpoint(self):
        m = pooled_model.PooledModel.__new__(pooled_model.PooledModel)
        m.bad, m.steps = set(), []
        e = {"url": "http://x/v1", "stamp": "s0"}
        import time
        sleep, time.sleep = time.sleep, lambda s: None
        try:
            m._failed(e, 0.0, "TimeoutError: timed out", move=False)
            self.assertEqual(m.bad, set())
            m._failed(e, 0.0, "URLError: refused")
            self.assertEqual(m.bad, {m._key(e)})
        finally:
            time.sleep = sleep

    def test_the_driver_passes_the_settings_resend_times_only_with_keep_warm(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = driver.Driver.__new__(driver.Driver)
            d.folder = Path(tmp)
            d.a = argparse.Namespace(keep_warm=False)
            self.assertIsNone(d.keep_warm())
            d.a = argparse.Namespace(keep_warm=True)
            self.assertEqual(d.keep_warm(), {"start": 15.0, "every": 10.0, "prefill_rate": 500.0, "margin": 4000.0, "per_endpoint": 2.0, "guard_share": 0.1, "guard_window": 600.0, "guard_pause": 600.0, "big_tokens": 120000.0})
            (Path(tmp) / "settings.json").write_text(json.dumps({"keep_warm_start": 20, "keep_warm_every": 8}))
            self.assertEqual(d.keep_warm(), {"start": 20.0, "every": 8.0, "prefill_rate": 500.0, "margin": 4000.0, "per_endpoint": 2.0, "guard_share": 0.1, "guard_window": 600.0, "guard_pause": 600.0, "big_tokens": 120000.0})
            (Path(tmp) / "settings.json").write_text(json.dumps({"keep_warm_every": 0}))
            self.assertIsNone(d.keep_warm())


class OldContextTest(unittest.TestCase):
    setUp, tearDown = RecordTest.setUp, RecordTest.tearDown

    def test_the_old_driver_runs_count_their_told_tokens_or_their_condition_estimate(self):
        d = driver.Driver(argparse.Namespace(tag="t6", start_context=30000))
        for k, top in enumerate((10000, 50000, 200000)):  # finished runs of immich/c1
            f = driver.run_dir(d.folder, driver.Unit("immich", "c1", f"U1-90{k}", 100))
            f.mkdir(parents=True)
            (f / "run.json").write_text(json.dumps({"model_steps": [{"prompt_tokens": 5000}, {"prompt_tokens": top}]}))
        told, silent = driver.Unit("immich", "c1", "U1-001", 100), driver.Unit("immich", "c1", "U1-002", 100)
        for u, rep in ((told, {"stamp": "s3", "context": 120000}), (silent, {"stamp": "s3"})):
            f = driver.run_dir(d.folder, u)
            f.mkdir(parents=True)
            (f / "model_endpoint.json").write_text(json.dumps(rep))
        d.old_busy = {told.key: told, silent.key: silent}
        self.assertEqual(d.old_estimate(silent), 50000)  # the 90th percentile of 10k, 50k, 200k, nearest below
        self.assertEqual(d.old_contexts(), {"s3": 170000})
        self.assertEqual(d.old_estimate(driver.Unit("wger", "c2", "U1-001", 100)), 30000)  # none finished: the floor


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
