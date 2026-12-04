"""Tests of immich_c2n's server-side bodies (../server/) without a container or a database: the disk, the ML service
and the release's scripts are stood in for (_release.node, read_file, write_file, predict, _in_container), and a
stand-in `db` answers each query from a table of SQL fragments. Every write a body returns is checked against this
app's state spec (../../../../../../.context/imc2n/1.6.0_10-dev-redline.md): each table and column it names is the
spec's. Standard library only:

    python3 -I -m unittest discover -s experiments/shared/app_builder/apps/immich/c2n/tests -v
"""
from __future__ import annotations

import datetime as dt
import re
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "server"
SHARED = HERE.parents[4]
import os  # noqa: E402
# the state spec the bodies answer to is step 1's output, kept in the run archive, not in this repository: point
# C2N_SPEC at a copy of it (default: the repository's scratch folder .context/imc2n/)
SPEC = Path(os.environ.get("C2N_SPEC", HERE.parents[6] / ".context" / "imc2n" / "1.6.0_10-dev-redline.md"))
if not SPEC.exists():
    raise unittest.SkipTest(f"no state spec at {SPEC}: set C2N_SPEC to step 1's 1.6.0_10-dev-redline.md")
for p in (str(SHARED), str(SERVER)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
for helper in ("_release", "_ext", "_media", "_exif", "_faces", "_outside", "_core_plugin"):
    sys.modules.pop(helper, None)  # another app's helper of the same name loaded earlier in this process

from exoapp import schema as S  # noqa: E402
from exoapp import server_worker as W  # noqa: E402

BODIES = W.load_bodies(SERVER)
sys.path.insert(0, str(SERVER))
import _core_plugin  # noqa: E402
import _faces  # noqa: E402
import _media  # noqa: E402
import _outside  # noqa: E402
import _release  # noqa: E402

EX, GT, DF, RF = BODIES["extract_exif"], BODIES["generate_thumbnails"], BODIES["detect_faces"], BODIES["recognize_faces"]
PT, SL, MAIL, RW = (BODIES["generate_person_thumbnail"], BODIES["scan_library"], BODIES["send_notification_email"],
                    BODIES["run_workflow"])
SCHEMA = S.load(SPEC)
NOW = dt.datetime(2026, 7, 14, 21, 30, 5, tzinfo=dt.timezone.utc)
U1, A1 = "00000000-0000-4000-8000-000000000002", "00000000-0000-4000-8000-0000000000aa"


class Db:
    """Answers each query by the first rule whose fragment is in the SQL; exoapp.now() is NOW. An unexpected query
    fails the test."""
    base = "public"

    def __init__(self, *rules):
        self.rules, self.asked = list(rules), []

    def rel(self, table):
        return f'"public"."{table}"'

    def query(self, sql, params=None):
        self.asked.append((sql, params))
        if "exoapp.now()" in sql:
            return [{"now": NOW}]
        for fragment, answer in self.rules:
            if fragment in sql:
                return answer(params) if callable(answer) else [dict(r) for r in answer]
        raise AssertionError(f"unexpected query: {sql}")


WRITE = re.compile(r'^\s*(INSERT INTO|UPDATE|DELETE FROM) "public"\."(\w+)"')


def check_writes(test, writes):
    """Each write names a table of the spec and only its columns."""
    for sql, _ in writes:
        m = WRITE.match(sql)
        if not m:
            test.assertTrue(sql.startswith("SELECT set_config('immich.writer'"), sql)
            continue
        table = SCHEMA.table(m.group(2))
        test.assertIsNotNone(table, sql)
        names = {c.name for c in table.columns}
        if m.group(1) == "INSERT INTO":
            cols = re.search(r"\(([^)]*)\)", sql[m.end():]).group(1)
            used = [c.strip().strip('"') for c in cols.split(",")]
        elif m.group(1) == "UPDATE":
            used = re.findall(r'"(\w+)" = ', sql.split(" WHERE ")[0])
        else:
            used = []
        test.assertTrue(set(used) <= names, f"{sql}: {set(used) - names} not columns of {table.name}")


def emb(*xs):
    v = [0.0] * 8
    for i, x in enumerate(xs):
        v[i] = x
    return v


def raw(v):
    return struct.pack(f"<{len(v)}f", *v)


class Binding(unittest.TestCase):
    def test_every_server_function_of_the_spec_has_one_body_and_no_body_is_extra(self):
        want = sorted(i.name for i in SCHEMA.app_code if i.side == "server")
        self.assertEqual(sorted(BODIES), want)
        bound = {b.function: b.table.name for b in W.bind(SCHEMA, BODIES)}
        self.assertEqual(bound["send_notification_email"], "notifications")
        self.assertEqual(bound["run_workflow"], "workflow_runs")
        for name in want:
            if name not in ("send_notification_email", "run_workflow"):
                self.assertEqual(bound[name], "background_tasks", name)
                task = name.replace("_", "-") if name not in ("delete_asset_files",) else "delete-file-on-disk"
                self.assertIn(f"t.name = '{task}'", BODIES[name].PENDING, name)

    def test_the_task_names_are_the_specs(self):
        names = re.findall(r"`([a-z-]+)`", str(SCHEMA.table("background_tasks").column("name").holds))
        for name, body in BODIES.items():
            m = re.search(r"t\.name = '([a-z-]+)'", body.PENDING)
            if m:
                self.assertIn(m.group(1), names, name)

    def test_the_base_bodies_still_run_from_the_base(self):
        for name in ("tag_image", "detect_object", "delete_asset_files"):
            text = (SERVER / f"{name}.py").read_text()
            self.assertIn('"1.6.0_10-dev"', text, name)
            self.assertTrue(callable(BODIES[name].run))


class ExtractExif(unittest.TestCase):
    ROW = {"id": "t1", "name": "extract-exif", "userId": U1, "assetId": A1,
           "originalPath": f"upload/{U1}/original/phone/photo.jpg", "resizePath": None, "status": "waiting"}
    PARSED = {"make": "Cam", "model": "C1", "imageName": "photo", "fileSizeInByte": 818, "latitude": 48.85,
              "longitude": 2.35, "dateTimeOriginal": "2026-07-01T08:00:00.000Z"}

    def db(self, asset=True, exif=False):
        return Db(('"assets"', [{"one": 1}] if asset else []), ('"exif"', [{"one": 1}] if exif else []))

    def test_a_file_with_an_offset_adds_the_row_and_sets_the_assets_time_zone(self):
        with mock.patch.object(_release, "node", return_value={**self.PARSED, "timeZone": "UTC+02:00"}):
            out = EX.run(dict(self.ROW), self.db())
        self.assertEqual(out["columns"], {"status": "completed", "attemptsMade": 1, "failedReason": None})
        (ins, params), (upd, tz) = out["also"]
        self.assertTrue(ins.startswith('INSERT INTO "public"."exif" ("assetId", "make"'))
        for col in ("city", "state", "country", "description", "timeZone"):
            self.assertNotIn(f'"{col}"', ins)  # no geocoding here; this spec's exif has no description or zone
        self.assertEqual(params[:3], [A1, "Cam", "C1"])
        self.assertIn('SET "timeZone" = %s', upd)
        self.assertEqual(tz, ["UTC+02:00", A1])
        check_writes(self, out["also"])

    def test_no_offset_no_time_zone_and_the_script_reads_the_offset(self):
        with mock.patch.object(_release, "node", return_value={**self.PARSED, "timeZone": None}) as node:
            out = EX.run(dict(self.ROW), self.db())
        self.assertEqual(len(out["also"]), 1)
        self.assertIn("OffsetTimeOriginal", node.call_args.args[0])

    def test_a_gone_asset_fails_three_times(self):
        with mock.patch.object(_release, "node", return_value=dict(self.PARSED)):
            out = EX.run(dict(self.ROW), self.db(asset=False))
        self.assertEqual(out["columns"]["status"], "failed")
        self.assertEqual(out["columns"]["attemptsMade"], 3)
        self.assertEqual(out["also"], [])

    def test_a_row_the_user_added_is_filled_and_keeps_its_position(self):
        with mock.patch.object(_release, "node", return_value=dict(self.PARSED)):
            out = EX.run(dict(self.ROW), self.db(exif=True))
        self.assertEqual(out["columns"]["status"], "completed")
        upd, params = out["also"][0]
        self.assertTrue(upd.startswith('UPDATE "public"."exif" SET "make" = %s'))
        self.assertNotIn('"latitude"', upd)
        self.assertNotIn('"longitude"', upd)
        self.assertEqual(params[-1], A1)
        check_writes(self, out["also"])


class Thumbnails(unittest.TestCase):
    ASSET = {"id": A1, "userId": U1, "type": "IMAGE", "originalPath": f"upload/{U1}/original/phone/p.jpg"}

    def run_with(self, files):
        db = Db(('FROM "public"."assets"', [self.ASSET]),
                ('"asset_edits"', [{"action": "rotate", "parameters": {"angle": 90}}]),
                ('"asset_files"', lambda p: [f for f in files if f["type"] == p[1]]))
        written = {}
        with mock.patch.object(_release, "read_file", return_value=b"img"), \
                mock.patch.object(_release, "write_file", side_effect=lambda p, d: written.__setitem__(p, d)), \
                mock.patch.object(_media, "image_of", return_value="IMG"), \
                mock.patch.object(_media, "edited", side_effect=lambda img, e: (img, tuple(x["action"] for x in e))), \
                mock.patch.object(_media, "jpeg", return_value=b"J"), mock.patch.object(_media, "webp", return_value=b"W"):
            out = GT.run({"id": "t", "assetId": A1, "name": "generate-thumbnails"}, db)
        return out, written, db

    def test_new_rows_at_the_specs_paths(self):
        out, written, db = self.run_with([])
        self.assertEqual(out["columns"]["status"], "completed")
        self.assertEqual(written, {f"upload/{U1}/thumbs/{A1}-preview.jpeg": b"J",
                                   f"upload/{U1}/thumbs/{A1}-thumbnail.webp": b"W"})
        self.assertEqual([p[2] for _, p in out["also"]], ["preview", "thumbnail"])
        self.assertTrue(all("INSERT INTO" in s for s, _ in out["also"]))
        self.assertTrue(any("ORDER BY sequence" in s for s, _ in db.asked))
        check_writes(self, out["also"])

    def test_existing_rows_keep_their_paths_and_get_updated_at(self):
        files = [{"id": "f1", "type": "preview", "path": "upload/x/old-preview.jpeg"},
                 {"id": "f2", "type": "thumbnail", "path": "upload/x/old-thumbnail.webp"}]
        out, written, _ = self.run_with(files)
        self.assertEqual(set(written), {"upload/x/old-preview.jpeg", "upload/x/old-thumbnail.webp"})
        self.assertEqual(out["also"], [('UPDATE "public"."asset_files" SET "updatedAt" = %s WHERE id = %s', [NOW, "f1"]),
                                       ('UPDATE "public"."asset_files" SET "updatedAt" = %s WHERE id = %s', [NOW, "f2"])])

    def test_a_gone_asset_fails(self):
        db = Db(('FROM "public"."assets"', []))
        out = GT.run({"id": "t", "assetId": A1}, db)
        self.assertEqual(out["columns"]["status"], "failed")
        self.assertIn("gone", out["columns"]["failedReason"])


class Faces(unittest.TestCase):
    ASSET = {"id": A1, "userId": U1, "type": "IMAGE", "originalPath": f"upload/{U1}/original/phone/p.jpg"}

    def face(self, x, score=0.9, vec=None):
        return {"imageWidth": 100, "imageHeight": 80, "score": score, "embedding": vec or emb(1),
                "boundingBox": {"x1": x, "y1": 10.4, "x2": x + 20.6, "y2": 40}}

    def db(self, people=(), known=(), open_=(), have_boxes=()):
        return Db(('FROM "public"."assets" WHERE', [self.ASSET]),
                  ('"boundingBoxX1", "boundingBoxY1"', list(have_boxes)),
                  ('FROM "public"."people" WHERE "ownerId"', [{"id": p} for p in people]),
                  ('f."personId" = ANY', list(known)),
                  ('f."personId" IS NULL', list(open_)))

    def test_detect_adds_the_faces_and_gives_a_known_person(self):
        db = self.db(people=["p1"], known=[{"id": "k1", "assetId": "a0", "personId": "p1", "embedding": raw(emb(1))}],
                     have_boxes=[{"boundingBoxX1": 50, "boundingBoxY1": 10, "boundingBoxX2": 71, "boundingBoxY2": 40}])
        answer = [self.face(5), self.face(50), self.face(30, score=0.5)]  # new; a box the asset has; too low a score
        with mock.patch.object(_release, "predict", return_value=answer) as predict:
            out = DF.run({"id": "t", "assetId": A1, "name": "detect-faces"}, db)
        self.assertEqual(predict.call_args.args, (DF.MODEL, self.ASSET["originalPath"]))
        ins, upd = out["also"]
        self.assertIn('INSERT INTO "public"."asset_faces"', ins[0])
        self.assertNotIn("updatedAt", ins[0])
        self.assertEqual(ins[1][2:8], [100, 80, 5, 10, 26, 40])
        self.assertEqual(upd[1], ["p1", ins[1][0]])
        check_writes(self, out["also"])

    def test_a_video_sends_its_frame_and_removes_it(self):
        video = dict(self.ASSET, type="VIDEO")
        db = Db(('FROM "public"."assets" WHERE', [video]), ('"boundingBoxX1", "boundingBoxY1"', []),
                ('FROM "public"."people"', []), ('f."personId" IS NULL', []))
        with mock.patch.object(_release, "read_file", return_value=b"v"), \
                mock.patch.object(_media, "video_frame", return_value="F") as frame, \
                mock.patch.object(_media, "jpeg", return_value=b"J"), \
                mock.patch.object(_release, "write_file") as write, \
                mock.patch.object(_release, "remove_file") as remove, \
                mock.patch.object(_release, "predict", return_value=[]) as predict:
            out = DF.run({"id": "t", "assetId": A1}, db)
        self.assertEqual(out["columns"]["status"], "completed")
        frame.assert_called_once()
        sent = predict.call_args.args[1]
        self.assertEqual(write.call_args.args[0], sent)
        remove.assert_called_once_with(sent)

    def test_three_alike_unassigned_faces_make_a_person_of_the_owner(self):
        open_ = [{"id": "o1", "assetId": "a2", "personId": None, "embedding": raw(emb(0, 1))},
                 {"id": "o2", "assetId": "a3", "personId": None, "embedding": raw(emb(0.1, 1))},
                 {"id": "far", "assetId": "a4", "personId": None, "embedding": raw(emb(1))}]
        db = self.db(open_=open_)
        with mock.patch.object(_release, "predict", return_value=[self.face(5, vec=emb(0, 1, 0.05))]):
            out = DF.run({"id": "t", "assetId": A1}, db)
        ins_face, person, *updates = out["also"]
        self.assertIn('INSERT INTO "public"."people" (id, "ownerId", name)', person[0])
        self.assertEqual(person[1][1:], [U1, ""])
        self.assertEqual([u[1][1] for u in updates], [ins_face[1][0], "o1", "o2"])  # the new face first
        self.assertTrue(all(u[1][0] == person[1][0] for u in updates))
        check_writes(self, out["also"])

    def test_recognize_gives_the_assets_open_faces_and_keeps_two_alone(self):
        open_asset = [{"id": "f1", "assetId": A1, "personId": None, "embedding": raw(emb(1))}]
        db = Db(('SELECT "userId" FROM "public"."assets"', [{"userId": U1}]),
                ('FROM "public"."people" WHERE "ownerId"', []),
                ('f."assetId" = %s', open_asset),
                ('a."userId"::text = %s', open_asset + [{"id": "f2", "assetId": "a2", "personId": None,
                                                          "embedding": raw(emb(1, 0.1))}]))
        out = RF.run({"id": "t", "assetId": A1, "name": "recognize-faces"}, db)
        self.assertEqual(out, {"columns": {"status": "completed", "attemptsMade": 1, "failedReason": None}, "also": []})

    def test_recognize_matches_a_shared_person_within_half(self):
        db = Db(('SELECT "userId" FROM "public"."assets"', [{"userId": U1}]),
                ('FROM "public"."people" WHERE "ownerId"', [{"id": "shared"}]),
                ('f."personId" = ANY', [{"id": "k", "assetId": "b", "personId": "shared", "embedding": raw(emb(1, 1))}]),
                ('f."assetId" = %s', [{"id": "f1", "assetId": A1, "personId": None, "embedding": raw(emb(1, 0.2))}]),
                ('a."userId"::text = %s', []))
        out = RF.run({"id": "t", "assetId": A1}, db)
        self.assertEqual(out["also"], [('UPDATE "public"."asset_faces" SET "personId" = %s WHERE id = %s AND '
                                        '"personId" IS NULL', ["shared", "f1"])])
        self.assertIn("person_shares", next(s for s, _ in db.asked if '"people"' in s))

    def test_a_gone_asset_has_nothing_to_recognize(self):
        out = RF.run({"id": "t", "assetId": A1}, Db(('SELECT "userId"', [])))
        self.assertEqual(out["columns"]["status"], "completed")


class PersonThumbnail(unittest.TestCase):
    def test_the_crop_goes_to_the_specs_path(self):
        face = {"id": "fa", "assetId": A1, "imageWidth": 100, "imageHeight": 80, "boundingBoxX1": 10,
                "boundingBoxY1": 10, "boundingBoxX2": 30, "boundingBoxY2": 40}
        db = Db(('FROM "public"."people"', [{"id": "p1", "ownerId": U1, "faceAssetId": "fa"}]),
                ('FROM "public"."asset_faces"', [face]),
                ('FROM "public"."assets"', [{"id": A1, "userId": U1, "type": "IMAGE", "originalPath": "upload/o.jpg"}]),
                ('FROM "public"."asset_files"', [{"id": "f", "type": "preview", "path": "upload/pre.jpeg"}]))
        with mock.patch.object(_release, "read_file", return_value=b"x") as read, \
                mock.patch.object(_media, "image_of", return_value="IMG"), \
                mock.patch.object(_media, "face_square", return_value=b"SQ") as square, \
                mock.patch.object(_release, "write_file") as write:
            out = PT.run({"id": "t", "personId": "p1", "name": "generate-person-thumbnail"}, db)
        read.assert_called_once_with("upload/pre.jpeg")
        self.assertEqual(square.call_args.args[2], 250)
        path = f"upload/{U1}/thumbs/people/p1.jpeg"
        write.assert_called_once_with(path, b"SQ")
        self.assertEqual(out["also"], [('UPDATE "public"."people" SET "thumbnailPath" = %s WHERE id = %s', [path, "p1"])])

    def test_a_gone_person_or_face_fails(self):
        for db in (Db(('FROM "public"."people"', [])),
                   Db(('FROM "public"."people"', [{"id": "p1", "ownerId": U1, "faceAssetId": None}])),
                   Db(('FROM "public"."people"', [{"id": "p1", "ownerId": U1, "faceAssetId": "x"}]),
                      ('FROM "public"."asset_faces"', []))):
            out = PT.run({"id": "t", "personId": "p1"}, db)
            self.assertEqual(out["columns"]["status"], "failed")

    def test_the_square_box_is_square_and_inside(self):
        face = {"imageWidth": 100, "imageHeight": 80, "boundingBoxX1": 10, "boundingBoxY1": 10, "boundingBoxX2": 30,
                "boundingBoxY2": 40}
        x1, y1, x2, y2 = _media.square_box(200, 160, face)  # the image twice the size the box was measured on
        self.assertEqual(x2 - x1, y2 - y1)
        self.assertTrue(0 <= x1 and 0 <= y1 and x2 <= 200 and y2 <= 160)
        self.assertTrue(x1 <= 20 and y1 <= 20 and x2 >= 60 and y2 >= 80)


class ScanLibrary(unittest.TestCase):
    LIB = {"id": "L1", "ownerId": U1, "importPaths": ["/mnt/photos/"], "exclusionPatterns": ["**/@eaDir/**"]}

    def test_new_files_gone_files_and_back_files(self):
        listing = ("1700000000.5\t1234\t/mnt/photos/a.jpg\n1700000001\t99\t/mnt/photos/@eaDir/x.jpg\n"
                   "1700000002\t5\t/mnt/photos/notes.txt\n1700000003\t7\t/mnt/photos/back.mp4\n"
                   "1700000004\t8\t/mnt/photos/elsewhere.png\n")
        have = [{"id": "g", "originalPath": "/mnt/photos/gone.jpg", "deletedAt": None},
                {"id": "b", "originalPath": "/mnt/photos/back.mp4", "deletedAt": NOW}]
        db = Db(("FROM \"public\".\"libraries\"", [self.LIB]),
                ('WHERE "libraryId" = %s', have),
                ('"deviceId" = %s', [{"deviceAssetId": "/mnt/photos/elsewhere.png"}]))

        def container(args, timeout=None):
            if "sha1sum" in args[2]:
                return b"".join(f"{'a' * 40}  {p}\n".encode() for p in args[4:])
            self.assertEqual(args[4:], ["/mnt/photos"])
            return listing.encode()
        with mock.patch.object(_release, "_in_container", side_effect=container):
            out = SL.run({"id": "t", "name": "scan-library", "userId": U1, "libraryId": "L1"}, db)
        self.assertEqual(out["columns"]["status"], "completed")
        ins, back, gone, refreshed = out["also"]
        self.assertIn('"fileSizeInByte", "libraryId"', ins[0])
        self.assertEqual(ins[1], ["/mnt/photos/a.jpg", U1, "Library Import", "IMAGE", "/mnt/photos/a.jpg",
                                  "2023-11-14T22:13:20.000", "2023-11-14T22:13:20.000", "image/jpeg", "a" * 40, 1234,
                                  "L1"])
        self.assertEqual(gone, ('UPDATE "public"."assets" SET "deletedAt" = %s WHERE id::text = %s', [NOW, "g"]))
        self.assertEqual(back, ('UPDATE "public"."assets" SET "deletedAt" = NULL WHERE id::text = %s', ["b"]))
        self.assertIn('"refreshedAt" = %s', refreshed[0])
        check_writes(self, out["also"])

    def test_a_gone_library_fails(self):
        out = SL.run({"id": "t", "libraryId": "L9"}, Db(("FROM \"public\".\"libraries\"", [])))
        self.assertEqual(out["columns"]["status"], "failed")


class NotificationEmail(unittest.TestCase):
    ROW = {"id": "n1", "userId": U1, "type": "AlbumInvite", "data": {"albumId": "al1", "senderId": "s"},
           "emailStatus": "pending"}

    def db(self, prefs=(), email="u@example.invalid"):
        return Db(('"user_preferences"', lambda p: [{"value": v} for k, v in prefs if k == p[1]]),
                  ('FROM "public"."albums"', [{"albumName": "Trip", "name": "Ann", "email": "ann@example.invalid"}]),
                  ("SELECT email FROM", [{"email": email}] if email else []))

    def test_both_preferences_on_by_default_send_naming_the_album_and_owner(self):
        with mock.patch.object(_outside, "send", return_value=None) as send:
            out = MAIL.run(dict(self.ROW), self.db())
        self.assertEqual(out["columns"], {"emailStatus": "sent", "emailError": None})
        kind, message = send.call_args.args
        self.assertEqual((kind, message["to"]), ("email", "u@example.invalid"))
        self.assertIn("Trip", message["subject"])
        self.assertIn("Ann", message["subject"])

    def test_either_preference_off_skips(self):
        for key in ("emailNotifications.enabled", "emailNotifications.albumInvite"):
            with mock.patch.object(_outside, "send") as send:
                out = MAIL.run(dict(self.ROW), self.db(prefs=[(key, False)]))
            self.assertEqual(out["columns"]["emailStatus"], "skipped")
            send.assert_not_called()

    def test_no_address_is_permanent_and_the_last_failure_is_written(self):
        with self.assertRaises(W.Permanent):
            MAIL.run(dict(self.ROW), self.db(email=None))
        self.assertEqual(MAIL.failed("smtp refused", dict(self.ROW)), {"emailStatus": "failed",
                                                                         "emailError": "smtp refused"})
        self.assertIn('"emailStatus" = \'pending\'', MAIL.PENDING)


class Workflow(unittest.TestCase):
    ASSET = {"id": A1, "userId": U1, "type": "IMAGE", "originalPath": f"upload/{U1}/original/p/Screenshot_1.png",
             "isFavorite": False, "visibility": "timeline", "description": None, "rating": None,
             "fileCreatedAt": NOW, "timeZone": None}
    ROW = {"id": "r1", "workflowId": "w1", "assetId": A1, "status": "waiting"}

    def db(self, steps, exif=True, asset=True, owner=U1):
        return Db(("FROM \"public\".\"workflows\" WHERE id", [{"id": "w1", "ownerId": owner}]),
                  ("FROM \"public\".\"assets\" WHERE", [self.ASSET] if asset else []),
                  ('FROM "public"."exif"', [{"assetId": A1, "latitude": None, "longitude": None}] if exif else []),
                  ('FROM "public"."tags"', [{"id": "tg1"}, {"id": "tg2"}]),
                  ('FROM "public"."tag_assets"', [{"tagId": "tg1"}]),
                  ('"workflow_steps"', [{"id": f"s{i}", "config": c, "method": m,
                                         "kind": "filter" if m.startswith("filter") else "action"}
                                        for i, (m, c) in enumerate(steps)]))

    def test_a_filter_that_says_no_stops_the_run_there(self):
        out = RW.run(dict(self.ROW), self.db([("filterFileName", {"pattern": "IMG_*"}), ("actionHide", {})]))
        self.assertEqual(out["columns"], {"status": "stopped", "stoppedAtStepId": "s0", "error": None,
                                          "finishedAt": NOW})
        self.assertEqual(out["also"], [])

    def test_actions_write_as_the_app_and_a_workflows_tags_start_no_run(self):
        steps = [("filterFileName", {"pattern": "screenshot*"}), ("filterTag", {"tagId": "tg1"}), ("actionHide", {}),
                 ("actionSetRating", {"rating": 4}), ("actionSetLocation", {"latitude": 37.5, "longitude": 127}),
                 ("actionSetDateTime", {"dateTime": "2026-07-01T10:00:00+09:00", "timeZone": "Asia/Seoul"}),
                 ("actionAddTag", {"tagId": "tg2"}), ("actionAddTag", {"tagId": "tg1"})]
        out = RW.run(dict(self.ROW), self.db(steps))
        self.assertEqual(out["columns"]["status"], "completed")
        sqls = [s for s, _ in out["also"]]
        assets, exif = out["also"][0], out["also"][1]
        self.assertIn('"visibility" = %s, "rating" = %s, "fileCreatedAt" = %s::timestamptz, "timeZone" = %s', assets[0])
        self.assertEqual(assets[1], ["hidden", 4, "2026-07-01T01:00:00+00:00", "Asia/Seoul", A1])
        self.assertEqual(exif[1], [37.5, 127.0, A1])
        self.assertEqual(sum("INSERT INTO \"public\".\"tag_assets\"" in s for s in sqls), 1)  # tg1 is on it already
        self.assertIn("set_config('immich.writer', 'run_workflow'", sqls[2])
        self.assertIn("r.xmin = (txid_current() %% 4294967296)", sqls[4])
        check_writes(self, out["also"])

    def test_a_refused_value_or_unknown_method_fails_the_run_keeping_earlier_steps(self):
        out = RW.run(dict(self.ROW), self.db([("actionFavorite", {}), ("actionSetRating", {"rating": 7})]))
        self.assertEqual(out["columns"]["status"], "failed")
        self.assertIsNone(out["columns"]["stoppedAtStepId"])
        self.assertIn("rating 7", out["columns"]["error"])
        self.assertEqual(out["also"][0][1], [True, A1])
        out = RW.run(dict(self.ROW), self.db([("actionMakeCoffee", {})]))
        self.assertEqual(out["columns"]["status"], "failed")
        out = RW.run(dict(self.ROW), self.db([("actionSetLocation", {"latitude": 1, "longitude": 2})], exif=False))
        self.assertIn("no metadata row", out["columns"]["error"])
        out = RW.run(dict(self.ROW), self.db([("actionAddTag", {"tagId": "someone-elses"})]))
        self.assertEqual(out["columns"]["status"], "failed")

    def test_a_gone_or_foreign_asset_fails(self):
        for db in (self.db([], asset=False), self.db([], owner="other")):
            out = RW.run(dict(self.ROW), db)
            self.assertEqual(out["columns"]["status"], "failed")
        self.assertEqual(RW.failed("boom", dict(self.ROW), self.db([]))["status"], "failed")

    def test_the_server_plugin_holds_the_methods_this_body_carries_out(self):
        names = {m["name"]: m["kind"] for m in _core_plugin.METHODS}
        self.assertEqual(set(names), set(RW.METHODS))
        for name in ("filterFileName", "actionHide", "actionFavorite", "actionSetDateTime", "actionSetLocation",
                     "actionSetDescription", "actionSetRating"):
            self.assertIn(name, names)
        self.assertEqual({n for n, k in names.items() if k == "filter"}, {"filterFileName", "filterTag"})
        sql = _core_plugin.install_sql()
        for table in ("plugins", "plugin_methods"):
            cols = re.search(rf"INSERT INTO public\.{table} \(([^)]*)\)", sql).group(1)
            used = {c.strip().strip('"') for c in cols.split(",")}
            self.assertTrue(used <= {c.name for c in SCHEMA.table(table).columns}, table)
        self.assertNotIn("plugin_templates", sql)


try:
    import PIL  # noqa: F401
except ImportError:
    PIL = None


@unittest.skipUnless(PIL, "needs Pillow (casablanca's Anaconda has it; locally: uv run --with pillow)")
class Images(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image = Image
        self.img = Image.new("RGB", (400, 300), (10, 20, 30))

    def size(self, data):
        import io
        with self.Image.open(io.BytesIO(data)) as im:
            return im.size, im.format

    def test_preview_and_thumbnail_sizes(self):
        big = self.Image.new("RGB", (3000, 2000))
        self.assertEqual(self.size(_media.jpeg(big, 1440)), ((1440, 960), "JPEG"))  # longest side
        self.assertEqual(self.size(_media.webp(big, 250)), ((375, 250), "WEBP"))  # short side

    def test_edits_in_order(self):
        out = _media.edited(self.img, [{"action": "crop", "parameters": {"x": 0, "y": 0, "width": 200, "height": 100}},
                                       {"action": "rotate", "parameters": '{"angle": 90}'},
                                       {"action": "mirror", "parameters": {"axis": "vertical"}}])
        self.assertEqual(out.size, (100, 200))

    def test_the_person_picture_is_250_square(self):
        face = {"imageWidth": 200, "imageHeight": 150, "boundingBoxX1": 20, "boundingBoxY1": 30, "boundingBoxX2": 60,
                "boundingBoxY2": 100}
        self.assertEqual(self.size(_media.face_square(self.img, face)), ((250, 250), "JPEG"))


if __name__ == "__main__":
    unittest.main()
