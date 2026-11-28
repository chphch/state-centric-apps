"""Tests of Immich v1.105.1's server-side bodies (../1.105.1/server/) without a database: a stand-in `db` answers
each query by the first rule whose text the query holds, and records what was asked. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -p 'test_server_bodies_1105.py'
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "1.105.1" / "server"
SHARED = Path(__file__).resolve().parents[4]
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
from exoapp import server_worker  # noqa: E402

BODIES = server_worker.load_bodies(SERVER)
sys.path.insert(0, str(SERVER))
import _common  # noqa: E402

A1, A2, A3, STACK, OWNER, LIB = "a1", "a2", "a3", "s1", "u1", "l1"


class FakeDb:
    base = "public"

    def __init__(self, rules: list[tuple[str, list[dict]]]):
        self.rules, self.asked = rules, []

    def query(self, sql, params=None):
        self.asked.append((sql, params))
        for text, rows in self.rules:
            if text in sql:
                return rows
        return []


def job(name: str, **data) -> dict:
    return {"id": "j1", "name": name, "queueName": _common.JOBS_TO_QUEUE[name], "data": data, "ownerId": None,
            "status": "waiting", "error": None, "createdAt": None}


def queued(outcome: dict) -> list[tuple[str, dict]]:
    """The jobs an outcome adds: (name, data)."""
    return [(p[1], json.loads(p[3])) for s, p in outcome["also"] if s.startswith("INSERT INTO public.jobs")]


class Shape(unittest.TestCase):
    def test_every_body_takes_waiting_jobs_of_its_names_whose_queue_runs(self):
        self.assertEqual(sorted(BODIES), ["run_asset_deletion", "run_cleanup_jobs", "run_delete_files",
                                          "run_library_jobs", "run_notification_jobs", "run_sidecar_jobs",
                                          "run_user_jobs"])
        for name, body in BODIES.items():
            self.assertIn("t.status = 'waiting' AND t.name IN (", body.PENDING, name)
            self.assertIn('"isPaused"', body.PENDING, name)
            self.assertEqual(body.failed("boom", {}), {"status": "failed", "error": "boom"})

    def test_every_job_a_body_adds_has_its_queue(self):
        for path in SERVER.glob("run_*.py"):
            for word in path.read_text(encoding="utf-8").split('queue(db, "')[1:]:
                self.assertIn(word.split('"')[0], _common.JOBS_TO_QUEUE, path.name)


class Files(unittest.TestCase):
    def test_a_path_of_a_row_maps_into_the_media_folder_and_never_out_of_it(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["IMMICH_PORT_MEDIA"] = root
            try:
                relative, absolute = _common.on_disk("upload/x/a.jpg"), _common.on_disk("/usr/src/app/upload/x/a.jpg")
                self.assertEqual(relative, absolute)
                self.assertTrue(str(relative).startswith(str(Path(root).resolve())))
                self.assertIsNone(_common.on_disk(None))
                escaped = _common.on_disk("../../../../../../etc/passwd")
                self.assertTrue(escaped is None or str(escaped).startswith(str(Path(root).resolve())))
            finally:
                del os.environ["IMMICH_PORT_MEDIA"]


class AssetDeletion(unittest.TestCase):
    def asset(self, **over) -> dict:
        row = {"id": A1, "ownerId": OWNER, "stackId": STACK, "livePhotoVideoId": A3, "thumbnailPath": "t",
               "previewPath": "p", "encodedVideoPath": "", "sidecarPath": "s.xmp", "originalPath": "o.jpg",
               "library_type": "UPLOAD", "library_deleted": None, "size": 100}
        row.update(over)
        return row

    def test_a_primary_asset_of_three_hands_the_stack_on_and_its_rows_and_files_go(self):
        db = FakeDb([("FROM public.assets a JOIN", [self.asset()]), ('SELECT "primaryAssetId"', [{"primaryAssetId": A1}]),
                     ('WHERE "stackId"', [{"id": A1}, {"id": A2}, {"id": A3}])])
        out = BODIES["run_asset_deletion"].run(job("asset-deletion", id=A1), db)
        sqls = [s for s, _ in out["also"]]
        self.assertEqual(out["columns"], {"status": "done", "error": None})
        self.assertIn(('UPDATE public.asset_stack SET "primaryAssetId" = %s WHERE id = %s', [A2, STACK]), out["also"])
        self.assertLess(sqls.index('UPDATE public.asset_stack SET "primaryAssetId" = %s WHERE id = %s'),
                        sqls.index("DELETE FROM public.assets WHERE id = %s"))
        self.assertTrue(any(s.startswith("INSERT INTO public.audit") and p == [A1, OWNER] for s, p in out["also"]))
        self.assertIn(('UPDATE public.users SET "quotaUsageInBytes" = "quotaUsageInBytes" - %s WHERE id = %s',
                       [100, OWNER]), out["also"])
        self.assertEqual(queued(out), [("asset-deletion", {"id": A3}),
                                       ("delete-files", {"files": ["t", "p", "", "s.xmp", "o.jpg"]})])

    def test_a_stack_of_two_goes_and_a_deleted_library_keeps_the_originals(self):
        db = FakeDb([("FROM public.assets a JOIN", [self.asset(livePhotoVideoId=None, library_type="EXTERNAL",
                                                               library_deleted="2026-11-20")]),
                     ('SELECT "primaryAssetId"', [{"primaryAssetId": A1}]),
                     ('WHERE "stackId"', [{"id": A1}, {"id": A2}])])
        out = BODIES["run_asset_deletion"].run(job("asset-deletion", id=A1), db)
        self.assertIn(("DELETE FROM public.asset_stack WHERE id = %s", [STACK]), out["also"])
        self.assertFalse(any("quotaUsageInBytes" in s for s, _ in out["also"]))  # not an UPLOAD library
        self.assertEqual(queued(out), [("delete-files", {"files": ["t", "p", ""]})])

    def test_a_missing_asset_fails_the_job(self):
        with self.assertRaises(server_worker.Permanent):
            BODIES["run_asset_deletion"].run(job("asset-deletion", id=A1), FakeDb([]))


class Sidecar(unittest.TestCase):
    def test_a_write_makes_the_sidecar_beside_the_original_and_queues_what_follows(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["IMMICH_PORT_MEDIA"] = root
            try:
                db = FakeDb([('SELECT id, "originalPath"', [{"id": A1, "originalPath": "upload/u1/o.jpg",
                                                              "sidecarPath": None, "isVisible": True}])])
                out = BODIES["run_sidecar_jobs"].run(job("sidecar-write", id=A1, description="Beach"), db)
                written = (Path(root) / "usr/src/app/upload/u1/o.jpg.xmp").read_text(encoding="utf-8")
            finally:
                del os.environ["IMMICH_PORT_MEDIA"]
        self.assertIn("<dc:description>Beach</dc:description>", written)
        self.assertIn(('UPDATE public.assets SET "sidecarPath" = %s WHERE id = %s', ["upload/u1/o.jpg.xmp", A1]),
                      out["also"])
        self.assertEqual(queued(out), [("metadata-extraction", {"id": A1, "source": "sidecar-write"}),
                                       ("link-live-photos", {"id": A1, "description": "Beach"})])

    def test_a_sync_that_finds_no_sidecar_empties_it(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["IMMICH_PORT_MEDIA"] = root
            try:
                db = FakeDb([('SELECT id, "originalPath"', [{"id": A1, "originalPath": "upload/u1/o.jpg",
                                                              "sidecarPath": "upload/u1/o.jpg.xmp", "isVisible": True}])])
                out = BODIES["run_sidecar_jobs"].run(job("sidecar-sync", id=A1), db)
            finally:
                del os.environ["IMMICH_PORT_MEDIA"]
        self.assertIn(('UPDATE public.assets SET "sidecarPath" = %s WHERE id = %s', [None, A1]), out["also"])


class Users(unittest.TestCase):
    def test_a_forced_deletion_removes_albums_then_tags_then_the_user(self):
        db = FakeDb([("FROM public.system_config", []),
                     ('SELECT id, "storageLabel"', [{"id": OWNER, "storageLabel": None, "ready": False}])])
        out = BODIES["run_user_jobs"].run(job("user-deletion", id=OWNER, force=True), db)
        self.assertEqual([s.split(" WHERE")[0] for s, _ in out["also"]],
                         ["DELETE FROM public.albums", "DELETE FROM public.tag_asset", "DELETE FROM public.tags",
                          "DELETE FROM public.users"])

    def test_a_user_not_ready_without_force_is_skipped(self):
        db = FakeDb([("FROM public.system_config", []),
                     ('SELECT id, "storageLabel"', [{"id": OWNER, "storageLabel": None, "ready": False}])])
        self.assertEqual(BODIES["run_user_jobs"].run(job("user-deletion", id=OWNER), db)["also"], [])


class Libraries(unittest.TestCase):
    def test_a_library_is_deleted_once_no_asset_is_left(self):
        lib = [{"id": LIB, "type": "EXTERNAL", "ownerId": OWNER, "importPaths": [], "exclusionPatterns": [],
                "deletedAt": "2026-11-20"}]
        empty = BODIES["run_library_jobs"].run(job("library-delete", id=LIB),
                                               FakeDb([("FROM public.libraries", lib)]))
        self.assertEqual(empty["also"], [("DELETE FROM public.libraries WHERE id = %s", [LIB])])
        full = BODIES["run_library_jobs"].run(job("library-delete", id=LIB),
                                              FakeDb([("FROM public.libraries", lib),
                                                      ('FROM public.assets WHERE "libraryId"', [{"id": A1}])]))
        self.assertEqual(queued(full), [("asset-deletion", {"id": A1})])
        self.assertFalse(any(s.startswith("DELETE") for s, _ in full["also"]))

    def test_a_refresh_of_missing_import_paths_only_stamps_the_library(self):
        lib = [{"id": LIB, "type": "EXTERNAL", "ownerId": OWNER, "importPaths": ["/mnt/photos"],
                "exclusionPatterns": [], "deletedAt": None}]
        with tempfile.TemporaryDirectory() as root:
            os.environ["IMMICH_PORT_MEDIA"] = root
            try:
                out = BODIES["run_library_jobs"].run(job("library-refresh", id=LIB),
                                                     FakeDb([("FROM public.libraries", lib)]))
            finally:
                del os.environ["IMMICH_PORT_MEDIA"]
        self.assertEqual(out["also"], [('UPDATE public.libraries SET "refreshedAt" = exoapp.now() WHERE id = %s',
                                        [LIB])])


class Mail(unittest.TestCase):
    """notification-send-email: to the outside-service stand-in when the deployment names one, always into mail.log."""
    SMTP_ON = [("WHERE key = %s", [{"value": "true"}])]
    MAIL = dict(to="new@example.invalid", subject="Welcome to Immich", html="<p>Hi</p>", text="Hi")

    def send(self, configured: bool, call=None) -> tuple[dict, list[dict]]:
        from unittest import mock  # noqa: PLC0415
        body = BODIES["run_notification_jobs"]
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"EXOAPP_RUN_DIR": folder}), \
                mock.patch("exoapp.outside.configured", return_value=configured), \
                mock.patch("exoapp.outside.call", call or mock.Mock(return_value={"accepted": True})) as sent:
            out = body.run(job("notification-send-email", **self.MAIL), FakeDb(self.SMTP_ON))
            log = Path(folder) / "mail.log"
            lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
            self.calls = sent.call_args_list
        return out, lines

    def test_with_the_stand_in_the_mail_goes_to_it_and_into_the_log(self):
        out, lines = self.send(True)
        self.assertEqual(out["columns"]["status"], "done")
        self.assertEqual([(c.args, c.kwargs) for c in self.calls],
                         [(("email", "send"), {"to": "new@example.invalid", "subject": "Welcome to Immich",
                                               "text": "Hi"})])
        self.assertEqual([(x["to"], x["subject"], x["text"]) for x in lines],
                         [("new@example.invalid", "Welcome to Immich", "Hi")])

    def test_without_the_stand_in_nothing_is_called_and_the_log_keeps_it(self):
        out, lines = self.send(False)
        self.assertEqual(out["columns"]["status"], "done")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(lines), 1)

    def test_a_refused_mail_fails_the_attempt(self):
        from unittest import mock  # noqa: PLC0415
        from exoapp import outside  # noqa: PLC0415
        with self.assertRaises(outside.Refused):
            self.send(True, mock.Mock(side_effect=outside.Refused("550 mailbox unavailable")))


if __name__ == "__main__":
    unittest.main()
