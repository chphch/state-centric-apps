"""ListenBrainz v-2022-03-16.0's recording lookup service, answered from an instance's own catalogue rows (pools.py
ListenBrainzPool; ../README.md §정할 것 3).

The release reads a playlist's recordings' names from outside the app: `fetch_playlist_recording_metadata` in
listenbrainz/webserver/views/playlist_api.py posts a list of {"[recording_mbid]": mbid} to the constant URL
https://labs.api.listenbrainz.org/recording-mbid-lookup/json and takes, per recording, the row whose
original_recording_mbid is the recording's: artist_credit_name, [artist_credit_mbids] and recording_name. In production
the service (listenbrainz/labs_api/labs/api/recording_from_recording_mbid.py) reads a MusicBrainz database. Here the
catalogue the experiment loads into every condition (README §초기 상태: the recordings, releases and artists the facts
point at, as rows the app wrote) is the instance's mbid_mapping_metadata, so this answers from that table and from no
other source: condition 1 reads the same names that conditions 2 and 3 hold.

The answer has the service's shape: one row per input, in the input's order; a recording the table does not hold gets
the service's row of nulls with its original_recording_mbid (as the service answers a recording MusicBrainz lacks); the
fields the table has no column for (length, comment) are null, and there are no redirected recordings. It runs in a
container of the release's image on the instance's network, over the instance's database (the same LB_DB_* environment
as the app), with a certificate for labs.api.listenbrainz.org that only the app's container trusts (REQUESTS_CA_BUNDLE).
Python 3.7 and psycopg2, as the image has them.

    python3 lb_labs_shim.py CERT_AND_KEY_PEM [PORT]
"""
import json
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg2

NULL_ROW = {"recording_mbid": None, "recording_name": None, "length": None, "comment": None,
            "artist_credit_id": None, "artist_credit_name": None, "[artist_credit_mbids]": None}


def connect():
    return psycopg2.connect(host=os.environ["LB_DB_HOST"], dbname=os.environ["LB_DB_NAME"], user="listenbrainz",
                            password=os.environ["LB_DB_PASSWORD"])


def lookup(mbids):
    """One answer row per input mbid, in order."""
    found = {}
    if mbids:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT DISTINCT ON (recording_mbid) recording_mbid::text, recording_name, artist_credit_id, "
                        "artist_credit_name, artist_mbids::text[] FROM public.mbid_mapping_metadata "
                        "WHERE recording_mbid::text = ANY(%s) ORDER BY recording_mbid, last_updated DESC",
                        ([m.lower() for m in mbids],))
            for mbid, name, ac_id, ac_name, artists in cur.fetchall():
                found[mbid] = {"recording_mbid": mbid, "recording_name": name, "length": None, "comment": None,
                               "artist_credit_id": ac_id, "artist_credit_name": ac_name,
                               "[artist_credit_mbids]": list(artists)}
    return [dict(found.get(m.lower(), NULL_ROW), original_recording_mbid=m) for m in mbids]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        path = self.path.split("?", 1)[0]
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
            if path != "/recording-mbid-lookup/json" or not isinstance(body, list):
                raise ValueError("not the recording lookup")
            out, code = lookup([str(p["[recording_mbid]"]) for p in body]), 200
        except (ValueError, KeyError, TypeError) as e:
            out, code = {"error": str(e)}, 400
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(sys.argv[1])
    srv = ThreadingHTTPServer(("0.0.0.0", int(sys.argv[2]) if len(sys.argv) > 2 else 443), Handler)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()
