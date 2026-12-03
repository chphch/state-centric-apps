"""The measured phase of experiment 1 (../README.md §측정): every request of the apps runs once (seed 100) in each of
the three conditions, each run from a fresh copy of its condition's start state, through the two
runners' run_unit (state_runner.py, api_runner.py) in one pool of processes, over b200 serve jobs that this driver
submits through the b200 queue and ends. Run it on casablanca in tmux (scripts/casa.py run); it can be stopped and run
again. Standard library and psycopg (casablanca's python3).

    python3 -I harness/driver.py plan   --tag TAG [--serves 4] [--show 12]   the order and the splits; runs nothing
    python3 -I harness/driver.py run    --tag TAG [--serves 4] [--passes 3]  the phase
    python3 -I harness/driver.py stop   --tag TAG [--now] [--handover]       ask the running driver to stop (without
                                                                             one: bring down what the tag left up)
    python3 -I harness/driver.py status --tag TAG
    python3 -I harness/driver.py prepare --tag TAG --apps ...            the start states and API pools of the apps
                                                                         the tag's plan does not have yet, while its
                                                                         driver runs (before a handover adds them)
    python3 -I harness/driver.py prepare --tag TAG --apps ... --grow --pool-size N
                                                                         more instances for the API pools of the
                                                                         tag's apps, up to N, while its driver runs
                                                                         (the next run after a handover uses them)

plan and run also take --apps (default: the three), --conditions (default: c1 c2 c3), --seeds (default: 100),
--requests APP=JSONL (default: the app's request set, $STORY_SUCCESS_OUT/<app>/requests/request_set.jsonl; its rows
marked excluded do not run), --frozen DIR (default: $STORY_SUCCESS_OUT, where the manifests below are) and
--order-seed.
Everything of a tag is in $STORY_SUCCESS_OUT/runs/<tag>/.

What a phase does:
  - Its units are (app, condition, request, seed), in one order: blocks of one (app, request, seed) sorted by a
    seeded hash, each block holding that request's run in every condition, in a seeded order of the conditions. So
    the conditions' runs go to the same model servers interleaved, a request's runs in the three conditions start
    together, and a subset (one app, what a rerun has left) keeps the same relative order.
  - Runs start in that order whenever a slot is free (--order-window W > 1: when a start waits for its condition's
    cap, one of the next W-1 may start before it; each run is the same, only when it starts moves):
    --runs-per-gpu (default common.RUNS_PER_GPU) slots for each healthy endpoint, counted
    again every cycle and shared by the conditions as the order mixes them. A condition at its own cap (an API pool's
    instances) holds the next start back instead of being skipped, so runs start exactly in the order.
  - A run finishes and leaves its record or leaves nothing: <tag>/<app>/<condition>/<cid>/seed<n>/ is a record once the
    runner wrote run.json, harness.json and end/ (its end state) and the driver then wrote record.json, last (the
    unit's place in the order, its pass, its times, the endpoints that served its steps). A folder without
    record.json (a run that failed or was stopped) is moved to <tag>/<app>/<condition>/.failed/ before its unit runs
    again. A run of the driver goes over the units still missing up to --passes times; a rerun of the driver goes on
    from what is missing, in the same order. The driver writes no other file in a run's folder; standin.jsonl there
    is the outside-service stand-in's (what it received, which the grader reads).
  - The measured phase (no --requests, --frozen or --limit) starts only after scripts/story_prereg.py's
    check_before_measured_phase finds every pre-registered input unchanged and none pending, and the outside-service
    stand-in answers (standin.py up); every state-centric run of it must then register with the stand-in
    (STANDIN_REQUIRED=1, standin.register).
  - Serves: --serves jobs of shared/eval/b200_serve_job.sh through the b200 queue (the hcs client, HCS), with the tag
    as their serve tag, from a folder stage_app.sh staged on b200 that holds this commit's serve files; endpoints.py
    runs as the driver's child and writes endpoints-<tag>/endpoints.json beside endpoints.py's own state folder,
    which every run's model reads. The jobs'
    ETAs are revised from the throughput so far. When the phase ends or the driver stops, the serve tag gets its STOP
    file, the jobs still queued or running are cancelled, and the endpoint manager ends; if the driver is killed, its
    children die with it and the serves end once their heartbeat is IDLE minutes old (b200_serve_wait.sh).
  - Stopping: `stop` (or SIGTERM, SIGINT) lets the runs under way finish and starts no new one; `stop --now` (or a
    second signal) ends the runs under way at once (their sandboxes are removed, so each runner ends its run, which
    leaves no record). The driver puts itself in a session of its own, so closing its tmux session does not stop it.
    `run --successor` takes over from a driver that was sent `stop --handover --wait N` without ending any run:
    it starts at once beside it, starts none of the units the old driver has under way (a run folder without a
    record when it starts), counts those against its slots and the conditions' caps until they have their records,
    uses an endpoint manager of its own (a second state folder, so the old driver's runs keep their forwards), and
    takes the tag's lock when the old driver ends. It does not read the STOP file that was there when it started.
  - Each run's model goes first to the endpoint the driver gives it (choose_endpoint: the healthy endpoint with the
    fewest of this driver's runs on it, at most --runs-per-gpu, counting where each run is now from the
    model_endpoint.json its model writes in its run folder), through assign.json beside the endpoints' state file
    (pooled_model.py). A run whose endpoint fails moves to the one with the fewest runs.
  - Immich's machine-learning services (the one each condition reaches: condition 1's pool stack, the clusters of
    conditions 2 and 3, whose immich_encode_text calls it from inside the database) get a text encoding before the
    phase's first run and every WARM_EVERY seconds after (warm_ml): the first CLIP call after a start took 52 s even
    with the model preloaded, and condition 2's immich_encode_text gives up after 60 s.
  - `--borrow-serves TAG` (a test) runs on another tag's serve jobs: it submits, revises and ends none of them, and
    its own endpoint manager reads that tag's endpoints.
    `stop --handover` (with or without --now) stops the same way but hands the serves to the next driver of the tag:
    the serve jobs stay queued or running, with their places in the queue, and the API pools stay up; only the
    endpoint manager ends, so the next driver must start within IDLE minutes (b200_serve_job.sh), when its own
    manager touches the heartbeat again and it adopts the jobs (serves.json, hcs status by title).
  - A tag's plan (plan.json) is fixed by its first run. A later run may name fewer seeds than the plan, and may add
    apps, with everything else the same (each of the plan's apps with the same requests and manifests): it runs the
    plan's units of those seeds and the added apps' units, in one order that keeps the plan's own relative order
    (order()); the other seeds' records stay on disk, unused. Each such run is a line in seeds.jsonl (its seeds,
    apps and units). Together with `stop --handover`, this lets a running phase take on another app on the same
    serve jobs.

The manifest of an app's condition, $STORY_SUCCESS_OUT/<app>/<condition>/frozen/manifest.json (whoever freezes the app
writes it there, beside the frozen app's files, so scripts/story_prereg.py registers it with them; --frozen names
another folder laid out the same way, as the tests' tests/frozen/). Paths are from the repository root, as the
deployed code holds it, unless absolute.
  condition c1 (kind "api"):
    {"condition": "c1", "kind": "api", "release": "2.0",
     "template": "<a database of the release's pool stack (api_runner.py stack-up): the start state each instance
                  copies before each run>",
     "operations": "experiments/story_support/inputs/wger/releases/2.0/api/operations.jsonl",
     "person": "<the name the prompt gives, as the initial state's user>"}
  conditions c2, c3 (kind "state"):
    {"condition": "c2", "kind": "state", "app_json": "experiments/shared/app_builder/apps/wger/2.0/app.json",
     "three": "<step 3's run folder on casablanca, with schema.md and rules.compiled.json>",
     "start": "<the database each run copies, on app.json's cluster: our app state over the initial state, the clock
               at the requests' moment (state_runner.py start makes one)>",
     "person": "..."}
  optional in any: "now" (must equal the requests' moment), "tables_sha256" (the sha256 of the start state's table
  hashes, capture.table_hashes as json.dumps(..., sort_keys=True); a start state that differs is refused); in a state
  one, "build_from" (a template the driver makes `start` from with state_runner.make_start when `start` does not
  exist; it then drops it when the phase is complete) and "files_sha256" ({"schema.md": ..., "rules.compiled.json":
  ...}, checked); in an api one whose pool keeps media files (wger), "media" and "media_sha256" (the files the start
  rows name and their digest, scripts/initial_state.py pool-media; a pool whose files differ is refused). Every condition of an app must give the same person. The app's name and description the agents
  read are ../../story_support/inputs/apps.json's "name" and "about", the same in every condition.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import math
import multiprocessing
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
EXP = HERE.parent  # experiments/story_success
REPO = HERE.parents[2]  # the repository root, as the deployed code holds it
sys.path[:0] = [str(HERE), str(EXP / "scripts")]
import api_functions  # noqa: E402
import api_runner  # noqa: E402
import common  # noqa: E402
import endpoints  # noqa: E402
import env  # noqa: E402  (scripts/env.py: out_root)
import pilot  # noqa: E402  (scrape: a serve's /metrics)
import pooled_model  # noqa: E402
import pools  # noqa: E402
import sandbox  # noqa: E402
import state_runner  # noqa: E402

CONDITIONS = ("c1", "c2", "c3", "c4")
DEFAULT_CONDITIONS = ("c1", "c2", "c3")  # experiment 1's; condition 4 (the strawman) runs alone, on its own tag
KIND = {"c1": "api", "c2": "state", "c3": "state", "c4": "state"}
NEEDS = {"api": ("release", "template", "operations", "person"), "state": ("app_json", "three", "start", "person")}
PROMPTS = {"api": EXP / "prompts" / "api.txt", "state": EXP / "prompts" / "state.txt"}
# a condition whose agent reads another prompt than its kind's (README §조건 4: the rules are not kept by the server)
CONDITION_PROMPTS = {"c4": EXP / "prompts" / "state_c4.txt"}


def prompt_for(cond: str) -> Path:
    return CONDITION_PROMPTS.get(cond) or PROMPTS[KIND[cond]]
APPS_JSON = REPO / "experiments" / "story_support" / "inputs" / "apps.json"
FACTS = REPO / "experiments" / "extended_app_success" / "scripts" / "facts.py"  # ZONE_TEXT, as requests.py reads it
SEEDS = (100,)  # one run per request (../README.md §측정)
ORDER_SEED = 2026
PASSES = 3
CYCLE = 15  # seconds between the dispatcher's looks
LOADS_EVERY, SERVES_EVERY, ETA_EVERY = 120, 300, 600  # seconds between logged loads, serve upkeep, ETA revisions
STOP_WAIT = 1800  # seconds a graceful stop waits for the runs under way before it ends them
EST_RATE = 40  # runs per GPU-hour assumed before any is measured (wger and ListenBrainz on 2026-11-28: 30-50)
SERVE_LOAD = 900  # seconds from a serve job's submission to its first answer, in the first ETA
RESUBMITS = 4  # serve jobs upkeep may submit beyond --serves in one run of the driver (a serve that keeps dying)
TAIL = 600  # seconds added to an ETA for the phase's last runs and its teardown
POOL_SPARE = 1.5  # an API pool's instances over its condition's expected share of the slots
HCS = Path(os.environ.get("SS_HCS") or "/data/users/hyunwoojung/work/story-success/hcs-client/hcs.py")
HCS_USER = "hyunwoo"
SERVE_SCR = str(Path(endpoints.SERVE_ROOT).parent)  # where stage_app.sh stages on b200 (serve.spec.json)
SERVE_FILES = ("experiments/shared/eval/b200_serve_job.sh", "experiments/shared/eval/b200_serve_wait.sh",
               "experiments/shared/eval/serve_record.py")
RECORD = "record.json"
KV_TOKENS = 968302  # tokens of KV cache one serve job has (vLLM's log: GPU KV cache size, Gemma-4 31B on a B200)
WARM_EVERY = 240  # seconds between warm calls to each Immich machine-learning service
# one CLIP text encoding through the service's own /predict (the fields immich_encode_text posts), inside its container
WARM_CODE = r"""
import sys, time, urllib.request, uuid
b = "----warm" + uuid.uuid4().hex
fields = [("modelName", sys.argv[1]), ("modelType", "clip"), ("options", '{"mode":"text"}'), ("text", "a photo")]
body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields)
body += f"--{b}--\r\n".encode()
t = time.time()
req = urllib.request.Request("http://127.0.0.1:3003/predict", data=body,
                             headers={"Content-Type": f"multipart/form-data; boundary={b}"})
urllib.request.urlopen(req, timeout=180).read()
print(round(time.time() - t, 2))
"""


class Unit(NamedTuple):
    app: str
    cond: str
    cid: str
    seed: int

    @property
    def key(self) -> str:
        return f"{self.app}/{self.cond}/{self.cid}/seed{self.seed}"

    @property
    def run_id(self) -> str:
        """What both runners name the run and the model hashes to pick its endpoint (a prefix is its app's name)."""
        return f"{self.app}/{self.cid}/seed{self.seed}"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def at(path: str) -> Path:
    return Path(path) if Path(path).is_absolute() else REPO / path


def tag_dir(tag: str) -> Path:
    return env.out_root() / "runs" / tag


def run_dir(tag_folder: Path, u: Unit) -> Path:
    return tag_folder / u.app / u.cond / u.cid / f"seed{u.seed}"


# ── what runs: requests, manifests, the order ─────────────────────────────────────────────────────────────────────
def zone_text() -> str:
    spec = importlib.util.spec_from_file_location("ss_driver_facts", FACTS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ZONE_TEXT


def runner_rows(app: str, path: Path, person: str | None) -> list[dict[str, Any]]:
    """The requests of a request set that run (not excluded), in the runners' shape: cid, request, now, zone,
    zone_text, name. A request set row's moment is its "today" at its scene's time, in the zone of the app's table of
    facts (requests.py); a row that already has "now" (the harness's hand-written requests) is taken as it is."""
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    out, table, words = [], None, None
    for r in rows:
        if r.get("excluded"):
            continue
        name = r.get("name") or person
        if r.get("name") and person and r["name"] != person:
            raise SystemExit(f"{path}: {r['cid']} names {r['name']!r}, the manifests {person!r}")
        if "now" in r:
            out.append({"cid": r["cid"], "request": r["request"], "now": r["now"], "zone": r["zone"],
                        "zone_text": r.get("zone_text") or r["zone"], "name": name})
            continue
        if table is None:
            table = json.loads((env.app_out(app) / "facts" / "table.json").read_text(encoding="utf-8"))
            words = zone_text()
        clock = (r.get("scene") or {}).get("time") or table["time"]
        now = dt.datetime.fromisoformat(f"{r.get('today') or table['today']}T{clock}").replace(
            tzinfo=ZoneInfo(table["zone"]))
        out.append({"cid": r["cid"], "request": r["request"], "now": now.isoformat(), "zone": table["zone"],
                    "zone_text": words, "name": name})
    cids = Counter(r["cid"] for r in out)
    twice = [c for c, n in cids.items() if n > 1]
    if twice:
        raise SystemExit(f"{path}: cids appear more than once: {twice[:5]}")
    return out


def manifest_path(frozen: Path, app: str, cond: str) -> Path:
    return frozen / app / cond / "frozen" / "manifest.json"


def read_manifest(frozen: Path, app: str, cond: str, folder: str | None = None) -> dict[str, Any] | None:
    """folder: the condition's folder when it is not named after it (c2p holds the port that was condition 2 until
    2026-12-04, whose manifest still says c2)."""
    path = manifest_path(frozen, app, folder or cond)
    if not path.exists():
        return None
    m = json.loads(path.read_text(encoding="utf-8"))
    kind = KIND[cond]
    if m.get("condition") != cond or m.get("kind") != kind:
        raise SystemExit(f"{path}: condition {m.get('condition')!r}, kind {m.get('kind')!r}; want {cond}, {kind}")
    lacking = [k for k in NEEDS[kind] if not m.get(k)]
    if lacking:
        raise SystemExit(f"{path}: lacks {', '.join(lacking)}")
    m["_path"], m["_sha256"] = str(path), sha256_file(path)
    return m


def order(cids: dict[str, list[str]], conditions: list[str], seeds: list[int], order_seed: int) -> list[Unit]:
    def h(*parts: Any) -> str:
        return hashlib.sha256("|".join(str(p) for p in (order_seed, *parts)).encode()).hexdigest()

    blocks = sorted((h(app, cid, s), app, cid, s) for app, ids in cids.items() for cid in ids for s in seeds)
    return [Unit(app, c, cid, s) for _, app, cid, s in blocks
            for c in sorted(conditions, key=lambda c: h(app, cid, s, c))]


class Plan:
    """The phase's units and what they read: each app's runner rows and each condition's manifest."""

    def __init__(self, a: argparse.Namespace, need_manifests: bool):
        self.apps, self.conditions, self.seeds = list(a.apps), list(a.conditions), list(a.seeds)
        self.order_seed = a.order_seed
        given = dict(x.split("=", 1) for x in a.requests or [])
        unknown = set(given) - set(self.apps)
        if unknown:
            raise SystemExit(f"--requests names apps not in --apps: {sorted(unknown)}")
        self.paths = {app: Path(given[app]) if app in given else env.app_out(app) / "requests" / "request_set.jsonl"
                      for app in self.apps}
        self.frozen = Path(a.frozen) if a.frozen else env.out_root()
        self.manifests = {(app, c): read_manifest(self.frozen, app, c) for app in self.apps for c in self.conditions}
        if need_manifests:
            lacking = [f"{app}/{c}" for (app, c), m in self.manifests.items() if m is None]
            if lacking:
                raise SystemExit(f"no manifest for {', '.join(lacking)} (want "
                                 f"{manifest_path(self.frozen, '<app>', '<condition>')})")
        self.person = {}
        for app in self.apps:
            names = {m["person"] for (p, _), m in self.manifests.items() if p == app and m}
            if len(names) > 1:
                raise SystemExit(f"{app}: its conditions' manifests give different persons: {sorted(names)}")
            self.person[app] = next(iter(names), None)
        self.rows = {app: runner_rows(app, self.paths[app], self.person[app]) for app in self.apps}
        self.by_cid = {app: {r["cid"]: r for r in rows} for app, rows in self.rows.items()}
        self.units = order({app: [r["cid"] for r in rows] for app, rows in self.rows.items()}, self.conditions,
                           self.seeds, self.order_seed)
        if getattr(a, "limit", None):
            self.units = self.units[:a.limit]  # a test: the first units of the order
        about = json.loads(APPS_JSON.read_text(encoding="utf-8"))
        self.title = {app: about[app]["name"] for app in self.apps}
        self.what = {app: about[app]["about"] for app in self.apps}

    def now(self, app: str) -> str:
        moments = {r["now"] for r in self.rows[app]}
        if len(moments) != 1:
            raise SystemExit(f"{app}: its requests have {len(moments)} moments ({sorted(moments)[:3]}); an API pool "
                             f"and a start database stand at one")
        now = moments.pop()
        for c in self.conditions:
            m = self.manifests[(app, c)]
            if m and m.get("now") and dt.datetime.fromisoformat(m["now"]) != dt.datetime.fromisoformat(now):
                raise SystemExit(f"{m['_path']}: now {m['now']}, the requests' {now}")
        return now

    def identity(self) -> dict[str, Any]:
        """What a tag's runs belong to: a rerun with any of it changed needs a new tag."""
        return {"apps": self.apps, "conditions": self.conditions, "seeds": self.seeds, "order_seed": self.order_seed,
                "units": len(self.units),
                "requests": {app: {"path": str(p), "sha256": sha256_file(p)} for app, p in self.paths.items()},
                "manifests": {f"{app}/{c}": m and {"path": m["_path"], "sha256": m["_sha256"]}
                              for (app, c), m in self.manifests.items()},
                "prompts": {**{k: sha256_file(p) for k, p in PROMPTS.items()},
                            **{f"state_{c}": sha256_file(CONDITION_PROMPTS[c]) for c in self.conditions
                               if c in CONDITION_PROMPTS}}}


def continues(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """new goes on with the plan old: fewer or the same seeds, the same or more apps, and each of old's apps with the
    same requests and manifests and the rest unchanged (order() keeps old's relative order in new's), not old itself."""
    if new == old or set(new) != set(old):
        return False
    same = all(old[k] == new[k] for k in old if k not in ("apps", "seeds", "units", "requests", "manifests"))
    kept = set(old["apps"]) <= set(new["apps"]) and set(new["seeds"]) <= set(old["seeds"])
    return (same and kept and all(new["requests"].get(a) == r for a, r in old["requests"].items())
            and all(new["manifests"].get(k) == m for k, m in old["manifests"].items()))


def start_limit(workers: int, per_gpu: int, stamps: list[str], old_at: dict[str, int]) -> int:
    """How many runs this driver may have under way: its slots on the live endpoints, less the old drivers' runs
    on each, up to per_gpu each (an endpoint over per_gpu takes no other endpoint's room)."""
    return max(0, min(workers, per_gpu * len(stamps)) - sum(min(per_gpu, old_at.get(x, 0)) for x in stamps))


def choose_endpoint(run_id: str, stamps: list[str], load: dict[str, int], cap: int, home: str | None = None,
                    free: dict[str, int] | None = None, context_room: dict[str, int] | None = None,
                    need: int = 0) -> str | None:
    """The endpoint a run starts on, among those with fewer than cap runs (None when none has): with
    `context_room` (each endpoint's context budget left), only those with at least `need` left, the one with the
    most; with `free` (each endpoint's free call capacity), the one with the most, then the fewest runs; without,
    its request's earlier endpoint (home) while that one has room, else the one with the fewest runs; ties by the
    run's id."""
    room = [x for x in stamps if load.get(x, 0) < cap]
    if context_room is not None:
        room = [x for x in room if context_room.get(x, 0) >= need]
    if not room:
        return None
    h = int(hashlib.sha256(run_id.encode()).hexdigest(), 16)
    if context_room is not None:
        return min(room, key=lambda x: (-context_room.get(x, 0), -(free or {}).get(x, 0), load.get(x, 0),
                                        (stamps.index(x) - h) % len(stamps)))
    if free is not None:
        return min(room, key=lambda x: (-free.get(x, 0), load.get(x, 0), (stamps.index(x) - h) % len(stamps)))
    if home in room:
        return home
    return min(room, key=lambda x: (load.get(x, 0), (stamps.index(x) - h) % len(stamps)))


def endpoint_of(u: Unit, n: int) -> int:
    """The endpoint a run first goes to among n healthy ones (pooled_model.PooledModel._pick)."""
    return int(hashlib.sha256(u.run_id.encode()).hexdigest(), 16) % n


def ml_containers(p: "Plan") -> list[str]:
    """Immich's machine-learning containers its conditions reach: condition 1's pool stack's, and the one on the
    network of each state condition's database cluster."""
    if "immich" not in p.apps:
        return []
    out = []
    for c in p.conditions:
        m = p.manifests.get(("immich", c))
        if not m:
            continue
        if KIND[c] == "api":
            out.append(f"{pools.pool_for('immich', m['release']).KEY}-ml")
            continue
        port = json.loads(at(m["app_json"]).read_text(encoding="utf-8"))["deploy"]["cluster"]["port"]
        db = subprocess.run(["docker", "ps", "--filter", f"publish={port}", "--format", "{{.Names}}"],
                            capture_output=True, text=True).stdout.split()
        nets = subprocess.run(["docker", "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}",
                               *db[:1]], capture_output=True, text=True).stdout.split() if db else []
        for net in nets:
            rows = subprocess.run(["docker", "ps", "--filter", f"network={net}", "--format", "{{.Names}} {{.Image}}"],
                                  capture_output=True, text=True).stdout.splitlines()
            out += [r.split()[0] for r in rows if "immich-machine-learning" in r]
    return sorted(set(out))


def warm_ml(names: list[str], log: "Log") -> None:
    """One CLIP text encoding on each service; the seconds it took, or why it failed, in the log."""
    sys.path.insert(0, str(pools.APPS / "immich"))
    import immich_env  # noqa: PLC0415 - apps/immich/immich_env.py: the release's CLIP model
    got = []
    for n in names:
        done = subprocess.run(["docker", "exec", n, "python3", "-c", WARM_CODE, immich_env.CLIP_MODEL],
                              capture_output=True, text=True, timeout=240)
        got.append(f"{n} {done.stdout.strip() + ' s' if done.returncode == 0 else 'failed: ' + done.stderr[-120:]}")
    log(f"machine-learning warm call: {'; '.join(got) or 'no service found'}")


def alive(pid: int) -> bool:
    """A driver process of this file is still running as pid."""
    try:
        return "driver.py" in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return False


def first_requests(units: list[Unit], k: int) -> list[Unit]:
    """The units of each app's first k requests in this order (what settings.json's story_limit keeps)."""
    keep = {}
    for u in units:
        cids = keep.setdefault(u.app, [])
        if u.cid not in cids and len(cids) < k:
            cids.append(u.cid)
    return [u for u in units if u.cid in keep[u.app]]


def plan_cmd(a: argparse.Namespace) -> int:
    p = Plan(a, need_manifests=False)
    if getattr(a, "story_limit", 0):
        p.units = first_requests(p.units, a.story_limit)
        print(f"story_limit {a.story_limit}: each app's first {a.story_limit} requests in the order")
    units = p.units
    print(f"order seed {p.order_seed}; seeds {' '.join(map(str, p.seeds))}; conditions {' '.join(p.conditions)}")
    for app in p.apps:
        ms = ", ".join(f"{c}: {'manifest' if m else 'no manifest yet'}"
                       for c in p.conditions for m in [p.manifests[(app, c)]])
        try:
            moment = f"at {p.now(app)}"
        except SystemExit as e:  # the phase would refuse to start; the plan says why
            moment = f"NOT ONE MOMENT: {e}"
        print(f"{app}: {len(p.rows[app])} requests to run from {p.paths[app]}, {moment} ({ms})")
    by = Counter((u.app, u.cond) for u in units)
    print(f"runs: {len(units)} = " + " + ".join(f"{app}/{c} {by[(app, c)]}" for app in p.apps for c in p.conditions))
    print(f"the first {a.show} of the order:")
    for i, u in enumerate(units[:a.show]):
        print(f"  {i:5d}  {u.key}")
    window = max(len(p.conditions), 3 * len(p.conditions) * 10)
    shares = {c: [] for c in p.conditions}
    for k in range(0, len(units) - window + 1, window):
        n = Counter(u.cond for u in units[k:k + window])
        for c in p.conditions:
            shares[c].append(n[c] / window)
    if any(shares.values()):
        print(f"each condition's share of every {window} consecutive starts: " + "; ".join(
            f"{c} {min(v):.3f} to {max(v):.3f}" for c, v in shares.items() if v))
    g = a.serves
    slots = common.RUNS_PER_GPU * g
    print(f"with {g} serve job(s): {slots} runs at a time ({common.RUNS_PER_GPU} per GPU), about "
          + ", ".join(f"{c} {slots * sum(by[(app, c)] for app in p.apps) / len(units):.1f}" for c in p.conditions)
          + " of them in each condition as the order mixes them")
    split = Counter((endpoint_of(u, g), u.cond) for u in units)
    print("the runs each endpoint is picked for first (a run's id hashed, as the model picks; a request's three "
          "conditions share one):")
    for e in range(g):
        total = sum(split[(e, c)] for c in p.conditions)
        print(f"  endpoint {e}: {total} runs (" + ", ".join(f"{c} {split[(e, c)]}" for c in p.conditions) + ")")
    for app in p.apps:
        if "c1" in p.conditions:
            print(f"{app}: API pool of {pool_size(p.units, app, g, a.pool_size)} instances")
    hours = len(units) / (g * EST_RATE)
    print(f"at {EST_RATE} runs per GPU-hour (assumed until measured) the phase takes about {hours:.1f} h on "
          f"{g} GPU(s); at the pilot's 750, {len(units) / (g * 750):.1f} h")
    if a.write:
        Path(a.write).write_text("".join(f"{i}\t{u.key}\n" for i, u in enumerate(units)), encoding="utf-8")
        print(f"the order: {a.write}")
    return 0


def pool_size(units: list[Unit], app: str, serves: int, given: int | None) -> int:
    """An API pool's instances for these units (a phase's, or what a rerun has left): the condition's expected share of
    the slots with room to spare, at most the pool's ports (pools.Pool.MAX_INSTANCES) and at most its runs."""
    runs = sum(1 for u in units if u.app == app and u.cond == "c1")
    if given:
        return max(1, min(given, pools.Pool.MAX_INSTANCES, runs))
    share = runs / max(1, len(units))
    return max(1, min(pools.Pool.MAX_INSTANCES, runs, math.ceil(common.RUNS_PER_GPU * serves * share * POOL_SPARE)))


# ── the log, the record ───────────────────────────────────────────────────────────────────────────────────────────
class Log:
    def __init__(self, path: Path):
        self.path = path

    def __call__(self, text: str) -> None:
        line = f"[{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}"
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        try:
            print(line, flush=True)
        except (BrokenPipeError, OSError):
            pass  # its tmux session (and the tee there) is gone; the log file has it


def complete(folder: Path) -> bool:
    """The runner finished the run: run.json, harness.json and the end state are there and whole (a run.json a stop
    cut short does not parse)."""
    try:
        for f in ("run.json", "harness.json", "end/tables.json"):
            json.loads((folder / f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return True


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_record(folder: Path, u: Unit, index: int, **extra: Any) -> dict[str, Any]:
    ran = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    served = Counter(f"{s.get('stamp')} (GPU {s.get('gpu')})" for s in ran.get("model_steps") or []
                     if not s.get("failed"))
    failed = sum(1 for s in ran.get("model_steps") or [] if s.get("failed"))
    rec = {"unit": u.key, "app": u.app, "condition": u.cond, "kind": KIND[u.cond], "cid": u.cid, "seed": u.seed,
           "order_index": index, "steps": ran.get("steps"), "completed": ran.get("completed"),
           "endpoints": dict(served), "failed_model_calls": failed, "driver_commit": common.commit(), **extra}
    write_json(folder / RECORD, rec)
    return rec


def move_aside(folder: Path, u: Unit) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    dest = folder.parents[1] / ".failed" / u.cid / f"seed{u.seed}.{stamp}"
    k = 1
    while dest.exists():
        dest, k = dest.with_name(f"seed{u.seed}.{stamp}.{k}"), k + 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))
    return dest


# ── one run, in a worker process ──────────────────────────────────────────────────────────────────────────────────
_CURRENT: list[Path] = []


def _pdeathsig() -> None:
    """This process gets SIGTERM when its parent ends (Linux): a killed driver leaves no worker or manager behind."""
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        except (OSError, AttributeError):
            pass


def _worker_init() -> None:
    _pdeathsig()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the driver decides what a Ctrl-C means
    signal.signal(signal.SIGTERM, _worker_term)


def _worker_term(signum: int, frame: Any) -> None:
    kill_sandboxes(list(_CURRENT))
    raise SystemExit(128 + signum)  # the runner's own cleanup runs (state_runner.run_unit's finally)


def _work(kind: str, folder: str, kw: dict[str, Any]) -> str:
    _CURRENT[:] = [Path(folder)]
    try:
        return (state_runner.run_unit if kind == "state" else api_runner.run_unit)(**kw)
    finally:
        _CURRENT.clear()


def kill_sandboxes(folders: list[Path]) -> list[str]:
    """Remove the sandbox containers (sandbox.run_worker's) that mount one of these run folders."""
    if not folders:
        return []
    want = {str(Path(f).resolve()) for f in folders}
    ids = subprocess.run(["docker", "ps", "-q", "--filter", "name=ss-"], capture_output=True, text=True).stdout.split()
    if not ids:
        return []
    out = subprocess.run(["docker", "inspect", "-f", "{{.Name}} {{range .Mounts}}{{.Source}} {{end}}", *ids],
                         capture_output=True, text=True).stdout
    gone = []
    for line in out.splitlines():
        name, *sources = line.split()
        if want & set(sources):
            subprocess.run(["docker", "rm", "-f", name.lstrip("/")], capture_output=True)
            gone.append(name.lstrip("/"))
    return gone


# ── the conditions' start states and pools ────────────────────────────────────────────────────────────────────────
class Condition:
    def __init__(self, p: Plan, app: str, cond: str, folder: Path, log: Log):
        self.app, self.cond, self.kind, self.folder, self.log = app, cond, KIND[cond], folder, log
        self.m = p.manifests[(app, cond)]
        # condition 1 starts from the rows of the port that was condition 2 until 2026-12-04, kept as c2p
        self.state_m = read_manifest(p.frozen, app, "c2", folder="c2p")
        self.title, self.what = p.title[app], p.what[app]
        self.cap = 10 ** 6
        self.functions: dict[str, Any] | None = None
        self.folder.mkdir(parents=True, exist_ok=True)

    def check_tables(self, db: str) -> str:
        path = self.folder / f"start.{db}.tables.json"
        digest = hashlib.sha256(json.dumps(json.loads(path.read_text(encoding="utf-8")), sort_keys=True).encode()
                                ).hexdigest()
        want = self.m.get("tables_sha256")
        if want and want != digest:
            raise SystemExit(f"{self.app}/{self.cond}: the start state {db}'s tables hash to {digest}, the "
                             f"manifest says {want}")
        return digest

    def prepare_state(self, now: str, built: list[dict[str, Any]]) -> dict[str, Any]:
        three = Path(self.m["three"])
        for name, want in (self.m.get("files_sha256") or {}).items():
            got = sha256_file(three / name)
            if got != want:
                raise SystemExit(f"{self.app}/{self.cond}: {three / name} hashes to {got}, the manifest says {want}")
        app = state_runner.App(at(self.m["app_json"]), three)
        start = self.m["start"]
        try:
            with app.cluster.connect() as c:
                have = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [start]).fetchone()
        except Exception as e:  # noqa: BLE001 - psycopg's OperationalError: the cluster is down
            raise SystemExit(f"{self.app}/{self.cond}: {self.m['app_json']}'s cluster does not answer: {e}") from None
        if not have:
            if not self.m.get("build_from"):
                raise SystemExit(f"{self.app}/{self.cond}: no database {start} on {self.m['app_json']}'s cluster")
            state_runner.make_start(app, self.m["build_from"], start, dt.datetime.fromisoformat(now))
            built.append({"app": self.app, "condition": self.cond, "db": start})
            self.log(f"{self.app}/{self.cond}: made the start database {start} from {self.m['build_from']}")
        want = self.m.get("prompt_sha256")
        if want and want != sha256_file(prompt_for(self.cond)):
            raise SystemExit(f"{self.app}/{self.cond}: {prompt_for(self.cond)} hashes to "
                             f"{sha256_file(prompt_for(self.cond))}, the manifest says {want}")
        state_runner.start_hashes(app, start, self.folder)  # before any run copies it
        return {"start": start, "tables_sha256": self.check_tables(start)}

    def prepare_api(self, now: str, size: int, first: int = 0) -> dict[str, Any]:
        """The condition's API pool. first > 0 (--pool-first): instances first..first+size-1 over the template's own
        copy _t<first>, so a second driver beside one whose pool holds instances 0.. of the same release shares no
        container, database or template with it (the template may be closed by then: the copy's hashes, checked
        against the manifest, stand for it)."""
        if first:
            return self.prepare_api_beside(now, size, first)
        pool = pools.pool_for(self.app, self.m["release"])
        template = self.m["template"]
        try:
            have = pool.psql(f"SELECT count(*) FROM pg_database WHERE datname = '{template}'")
        except (SystemExit, RuntimeError, subprocess.SubprocessError) as e:
            raise SystemExit(f"{self.app}/c1: the {self.m['release']} pool's stack does not answer ({e}); start it "
                             f"(api_runner.py stack-up) and restore the template") from None
        if have.strip() != "1":
            raise SystemExit(f"{self.app}/c1: no database {template} in the {self.m['release']} pool's stack")
        meta_path = self.folder / "pool.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if (meta["template"], meta["release"], meta["now"]) != (template, self.m["release"], now):
                raise SystemExit(f"{meta_path} is a pool of {meta['template']} at {meta['now']}; take it down first")
            self.log(f"{self.app}/c1: the pool of {len(meta['instances'])} instances is up already")
        else:
            api_runner.template_hashes(pool, template, self.folder)  # first: a pool may close its template
            extra = {}
            if getattr(pool, "STATE_ROWS", None):  # what the release keeps outside its database (pools.py)
                extra["state_rows"] = self.state_rows(pool.STATE_ROWS)
                self.log(f"{self.app}/c1: {len(extra['state_rows'])} row(s) of {pool.STATE_ROWS} from condition 2's "
                         f"start for the pool's instances")
            instances = pool.up(size, template, dt.datetime.fromisoformat(now), **extra)
            meta = {"app": self.app, "release": self.m["release"], "template": template, "now": now,
                    "title": self.title, "what": self.what, "instances": instances}
            write_json(meta_path, meta)
            self.log(f"{self.app}/c1: a pool of {len(instances)} instances over copies of {template}")
        if hasattr(pool, "media_sha256"):  # the files the start rows name (initial_state.py pool-media)
            got, want = pool.media_sha256(template), self.m.get("media_sha256")
            if got != want:
                raise SystemExit(f"{self.app}/c1: the media files of {template} hash to {got}, the manifest says "
                                 f"{want} (initial_state.py pool-media)")
        self.cap = len(meta["instances"])
        self.functions = api_functions.functions(api_functions.load(at(self.m["operations"])))
        write_json(self.folder / "functions.json", self.functions)
        return {"template": template, "instances": self.cap, "tables_sha256": self.check_tables(template),
                "functions_sha256": common.sha256(json.dumps(self.functions["functions"], sort_keys=True))}

    def prepare_api_beside(self, now: str, size: int, first: int) -> dict[str, Any]:
        pool = pools.pool_for(self.app, self.m["release"])
        template = self.m["template"]
        meta_path = self.folder / "pool.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if (meta["template"], meta["release"], meta["now"]) != (template, self.m["release"], now):
                raise SystemExit(f"{meta_path} is a pool of {meta['template']} at {meta['now']}; take it down first")
            if meta["instances"][0]["i"] != first:
                raise SystemExit(f"{meta_path}: its instances start at {meta['instances'][0]['i']}, not {first}")
            self.log(f"{self.app}/c1: the pool of {len(meta['instances'])} instances is up already")
        else:
            copy = pool.make_template_copy(template, first, common.copy_lock(self.folder))
            pool.psql(f"ALTER DATABASE {copy} ALLOW_CONNECTIONS true")  # a copy an earlier pool made and closed
            hashes = api_runner.template_hashes(pool, copy, self.folder)
            self.check_tables(copy)  # the copy's rows are the manifest's
            own = self.folder / f"start.{template}.tables.json"  # what run_unit compares end states with
            if not own.exists():
                write_json(own, hashes)
            pool.close_template_copy(copy)
            extra = {}
            if getattr(pool, "STATE_ROWS", None):
                extra["state_rows"] = self.state_rows(pool.STATE_ROWS)
            with pool.copy_lock_of({"template": copy}, common.copy_lock(self.folder)):
                made = pool.up(first + size, copy, dt.datetime.fromisoformat(now), first=first, **extra)
            meta = {"app": self.app, "release": self.m["release"], "template": template, "now": now,
                    "title": self.title, "what": self.what, "instances": [{**x, "template": copy} for x in made]}
            write_json(meta_path, meta)
            self.log(f"{self.app}/c1: a pool of {len(made)} instances ({first}..{first + size - 1}) over the "
                     f"template copy {copy}")
        if hasattr(pool, "media_sha256") and pool.media_sha256(template) != self.m.get("media_sha256"):
            raise SystemExit(f"{self.app}/c1: the media files of {template} do not hash to the manifest's")
        self.cap = len(meta["instances"])
        self.functions = api_functions.functions(api_functions.load(at(self.m["operations"])))
        write_json(self.folder / "functions.json", self.functions)
        return {"template": template, "instances": self.cap, "first": first,
                "tables_sha256": self.check_tables(template),
                "functions_sha256": common.sha256(json.dumps(self.functions["functions"], sort_keys=True))}

    def state_rows(self, table: str) -> list[dict[str, Any]]:
        """The rows of `table` in condition 2's start (its manifest's database), as JSON."""
        m = self.state_m
        if m is None:
            raise SystemExit(f"{self.app}/c1: its pool takes {table} from condition 2's start, which has no manifest")
        app = state_runner.App(at(m["app_json"]), Path(m["three"]))
        with app.cluster.connect(m["start"]) as c:
            return [r[0] for r in c.execute(f"SELECT row_to_json(t) FROM {table} t").fetchall()]

    def pool_down(self) -> None:
        meta_path = self.folder / "pool.json"
        if self.kind != "api" or not meta_path.exists():
            return
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pools.pool_for(self.app, meta["release"]).down(meta["instances"], meta["template"])
        meta_path.unlink()
        self.log(f"{self.app}/c1: took the pool's {len(meta['instances'])} instances down")

    def kwargs(self, row: dict[str, Any], seed: int, state: Path, max_steps: int) -> dict[str, Any]:
        if self.kind == "api":
            return dict(out=self.folder, request=row, seed=seed, prompt_file=PROMPTS["api"], functions=self.functions,
                        state=state, max_steps=max_steps)
        return dict(app_json=at(self.m["app_json"]), three=Path(self.m["three"]), start=self.m["start"],
                    request=row, seed=seed, prompt_file=prompt_for(self.cond), out=self.folder, state=state,
                    max_steps=max_steps, zone_text=row["zone_text"], title=self.title, what=self.what)


# ── the serve jobs and their endpoints ────────────────────────────────────────────────────────────────────────────
def b200(script: str, timeout: float = 120) -> str:
    done = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", endpoints.HOST, "bash", "-s"],
                          input=script, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(f"b200: exit {done.returncode}: {done.stderr.strip()[-300:]}")
    return done.stdout


def fmt_duration(seconds: float) -> str:
    minutes = max(10, int(math.ceil(seconds / 60)))
    h, m = divmod(minutes, 60)
    return f"{h}h{m}m" if h else f"{m}m"


class Serves:
    def __init__(self, tag: str, folder: Path, log: Log, borrow: str | None = None, suffix: str = ""):
        self.tag, self.folder, self.log = tag, folder, log
        self.borrow = borrow  # a test: another tag's serve jobs, used and never changed
        self.serve_tag = borrow or tag
        self.title = f"ss-{self.serve_tag}."  # each job is <title><n>: hcs adopts a lost submit by its title
        # the endpoint manager's folder, beside endpoints.py's own: its ssh master's socket goes in it, and a socket's
        # path (ssh adds 17 characters while it makes one) must stay within 107 bytes, which the tag folder is not;
        # a successor's has a suffix (its own manager while the old driver's still serves its runs)
        self.state = endpoints.STATE.parent / f"endpoints-{tag}{suffix}"
        self.file = folder / "serves.json"
        self.jobs: dict[str, dict[str, Any]] = json.loads(self.file.read_text())["jobs"] if self.file.exists() else {}
        self.proc: subprocess.Popen | None = None
        self.last_submit = 0.0
        self.submitted = 0  # by this run of the driver: upkeep submits at most RESUBMITS more than --serves
        self.first_healthy: float | None = None

    def save(self) -> None:
        write_json(self.file, {"title": self.title, "jobs": self.jobs})

    def hcs(self, *args: str, timeout: float = 300) -> subprocess.CompletedProcess:
        if not HCS.exists():
            raise SystemExit(f"no hcs client at {HCS} (copy client/hcs.py, config.toml and .hcs-user of snuhcs/b200 "
                             f"there, or name it with SS_HCS)")
        e = {**os.environ, "HCS_USER": HCS_USER, "HCS_SESSION": f"ss-driver-{self.serve_tag}"}
        e.pop("CLAUDE_CODE_SESSION_ID", None)  # the session the jobs are stamped with is the driver's
        return subprocess.run([sys.executable, "-I", str(HCS), *args], capture_output=True, text=True, env=e,
                              timeout=timeout)

    def stage(self) -> str:
        """A folder stage_app.sh staged on b200 that holds this code's three serve files, the newest first."""
        if self.borrow:
            return ""
        ours = [sha256_file(REPO / f) for f in SERVE_FILES]
        files = " ".join(shlex.quote(f) for f in SERVE_FILES)
        out = b200(f"cd {shlex.quote(SERVE_SCR)} 2>/dev/null || exit 0\n"
                   f"for d in $(ls -dt dataact-*/ 2>/dev/null); do printf '%s' \"$d\"; for f in {files}; do "
                   f"printf ' %s' \"$(sha256sum \"$d$f\" 2>/dev/null | cut -c1-64)\"; done; echo; done\n")
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[1:] == ours:
                return f"{SERVE_SCR}/{parts[0].rstrip('/')}"
        raise SystemExit(f"no folder staged on b200 holds this code's serve files; on macmini, at this commit: "
                         f"SCR={SERVE_SCR} bash experiments/shared/eval/stage_app.sh "
                         f"story_success/harness/serve.spec.json")

    def live(self) -> dict[str, str]:
        """This tag's serve jobs that are queued or running: id -> state (hcs status, the owner's jobs)."""
        done = self.hcs("status")
        mine, seen = {}, False
        for line in done.stdout.splitlines():
            if line.startswith("== ") and "'s jobs ==" in line:
                seen = True
                continue
            t = line.split()
            if seen and len(t) >= 4 and t[0].isdigit() and t[3].startswith(self.title) \
                    and t[1] in ("queued", "running"):
                mine[t[0]] = t[1]
        if done.returncode != 0 and not mine:
            raise RuntimeError(f"hcs status exited {done.returncode}: {done.stderr.strip()[-200:]}")
        return mine

    def submit(self, n: int, end: float, stage: str, max_seqs: int) -> None:
        if self.borrow:
            return
        for _ in range(n):
            now = time.time()
            title = f"{self.title}{len(self.jobs) + 1}"
            done = self.hcs("run", "--user", HCS_USER, "--title", title, "--eta", fmt_duration(end - now),
                            "--gpus", "1", "bash", f"{stage}/experiments/shared/eval/b200_serve_job.sh", self.tag,
                            f"MAX_SEQS={max_seqs}")
            first = (done.stdout.strip().splitlines() or [""])[0].strip()
            if done.returncode != 0 or not first.isdigit():
                raise RuntimeError(f"hcs run exited {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}")
            self.jobs[first] = {"title": title, "submitted": now, "eta_end": end}
            self.submitted += 1
            self.log(f"serve job {first} submitted (ETA {fmt_duration(end - now)}, by "
                     f"{dt.datetime.fromtimestamp(end).strftime('%m-%d %H:%M')})")
        self.last_submit = time.time()
        self.save()

    def revise(self, end: float, live: dict[str, str]) -> None:
        if self.borrow:
            return
        now = time.time()
        for jid in live:
            job = self.jobs.setdefault(jid, {"submitted": now, "eta_end": None})  # a job the queue replayed
            posted = job.get("eta_end")
            if posted and abs(end - posted) < max(1200, 0.15 * max(0.0, end - now)):
                continue
            done = self.hcs("eta", jid, fmt_duration(end - job["submitted"]))
            if done.returncode == 0:
                job["eta_end"] = end
                self.log(f"serve job {jid}: ETA revised to {fmt_duration(end - job['submitted'])} from its "
                         f"submission, by {dt.datetime.fromtimestamp(end).strftime('%m-%d %H:%M')}")
            else:
                self.log(f"serve job {jid}: hcs eta exited {done.returncode}: {done.stderr.strip()[-200:]}")
        self.save()

    def manager_up(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            return
        if self.proc is not None:
            self.log(f"the endpoint manager ended with {self.proc.returncode}; starting it again")
        else:  # what an earlier manager of the tag listed is gone with its forwards
            (self.state / "endpoints.json").unlink(missing_ok=True)
        out = open(self.folder / "endpoints.log", "ab")
        self.proc = subprocess.Popen([sys.executable, "-I", str(HERE / "endpoints.py"), "run", "--tag", self.serve_tag,
                                      "--state", str(self.state)], stdout=out, stderr=subprocess.STDOUT,
                                     preexec_fn=_pdeathsig)
        out.close()

    def healthy(self) -> list[dict[str, Any]]:
        live = pooled_model.read_endpoints(self.state / "endpoints.json")
        if live and self.first_healthy is None:
            self.first_healthy = time.time()
        return live

    def manager_down(self) -> None:
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        (self.state / "endpoints.json").unlink(missing_ok=True)

    def down(self) -> None:
        """The serve tag's STOP file (running jobs end within 15 s), the jobs still listed cancelled, the manager
        ended, and what served the runs (serve.jsonl) copied here."""
        if self.borrow:
            self.manager_down()
            self.log(f"serves of {self.borrow} borrowed: left as they are")
            return
        root = shlex.quote(f"{endpoints.SERVE_ROOT}/{self.tag}")
        try:
            b200(f"mkdir -p {root} && touch {root}/STOP")
        except (RuntimeError, subprocess.SubprocessError) as e:
            self.log(f"could not write the serve tag's STOP file: {e}")
        deadline = time.time() + 120
        live = {}
        while time.time() < deadline:
            try:
                live = self.live()
            except (RuntimeError, subprocess.SubprocessError) as e:
                self.log(f"hcs status: {e}")
                break
            for jid, state in live.items():
                if state == "queued":
                    self.hcs("cancel", jid)
            if not any(s == "running" for s in live.values()):
                break
            time.sleep(15)
        for jid, state in live.items():
            if state == "running":
                done = self.hcs("cancel", jid)
                self.log(f"serve job {jid} still ran after its STOP file; hcs cancel exited {done.returncode}")
        self.manager_down()
        try:
            text = b200(f"cat {root}/serve.jsonl 2>/dev/null || true")
            if text.strip():
                (self.folder / "serve.jsonl").write_text(text, encoding="utf-8")
        except (RuntimeError, subprocess.SubprocessError) as e:
            self.log(f"could not copy serve.jsonl: {e}")
        try:
            left = self.live()
        except (RuntimeError, subprocess.SubprocessError):
            left = {"?": "unknown"}
        self.log(f"serves down: {'none of the tag is queued or running' if not left else f'still listed: {left}'}")

    def loads(self, live: list[dict[str, Any]]) -> str:
        parts = []
        for e in live:
            try:
                m = pilot.scrape(e["url"])
                parts.append(f"GPU {e.get('gpu')} {int(m.get('vllm:num_requests_running', 0))} running "
                             f"{int(m.get('vllm:num_requests_waiting', 0))} waiting")
            except Exception as err:  # noqa: BLE001 - a missed look is a gap in the log
                parts.append(f"GPU {e.get('gpu')} ({type(err).__name__})")
        return "; ".join(parts) or "no healthy endpoint"


# ── the phase ─────────────────────────────────────────────────────────────────────────────────────────────────────
class Driver:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.folder = tag_dir(a.tag)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = Log(self.folder / "workload.log")
        self.signals = 0
        self.handover = False  # stop --handover: leave the serve jobs and pools to the next driver
        self.stop_wait = STOP_WAIT
        self.old_pid: int | None = None  # --successor: the driver this one takes over from, while it runs
        self.old_pids: list[int] = []  # every driver of the tag still running when this one started (old_pid last)
        self.old_busy: dict[str, Unit] = {}  # its units under way (a run folder without a record)
        self.old_where: dict[str, str] = {}  # their endpoints as its runs picked them (an estimate)
        self.stop_ignore = 0.0  # --successor: the STOP file's time when it started (that file is the old driver's)
        self.where: dict[str, str] = {}  # this driver's runs under way: unit key -> endpoint stamp
        self.ctx: dict[str, int] = {}  # their contexts (tokens) as their models last told
        self.home: dict[str, str] = {}  # run id (a request's conditions) -> the endpoint its first run went to

    def stop_wanted(self) -> str | None:
        f = self.folder / "STOP"
        if self.signals >= 2:
            return "now"
        if f.exists() and not (self.stop_ignore and f.stat().st_mtime <= self.stop_ignore):
            words = f.read_text().split()
            for w in words:
                if w.startswith("wait=") and w[5:].isdigit():
                    self.stop_wait = int(w[5:])  # stop --wait: how long the runs under way may take
            if "handover" in words and not self.handover:
                self.handover = True
                self.log("handover: the serve jobs and the API pools stay up for the next driver of the tag")
            return "now" if "now" in words else "graceful"
        return "graceful" if self.signals else None

    def on_signal(self, signum: int, frame: Any) -> None:
        if signum == signal.SIGHUP:
            self.log("SIGHUP (the tmux session closed?): going on; `driver.py stop` stops the driver")
            return
        self.signals += 1
        self.log(f"signal {signum}: {'stopping at once' if self.signals >= 2 else 'stopping after the runs under way'}")

    def check_identity(self, p: Plan) -> None:
        ident = p.identity()
        path = self.folder / "plan.json"
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
            if old != ident and continues(old, ident):
                added = [x for x in ident["apps"] if x not in old["apps"]]
                self.log(f"tag {self.a.tag}: seeds {' '.join(map(str, ident['seeds']))} of the plan's "
                         f"{' '.join(map(str, old['seeds']))}"
                         + (f", apps {', '.join(added)} added" if added else "")
                         + f" ({ident['units']} runs, the plan's {old['units']}); the other seeds' records stay, unused")
                with open(self.folder / "seeds.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"),
                                        "seeds": ident["seeds"], "apps": ident["apps"], "units": ident["units"],
                                        "commit": common.commit()}) + "\n")
            elif old != ident:
                diff = sorted(k for k in set(old) | set(ident) if old.get(k) != ident.get(k))
                raise SystemExit(f"tag {self.a.tag} holds runs of another plan (differs in {', '.join(diff)}); use a "
                                 f"new tag")
        else:
            write_json(path, ident)
        commit = common.commit() or "unknown"
        cpath = self.folder / "COMMIT"
        if cpath.exists() and cpath.read_text().split()[0] != commit and not self.a.new_commit_ok:
            raise SystemExit(f"tag {self.a.tag} holds runs of commit {cpath.read_text().split()[0]}, this code is "
                             f"{commit}; use a new tag (or --new-commit-ok, which the log keeps)")
        if not cpath.exists():
            cpath.write_text(commit + "\n")
        elif cpath.read_text().split()[0] != commit:
            with open(cpath, "a") as f:
                f.write(f"{commit} (from {dt.datetime.now().isoformat(timespec='seconds')}, --new-commit-ok)\n")

    def missing(self, p: Plan) -> list[tuple[int, Unit]]:
        out, adopted = [], []
        for i, u in enumerate(p.units):
            d = run_dir(self.folder, u)
            if (d / RECORD).exists():
                continue
            if u.key in self.old_busy:  # the old driver's, which writes its record
                out.append((i, u))
                continue
            if complete(d):  # the runner finished it, the driver stopped before its record
                write_record(d, u, i, adopted=True)
                adopted.append(u.key)
                continue
            out.append((i, u))
        if adopted:
            self.log(f"{len(adopted)} run(s) the runner finished before the driver stopped get their record: "
                     f"{', '.join(adopted[:6])}{' ...' if len(adopted) > 6 else ''}")
        return out

    def run(self) -> int:
        a = self.a
        self.lock = open(self.folder / "driver.lock", "a+")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pid = (self.folder / "driver.pid").read_text().strip()
            if not a.successor:
                raise SystemExit(f"another driver runs tag {a.tag} (pid {pid})") from None
            stop = self.folder / "STOP"
            if "handover" not in (stop.read_text().split() if stop.exists() else []):
                raise SystemExit(f"--successor: the driver of {a.tag} (pid {pid}) was not sent stop --handover")
            self.next_lock = open(self.folder / "driver.next.lock", "a+")
            olds, name = [int(pid)], "driver.next.pid"
            try:
                fcntl.flock(self.next_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                # a successor still waits for its old driver: this one follows both, once the STOP file (written
                # after that successor started) hands its runs over too
                nxt = self.folder / "driver.next.pid"
                if not nxt.exists() or stop.stat().st_mtime <= nxt.stat().st_mtime:
                    raise SystemExit(f"another successor of {a.tag} waits and was not sent stop --handover") from None
                self.next_lock.close()
                self.next_lock = open(self.folder / "driver.next2.lock", "a+")
                try:
                    fcntl.flock(self.next_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise SystemExit(f"two successors of {a.tag} wait") from None
                olds, name = olds + [int(nxt.read_text().strip())], "driver.next2.pid"
            self.old_pids, self.old_pid, self.stop_ignore = olds, olds[-1], stop.stat().st_mtime
            (self.folder / name).write_text(f"{os.getpid()}\n")
            self.log(f"successor of driver(s) {', '.join(map(str, self.old_pids))}: they keep their runs to the "
                     f"end; this driver starts the rest")
        if self.old_pid is None:
            (self.folder / "driver.pid").write_text(f"{os.getpid()}\n")
            (self.folder / "STOP").unlink(missing_ok=True)
        try:
            os.setsid()  # closing the tmux session (SIGHUP to its process group) reaches neither us nor the runs
        except OSError:
            pass
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, self.on_signal)

        p = Plan(a, need_manifests=True)
        if a.requests or a.frozen or a.limit:
            self.log("a test (--requests, --frozen or --limit given): the pre-registration is not checked")
        else:
            if "c4" in p.conditions:
                if set(p.conditions) != {"c4"}:
                    raise SystemExit("condition 4 runs alone, on its own tag (--conditions c4)")
                import condition4_prereg  # noqa: PLC0415 - scripts/: condition 4's own registration
                condition4_prereg.check_before_measured_phase(env.out_root(), p.apps)
                self.log("the pre-registration check passed (condition4_prereg.py)")
            else:
                import story_prereg  # noqa: PLC0415 - scripts/: raises PreregError (a SystemExit) on any difference
                story_prereg.check_before_measured_phase(env.out_root(), p.apps)
                self.log("the pre-registration check passed (story_prereg.py)")
            import standin  # noqa: PLC0415 - beside this file: the outside-service stand-in
            if not standin.healthy(standin.address()):
                raise SystemExit("the outside-service stand-in is not up: python3 -I harness/standin.py up")
            os.environ[standin.REQUIRED_ENV] = "1"  # every state-centric run is registered with it, or fails
            self.log(f"the outside-service stand-in answers at {standin.address()}")
        self.check_identity(p)
        if self.old_pid is not None:
            self.old_busy = {u.key: u for u in p.units if run_dir(self.folder, u).exists()
                             and not (run_dir(self.folder, u) / RECORD).exists()}
            self.log(f"successor: {len(self.old_busy)} run(s) under way are the old driver's")
        left = [u for _, u in self.missing(p)]
        if not left:
            self.log(f"tag {a.tag}: all {len(p.units)} runs have their record; nothing to do")
            return 0
        problems = common.prompt_check.check(PROMPTS["state"], PROMPTS["api"])
        for c in p.conditions:
            if c in CONDITION_PROMPTS:
                problems += [f"{c}: {x}" for x in common.prompt_check.check(CONDITION_PROMPTS[c], PROMPTS["api"])]
        if problems:
            raise SystemExit("the prompts: " + "; ".join(problems))
        suffix = ""
        if self.old_pid is not None:  # the old drivers' managers keep their folders (plain, -b, -c) for their runs
            fresh, used = None, []
            for x in ("", "-b", "-c"):
                f = endpoints.STATE.parent / f"endpoints-{a.tag}{x}" / "endpoints.json"
                if f.exists() and time.time() - f.stat().st_mtime < 300:
                    used.append(x)
                    fresh = fresh or f
            free = [x for x in ("", "-b", "-c") if x not in used]
            if not free:
                raise SystemExit(f"three endpoint managers of {a.tag} are live: no folder for a fourth")
            suffix = free[0]
            if fresh is not None and (fresh.parent / "slots").is_dir():  # share the old driver's call slots
                self.slots_from = (fresh.parent / "slots").resolve()
            if fresh is not None:  # its endpoints, in its order, for where its runs are (their first pick: the run's id)
                plain = fresh
                old = pooled_model.read_endpoints(plain)
                for key, u in self.old_busy.items():
                    if old:
                        h = int(hashlib.sha256(u.run_id.encode()).hexdigest(), 16)
                        self.old_where[key] = old[h % len(old)].get("stamp")
        self.serves = Serves(a.tag, self.folder, self.log, borrow=a.borrow_serves, suffix=suffix)
        stage = self.serves.stage()
        try:
            self.serves.live()  # the hcs client answers before anything is brought up
        except (RuntimeError, subprocess.SubprocessError) as e:
            raise SystemExit(f"hcs status: {e}") from None
        self.log(f"tag {a.tag}: {len(p.units)} runs ({', '.join(p.apps)} x {', '.join(p.conditions)} x seeds "
                 f"{' '.join(map(str, p.seeds))}), code {common.commit()}, {a.serves} serve job(s) from {stage}, "
                 f"{a.passes} passes")
        sandbox.ensure_image()
        conds: dict[tuple[str, str], Condition] = {}
        built_path = self.folder / "built.json"
        built = json.loads(built_path.read_text())["databases"] if built_path.exists() else []
        complete_phase = False
        try:
            made: dict[str, Any] = {}
            for app in p.apps:
                now = p.now(app)
                for c in p.conditions:
                    cond = conds[(app, c)] = Condition(p, app, c, self.folder / app / c, self.log)
                    made[f"{app}/{c}"] = (cond.prepare_api(now, pool_size(left, app, a.serves, a.pool_size), a.pool_first)
                                          if cond.kind == "api" else cond.prepare_state(now, built))
                    write_json(built_path, {"databases": built})
                if f"{app}/c1" in made and f"{app}/c2" in made:  # README §초기 상태: the two start from the same rows
                    one = json.loads((self.folder / app / "c1" / f"start.{made[f'{app}/c1']['template']}.tables.json")
                                     .read_text(encoding="utf-8"))
                    two = json.loads((self.folder / app / "c2" / f"start.{made[f'{app}/c2']['start']}.tables.json")
                                     .read_text(encoding="utf-8"))
                    differ = sorted(t for t in set(one) | set(two) if one.get(t, {}).get("md5") !=
                                    two.get(t, {}).get("md5"))
                    made[f"{app}/c1-c2"] = {"same_rows": not differ, "tables_that_differ": differ}
                    self.log(f"{app}: conditions 1 and 2 start from "
                             + ("the same rows" if not differ else f"rows that differ in {len(differ)} tables: "
                                f"{', '.join(differ[:8])}"))
            write_json(self.folder / "conditions.json", made)
            self.ml = ml_containers(p)
            if self.ml:
                warm_ml(self.ml, self.log)  # before Immich's first run
            complete_phase = self.phase(p, conds, stage)
        finally:
            self.teardown(conds, built, complete_phase)
        return 0 if complete_phase else 1

    def eta_end(self, remaining: int, done_since: int) -> float:
        """When the serves' work ends: this phase's runs left and --eta-extra-runs (runs the serves will take on
        after a handover adds them), at the rate measured since the first endpoint answered."""
        remaining += self.a.eta_extra_runs
        now = time.time()
        g = max(1, len(self.serves.healthy()) or self.a.serves)
        first = self.serves.first_healthy
        if first is None:
            return now + SERVE_LOAD + remaining * 3600 / (self.a.serves * EST_RATE) + TAIL
        if done_since < 30 or now - first < 1800:
            return now + remaining * 3600 / (g * EST_RATE) + TAIL
        return now + remaining * (now - first) / done_since + TAIL

    def phase(self, p: Plan, conds: dict[tuple[str, str], Condition], stage: str) -> bool:
        a, log, serves = self.a, self.log, self.serves
        root = shlex.quote(f"{endpoints.SERVE_ROOT}/{a.tag}")
        b200(f"rm -f {root}/STOP")  # a STOP file an earlier stop of this tag left would end the new serves
        serves.manager_up()
        if a.call_cap:
            # the runs' call slots (pooled_model.py): one folder for every driver of the serve tag, so an old
            # driver's runs and a successor's share one cap per endpoint; the state folder links to it
            shared = getattr(self, "slots_from", None) or endpoints.STATE.parent / f"slots-{serves.serve_tag}"
            shared.mkdir(parents=True, exist_ok=True)
            serves.state.mkdir(parents=True, exist_ok=True)
            link = serves.state / "slots"
            if link.exists() and link.resolve() != shared.resolve():  # an earlier driver's own, no longer used
                link.rename(link.with_name(f"slots.old.{int(time.time())}"))
            if not link.exists():
                link.symlink_to(shared, target_is_directory=True)
        todo = self.missing(p)
        try:
            live = serves.live()
        except (RuntimeError, subprocess.SubprocessError) as e:
            raise SystemExit(f"hcs status: {e}") from None
        if todo and len(live) < a.serves:
            serves.submit(a.serves - len(live), self.eta_end(len(todo), 0), stage, a.max_seqs)
        # spawn, not fork: a worker holds none of the driver's files (its lock) or connections
        per_gpu = a.runs_per_gpu or common.RUNS_PER_GPU
        workers = per_gpu * a.serves
        executor = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                                       initializer=_worker_init)
        done_since = 0
        last = {"loads": 0.0, "serves": time.time(), "eta": time.time(), "warm": time.time()}
        warming: threading.Thread | None = None
        try:
            for k in range(1, a.passes + 1):
                todo = self.missing(p)
                if not todo:
                    break
                log(f"pass {k}: {len(todo)} runs to do")
                inflight: dict[Any, tuple[int, Unit, float]] = {}
                per = Counter()
                waiting, stopping_since = list(todo), None
                held: list[tuple[int, Unit]] = []  # past settings.json's story_limit: not started, kept for later
                window = max(1, a.order_window)
                while waiting or inflight or (held and k == a.passes):
                    stop = self.stop_wanted()
                    if stop == "now" or (stopping_since and time.time() - stopping_since > self.stop_wait):
                        self.end_now(executor, inflight)
                        return False
                    if stop and stopping_since is None:
                        stopping_since = time.time()
                        log(f"stopping: no new run; {len(inflight)} under way")
                    kept = self.story_limit(p, inflight)
                    if held:  # a raised (or removed) limit makes them startable again, in their order
                        back = [x for x in held if self.kept(x[1], kept)]
                        if back:
                            held[:] = [x for x in held if not self.kept(x[1], kept)]
                            waiting[:] = sorted(waiting + back, key=lambda x: x[0])
                    healthy = serves.healthy()
                    self.follow_old()
                    old = Counter((x.app, x.cond) for x in self.old_busy.values())
                    if a.call_cap:
                        self.free_calls(healthy)  # each endpoint's calls now, the old driver's runs among them
                    # the old drivers' runs count where they are (loads) against each endpoint's --runs-per-gpu,
                    # so the runs per GPU come down to it as theirs end; one endpoint's excess takes no other's room
                    stamps = [e.get("stamp") for e in healthy]
                    old_at = Counter(self.old_stamps().values()) if self.old_busy else Counter()
                    limit = 0 if stop else start_limit(workers, per_gpu, stamps, old_at)
                    self._lane = self.big_lane(healthy)
                    starts = [x for x in stamps if not self._lane or x != self._lane["stamp"]]  # no start on it
                    self.track(inflight, stamps, per_gpu)
                    at = 0
                    while at < min(len(waiting), window) and len(inflight) < limit:
                        i, u = waiting[at]
                        cond = conds[(u.app, u.cond)]
                        if (run_dir(self.folder, u) / RECORD).exists():  # the old driver finished it meanwhile
                            waiting.pop(at)
                            continue
                        if u.key in self.old_busy:  # under way in the old driver
                            waiting.pop(at)
                            waiting.append((i, u))  # to its turn again once the old driver is gone
                            if all(x.key in self.old_busy for _, x in waiting):
                                break
                            continue
                        if not self.kept(u, kept):  # past the app's story_limit: held, not started
                            held.append(waiting.pop(at))
                            continue
                        if per[(u.app, u.cond)] + old[(u.app, u.cond)] >= cond.cap:
                            at += 1  # this start waits for its condition; a later one of the window may start
                            continue
                        stamp = choose_endpoint(u.run_id, starts, self.loads(), per_gpu, self.home.get(u.run_id),
                                                self.free_calls(healthy) if a.call_cap else None,
                                                self.start_room(u, healthy) if a.context_budget else None,
                                                a.start_context)
                        if stamp is None:
                            break  # every endpoint has its runs
                        self.home[u.run_id] = self.where[u.key] = stamp
                        self._units_by_key = getattr(self, "_units_by_key", {})
                        self._units_by_key[u.key] = u
                        if a.call_cap:
                            self._sent[stamp] += 1  # its first call is coming
                        self.ctx[u.key] = a.start_context  # until its model tells its own
                        self.write_assign(inflight, u, per_gpu)
                        d = run_dir(self.folder, u)
                        if d.exists():
                            log(f"{u.key}: an earlier attempt left {move_aside(d, u).relative_to(self.folder)}")
                        d.parent.mkdir(parents=True, exist_ok=True)
                        row = p.by_cid[u.app][u.cid]
                        f = executor.submit(_work, cond.kind, str(d), cond.kwargs(row, u.seed, serves.state,
                                                                                  a.max_steps))
                        inflight[f] = (i, u, time.time())
                        per[(u.app, u.cond)] += 1
                        waiting.pop(at)
                    if stop and not inflight:
                        return False
                    if inflight:
                        finished, _ = wait(list(inflight), timeout=CYCLE, return_when=FIRST_COMPLETED)
                    else:
                        finished = set()
                        time.sleep(CYCLE)
                    for f in finished:
                        i, u, started = inflight.pop(f)
                        per[(u.app, u.cond)] -= 1
                        self.where.pop(u.key, None)
                        self.ctx.pop(u.key, None)
                        d = run_dir(self.folder, u)
                        try:
                            msg = f.result()
                        except BrokenProcessPool:
                            inflight[f] = (i, u, started)
                            self.end_now(executor, inflight)
                            raise SystemExit("a worker process died and the pool is broken; run the driver again, "
                                             "it goes on from what is missing") from None
                        except BaseException as e:  # noqa: BLE001 - a run's failure is its own; the phase goes on
                            msg = f"failed: {type(e).__name__}: {e}"
                        if complete(d):
                            write_record(d, u, i, **{"pass": k, "started": started, "ended": time.time(),
                                                     "runner": msg[:400]})
                            done_since += 1
                            log(f"[{i}] {u.key}: {msg[:220]}")
                        else:
                            where = move_aside(d, u).relative_to(self.folder) if d.exists() else "nothing"
                            log(f"[{i}] {u.key}: no record ({msg[:200]}); left {where}")
                    now = time.time()
                    if getattr(self, "ml", None) and now - last["warm"] > WARM_EVERY and \
                            (warming is None or not warming.is_alive()):
                        last["warm"] = now
                        warming = threading.Thread(target=warm_ml, args=(self.ml, log), daemon=True)
                        warming.start()
                    self.progress(p, k, len(waiting), inflight, healthy)
                    if now - last["loads"] > LOADS_EVERY:
                        last["loads"] = now
                        serves.manager_up()
                        log(f"in flight {len(inflight)} (" + ", ".join(f"{a_}/{c} {n}" for (a_, c), n in
                                                                       sorted(per.items()) if n) + f"); loads: "
                            f"{serves.loads(healthy)}")
                    if now - last["serves"] > SERVES_EVERY and not stop:
                        last["serves"] = now
                        self.upkeep(p, stage, done_since)
                    if now - last["eta"] > ETA_EVERY and not stop:
                        last["eta"] = now
                        try:
                            serves.revise(self.eta_end(len(self.missing_count(p)) - len(held), done_since),
                                          serves.live())
                        except (RuntimeError, subprocess.SubprocessError) as e:
                            log(f"ETA revision: {e}")
            left = self.missing(p)
            log(f"{len(p.units) - len(left)} of {len(p.units)} runs have their record; {len(left)} missing")
            return not left
        finally:
            executor.shutdown(wait=True, cancel_futures=True)

    def story_limit(self, p: Plan, inflight: dict) -> dict[str, set[str]]:
        """settings.json's "story_limit" ({app: k}; absent or 0: no limit), read at each look: per limited app, the
        cids of its first k requests in the plan's own order (order(), seeded before any result, one request at a
        time across the conditions). Each change is written to story_limit.<app>.json (the kept cids, in order)
        and story_limit.jsonl in the tag folder, and logged with the units it holds and those in flight past it."""
        raw = self.setting("story_limit")
        limits = {}
        if isinstance(raw, dict):
            for app, k in raw.items():
                try:
                    if app in p.apps and int(k) > 0:
                        limits[app] = int(k)
                except (TypeError, ValueError):
                    continue
        if limits == getattr(self, "_limits", None):
            return self._kept
        ranked = {app: list(dict.fromkeys(u.cid for u in p.units if u.app == app))
                  for app in set(limits) | set(getattr(self, "_limits", None) or {})}
        kept = {app: set(ranked[app][:k]) for app, k in limits.items()}
        now = dt.datetime.now().isoformat(timespec="seconds")
        for app in sorted(set(limits) | set(getattr(self, "_limits", None) or {})):
            k = limits.get(app, 0)
            cids = ranked[app][:k] if app in limits else []
            write_json(self.folder / f"story_limit.{app}.json", {"app": app, "k": k, "cids": cids, "at": now,
                                                                 "commit": common.commit()})
            with open(self.folder / "story_limit.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now, "app": app, "k": k, "cids": cids}) + "\n")
            missing = [u for u in self.missing_count(p) if u.app == app]
            past = [u for u in missing if app in kept and u.cid not in kept[app]]
            flying = [u for _, u, _ in inflight.values() if u.app == app and app in kept and u.cid not in kept[app]]
            flying += [u for u in self.old_busy.values() if u.app == app and app in kept and u.cid not in kept[app]]
            self.log(f"story_limit {app}: k {k or 'none'} of {len(ranked.get(app) or [])} requests; units held "
                     f"{len(past) - len(flying)}; in flight past k {len(flying)}")
        self._limits, self._kept = limits, kept
        return kept

    @staticmethod
    def kept(u: Unit, kept: dict[str, set[str]]) -> bool:
        return u.app not in kept or u.cid in kept[u.app]

    def loads(self) -> dict[str, int]:
        """Runs per endpoint: this driver's where they are now, and the old driver's: with a call cap, the calls
        its vLLM is serving beyond this driver's runs there (vLLM's metrics, free_calls); without, where its runs
        first went (old_where)."""
        own = Counter(self.where.values())
        if not self.old_busy:
            return dict(own)
        return dict(own + Counter(self.old_stamps().values()))

    def old_stamps(self) -> dict[str, str]:
        """Where the old drivers' runs are: their model_endpoint.json's stamp, else their first pick (old_where).
        Every run counts, between calls too: counting only the calls open (vLLM's metrics) let a successor start
        its full share beside the old runs, 67 conversations on 3 GPUs (2026-11-29)."""
        out = {}
        for key, u in self.old_busy.items():
            if complete(run_dir(self.folder, u)):
                continue  # finished and waiting for its record (or left by a driver that ended): on no GPU
            try:
                told = json.loads((run_dir(self.folder, u) / "model_endpoint.json").read_text())
            except (OSError, ValueError):
                told = {}
            stamp = told.get("stamp") or self.old_where.get(key)
            if stamp:
                out[key] = stamp
        return out

    def free_calls(self, healthy: list[dict[str, Any]]) -> dict[str, int]:
        """Each endpoint's free call capacity: --call-cap less the calls its vLLM is running or holding (every
        driver's, the old driver's included, which take no slot), less this cycle's starts sent there; read at most
        once a cycle."""
        now = time.time()
        if now - getattr(self, "_calls_at", 0.0) > CYCLE / 2:
            self._calls: dict[str, int] = {}
            self._kv: dict[str, float] = {}
            for e in healthy:
                try:
                    m = pilot.scrape(e["url"])
                    self._calls[e.get("stamp")] = int(m.get("vllm:num_requests_running", 0)) + \
                        int(m.get("vllm:num_requests_waiting", 0))
                    self._kv[e.get("stamp")] = float(m.get("vllm:kv_cache_usage_perc",
                                                           m.get("vllm:gpu_cache_usage_perc", 1.0)))
                except Exception:  # noqa: BLE001 - an endpoint not answering has no free capacity
                    self._calls[e.get("stamp")] = self.a.call_cap
                    self._kv[e.get("stamp")] = 1.0
            self._calls_at, self._sent = now, Counter()
            # the old driver's runs where they are: the calls seen now beyond this driver's runs there, kept until
            # the next look (counting the calls again after each start would take this driver's new runs for its)
            own = Counter(self.where.values())
            self._old_calls = {x: max(0, n - own[x]) for x, n in self._calls.items()} if self.old_busy else {}
            self._old_ctx = self.old_contexts() if self.old_busy else {}
        return {s: self.a.call_cap - n - self._sent[s] for s, n in self._calls.items()}

    def start_room(self, u: Unit, healthy: list[dict[str, Any]]) -> dict[str, int]:
        """context_room, and with the big-conversation limit on, a run of an app and condition whose conversations
        grow big (old_estimate over big_tokens) gets no room on an endpoint that has a big one while another has
        none."""
        room = self.context_room(healthy)
        limit = self.big_tokens()
        if limit and self.old_estimate(u) > limit:
            busy = set(self.big_lists())
            if any(x not in busy for x in room):
                room = {x: (0 if x in busy else r) for x, r in room.items()}
        return room

    def setting(self, name: str) -> Any:
        """A setting of settings.json in the tag folder, read at each look (no handover to change it)."""
        try:
            return json.loads((self.folder / "settings.json").read_text()).get(name)
        except (OSError, ValueError, AttributeError):
            return None

    def keep_warm(self) -> dict[str, float] | None:
        """With --keep-warm, the open calls' resend times for pooled_model: settings.json's "keep_warm_start"
        (default 15 s), "keep_warm_every" (default 10 s; 0 turns the resends off), "keep_warm_prefill_rate"
        (tokens a second a call's prefill is assumed to take at least, default 500), "keep_warm_margin" (tokens,
        default 4000), "keep_warm_per_endpoint" (resends in flight per endpoint, default 2) and the guard's
        "keep_warm_guard_share" (default 0.1; 0 turns it off), "keep_warm_guard_window" and "keep_warm_guard_pause"
        (seconds, default 600 each), and "keep_warm_big_tokens" (default 120000; 0 off: no refresh or resend of
        a prompt over it right after the run's last attempt on one missed), read at each look."""
        if not getattr(self.a, "keep_warm", False):
            return None
        values = {}
        for name, default in (("start", 15.0), ("every", 10.0), ("prefill_rate", 500.0), ("margin", 4000.0),
                              ("per_endpoint", 2.0), ("guard_share", 0.1), ("guard_window", 600.0),
                              ("guard_pause", 600.0), ("big_tokens", 120000.0)):
            v = self.setting(f"keep_warm_{name}")
            try:
                values[name] = default if v is None else float(v)
            except (TypeError, ValueError):
                values[name] = default
        return values if values["every"] > 0 else None

    def big_lane(self, healthy: list[dict[str, Any]]) -> dict[str, Any] | None:
        """settings.json's "big_lane_gpu" (a GPU index; none: no lane) as pooled_model's big lane: that endpoint,
        "big_lane_tokens" (default 120000) and "big_lane_cap" (default 3); only with another healthy endpoint."""
        gpu = self.setting("big_lane_gpu")
        if gpu is None or len(healthy) < 2:
            return None
        stamp = next((e.get("stamp") for e in healthy if str(e.get("gpu")) == str(gpu)), None)
        if stamp is None:
            return None
        try:
            return {"stamp": stamp, "tokens": int(self.setting("big_lane_tokens") or 120000),
                    "cap": int(self.setting("big_lane_cap") or 3)}
        except (TypeError, ValueError):
            return None

    def big_tokens(self) -> int:
        """The size over which a conversation is big (settings.json's "big_tokens" in the tag folder, read at each
        look so it can be turned on or off without a handover); 0: no limit."""
        try:
            return int(json.loads((self.folder / "settings.json").read_text()).get("big_tokens") or 0)
        except (OSError, ValueError, TypeError):
            return 0

    def big_lists(self) -> dict[str, list[str]]:
        """Per endpoint, this driver's runs over big_tokens, in the order they first went over it."""
        limit = self.big_tokens()
        if not limit:
            self._big_since = {}
            return {}
        since = getattr(self, "_big_since", {})
        now = time.time()
        for key in list(since):
            if key not in self.where:
                del since[key]  # ended
        for key in self.where:
            if self.ctx.get(key, 0) > limit:
                since.setdefault(key, now)
        self._big_since = since
        out: dict[str, list[str]] = {}
        units = getattr(self, "_units_by_key", {})
        for key in sorted(since, key=since.get):
            u = units.get(key)
            if u is not None:
                out.setdefault(self.where[key], []).append(str(run_dir(self.folder, u).resolve()))
        return out

    def old_contexts(self) -> dict[str, int]:
        """The old driver's conversations per endpoint: each of its runs where its model_endpoint.json says, with
        the tokens it told there; a run that told none counts its app and condition's estimate (old_estimate). Never
        the KV cache in use: that counts only the calls running, not the runs between calls (2026-11-29)."""
        out: Counter = Counter()
        for key, u in self.old_busy.items():
            try:
                told = json.loads((run_dir(self.folder, u) / "model_endpoint.json").read_text())
            except (OSError, ValueError):
                told = {}
            stamp = told.get("stamp") or self.old_where.get(key)
            if stamp:
                out[stamp] += int(told.get("context") or self.old_estimate(u))
        return dict(out)

    def old_estimate(self, u: Unit) -> int:
        """A run's conversation when it tells none: the 90th percentile of the largest prompt of the finished runs
        of its app and condition in this tag (run.json), at least --start-context."""
        est = getattr(self, "_estimates", None)
        if est is None:
            sizes: dict[tuple[str, str], list[int]] = {}
            for path in self.folder.glob("*/c*/*/seed*/run.json"):
                try:
                    steps = json.loads(path.read_text()).get("model_steps") or []
                except (OSError, ValueError):
                    continue
                top = max((s.get("prompt_tokens") or 0 for s in steps), default=0)
                if top:
                    sizes.setdefault((path.parts[-5], path.parts[-4]), []).append(top)
            est = self._estimates = {k: sorted(v)[int(0.9 * (len(v) - 1))] for k, v in sizes.items()}
        return max(self.a.start_context, est.get((u.app, u.cond), 0))

    def contexts(self, include_old: bool = True) -> dict[str, int]:
        """Tokens of the conversations on each endpoint: this driver's runs' as their models last told (a run that
        has not told yet counts --start-context), and the old driver's as free_calls last read them."""
        out: Counter = Counter()
        for key, stamp in self.where.items():
            out[stamp] += self.ctx.get(key, self.a.start_context)
        if include_old:
            out.update(getattr(self, "_old_ctx", {}))
        return dict(out)

    def context_room(self, healthy: list[dict[str, Any]]) -> dict[str, int]:
        """Each endpoint's context budget left, the old driver's runs counted as old_contexts does."""
        self.free_calls(healthy)
        used = self.contexts()
        return {e.get("stamp"): self.a.context_budget - used.get(e.get("stamp"), 0) for e in healthy}

    def track(self, inflight: dict, stamps: list[str], cap: int) -> None:
        """Where this driver's runs are now (their model's model_endpoint.json), and assign.json written again."""
        for _, u, _ in inflight.values():
            try:
                told = json.loads((run_dir(self.folder, u) / "model_endpoint.json").read_text())
            except (OSError, ValueError):
                continue
            if told.get("stamp"):
                self.where[u.key] = told["stamp"]
            if told.get("context"):
                self.ctx[u.key] = int(told["context"])
        self.write_assign(inflight, None, cap)

    def write_assign(self, inflight: dict, starting: Unit | None, cap: int) -> None:
        key = lambda u: str(run_dir(self.folder, u).resolve())  # noqa: E731 - sandbox.py's POOLED_UNIT
        runs = {key(u): self.where[u.key] for _, u, _ in inflight.values() if u.key in self.where}
        if starting is not None:
            runs[key(starting)] = self.where[starting.key]
        write_json(self.serves.state / pooled_model.ASSIGN, {"runs": runs, "load": self.loads(), "cap": cap,
                                                             "call_cap": self.a.call_cap or None,
                                                             # the calls' wait on the budget only when
                                                             # settings.json turns it on: it serialised a
                                                             # GPU over budget (2026-11-29); starts keep it
                                                             "context_budget": (self.a.context_budget or None)
                                                             if self.setting("budget_wait") else None,
                                                             "context": self.contexts(),
                                                             "refresh": bool(self.a.refresh),
                                                             "keep_warm": self.keep_warm(),
                                                             "big_tokens": self.big_tokens() or None,
                                                             "big": self.big_lists(),
                                                             "big_lane": getattr(self, "_lane", None),
                                                             "updated": time.time()})

    def follow_old(self) -> None:
        """--successor: the old driver's units that got their record, or that it ended (moved aside), are no longer
        its; once it has ended, its
        units without a record are this driver's to run, and the tag's lock is taken."""
        if self.old_pid is None:
            return
        # its runs that got their record, and those it ended (it moved their folder aside), are no longer under way
        for key in [k for k, u in self.old_busy.items()
                    if (run_dir(self.folder, u) / RECORD).exists() or not run_dir(self.folder, u).exists()]:
            del self.old_busy[key]
        if any(alive(x) for x in self.old_pids or [self.old_pid]):
            return
        fcntl.flock(self.lock, fcntl.LOCK_EX)  # it has ended, so this does not wait
        (self.folder / "driver.pid").write_text(f"{os.getpid()}\n")
        stop = self.folder / "STOP"
        if stop.exists() and stop.stat().st_mtime <= self.stop_ignore:
            stop.unlink()
        self.log(f"the old driver(s) {', '.join(map(str, self.old_pids or [self.old_pid]))} have ended; "
                 f"{len(self.old_busy)} of their runs had no record and run again here; this driver holds the tag")
        self.old_pid, self.old_pids, self.old_busy, self.old_where, self.stop_ignore = None, [], {}, {}, 0.0
        fcntl.flock(self.next_lock, fcntl.LOCK_UN)

    def missing_count(self, p: Plan) -> list[Unit]:
        return [u for u in p.units if not (run_dir(self.folder, u) / RECORD).exists()]

    def upkeep(self, p: Plan, stage: str, done_since: int) -> None:
        """Serve jobs back to --serves when one ended (relegated, crashed) and work is left, one per 10 minutes."""
        if self.serves.borrow:
            return
        try:
            live = self.serves.live()
        except (RuntimeError, subprocess.SubprocessError) as e:
            self.log(f"serve upkeep: {e}")
            return
        left = len(self.missing_count(p))
        if self.serves.submitted >= self.a.serves + RESUBMITS:
            if len(live) < self.a.serves and left:
                self.log(f"{len(live)} of {self.a.serves} serve jobs up and {RESUBMITS} replaced already; not "
                         f"submitting more (look at the serve logs on b200)")
            return
        if live and len(live) < self.a.serves and left > common.RUNS_PER_GPU * len(live) \
                and time.time() - self.serves.last_submit > 600:
            self.log(f"{len(live)} of {self.a.serves} serve jobs are queued or running; submitting one")
            self.serves.submit(1, self.eta_end(left, done_since), stage, self.a.max_seqs)
        elif not live and left:
            self.log("no serve job of this tag is queued or running; submitting them again")
            self.serves.submit(self.a.serves, self.eta_end(left, done_since), stage, self.a.max_seqs)

    def progress(self, p: Plan, k: int, waiting: int, inflight: dict, healthy: list) -> None:
        by = Counter((u.app, u.cond) for u in p.units if (run_dir(self.folder, u) / RECORD).exists())
        write_json(self.folder / "progress.json", {
            "updated": time.time(), "pass": k, "runs": len(p.units), "recorded": sum(by.values()),
            "recorded_by_condition": {f"{a_}/{c}": n for (a_, c), n in sorted(by.items())},
            "in_flight": len(inflight), "waiting_to_start_this_pass": waiting,
            "healthy_endpoints": [f"GPU {e.get('gpu')} {e.get('url')}" for e in healthy],
            "serve_jobs": self.serves.jobs})

    def end_now(self, executor: ProcessPoolExecutor, inflight: dict) -> None:
        folders = [run_dir(self.folder, u) for _, u, _ in inflight.values()]
        gone = kill_sandboxes(folders)
        self.log(f"stopping at once: removed {len(gone)} sandbox(es) of {len(inflight)} run(s) under way")
        finished, rest = wait(list(inflight), timeout=300)
        if rest:  # still copying a database or waiting for an instance
            for proc in list(getattr(executor, "_processes", {}).values()):
                proc.terminate()
            wait(list(rest), timeout=120)
        for _, u, _ in inflight.values():
            d = run_dir(self.folder, u)
            if d.exists() and not (d / RECORD).exists():
                if complete(d):
                    continue  # it finished before its sandbox went; the next start keeps it as a record
                move_aside(d, u)

    def teardown(self, conds: dict[tuple[str, str], Condition], built: list[dict[str, Any]], done: bool) -> None:
        log = self.log
        # a successor ending before its old drivers: the serves and pools are still theirs
        if self.old_pid is not None and any(alive(x) for x in self.old_pids or [self.old_pid]):
            self.handover = True
            log(f"the old driver {self.old_pid} still runs: its serve jobs and pools stay")
        if getattr(self, "serves", None) is not None:
            if self.handover:
                self.serves.manager_down()
                try:
                    left = self.serves.live()
                except (RuntimeError, subprocess.SubprocessError) as e:
                    left = {"?": str(e)[:80]}
                log(f"handover: serve jobs left for the next driver: "
                    f"{', '.join(f'{j} {s}' for j, s in sorted(left.items())) or 'none'}")
            else:
                self.serves.down()
        if self.handover:
            log("handover: the API pools stay up (pool.json) for the next driver")
        elif not self.a.keep_pools:
            for cond in conds.values():
                try:
                    cond.pool_down()
                except (SystemExit, RuntimeError, subprocess.SubprocessError) as e:
                    log(f"{cond.app}/c1: pool down failed: {e}")
        if done:
            for b in list(built):
                cond = conds.get((b["app"], b["condition"]))
                if cond is None:
                    continue
                app = state_runner.App(at(cond.m["app_json"]), Path(cond.m["three"]))
                app.cluster.drop(b["db"])
                built.remove(b)
                log(f"{b['app']}/{b['condition']}: dropped the start database {b['db']} the driver made")
            write_json(self.folder / "built.json", {"databases": built})
            self.manifest()
        log(f"the driver ends: {'every run has its record' if done else 'runs are missing; run it again'}")

    def manifest(self) -> None:
        lines = []
        for path in sorted(self.folder.rglob("*")):
            rel = path.relative_to(self.folder)
            if path.is_file() and ".failed" not in rel.parts \
                    and rel.name not in ("MANIFEST.sha256", "driver.lock", "progress.json"):
                lines.append(f"{sha256_file(path)}  {rel}\n")
        (self.folder / "MANIFEST.sha256").write_text("".join(lines), encoding="utf-8")
        self.log(f"MANIFEST.sha256: {len(lines)} files")


def stop_cmd(a: argparse.Namespace) -> int:
    folder = tag_dir(a.tag)
    if not folder.exists():
        raise SystemExit(f"no tag {a.tag} in {folder.parent}")
    with open(folder / "driver.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            (folder / "STOP").write_text(("now" if a.now else "graceful") + (" handover" if a.handover else "")
                                         + (f" wait={a.wait}" if a.wait else "") + "\n")
            print(f"asked the driver of {a.tag} to stop {'at once' if a.now else 'after the runs under way'}"
                  + (", leaving its serve jobs and pools to the next driver" if a.handover else ""))
            return 0
        if a.handover:
            print(f"no driver runs tag {a.tag}: nothing to hand over")
            return 0
        log = Log(folder / "workload.log")
        log("stop with no driver running: bringing down what the tag left up")
        Serves(a.tag, folder, log).down()
        for meta_path in folder.glob("*/c1/pool.json"):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            pools.pool_for(meta["app"], meta["release"]).down(meta["instances"], meta["template"])
            meta_path.unlink()
            log(f"{meta['app']}/c1: took the pool's {len(meta['instances'])} instances down")
    return 0


def prepare_cmd(a: argparse.Namespace) -> int:
    """What a run of the driver prepares before its phase (each condition's start state, an API pool's instances),
    for the apps the tag's plan does not have yet, so that the run that adds them (after `stop --handover`) finds
    them ready and starts its runs within the serves' idle limits. The running driver of the tag touches none of
    their folders; no agent runs, and the run that follows makes every check a run makes."""
    folder = tag_dir(a.tag)
    plan_path = folder / "plan.json"
    if not plan_path.exists():
        raise SystemExit(f"tag {a.tag} has no plan yet: run it")
    have = set(json.loads(plan_path.read_text(encoding="utf-8"))["apps"])
    p = Plan(a, need_manifests=True)
    log = Log(folder / "workload.log")
    if a.grow:
        return grow_pools(a, p, folder, log)
    new = [app for app in p.apps if app not in have]
    if not new:
        raise SystemExit(f"tag {a.tag}'s plan already has {', '.join(p.apps)}")
    left = [u for u in p.units if not (run_dir(folder, u) / RECORD).exists()]
    for app in new:
        now = p.now(app)
        for c in p.conditions:
            cond = Condition(p, app, c, folder / app / c, log)
            made = (cond.prepare_api(now, pool_size(left, app, a.serves, a.pool_size)) if cond.kind == "api"
                    else cond.prepare_state(now, []))
            log(f"prepare: {app}/{c} ready for the run that adds it: {json.dumps(made)[:200]}")
    names = ml_containers(p)
    if names:
        warm_ml(names, log)
    return 0


def grow_pools(a: argparse.Namespace, p: Plan, folder: Path, log: Log) -> int:
    """Each of the apps' API pools (its pool.json in the tag) brought up to --pool-size instances: the new ones start
    as up() starts any, and pool.json is replaced with the longer list once they all answer. A runner reads pool.json
    at each run, so a driver running then may lease the new ones as well; its own cap stays what it read, and the
    next run of the driver takes the new count as the condition's cap."""
    if not a.pool_size:
        raise SystemExit("--grow needs --pool-size")
    for app in p.apps:
        for c in p.conditions:
            if KIND[c] != "api":
                continue
            cond = Condition(p, app, c, folder / app / c, log)
            meta_path = cond.folder / "pool.json"
            if not meta_path.exists():
                raise SystemExit(f"{app}/{c}: no pool to grow ({meta_path})")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            have, want = len(meta["instances"]), min(a.pool_size, pools.Pool.MAX_INSTANCES)
            if [i["i"] for i in meta["instances"]] != list(range(have)):
                raise SystemExit(f"{meta_path}: its instances are not 0..{have - 1}")
            pool = pools.pool_for(app, meta["release"])
            template, now = meta["template"], dt.datetime.fromisoformat(meta["now"])
            copies = []
            for j in range(a.templates):  # each the template's rows, checked by their tables' hashes
                name = pool.make_template_copy(template, j, common.copy_lock(cond.folder))
                api_runner.template_hashes(pool, name, cond.folder)
                if cond.check_tables(name) != cond.check_tables(template):
                    raise SystemExit(f"{app}/{c}: the template copy {name}'s tables differ from {template}'s")
                pool.close_template_copy(name)
                copies.append(name)
            extra = {}
            if getattr(pool, "STATE_ROWS", None):
                extra["state_rows"] = cond.state_rows(pool.STATE_ROWS)
            more = []
            for i in range(have, want):  # each new instance copies its own template copy, under that copy's lock
                own = copies[i % len(copies)] if copies else template
                lock = pool.copy_lock_of({"template": own} if copies else {}, common.copy_lock(cond.folder))
                with lock:
                    made = pool.up(i + 1, own, now, first=i, **extra)
                more += [{**x, **({"template": own} if copies else {})} for x in made]
            meta = json.loads(meta_path.read_text(encoding="utf-8"))  # unchanged meanwhile but for its instances
            old = [{**x, **({"template": copies[x["i"] % len(copies)]} if copies else {})} for x in meta["instances"]]
            write_json(meta_path, {**meta, "instances": old + more})
            log(f"grow: {app}/{c}: {len(more)} more instances, {have + len(more)} in all"
                + (f"; each resets from one of {len(copies)} template copies" if copies else ""))
    return 0


def status_cmd(a: argparse.Namespace) -> int:
    folder = tag_dir(a.tag)
    for name in ("progress.json", "serves.json"):
        if (folder / name).exists():
            print((folder / name).read_text(encoding="utf-8").rstrip())
    if (folder / "workload.log").exists():
        print("".join((folder / "workload.log").read_text(encoding="utf-8").splitlines(True)[-a.n:]).rstrip())
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "prepare"):
        s = sub.add_parser(name)
        s.add_argument("--tag", required=True)
        s.add_argument("--apps", nargs="+", default=list(env.APPS), choices=list(env.APPS))
        s.add_argument("--conditions", nargs="+", default=list(DEFAULT_CONDITIONS), choices=list(CONDITIONS))
        s.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
        s.add_argument("--requests", action="append", metavar="APP=JSONL")
        s.add_argument("--frozen", type=Path, help="a folder of manifests laid out as $STORY_SUCCESS_OUT (a test)")
        s.add_argument("--order-seed", type=int, default=ORDER_SEED)
        s.add_argument("--serves", type=int, default=4, help="serve jobs (one GPU each)")
        s.add_argument("--pool-size", type=int, help="an API pool's instances (default: pool_size())")
        s.add_argument("--pool-first", type=int, default=0,
                       help="an API pool's first instance (> 0: beside another driver's pool of the same release, "
                            "over the template's own copy; Condition.prepare_api)")
        s.add_argument("--limit", type=int, help="only the first N units of the order (a test)")
        s.add_argument("--runs-per-gpu", type=int, help=f"runs at a time per healthy endpoint (default "
                                                        f"{common.RUNS_PER_GPU})")
    s = sub.choices["plan"]
    s.add_argument("--show", type=int, default=12)
    s.add_argument("--story-limit", type=int, default=0,
                   help="only each app's first N requests in the order, as settings.json's story_limit keeps them")
    s.add_argument("--write", help="write the whole order here (index, unit)")
    sub.choices["prepare"].add_argument("--grow", action="store_true")
    sub.choices["prepare"].add_argument("--templates", type=int, default=0,
                                        help="--grow: copies of each pool's template its instances reset from")
    s = sub.choices["run"]
    s.add_argument("--passes", type=int, default=PASSES)
    s.add_argument("--max-steps", type=int, default=40)
    s.add_argument("--max-seqs", type=int, default=32, help="b200_serve_job.sh's MAX_SEQS")
    s.add_argument("--keep-pools", action="store_true")
    s.add_argument("--order-window", type=int, default=1,
                   help="runs a start may pass over while the one before it waits for its condition's cap (1: the "
                        "strict order)")
    s.add_argument("--eta-extra-runs", type=int, default=0,
                   help="runs a later handover will add, counted in the serve jobs' ETAs")
    s.add_argument("--new-commit-ok", action="store_true")
    s.add_argument("--successor", action="store_true",
                   help="take over from the tag's driver after stop --handover --wait, ending none of its runs")
    s.add_argument("--borrow-serves", metavar="TAG", help="a test: run on TAG's serve jobs, changing none of them")
    s.add_argument("--context-budget", type=int, default=0,
                   help="tokens the conversations on one endpoint may hold together (0: no budget)")
    s.add_argument("--start-context", type=int, default=30000, help="tokens a new run counts until it tells its own")
    s.add_argument("--refresh", action="store_true",
                   help="each call is followed by its request again with max_tokens 1, to keep its prefix cached")
    s.add_argument("--keep-warm", action="store_true",
                   help="while a call is open, its request with max_tokens 1 at intervals (settings.json's keep_warm_*)")
    s.add_argument("--call-cap", type=int, default=0,
                   help="model calls open at once per endpoint across this driver's runs (0: no cap)")
    s = sub.add_parser("stop")
    s.add_argument("--tag", required=True)
    s.add_argument("--now", action="store_true")
    s.add_argument("--handover", action="store_true", help="leave the serve jobs and API pools to the next driver")
    s.add_argument("--wait", type=int, help=f"seconds the runs under way may take before they end (default {STOP_WAIT})")
    s = sub.add_parser("status")
    s.add_argument("--tag", required=True)
    s.add_argument("-n", type=int, default=20)
    a = ap.parse_args(argv)
    if a.cmd in ("plan", "run", "prepare"):
        if not a.tag.replace("-", "").replace("_", "").isalnum() or len(a.tag) > 16:
            raise SystemExit("a tag is at most 16 letters, digits, '_' and '-' (its serve jobs' titles, "
                             "ss-<tag>.<n>, must fit the 24 characters hcs status shows)")
        if a.serves < 1:
            raise SystemExit("--serves must be at least 1")
    if a.cmd == "plan":
        return plan_cmd(a)
    if a.cmd == "run":
        return Driver(a).run()
    if a.cmd == "prepare":
        return prepare_cmd(a)
    if a.cmd == "stop":
        return stop_cmd(a)
    return status_cmd(a)


if __name__ == "__main__":
    sys.exit(main())
