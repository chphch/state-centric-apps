"""Step 4's twin copies (../../runtime_tester.py) for ListenBrainz v-2022-03-16.0 or v-2017-07-27: a few hand-written
cases over common writes (a smoke run), each as the API calls (adapter.py) and as the SQL statements an agent sends as
the same user for the same change; or with --generated the cases ../../case_writer.py wrote from every write of the
release's API.

    python3 -I twin_smoke.py v-2022-03-16.0|v-2017-07-27 --app-only [--cases a,b] [--keep]   the API side alone
    python3 -I twin_smoke.py v-2022-03-16.0|v-2017-07-27 [--keep] [--cases a,b] [--leave-up]  the twin run
    python3 -I twin_smoke.py v-2022-03-16.0|v-2017-07-27 --generated [--shared] [--triage|--triage-all]  the written
                                                       cases, then 4e on the cases where a difference first appears
A twin run takes step 3's deployment and the original app down when it ends (take_down), unless --leave-up or --keep.

--app-only checks the environment before any port exists: it copies the served database (the release's pg_env.py
snapshot, which for 2017 copies its InfluxDB database too), serves the copy with the app's clock stopped at MOMENT
(lb_env.serve), puts in the rows the cases need that the API cannot make (SEED: a second listener to follow, the
listens a delete removes), runs each case's API calls through the adapter, which waits after each write until the
writer has stored it and (2022) runs the release's listen-metadata job, and prints what each case changed, table by
table, over every schema of the app and, for 2017, the listens InfluxDB and the now-playing Redis hold
(adapter.extra_rows, as the port's tables listens and playing_now). A case fails when a table it names did not change,
a table it says stays as it was changed, or a call was refused. It calls no model and needs no deployment.

The twin run needs step 3's deployment (`deploy.py apps/listenbrainz/<release>/app.json up`). runtime_tester.py
compares the schemas app.json's deploy.base names and, for 2017, the rows adapter.extra_rows gives with the port's
tables of the same names, matched as MATCH says (those tables have no primary key) and with the MessyBrainz ids
compared only for being empty or not (PRESENCE: the port computes them from their data, the app draws them at
random; step 1's state spec, messybrainz_ids).

The app's clock stands still at MOMENT; the columns stamped with the real clock (the database's DEFAULT now(), the
writer's and the metadata job's own) carry it on both sides, so IGNORE leaves them out of the comparison.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2]
for p in (str(HERE), str(HERE.parent.parent), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import lb_env  # noqa: E402
from adapter import ListenBrainzAPI  # noqa: E402

L = "listenbrainz"  # the port's app prefix
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)  # the smoke's frozen clock
EPOCH = int(MOMENT.timestamp())
# The columns stamped with the real clock, measured on the smoke's copy (2026-11-27): the database's DEFAULT now(),
# or the writer's and the metadata job's own (lb_env.py §Time). A pin's created and pinned_until come from the app's
# frozen clock and are compared.
IGNORE: dict[str, set[str]] = {"listen": {"created"}, "listen_user_metadata": {"created"},
                               "recording_feedback": {"created"}, "user_relationship": {"created"},
                               "playlist__playlist": {"created", "last_updated"}, "recording": {"submitted"},
                               # 2022's other columns its database stamps (DEFAULT now(), or NOW() in its statements),
                               # measured on the first twin run (2026-11-27; v-2022-03-16.0.answers.md, direction A)
                               "recommendation_feedback": {"created"}, "user_timeline_event": {"created"},
                               "listens_importer": {"last_updated"}, "reported_users": {"reported_at"},
                               "artist_credit": {"submitted"}, "release": {"submitted"}}
# 2022 (v-2022-03-16.0.answers.md 7 and 9): a table without a primary key by its unique key; a playlist's items by
# playlist and position, as a move re-adds the app's rows with new ids; the one playing-now of a user
MATCH: dict[str, list[str]] = {"listen": ["listened_at", "track_name", "user_id"], "listen_user_metadata": ["user_id"],
                               "playlist__playlist_collaborator": ["playlist_id", "collaborator_id"],
                               "reported_users": ["reporter_user_id", "reported_user_id"],
                               "playlist__playlist_recording": ["playlist_id", "position"], "playing_now": ["user_id"],
                               # MessyBrainz's artists and releases are keyed by the gid each side draws: by their name
                               "artist_credit": ["name"], "release": ["title"]}
# 2022: the ids each side draws at random (uuid4 in the app, gen_random_uuid in the port), compared only for being set:
# MessyBrainz's gids, the recording's links to its artist's and release's, and the copies of them in a listen's
# additional_info; a playlist's mbid
PRESENCE: dict[str, set[str]] = {
    "listen": {f"data.track_metadata.additional_info.{m}" for m in ("artist_msid", "release_msid", "recording_msid")},
    "recording": {"gid", "artist", "release"}, "artist_credit": {"gid"}, "release": {"gid"},
    "playlist__playlist": {"mbid"}}


def live_moment() -> dt.datetime:
    """2022's twin moment: the run's start, in whole minutes. The app's clock stands still there while its database's
    runs (lb_env.py §Time), and the app compares the two: a pin made at a moment over a week old had already expired
    by the database's clock, so its unpin was refused (the first twin run, 2026-11-27, whose MOMENT was a week back)."""
    return dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
# 2017: the tables a port adds for what the app keeps outside PostgreSQL, matched as the app tells their rows apart (a
# point of a user's measurement by its time and dedup_tag; a user's one playing-now key), and their MessyBrainz ids
MATCH_2017: dict[str, list[str]] = {"listens": ["user_name", "time", "dedup_tag"], "playing_now": ["user_id"]}
MSIDS = {"artist_msid", "release_msid", "recording_msid"}
PRESENCE_2017: dict[str, set[str]] = {"listens": MSIDS, "playing_now": MSIDS}
FRIEND = "friend"  # the second listener SEED makes, id 9001
SEEDED_MSID = "00000000-0000-4000-8000-00000000b001"  # the listen seed_2022 puts in, which delete_listen removes
PLAYLIST_TRACK = "https://musicbrainz.org/recording/"  # a playlist track's identifier, then its MBID (playlist_api.py)
USERNAME_UPPER = lb_env.USERNAME.upper()  # the creator in another letter case


def scrobble(track: str, when: int) -> tuple[str, dict[str, Any]]:
    """A Last.fm-compatible scrobble, as a scrobbler sends it (adapter.py adds the session key and api_key)."""
    return ("POST /2.0/?method=track.scrobble",
            {"artist[0]": "Scrobble Artist", "track[0]": track, "album[0]": "Scrobble Album", "timestamp[0]": when})


def listen(track: str, when: int, listen_type: str = "single") -> dict[str, Any]:
    entry: dict[str, Any] = {"track_metadata": {"artist_name": "Smoke Artist", "track_name": track,
                                                "release_name": "Smoke Release"}}
    if listen_type != "playing_now":
        entry["listened_at"] = when
    return {"listen_type": listen_type, "payload": [entry]}


def now_playing(track: str) -> tuple[str, dict[str, Any]]:
    """A Last.fm-compatible now playing, as a scrobbler sends it: one track, no index, no time."""
    return ("POST /2.0/?method=track.updateNowPlaying",
            {"artist": "Scrobble Artist", "track": track, "album": "Scrobble Album"})


@dataclass
class Smoke:
    name: str
    api: list[tuple[str, dict[str, Any] | None]]
    sql: list[str]
    changes: set[str] = field(default_factory=set)  # tables the API calls must change
    kept: set[str] = field(default_factory=set)  # tables the API calls must leave as they were
    # values the case must leave on the app's side: (what, read(conn, api) -> value, expected value); 2022's patched
    # bugs are confirmed this way (../patches/README.md)
    expect: list[tuple[str, Any, Any]] = field(default_factory=list)


def cases_2022() -> list[Smoke]:
    msid = "00000000-0000-4000-8000-00000000a001"
    return [
        Smoke("listen", [("POST /1/submit-listens", listen("Smoke Song", EPOCH - 3600))],
              [f"INSERT INTO {L}.listen (listened_at, track_name, user_name, user_id, data) VALUES "
               f"({EPOCH - 3600}, 'Smoke Song', '{lb_env.USERNAME}', 1, '{{}}')"],
              {"listen", "listen_user_metadata"}),
        Smoke("feedback", [("POST /1/feedback/recording-feedback", {"recording_msid": msid, "score": 1})],
              [f"INSERT INTO {L}.recording_feedback (user_id, recording_msid, score) VALUES (1, '{msid}', 1)"],
              {"recording_feedback"}),
        Smoke("follow", [(f"POST /1/user/{FRIEND}/follow", {})],
              [f"INSERT INTO {L}.user_relationship (user_0, user_1, relationship_type) VALUES (1, 9001, 'follow')"],
              {"user_relationship"}),
        Smoke("playlist", [("POST /1/playlist/create",
                            {"playlist": {"title": "Smoke playlist", "track": [], "extension": {
                                "https://musicbrainz.org/doc/jspf#playlist": {"public": True}}}})],
              [f"INSERT INTO {L}.playlist (creator_id, name, public) VALUES (1, 'Smoke playlist', true)"],
              {"playlist.playlist"}),
        Smoke("pin", [("POST /1/pin", {"recording_msid": msid, "blurb_content": "Smoke pin"})],
              [f"INSERT INTO {L}.pinned_recording (user_id, recording_msid, blurb_content) VALUES "
               f"(1, '{msid}', 'Smoke pin')"],
              {"pinned_recording"}),
        Smoke("delete_listen", [("POST /1/delete-listen", {"listened_at": EPOCH - 7200, "recording_msid": SEEDED_MSID})],
              [f"DELETE FROM {L}.listen WHERE listened_at = {EPOCH - 7200} AND user_id = 1"],
              {"listen", "listen_user_metadata"}),
        Smoke("scrobble", [scrobble("Scrobbled Song", EPOCH - 1800)], [], {"listen"}),
        *patched_2022(),
    ]


def _one(sql: str) -> Any:
    """A check that reads one value from the app's copy."""
    return lambda c, api: c.execute(sql).fetchone()[0]


def _playlist(title: str, collaborators: list[str] | None = None) -> dict[str, Any]:
    ext: dict[str, Any] = {"public": True}
    if collaborators is not None:
        ext["collaborators"] = collaborators
    return {"playlist": {"title": title, "track": [], "extension": {"https://musicbrainz.org/doc/jspf#playlist": ext}}}


def _expires_in(c: Any, api: Any) -> Any:
    """Seconds from the app's stopped moment to when the user's playing-now expires (adapter.extra_rows)."""
    row = api.extra_rows().get("playing_now", {}).get(json.dumps([1]))
    return None if row is None else int((row["expires_at"] - MOMENT.replace(microsecond=0)).total_seconds())


def patched_2022() -> list[Smoke]:
    """One case for each bug app.patch fixes (../patches/README.md): on the release as it is each case fails, on the
    patched image each passes."""
    track = f"{PLAYLIST_TRACK}00000000-0000-4000-8000-00000000d001"
    in_gap = "SELECT string_agg(pr.position::text, ',') FROM playlist.playlist_recording pr JOIN playlist.playlist p " \
             "ON p.id = pr.playlist_id WHERE p.name = 'Gap playlist'"
    collaborating = "SELECT count(*) FROM playlist.playlist_collaborator pc JOIN playlist.playlist p ON " \
                    "p.id = pc.playlist_id WHERE p.name = '{}'"
    return [
        Smoke("null_release", [("POST /1/submit-listens", {"listen_type": "single", "payload": [{
            "listened_at": EPOCH - 5400, "track_metadata": {"artist_name": "Smoke Artist", "track_name": "No Release",
                                                            "release_name": None}}]})],
              [], {"listen"}, expect=[("the listen is stored", _one(
                  "SELECT count(*) FROM listen WHERE track_name = 'No Release'"), 1)]),
        Smoke("add_beyond_end", [("POST /1/playlist/create", _playlist("Gap playlist")),
                                 ("POST /1/playlist/{{0.playlist_mbid}}/item/add/5",
                                  {"playlist": {"track": [{"identifier": track}]}})],
              [], {"playlist.playlist_recording"}, expect=[("the recording is appended", _one(in_gap), "0")]),
        Smoke("creator_other_case", [("POST /1/playlist/create", _playlist("Case playlist", [USERNAME_UPPER]))],
              [], {"playlist.playlist"}, kept={"playlist.playlist_collaborator"},
              expect=[("the creator is no collaborator", _one(collaborating.format("Case playlist")), 0)]),
        Smoke("creator_other_case_edit", [("POST /1/playlist/create", _playlist("Edit playlist")),
                                          ("POST /1/playlist/edit/{{0.playlist_mbid}}",
                                           _playlist("Edit playlist", [USERNAME_UPPER]))],
              [], {"playlist.playlist"}, kept={"playlist.playlist_collaborator"},
              expect=[("the creator is no collaborator", _one(collaborating.format("Edit playlist")), 0)]),
        Smoke("duration_text", [("POST /1/submit-listens", {"listen_type": "playing_now", "payload": [{
            "track_metadata": {"artist_name": "Smoke Artist", "track_name": "Text Duration",
                               "additional_info": {"duration": "three minutes"}}}]})],
              [], {"playing_now"}, expect=[("it expires after the fallback time", _expires_in, 600)]),
        Smoke("duration_zero", [("POST /1/submit-listens", {"listen_type": "playing_now", "payload": [{
            "track_metadata": {"artist_name": "Smoke Artist", "track_name": "Zero Duration",
                               "additional_info": {"duration": 0}}}]})],
              [], {"playing_now"}, expect=[("it expires after the fallback time", _expires_in, 600)]),
    ]


def seed_2022() -> list[str]:
    """Rows the cases need that the API cannot make: a second listener to follow, and a listen to delete (with its
    MessyBrainz recording id in its data, as the writer stores it), counted in listen_user_metadata."""
    data = json.dumps({"track_metadata": {"artist_name": "Seed Artist", "track_name": "Seed Song",
                                          "additional_info": {"recording_msid": SEEDED_MSID}},
                       "user_name": lb_env.USERNAME})
    return [
        "INSERT INTO \"user\" (id, musicbrainz_id, musicbrainz_row_id, auth_token) "
        f"VALUES (9001, '{FRIEND}', 9001, '{uuid.UUID(int=9001)}')",
        "INSERT INTO listen_user_metadata (user_id, count, min_listened_at, max_listened_at, created) "
        "VALUES (9001, 0, NULL, NULL, 'epoch') ON CONFLICT DO NOTHING",
        f"INSERT INTO listen (listened_at, track_name, user_name, user_id, data) VALUES "
        f"({EPOCH - 7200}, 'Seed Song', '{lb_env.USERNAME}', 1, '{data}'::jsonb)",
        "UPDATE listen_user_metadata SET count = 1, min_listened_at = " + str(EPOCH - 7200) +
        ", max_listened_at = " + str(EPOCH - 7200) + ", created = now() WHERE user_id = 1",
    ]


def cases_2017() -> list[Smoke]:
    """The port side writes the tables of step 1's state spec: listens and playing_now hold what the app keeps in
    InfluxDB and Redis, and the port's triggers fill the rest (user_name, the MessyBrainz ids, dedup_tag)."""
    insert = f'INSERT INTO {L}.listens ("time", artist_name, track_name, release_name) VALUES '

    def row(track: str, when: int, artist: str = "Smoke Artist", release: str = "Smoke Release") -> str:
        return f"({when}, '{artist}', '{track}', '{release}')"

    def playing(track: str, artist: str = "Smoke Artist", release: str = "Smoke Release") -> str:
        meta = json.dumps({"artist_name": artist, "track_name": track, "release_name": release})
        return f"INSERT INTO {L}.playing_now (track_metadata) VALUES ('{meta}')"

    return [
        Smoke("listen", [("POST /1/submit-listens", listen("Smoke Song", EPOCH - 3600))],
              [insert + row("Smoke Song", EPOCH - 3600)], {"listens", "recording"}),
        Smoke("two_listens", [("POST /1/submit-listens", {"listen_type": "import", "payload": [
            listen("First Import", EPOCH - 86400)["payload"][0], listen("Second Import", EPOCH - 86000)["payload"][0]]})],
              [insert + row("First Import", EPOCH - 86400) + ", " + row("Second Import", EPOCH - 86000)], {"listens"}),
        Smoke("latest_import", [("POST /1/latest-import", {"ts": EPOCH - 600})],
              [f"UPDATE {L}.\"user\" SET latest_import = to_timestamp({EPOCH - 600}) WHERE id = 1"], {"user"}),
        Smoke("playing_now", [("POST /1/submit-listens", listen("Now Song", 0, "playing_now"))],
              [playing("Now Song")], {"playing_now"}, {"listens"}),
        Smoke("scrobble", [scrobble("Scrobbled Song", EPOCH - 1800)],
              [insert + row("Scrobbled Song", EPOCH - 1800, "Scrobble Artist", "Scrobble Album")], {"listens"}),
        # patches/README.md, the second fix: a now playing, not a listen
        Smoke("compat_playing_now", [now_playing("Compat Now Song")],
              [playing("Compat Now Song", "Scrobble Artist", "Scrobble Album")], {"playing_now"}, {"listens"}),
    ]


def resolve(value: Any, responses: list[Any]) -> Any:
    import runtime_tester as RT  # noqa: PLC0415 - the twin run's own reference resolver
    return RT.resolve_refs(value, responses)


@contextlib.contextmanager
def tunnel(r: lb_env.Release):
    """One ssh master to casablanca forwarding the release's PostgreSQL and app to the same local ports; closed on
    exit. On casablanca itself there is nothing to forward."""
    if lb_env.ON_HOST:
        yield
        return
    sock = Path(tempfile.gettempdir()) / f"{r.key}-{uuid.uuid4().hex[:8]}.sock"
    fwd = [x for port in (r.db_port, r.app_port) for x in ("-L", f"{port}:127.0.0.1:{port}")]
    base = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]
    subprocess.run([*base, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN", *fwd, lb_env.HOST],
                   check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "-S", str(sock), "-O", "exit", lb_env.HOST], capture_output=True, check=False)
        sock.unlink(missing_ok=True)


def admin(r: lb_env.Release, db: str = "postgres") -> str:
    password = lb_env.ssh(f"cat {r.secrets}/pg_password").strip()
    return f"host=127.0.0.1 port={r.db_port} user=postgres password={password} dbname={db}"


def table_rows(conn: Any) -> dict[str, dict[str, Any]]:
    """Every table of the app's schemas (public by its name, any other by schema.table): its rows by primary key (a
    row's JSON when a table has none)."""
    tables = conn.execute(f"SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN {lb_env.NOT_APP} "
                          "ORDER BY schemaname, tablename").fetchall()
    out = {}
    for schema, t in tables:
        qualified = f'{schema}."{t}"'
        keys = [k for (k,) in conn.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY a.attnum", [qualified]).fetchall()]
        table = {}
        for (text,) in conn.execute(f"SELECT row_to_json(x)::text FROM {qualified} x").fetchall():
            row = json.loads(text)
            table[json.dumps([row[k] for k in keys]) if keys else text] = row
        out[t if schema == "public" else f"{schema}.{t}"] = table
    return out


def changed(before: dict, after: dict) -> dict[str, dict[str, int]]:
    out = {}
    for t in sorted(set(before) | set(after)):
        b, a = before.get(t, {}), after.get(t, {})
        added = len(set(a) - set(b))
        removed = len(set(b) - set(a))
        updated = sum(1 for k in set(a) & set(b) if a[k] != b[k])
        if added or removed or updated:
            out[t] = {"added": added, "removed": removed, "updated": updated}
    return out


def app_only(r: lb_env.Release, chosen: list[Smoke], keep: bool) -> int:
    import psycopg  # noqa: PLC0415 - on casablanca's python3
    template, db = f"{r.key}_smoke_tpl", f"{r.key}_smoke"

    def drop(name: str) -> None:
        lb_env.drop_copy(r, name)

    drop(template)
    lb_env.snapshot(r, template)
    failed = 0
    api = ListenBrainzAPI(r.tag)
    try:
        with tunnel(r):
            with psycopg.connect(admin(r), autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
            if r.timescale:
                with psycopg.connect(admin(r, db), autocommit=True) as c:
                    for statement in seed_2022():
                        c.execute(statement)
            api.start(db, MOMENT)

            def rows(c: Any) -> dict[str, dict[str, Any]]:
                return {**table_rows(c), **api.extra_rows()}

            with psycopg.connect(admin(r, db), autocommit=True) as c:
                for case in chosen:
                    before, responses, refused = rows(c), [], []
                    for op, arguments in case.api:
                        op, arguments = resolve(op, responses), resolve(arguments, responses)
                        try:
                            responses.append(api.call(op, arguments))
                        except RuntimeError as e:
                            responses.append(None)
                            refused.append(str(e)[:300])
                    diff = changed(before, rows(c))
                    missing = sorted(case.changes - set(diff))
                    moved = sorted(case.kept & set(diff))
                    values = {what: read(c, api) for what, read, _ in case.expect}
                    wrong = {what: values[what] for what, _, want in case.expect if values[what] != want}
                    ok = not refused and not missing and not moved and not wrong
                    failed += not ok
                    print(json.dumps({"case": case.name, "ok": ok, "changed": diff, "missing": missing,
                                      "changed_but_kept": moved, "refused": refused, "values": values,
                                      "wrong": wrong, "answers": [str(x)[:160] for x in responses]}, default=str),
                          flush=True)
                if r.timescale:
                    pinned = c.execute("SELECT max(created)::text, max(pinned_until)::text FROM pinned_recording"
                                       ).fetchone()
                    listened = c.execute("SELECT max(created)::text FROM listen").fetchone()[0]
                    print(f"the clocks: a pin made in the smoke has created {pinned[0]} and pinned_until {pinned[1]} "
                          f"(the app's clock, frozen at {MOMENT}); a listen's created is {listened} (the "
                          "database's own clock)")
    finally:
        api.stop()
        lb_env.serve(r, lb_env.DATABASE)
        if not keep:
            drop(db)
        drop(template)
    print(f"{len(chosen) - failed} of {len(chosen)} smoke cases changed what they should, with no refusal")
    return 1 if failed else 0


def twin(r: lb_env.Release, chosen: list[Smoke], args: argparse.Namespace) -> int:
    """The twin run, as apps/wger/twin_smoke.py makes it (step 3's deployment, runtime_tester.run_twin), over the
    schemas app.json's deploy.base names and, for 2017, the rows adapter.extra_rows gives."""
    import runs  # noqa: PLC0415
    import runtime_tester as RT  # noqa: PLC0415
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415
    from exoapp.agent_interface import DeviceAnswer  # noqa: PLC0415
    from port import Config  # noqa: PLC0415
    cfg = Config.load(HERE / r.tag / "app.json")
    user = str(r.app_json["deploy"]["users"][0])
    with cfg.open_run("step4", "twin" if args.generated else "twin-smoke") as run:
        three = runs.latest(cfg.name, cfg.version, "step3")
        if three is None or not (three / "schema.md").exists() or not (three / "rules.compiled.json").exists():
            raise SystemExit(f"step 3 has deployed nothing to test: run `deploy.py apps/listenbrainz/{r.tag}/app.json "
                             "up` first")
        schema = S.load(three / "schema.md")
        rules = pg.load_rules(three / "rules.compiled.json")
        if args.generated:
            import case_writer  # noqa: PLC0415
            written = case_writer.load_cases(cfg.file(".cases.jsonl"), user)
            if args.cases:  # only the cases a change can affect (principle 9)
                wanted = set(args.cases.split(","))
                missing = sorted(wanted - {c.name for c in written})
                if missing:
                    raise SystemExit(f"twin_smoke.py: no written case named {missing}")
                written = [c for c in written if c.name in wanted]
        else:
            written = [RT.Case(c.name, user, c.api, c.sql) for c in chosen]
        expected_file = cfg.file(".twin_expected.json")
        expected = RT.load_expected(expected_file) if expected_file.exists() else []
        agent = None
        if any(getattr(c, "request", None) for c in written):
            import test_agent  # noqa: PLC0415
            agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                         (three / "agent_description.md").read_text(encoding="utf-8"),
                                         device_wait=10, log_dir=run.file("agent"))
            run.file("agent").mkdir(exist_ok=True)
        password = lb_env.ssh(f"cat {r.secrets}/pg_password").strip()
        cluster = RT.Cluster(admin(r), user_password=RT.users_password(password))
        template = f"{r.key}_twin_tpl"
        moment = live_moment() if r.timescale else MOMENT  # 2022: see live_moment
        drop = ["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
                f"DROP DATABASE IF EXISTS {template} WITH (FORCE)"]
        lb_env.serve(r, lb_env.DATABASE)
        lb_env.ssh(drop)
        lb_env.snapshot(r, template)
        if r.timescale:
            add_step4_user(r, template)  # the same second person as the deployed port's start (prepare_start)
        try:
            with tunnel(r):
                report = RT.run_twin(written, ListenBrainzAPI(r.tag), cluster=cluster, template=template,
                                     schema=schema, rules=rules, base=r.app_json["deploy"]["base"],
                                     owner=lb_env.OWNER, ignore=IGNORE, now=moment, expected=expected,
                                     device=lambda changes: DeviceAnswer(True, None), device_wait=10, keep=args.keep,
                                     prefix=f"{r.key}smoke", match=MATCH if r.timescale else MATCH_2017,
                                     presence=PRESENCE if r.timescale else PRESENCE_2017,
                                     isolated=args.generated and not args.shared, agent=agent)
                summary = report.summary()
                run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n",
                                                   encoding="utf-8")
                print(json.dumps(summary, indent=1, default=str)[:60000])
                # a case at which a difference first appears, or that one side took and the other refused
                firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
                if firsts:
                    print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                if firsts and (args.triage or args.triage_all):
                    compiled = json.loads((three / "rules.compiled.json").read_text(encoding="utf-8"))
                    verdicts = {}
                    for name in firsts if args.triage_all else firsts[:1]:
                        verdicts[name] = RT.triage(report, name, cluster=cluster, template=template, schema=schema,
                                                   rules=rules, base=r.app_json["deploy"]["base"],
                                                   owner=lb_env.OWNER, now=moment,
                                                   device=lambda changes: DeviceAnswer(True, None), device_wait=10,
                                                   compiled=compiled)
                        print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                    run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n",
                                                       encoding="utf-8")
        finally:
            lb_env.serve(r, lb_env.DATABASE)
            lb_env.ssh(drop)
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("release", choices=sorted(lb_env.RELEASES))
    ap.add_argument("--app-only", action="store_true", help="the API side alone, on a copy (no port needed)")
    ap.add_argument("--cases", help="comma-separated case names")
    ap.add_argument("--keep", action="store_true", help="leave the copies (and the deployment) for a look")
    ap.add_argument("--generated", action="store_true", help="the cases case_writer.py wrote")
    ap.add_argument("--shared", action="store_true", help="with --generated: one pair of copies for every case")
    ap.add_argument("--leave-up", action="store_true", help="leave step 3's deployment and the app up at the end")
    ap.add_argument("--triage", action="store_true",
                    help="run triage (4e) on the first differing case: replays without an agent, and makes one "
                         "model call only when the difference comes back")
    ap.add_argument("--triage-all", action="store_true",
                    help="triage every case at which a difference first appears, not only the first")
    ap.add_argument("--prepare-start", action="store_true",
                    help="2022: make step 4's start (deploy.template) with the second person, before deploy.py up")
    args = ap.parse_args(argv[1:])
    r = lb_env.release(args.release)
    if args.prepare_start:
        prepare_start(r)
        return 0
    every = cases_2022() if r.timescale else cases_2017()
    chosen = [c for c in every if not args.cases or c.name in args.cases.split(",")]
    if args.cases and not args.generated and len(chosen) != len(args.cases.split(",")):
        raise SystemExit(f"twin_smoke.py: unknown cases in {args.cases!r} (known: {', '.join(c.name for c in every)})")
    if args.app_only:
        return app_only(r, chosen, args.keep)
    try:
        return twin(r, chosen, args)
    finally:
        take_down(r, args)


# 2022's step-4 start holds a second person besides the case's user, so that following, unfollowing and naming a
# collaborator have someone to act on: made with the release's own functions, as lb_env.make_user makes the first
STEP4_USER = (2, "friend")  # (musicbrainz_row_id, musicbrainz_id)
STEP4_USER_PY = """
from listenbrainz.webserver import create_app
import listenbrainz.db.user as db_user
app = create_app()
with app.app_context():
    print(db_user.get_or_create({row_id}, "{name}")["id"])
"""


def add_step4_user(r: lb_env.Release, db: str) -> None:
    """The step-4 start's second person in database `db` of the original app's server (2022): the user row, made by
    db_user.get_or_create as the release's login makes it, and the listen_user_metadata row its listens API reads
    through, made by the release's own command. Run on a database nobody else uses (a template being made)."""
    row_id, name = STEP4_USER
    script = f"""
set -euo pipefail
{lb_env.functions(r)}
made=$(run_py {db} <<'PY' | tail -n 1
{STEP4_USER_PY.format(row_id=row_id, name=name)}
PY
)
case "$made" in ''|*[!0-9]*) echo "twin_smoke.py: no user id came back: $made" >&2; exit 1;; esac
run_once {db} python3 manage.py add_missing_to_listen_users_metadata | tail -n 1
echo "made {name} (user $made) in {db}"
"""
    print(lb_env.ssh(["bash", "-s"], stdin=script).strip(), flush=True)


def prepare_start(r: lb_env.Release) -> None:
    """Step 4's start state for the deployed port (2022): app.json's deploy.template made again as a copy of the
    original app's served database with the second person (add_step4_user), before deploy.py up builds the port over
    it and case_writer.py start reads it; the twin run adds the same person to its own copy of the same database. It
    holds the original app's lock, as every run that uses that server does (applock.py)."""
    import applock  # noqa: PLC0415
    if not r.timescale:
        raise SystemExit("twin_smoke.py --prepare-start: only 2022's step-4 start has a second person")
    template = r.app_json["deploy"]["template"]
    with applock.holding(applock.key_for_port(r.db_port), purpose=f"step 4 start, ListenBrainz {r.tag}"):
        lb_env.serve(r, lb_env.DATABASE)
        lb_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
                    f"DROP DATABASE IF EXISTS {template} WITH (FORCE)"])
        lb_env.snapshot(r, template)
        add_step4_user(r, template)
    print(f"step 4's start: {template}, a copy of {lb_env.DATABASE} with {STEP4_USER[1]}", flush=True)


def take_down(r: lb_env.Release, args: argparse.Namespace) -> None:
    """What step 3 put up is for step 4 to test (../../README.md §실행 환경과 산출물): when the twin run ends, however it
    ends, deploy.py down stops the server, removes the client app, stops the emulator and takes the original app
    (pg_env.py) down. --leave-up or --keep leaves it up (the kept copies live in the original app's PostgreSQL)."""
    if args.leave_up or args.keep:
        print("left up: step 3's deployment and the original app (deploy.py APP_JSON down takes them down)", flush=True)
    elif not lb_env.ON_HOST:
        print(f"run `deploy.py apps/listenbrainz/{r.tag}/app.json down` on {lb_env.HOST}: deploy.py runs there",
              flush=True)
    else:
        import deploy  # noqa: PLC0415
        deploy.down(deploy.App(HERE / r.tag / "app.json"))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
