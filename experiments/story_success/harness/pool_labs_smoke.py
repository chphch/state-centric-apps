"""End-to-end check of condition 1's playlist read on ListenBrainz v-2022-03-16.0 (pools.py, lb_labs_shim.py): with the
instance's outside calls closed, GET /1/playlist/<mbid> carries each recording's names from the instance's own
mbid_mapping_metadata rows, and a recording without a row gets the service's nulls. Run it on casablanca
(casa.py sh); it makes the pool's stack, one instance and a playlist, and removes them. Standard library.

    python3 -I harness/pool_labs_smoke.py [--keep-stack]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from typing import Any
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pools  # noqa: E402

TEMPLATE = "sslb_labs_tmpl"
KNOWN = "5b2e1c1a-0000-4000-8000-000000000001"
UNKNOWN = "5b2e1c1a-0000-4000-8000-000000000002"
ARTIST = "5b2e1c1a-0000-4000-8000-0000000000aa"


def call(url: str, headers: dict[str, str], body: Any = None) -> tuple[int, Any]:
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 headers={**headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-stack", action="store_true")
    a = ap.parse_args()
    pool = pools.pool_for("listenbrainz", "v-2022-03-16.0")
    pool.stack_up()
    insts: list = []
    try:
        pool.snapshot(TEMPLATE)
        insts = pool.up(1, TEMPLATE, dt.datetime(2022, 3, 14, 10, 12, tzinfo=dt.timezone(dt.timedelta(hours=-7))))
        inst = insts[0]
        headers = pool.headers(inst["db"])
        pool.psql("INSERT INTO public.mbid_mapping_metadata (artist_credit_id, recording_mbid, release_mbid, "
                  "release_name, artist_mbids, artist_credit_name, recording_name) VALUES (1, "
                  f"'{KNOWN}', md5('rel')::uuid, 'Fado Nights', ARRAY['{ARTIST}']::uuid[], 'Amalia', 'Lisboa')",
                  db=inst["db"])
        track = lambda m: {"identifier": f"https://musicbrainz.org/recording/{m}"}  # noqa: E731
        code, made = call(inst["base_url"] + "/1/playlist/create", headers,
                          {"playlist": {"title": "Road trip", "extension": {"https://musicbrainz.org/doc/jspf#playlist": {"public": True}}, "track": [track(KNOWN), track(UNKNOWN)]}})
        assert code == 200, (code, made)
        mbid = made["playlist_mbid"]
        code, got = call(f"{inst['base_url']}/1/playlist/{mbid}", headers)
        assert code == 200, f"the playlist read answers {code}: {got}"
        tracks = got["playlist"]["track"]
        print(json.dumps(tracks, indent=1))
        assert (tracks[0]["title"], tracks[0]["creator"]) == ("Lisboa", "Amalia"), tracks[0]
        assert tracks[1].get("title") in (None, "") and tracks[1].get("creator") in (None, ""), tracks[1]
        code, _ = call(f"{inst['base_url']}/1/playlist/{mbid}?fetch_metadata=false", headers)
        assert code == 200
        print("OK: names come from the instance's catalogue rows; an unknown recording has none")
        return 0
    finally:
        pool.down(insts, TEMPLATE)
        if not a.keep_stack:
            pool.stack_down()


if __name__ == "__main__":
    sys.exit(main())
