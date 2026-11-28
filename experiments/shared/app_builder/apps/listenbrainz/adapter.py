"""ListenBrainz's side of a twin run (../../runtime_tester.py, AppAPI): the app's own API on casablanca, for release
v-2022-03-16.0 or v-2017-07-27, with the person's token ("Authorization: Token <uuid>").

    api = ListenBrainzAPI("v-2022-03-16.0")
    api.start(db, now)          serve database `db` with the app, its clock stopped at `now` (lb_env.serve)
    api.call("POST /1/submit-listens", {"listen_type": "single", "payload": [...]})
    api.call("GET /1/user/listener/listens", {"count": 10})
    api.extra_rows()            the rows the app keeps outside PostgreSQL, as rows of the port's tables (see
                                below): 2017's listens (InfluxDB) and now-playing (Redis); 2022's now-playing
    api.reset()                 after the served database was made again (an isolated run)
    api.stop()

An operation is "<METHOD> <path>"; a GET's arguments are its query, a write's are its JSON body (the REST API takes
JSON). The Last.fm-compatible /2.0/ endpoint takes what to do as `method=...` in the op's own query
(api_operations.py names each method as an operation of its own) and the person's session key and api_key, which the
adapter adds, as a scrobbler would (call). call raises RuntimeError with the response when the app answers 4xx or 5xx:
a refusal the twin run compares with the port's. It returns the JSON the app answers, or its text, or None for an
empty answer.

A write is asynchronous in both releases: the web app answers once it has put the listens on RabbitMQ's `incoming`
queue, and a writer process stores them. After a write call returns, `settle` waits until `incoming` holds no message,
ready or unacknowledged: both writers acknowledge a message only after storing it (timescale_writer.py and
influx-writer.py at the tags, `callback`), so the write is then stored. It also waits until the writer is consuming
(one consumer on `incoming`), so a message put there before the writer was up is not mistaken for none. On
v-2022-03-16.0 it then runs the release's hourly cron job, manage.py delete_listens_and_update_metadata
(docker/services/cron/crontab), which completes listen deletes and brings listen_user_metadata (the per-user listen
count and first and last listen times, which the listens API reads through) up to date: the state a twin run compares
is the app's once it has done what it does after a write. The job runs with the real clock: it compares the listens'
`created`, which the database stamps with its own (lb_env.py §Time). Every POST counts as a write, as the API's writes
are all POST (and GETs write nothing).

2017 keeps two kinds of the user's data outside PostgreSQL, which the twin run's comparison (runtime_tester.extra_rows)
and step 1's writes check (api_writes.py) cannot see otherwise. extra_rows() gives them as the rows of the port's
tables that hold them, in those tables' columns (step 1's state spec):
- listens: InfluxDB keeps them, one measurement per user, named after the user in quotes ("listener"); each point is a
  row (listens_rows): its time in seconds since the epoch (the release writes them with time_precision='s'), its
  dedup_tag (0 when the point has none), each field Listen.to_influx names, and every other field in
  additional_info. The two listen-count bookkeeping measurements of listenstore/influx_listenstore.py
  (COUNT_MEASUREMENTS) are left out: they are counts the app recomputes, stamped with the writer's real clock.
- playing_now: Redis keeps each user's as the key playing_now:<user id>, the looked-up listen as JSON, set to expire
  after the track's `duration` or PLAYING_NOW_MAX_DURATION (api_tools.py#_send_listens_to_queue); each key is a row
  (playing_now_rows): the MessyBrainz ids in their own columns, the rest of track_metadata, and expires_at, the
  moment the app's clock stands at plus the time to live the app gave the key. Redis keeps only the time left on the
  real clock, which goes on while the app's stands still, so after each write the adapter reads each key once and
  notes the time to live this write gave it (note_playing_now).

2022 keeps its listens in PostgreSQL and only the now-playing in Redis: each user's under the key
listenbrainz:pn.<user id> (brainzutils' cache: the namespace REDIS_NAMESPACE, then PLAYING_NOW_KEY), its value the
listen as JSON packed with msgpack, set and then given its expiry (redis_listenstore.py#put_playing_now). Each key is a
row of the port's playing_now (playing_now_rows_2022): user_id, user_name, the listen's track_metadata, and expires_at
as for 2017.

The app runs on casablanca and listens on 127.0.0.1 there (lb_env.py), so a caller elsewhere needs a tunnel to its
port (twin_smoke.py opens one). The token is read from casablanca at each start and never written here.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import lb_env  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}
SETTLE_TIMEOUT = 120  # seconds a write may take to be stored before settle gives up


class ListenBrainzAPI:
    def __init__(self, release: str, base: str | None = None):
        self.env = lb_env.release(release)
        self.base = base or self.env.base_url
        self.token: str | None = None
        self.session: str | None = None  # the Last.fm-compatible session key (lb_env.make_user)
        self.db: str | None = None
        self.now: Any = None
        self.called: float | None = None  # time.monotonic() when the last call's answer came
        self.playing: dict[str, dict[str, Any]] = {}  # each now-playing key's expiry and time to live (note_playing_now)
        self.opener = urllib.request.build_opener()

    def start(self, db: str, now: Any = None) -> None:
        lb_env.serve(self.env, db, now)
        self.db, self.now, self.playing = db, now, {}
        self.token = lb_env.ssh(f"cat {self.env.secrets}/token").strip()
        self.session = lb_env.ssh(f"cat {self.env.secrets}/compat_session").strip()

    def headers(self, compat: bool = False) -> dict[str, str]:
        if self.token is None:
            raise RuntimeError("ListenBrainzAPI: start() first")
        if compat:
            return {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
        return {"Authorization": f"Token {self.token}", "Accept": "application/json",
                "Content-Type": "application/json"}

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        """A REST API call takes the token in its header and a write's arguments as JSON. A Last.fm-compatible call
        (/2.0/) takes its `method` from the op's own query and, as a scrobbler sends them, the person's session key
        (sk) and api_key (the ListenBrainz token) with its arguments, as a form for a POST and a query for a GET. A
        read also sends format=json, so the app answers JSON rather than XML. A write sends no format, as scrobblers
        do, so its answer is XML, returned as text; one whose arguments give format=json is answered in JSON (2017's
        JSON answers and a scrobble's `format` are fixed in the image, patches/README.md)."""
        method, path = operation.split(" ", 1)
        route, _, own_query = path.partition("?")
        compat = route == "/2.0/"
        query = urllib.parse.parse_qsl(own_query, keep_blank_values=True)
        arguments = dict(arguments or {})
        if compat:
            read = {"format": "json"} if method == "GET" else {}
            arguments = {"api_key": self.token, "sk": self.session, **read, **dict(query), **arguments}
            query = []
        body = None
        if method == "GET":
            query += [(k, v) for k, vs in arguments.items() for v in (vs if isinstance(vs, list) else [vs])]
        elif compat:
            body = urllib.parse.urlencode(arguments, doseq=True).encode()
        else:  # a write with no arguments still sends {}: the app reads a JSON body on every POST it parses
            body = json.dumps(arguments).encode()
        url = self.base + route + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, data=body, method=method, headers=self.headers(compat))
        try:
            try:
                with self.opener.open(req, timeout=120) as r:
                    text = r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                raise RuntimeError(f"{method} {path}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:500]}") \
                    from None
            finally:
                self.called = time.monotonic()
        finally:
            if method in WRITES:
                self.settle()
                self.note_playing_now()
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    def settle(self, timeout: float | None = None) -> None:
        """Wait until the writer has stored every message put on `incoming`, then (2022) run the release's hourly
        listen-metadata job; raise RuntimeError when the writer does not drain the queue in `timeout` seconds
        (SETTLE_TIMEOUT by default). call runs it after every write; the shared steps (runtime_tester.py, api_writes.py)
        also call an adapter's settle() before they read the app's rows, which is safe: a second call finds the queue
        empty and the metadata job recomputes the same values from the stored listens."""
        k = self.env.key
        limit = SETTLE_TIMEOUT if timeout is None else timeout
        deadline = time.monotonic() + limit
        state = ""
        while time.monotonic() < deadline:
            state = lb_env.ssh(f"docker exec {k}-mq rabbitmqctl -q list_queues name messages_ready "
                               "messages_unacknowledged consumers").strip()
            row = next((line.split() for line in state.splitlines() if line.split()[:1] == ["incoming"]), None)
            if row is not None and len(row) == 4 and row[1:3] == ["0", "0"] and row[3] != "0":
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f"settle: the writer did not store the write within {limit} s: {state!r}")
        if self.env.timescale:
            lb_env.ssh(f"docker exec -e LD_PRELOAD= {k}-app python3 manage.py delete_listens_and_update_metadata "
                       ">/dev/null")

    def note_playing_now(self) -> None:
        """After a write: for each now-playing key whose expiry this write set or moved, note the time to live
        the app gave it: the time it has left plus the time since the write's answer came, in whole seconds as setex
        takes them (the key is set just before the answer). A key whose expiry did not move keeps what an earlier write
        noted, so a later write does not shorten it; a key that is gone is forgotten."""
        if self.called is None:
            return
        before = time.monotonic()
        clock, entries = redis_playing_now(self.env)
        read = (before + time.monotonic()) / 2
        playing: dict[str, dict[str, Any]] = {}
        for key, _value, pttl in entries:
            if pttl < 0:  # no expiry: not a key this release writes
                continue
            expires = clock + pttl / 1000
            known = self.playing.get(key)
            if known is not None and abs(known["expires"] - expires) < MOVED:
                playing[key] = known
            else:
                playing[key] = {"expires": expires, "ttl": round(pttl / 1000 + (read - self.called))}
        self.playing = playing

    def extra_rows(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Rows the app keeps outside PostgreSQL, under the names of the port's tables that hold them and in their
        columns, each table's rows by key: 2017's listens (InfluxDB) as "listens", and each release's now-playing
        (Redis) as "playing_now"."""
        if self.db is None:
            return {}
        clock, entries = redis_playing_now(self.env)
        ttl = {}
        for key, _value, pttl in entries:
            known = self.playing.get(key)
            if pttl >= 0 and known is not None and abs(known["expires"] - (clock + pttl / 1000)) < MOVED:
                ttl[key] = known["ttl"]
            elif pttl >= 0:  # set by no write this adapter made: the time it has left
                ttl[key] = round(pttl / 1000)
        if self.env.timescale:
            return {"playing_now": playing_now_rows_2022(clock, entries, ttl, self.now)}
        return {"listens": listens_rows(influx_points(self.env, self.db)),
                "playing_now": playing_now_rows(clock, entries, ttl, self.now)}

    def reset(self) -> None:
        """The served database was just made again from the template (an isolated twin run drops it WITH (FORCE),
        which ends the app's pooled connections): Redis and the queues belong to the run that ended, 2017's InfluxDB
        database is made a copy of the template's again, and the app and the writer start again over the new copy at
        the same moment."""
        if self.db is not None:
            lb_env.serve(self.env, self.db, self.now)  # which empties Redis and the queues and copies InfluxDB
            self.playing = {}

    def stop(self) -> None:
        self.token = self.session = None


INFLUX_READ = r'''
import json, subprocess, sys
container, db = sys.argv[1:3]

def query(text):
    out = subprocess.run(["docker", "exec", container, "influx", "-format", "json", "-precision", "s",
                          "-database", db, "-execute", text], capture_output=True, text=True, check=True).stdout
    return json.loads(out)

def ident(name):  # an InfluxQL identifier; 2017 writes user measurements with quotes in their names ("listener")
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'

names = [v[0] for s in query("SHOW MEASUREMENTS")["results"][0].get("series", []) for v in s.get("values", [])]
counts = set(sys.argv[3].split(","))
print(json.dumps({m: query("SELECT * FROM " + ident(m)) for m in names if m not in counts}))
'''
# 2017's listen-count bookkeeping, not the user's data: TIMELINE_COUNT_MEASUREMENT and TEMP_COUNT_MEASUREMENT of
# listenstore/influx_listenstore.py at the tag, whose points the writer stamps with its own (real) clock
COUNT_MEASUREMENTS = ("listen_count", "one_week.listen_count")
# the fields Listen.to_influx writes by name (listen.py at the tag); a point's other fields are the keys of the
# player's additional_info it keeps, and dedup_tag is its only tag
LISTEN_FIELDS = ("user_name", "artist_name", "artist_msid", "artist_mbids", "release_name", "release_msid",
                 "release_mbid", "track_name", "recording_msid", "recording_mbid", "tags")
# every now-playing key with its value and milliseconds to live, and Redis's own clock, read in one script so that
# all of them are read at one moment (Redis 3.2.1 has cjson and allows TIME in a script that writes nothing)
PLAYING_LUA = """
local out = {}
for _, k in ipairs(redis.call('KEYS', 'playing_now:*')) do
  out[#out + 1] = {k, redis.call('GET', k), redis.call('PTTL', k)}
end
return cjson.encode({redis.call('TIME'), out})
"""
# 2022: brainzutils' cache prefixes the key with the namespace and packs the value with msgpack, the listen's JSON as
# one msgpack bin (or str), whose header the script drops: Redis 6.2's cmsgpack refuses the bin types ("Bad data
# format in input", measured 2026-11-27). A key gone between KEYS and GET reads as false.
PLAYING_LUA_2022 = """
local function payload(v)
  local b = string.byte(v, 1)
  if b == 0xc4 or b == 0xd9 then return string.sub(v, 3) end
  if b == 0xc5 or b == 0xda then return string.sub(v, 4) end
  if b == 0xc6 or b == 0xdb then return string.sub(v, 6) end
  if b >= 0xa0 and b <= 0xbf then return string.sub(v, 2) end
  return v
end
local out = {}
for _, k in ipairs(redis.call('KEYS', 'listenbrainz:pn.*')) do
  local v = redis.call('GET', k)
  out[#out + 1] = {k, v and payload(v) or false, redis.call('PTTL', k)}
end
return cjson.encode({redis.call('TIME'), out})
"""
MOVED = 0.05  # seconds: a now-playing key whose expiry moved by more than this was set again


def influx_points(r: lb_env.Release, db: str) -> dict[str, Any]:
    """Every point of every user measurement of InfluxDB database `db` (INFLUX_READ's output: each measurement's
    query result), the listen-count bookkeeping measurements (COUNT_MEASUREMENTS) left out."""
    out = lb_env.ssh(["python3", "-", f"{r.key}-influx", db, ",".join(COUNT_MEASUREMENTS)], stdin=INFLUX_READ)
    return json.loads(out.strip().splitlines()[-1])


def listens_rows(points: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The points of every user measurement (influx_points) as rows of listenbrainz.listens, keyed by user_name, time
    and dedup_tag, which tell a user's listens apart: time (seconds since the epoch), dedup_tag (the point's tag; 0
    when it has none), the fields Listen.to_influx names (LISTEN_FIELDS; NULL when the point has none), and every
    other field the point has in additional_info. A query over a measurement gives every point all the measurement's
    fields, NULL where the point has none, so a NULL is a field the point does not have."""
    own = {"time", "dedup_tag", *LISTEN_FIELDS}
    rows: dict[str, dict[str, Any]] = {}
    for result in points.values():
        for series in result["results"][0].get("series", []):
            cols = series["columns"]
            for values in series.get("values", []):
                point = dict(zip(cols, values, strict=True))
                row = {"time": int(point["time"]), "dedup_tag": int(point.get("dedup_tag") or 0),
                       **{f: point.get(f) for f in LISTEN_FIELDS},
                       "additional_info": {k: v for k, v in point.items() if k not in own and v is not None}}
                rows[json.dumps([row["user_name"], row["time"], row["dedup_tag"]])] = row
    return rows


def redis_playing_now(r: lb_env.Release) -> tuple[float, list[tuple[str, Any, int]]]:
    """Redis's clock (seconds since the epoch) and every now-playing key with its value and its milliseconds to live
    (negative: no expiry, or gone), read in one script (PLAYING_LUA)."""
    script = PLAYING_LUA_2022 if r.timescale else PLAYING_LUA
    out = lb_env.ssh(["docker", "exec", f"{r.key}-redis", "redis-cli", "--raw", "EVAL", script, "0"])
    clock, entries = json.loads(out.strip().splitlines()[-1])
    return int(clock[0]) + int(clock[1]) / 1e6, [(k, v, int(p)) for k, v, p in (entries or [])]


def playing_now_rows(clock: float, entries: list[tuple[str, Any, int]], ttl: dict[str, int],
                     now: dt.datetime | None) -> dict[str, dict[str, Any]]:
    """The now-playing keys (redis_playing_now) as rows of listenbrainz.playing_now, keyed by user_id: the stored
    listen's track_metadata without the MessyBrainz ids, which go to their own columns (artist_msid and release_msid
    from its additional_info, recording_msid from the listen), and expires_at. With the app's clock standing still at
    `now`, expires_at is that moment (`now` in whole seconds, as lb_env.moment_text gives it to the app) plus the
    time to live the app gave the key (`ttl`, ListenBrainzAPI.note_playing_now); with the real clock, it is the key's
    expiry, Redis's clock plus the time the key has left. A key without a time to live is not a row."""
    base = None if now is None else now.astimezone(dt.timezone.utc).replace(microsecond=0)
    rows: dict[str, dict[str, Any]] = {}
    for key, value, pttl in entries:
        if not isinstance(value, str) or pttl < 0 or key not in ttl:
            continue
        listen = json.loads(value)
        meta = dict(listen.get("track_metadata") or {})
        info = dict(meta.get("additional_info") or {})
        artist_msid, release_msid = info.pop("artist_msid", None), info.pop("release_msid", None)
        meta["additional_info"] = info
        user_id = int(key.split(":", 1)[1])
        expires = (base + dt.timedelta(seconds=ttl[key]) if base is not None else
                   dt.datetime.fromtimestamp(round(clock + pttl / 1000), dt.timezone.utc))
        rows[json.dumps([user_id])] = {"user_id": user_id, "track_metadata": meta, "artist_msid": artist_msid,
                                       "release_msid": release_msid, "recording_msid": listen.get("recording_msid"),
                                       "expires_at": expires}
    return rows


def playing_now_rows_2022(clock: float, entries: list[tuple[str, Any, int]], ttl: dict[str, int],
                          now: dt.datetime | None) -> dict[str, dict[str, Any]]:
    """2022's now-playing keys (redis_playing_now) as rows of listenbrainz.playing_now, keyed by user_id: the user's
    id (from the key) and name and the stored listen's track_metadata as the app keeps them, and expires_at as
    playing_now_rows gives it. A key without a time to live is not a row."""
    base = None if now is None else now.astimezone(dt.timezone.utc).replace(microsecond=0)
    rows: dict[str, dict[str, Any]] = {}
    for key, value, pttl in entries:
        if not isinstance(value, str) or pttl < 0 or key not in ttl:
            continue
        listen = json.loads(value)
        user_id = int(key.rsplit("pn.", 1)[1])
        expires = (base + dt.timedelta(seconds=ttl[key]) if base is not None else
                   dt.datetime.fromtimestamp(round(clock + pttl / 1000), dt.timezone.utc))
        rows[json.dumps([user_id])] = {"user_id": user_id, "user_name": listen.get("user_name"),
                                       "track_metadata": listen.get("track_metadata"), "expires_at": expires}
    return rows
