"""Offline tests of experiment 1's agent-run code (../): what needs no GPU, no Docker and no PostgreSQL. The API
agent's functions from wger 2.0's API description, the two prompts' shared lines, the endpoint pool's state file and
pick, the worker's HTTP function against a local server, the pool's own stack names and ports, and the instance lease.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -v
"""
from __future__ import annotations

import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
EXP = HARNESS.parent
REPO = EXP.parents[1]
sys.path[:0] = [str(HARNESS), str(REPO / "experiments" / "shared" / "eval")]
import api_functions  # noqa: E402
import api_runner  # noqa: E402
import pooled_model  # noqa: E402
import pools  # noqa: E402
import worker  # noqa: E402

WGER_OPS = REPO / "experiments" / "story_support" / "inputs" / "wger" / "releases" / "2.0" / "api" / "operations.jsonl"


class Functions(unittest.TestCase):
    def test_wger_2_0(self):
        f = api_functions.functions(api_functions.load(WGER_OPS))
        names = [x["name"] for x in f["functions"]]
        self.assertEqual(len(names), len(set(names)), "function names are unique")
        self.assertEqual(len(names), 159)
        self.assertEqual(sum(f["left_out"].values()), 35)
        day = next(x for x in f["functions"] if x["name"] == "delete_day_by_id")
        self.assertEqual((day["method"], day["path"], day["path_params"]), ("DELETE", "/api/v2/day/{id}/", ["id"]))
        for x in f["functions"]:  # the description is the row's name, arguments and returns: no code, no rows
            self.assertNotIn("code", x)
            self.assertNotIn("rows", x)

    def test_immich_colon_parameters(self):
        """Immich's rows write a path's parameters NestJS's way (/api/album/:id): they are the function's arguments."""
        f = api_functions.functions(api_functions.load(EXP.parent / "story_support" / "inputs" / "immich" / "releases"
                                                       / "v1.105.1" / "api" / "operations.jsonl"))["functions"]
        by = {x["name"]: x for x in f}
        self.assertEqual((by["get_album_by_id"]["path"], by["get_album_by_id"]["path_params"]),
                         ("/api/album/{id}", ["id"]))
        self.assertEqual(by["delete_album_by_id_user_by_userId"]["path_params"], ["id", "userId"])
        self.assertFalse([x["name"] for x in f if ":" in x["path"]], "no path keeps a :name")


class Prompts(unittest.TestCase):
    def test_shared_lines(self):
        done = subprocess.run([sys.executable, "-I", str(EXP / "prompts" / "prompt_check.py")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class Endpoints(unittest.TestCase):
    def test_read_and_pick(self):
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "endpoints.json"
            self.assertEqual(pooled_model.read_endpoints(state), [])  # missing file: none
            state.write_text("{not json")
            self.assertEqual(pooled_model.read_endpoints(state), [])  # torn file: none
            state.write_text(json.dumps({"endpoints": [
                {"url": "http://127.0.0.1:18900/v1", "stamp": "a", "healthy": True},
                {"url": "http://127.0.0.1:18901/v1", "stamp": "b", "healthy": False},
                {"url": "http://127.0.0.1:18902/v1", "stamp": "c", "healthy": True}]}))
            self.assertEqual([e["stamp"] for e in pooled_model.read_endpoints(state)], ["a", "c"])
            m1 = pooled_model.PooledModel(state, "m", 100, "wger/x/seed100")
            m2 = pooled_model.PooledModel(state, "m", 100, "wger/x/seed100")
            self.assertEqual(m1._pick()["stamp"], m2._pick()["stamp"], "a run's first pick depends on its id only")
            import common  # noqa: PLC0415
            self.assertEqual(common.default_workers(Path(d)), 2 * common.RUNS_PER_GPU, "per healthy endpoint")
            self.assertEqual(common.default_workers(Path(d) / "none"), common.RUNS_PER_GPU, "as one when none is")

    def test_free_port_skips_a_port_in_use(self):
        import socket  # noqa: PLC0415
        import endpoints  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as d, socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen(1)
            busy = held.getsockname()[1]
            m = endpoints.Manager(["t"], Path(d), busy)
            self.assertFalse(endpoints.bindable(busy))
            self.assertNotEqual(m.free_port(), busy, "a port a stale forward or another program holds is skipped")


class Handler(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode() if n else ""
        if self.path.startswith("/fail"):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"detail": "bad weight"}')
            return
        out = json.dumps({"method": self.command, "path": self.path, "body": body,
                          "auth": self.headers.get("Authorization")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_DELETE = do_PATCH = _answer

    def log_message(self, *a):
        pass


class HttpFunction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_get_post_and_refusal(self):
        log: list = []
        h = {"Authorization": "Token t"}
        get = worker.http_function(self.base, h, {"name": "get_x", "method": "GET", "path": "/api/v2/x/{id}/",
                                                  "path_params": ["id"]}, log)
        r = get(id=7, limit=2)
        self.assertEqual((r["method"], r["path"], r["auth"]), ("GET", "/api/v2/x/7/?limit=2", "Token t"))
        post = worker.http_function(self.base, h, {"name": "post_x", "method": "POST", "path": "/api/v2/x/"}, log)
        self.assertEqual(json.loads(post(weight="80.5")["body"]), {"weight": "80.5"})
        bad = worker.http_function(self.base, h, {"name": "post_fail", "method": "POST", "path": "/fail/"}, log)
        with self.assertRaisesRegex(Exception, "HTTP 400: .*bad weight"):
            bad(weight="-1")
        with self.assertRaisesRegex(Exception, "needs the argument 'id'"):
            get()
        self.assertEqual([e["status"] for e in log], [200, 200, 400])

    def test_delete_sends_its_arguments_as_the_body(self):
        log: list = []
        dele = worker.http_function(self.base, {}, {"name": "delete_asset", "method": "DELETE", "path": "/api/asset"},
                                    log)
        r = dele(ids=["a", "b"], force=True)
        self.assertEqual((r["method"], r["path"], json.loads(r["body"])), ("DELETE", "/api/asset",
                                                                           {"ids": ["a", "b"], "force": True}))
        self.assertEqual(dele()["body"], "", "a DELETE without arguments sends no body")


class Pool(unittest.TestCase):
    def test_own_stack(self):
        p = pools.pool_for("wger", "2.0")
        base = p.W.release("2.0")
        self.assertEqual((p.env.key, p.env.db_port, p.env.secrets), ("sswg20", 55510, "~/.cache/ss-wger-2.0"))
        self.assertNotEqual((p.env.db_port, p.env.secrets), (base.db_port, base.secrets),
                            "the pool never shares the port runs' PostgreSQL or secrets")
        self.assertEqual(p.env.image, base.image, "the same image of the release")
        self.assertEqual(p.instance(2)["port"], pools.WgerPool.FIRST_PORT + 2)
        with self.assertRaises(SystemExit):
            pools.pool_for("wger", "1.0")

    def test_listenbrainz_playing_now_stands_at_the_moment(self):
        now = pools.dt.datetime.fromisoformat("2026-10-19T09:30:00-07:00")
        rows = [{"user_id": 3, "user_name": "jonah_r", "track_metadata": {"track_name": "Cobra", "artist_name": "Geese"},
                 "expires_at": "2026-10-19T16:28:00+00:00"},
                {"user_id": 1, "user_name": "mirakowal", "expires_at": "2026-10-19T16:34:00+00:00",
                 "track_metadata": {"track_name": "Fool", "artist_name": "Adrianne Lenker"}}]
        got = pools.ListenBrainzPool.playing_now(rows, now)
        self.assertEqual([(e["user_name"], e["left"]) for e in got], [("mirakowal", 240)])  # jonah_r's had ended
        self.assertEqual(got[0]["expire"], 240 + pools.ListenBrainzPool.RUN_ALLOWANCE)
        self.assertEqual(pools.ListenBrainzPool.STATE_ROWS, "listenbrainz.playing_now")
        self.assertFalse(hasattr(pools.WgerPool, "STATE_ROWS"))

    def test_immich_and_listenbrainz_stacks(self):
        im = pools.pool_for("immich", "1.105.1")
        base = im.E.release("1.105.1")
        self.assertEqual((im.env.key, im.env.db_port, im.env.secrets), ("ssim1105", 55511, "~/.cache/ss-immich-1.105.1"))
        self.assertEqual([im.env.image(p) for p in ("app", "db")], [base.image(p) for p in ("app", "db")],
                         "the release's own images, though their names carry the environment's key")
        self.assertNotEqual((im.env.db_port, im.env.secrets), (base.db_port, base.secrets))
        self.assertEqual({k: im.instance(1)[k] for k in ("redis", "upload")},
                         {"redis": "ssim1105-p1-redis", "upload": "ssim1105-p1-upload"})
        lb = pools.pool_for("listenbrainz", "v-2022-03-16.0")
        lbase = lb.E.release("v-2022-03-16.0")
        self.assertEqual((lb.env.key, lb.env.db_port, lb.env.image), ("sslb22", 55512, lbase.image))
        self.assertEqual(lb.base_schema, "public,statistics,recommendation,playlist,api_compat")
        self.assertEqual(lb.instance(3)["vhost"], "sspool3")
        with self.assertRaises(SystemExit):
            pools.pool_for("immich", "1.6.0_10-dev")

    def test_ports_do_not_overlap(self):
        """Each pool's app, instances and PostgreSQL ports are its own, apart from the other pools' and from the
        environments' own stacks."""
        used: dict[int, str] = {}
        for app, release in (("wger", "2.0"), ("immich", "1.105.1"), ("listenbrainz", "v-2022-03-16.0")):
            p = pools.pool_for(app, release)
            ports = [p.APP_PORT, p.DB_PORT] + [p.instance(i)["port"] for i in range(p.MAX_INSTANCES)]
            self.assertEqual(len(set(ports)), len(ports))
            own = p.E.release(release)
            for port in ports:
                self.assertNotIn(port, used, f"{app}'s port {port} is {used.get(port)}'s")
                used[port] = app
            self.assertNotIn(own.app_port, ports)
            self.assertNotIn(own.db_port, ports)

    def test_immich_app_clock_is_audited(self):
        """The audit of an Immich instance also reads node's clock (the Date header of the app's answer): an app on
        the wall clock fails it, and the app's start mounts libfaketime through /etc/ld.so.preload."""
        import datetime as dt  # noqa: PLC0415
        now = dt.datetime(2026, 10, 19, 16, 30, tzinfo=dt.timezone.utc)
        p = pools.pool_for("immich", "1.105.1")
        p.psql = lambda sql, db="postgres": f"{now.timestamp():.3f} {now.timestamp():.3f}"
        inst = {"db": "sspool0", "base_url": "http://127.0.0.1:1"}
        for read, ok in ((f"{now.timestamp()}", True), (f"{now.timestamp() + 1.0}", True),
                         ("1795877000.0", False), ("", False)):
            with mock.patch.object(p.E, "ssh", return_value=read + "\n"):
                problem = p._clock_problem(inst, now)
            self.assertEqual(problem is None, ok, (read, problem))
        sent = []
        p.sh = lambda script, timeout=0: sent.append(script)
        with mock.patch.object(p.E, "app_env", return_value="-e REDIS_HOSTNAME=ssim1105-redis "
                               "-e IMMICH_MACHINE_LEARNING_ENABLED=false"):
            p._start({"name": "n", "redis": "r", "upload": "u", "library": "l", "db": "d", "port": 1,
                      "base_url": "http://x"})
        self.assertIn(p.E.LIBFAKETIME, sent[0])
        self.assertIn('-v "$S/ld.so.preload":/etc/ld.so.preload:ro', sent[0])

    def test_the_database_clock_stands_at_the_runs_moment(self):
        """Every pool stops its stack's PostgreSQL at the runs' moment (the UTC wall time in the clock file) and the
        audit reads the instance's database clock: a database on the real clock fails it."""
        import datetime as dt  # noqa: PLC0415
        from zoneinfo import ZoneInfo  # noqa: PLC0415
        now = dt.datetime(2026, 10, 19, 9, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
        for app, release in (("wger", "2.0"), ("immich", "1.105.1"), ("listenbrainz", "v-2022-03-16.0")):
            p = pools.pool_for(app, release)
            script = pools.PG_CLOCK.set_script(p.KEY, now)
            self.assertIn(f"docker exec {p.KEY}-db sh -c \"printf '%s\\n' '2026-10-19 16:30:00' > /faketime/now\"", script)
            self.assertIn("rm -f /faketime/now", pools.PG_CLOCK.set_script(p.KEY, None))
            answers = {"frozen": f"{now.timestamp():.3f} {now.timestamp():.3f}", "real": "1795877000.123 1795877000.125"}
            for reads, ok in (("frozen", True), ("real", False)):
                p.psql = lambda sql, db="postgres", reads=reads: answers[reads]
                with mock.patch.object(p.E, "ssh", return_value=f"{now.timestamp()}\n"):  # Immich's app clock too
                    problem = p._clock_problem({"db": "sspool0", "base_url": "http://127.0.0.1:1"}, now)
                self.assertEqual(problem is None, ok, (app, reads, problem))
        lb = pools.pool_for("listenbrainz", "v-2022-03-16.0")
        self.assertTrue(lb.env.images["db"].startswith("pg-clock-timescaledb:"))
        self.assertTrue(pools.pool_for("wger", "2.0").W.pg_clock.image("postgres16").startswith("pg-clock-postgres16:"))


class Lease(unittest.TestCase):
    def test_one_run_per_instance(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            insts = [{"name": "a"}, {"name": "b"}]
            with api_runner.lease(out, insts) as x, api_runner.lease(out, insts) as y:
                self.assertNotEqual(x["name"], y["name"])
                saved, api_runner.LEASE_WAIT = api_runner.LEASE_WAIT, 0.3
                try:
                    with self.assertRaises(TimeoutError):
                        with api_runner.lease(out, insts):
                            pass
                finally:
                    api_runner.LEASE_WAIT = saved
            with api_runner.lease(out, insts) as z:
                self.assertEqual(z["name"], "a", "a lease given back is taken again")


class Pilot(unittest.TestCase):
    def test_variants_differ_and_keep_the_rest(self):
        import pilot  # noqa: PLC0415
        rows = [{"cid": "a", "request": 'Add an account named "Checking".', "now": "N", "zone": "Z"},
                {"cid": "b", "request": "How many weights do I have?", "now": "N", "zone": "Z"}]
        made = pilot.variants(rows, 5, 8)
        self.assertEqual([m["cid"] for m in made], ["a.L8k0", "b.L8k1", "a.L8k2", "b.L8k3", "a.L8k4"])
        self.assertEqual(made[0]["request"], 'Add an account named "Checking L8k0".')
        self.assertTrue(made[1]["request"].endswith("(This is my request L8k1.)"))
        self.assertEqual(len({m["request"] for m in made}), 5, "no two made requests are the same")
        self.assertEqual(made[2]["now"], "N")

    def test_metrics_summary(self):
        import pilot  # noqa: PLC0415
        text = ('vllm:kv_cache_usage_perc{engine="0",model_name="g"} 0.25\n'
                'vllm:num_requests_running{engine="0"} 3.0\n# HELP x\n'
                'vllm:prefix_cache_queries_total{engine="0"} 1000.0\nvllm:prefix_cache_hits_total{engine="0"} 800.0\n'
                'vllm:generation_tokens_total{engine="0"} 50.0\nvllm:num_preemptions_total{engine="0"} 0.0\n')
        got = {m.group("name"): float(m.group("value")) for m in map(pilot.LINE.match, text.splitlines()) if m}
        self.assertEqual(got["vllm:prefix_cache_hits_total"], 800.0)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.jsonl"
            p.write_text(json.dumps({"t": 0, **got}) + "\n" + json.dumps(
                {"t": 10, **got, "vllm:kv_cache_usage_perc": 0.5, "vllm:prefix_cache_queries_total": 2000.0,
                 "vllm:prefix_cache_hits_total": 1700.0, "vllm:generation_tokens_total": 550.0}) + "\n")
            s = pilot.metrics_summary(p)
        self.assertEqual(s["kv_cache_use_max"], 0.5)
        self.assertEqual(s["prefix_cache_hit_rate"], 0.9)
        self.assertEqual(s["generation_tokens_per_s"], 50.0)
        self.assertEqual(s["preemptions"], 0.0)


if __name__ == "__main__":
    unittest.main()
