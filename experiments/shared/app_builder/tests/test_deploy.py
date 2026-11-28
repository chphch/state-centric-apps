"""What a deployment is named after (../deploy.py App): the app and its version together, so two releases of one app
are up side by side; the names are ones PostgreSQL, tmux and a Java package all take."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))
import deploy  # noqa: E402

APPS = HERE.parent / "apps"


class Names(unittest.TestCase):
    def test_a_deployment_is_named_after_the_app_and_its_version(self):
        self.assertEqual(deploy.deployment_name("wger", "2.0"), "wger_2_0")
        self.assertEqual(deploy.deployment_name("fireflyiii", "6.7.9-fmt"), "fireflyiii_6_7_9_fmt")
        self.assertEqual(deploy.deployment_name("listenbrainz", "v-2022-03-16.0"), "listenbrainz_v_2022_03_16_0")

    def test_two_releases_of_one_app_share_no_name_or_port(self):
        new, old = deploy.App(APPS / "wger" / "2.0" / "app.json"), deploy.App(APPS / "wger" / "1.0" / "app.json")
        for attr in ("db", "session", "package", "secrets", "container", "port", "db_port"):
            self.assertNotEqual(getattr(new, attr), getattr(old, attr), attr)
        self.assertEqual((new.db, new.session, new.package), ("wger_2_0_deploy", "ab-wger_2_0-server",
                                                              "dev.dataact.client.wger_2_0"))

    def test_every_apps_names_are_taken_as_they_are(self):
        for app_json in sorted(APPS.glob("**/app.json")):
            app = deploy.App(app_json)
            self.assertRegex(app.deployment, r"^[a-z][a-z0-9_]*$", app_json)  # PostgreSQL and a Java package part
            self.assertFalse(re.search(r"[.:]", app.session), app_json)  # tmux reads '.' and ':' as separators


class CodeFindings(unittest.TestCase):
    """What step 4's latest run sends back to step 3 (deploy.code_findings): its server- and device-code causes, from
    a story-built app's triage and a port's alike, with the functions step 4 named."""

    def setUp(self):
        import json  # noqa: PLC0415
        import tempfile  # noqa: PLC0415

        import runs  # noqa: PLC0415
        self.runs, self._root = runs, runs.ROOT
        self.tmp = Path(tempfile.mkdtemp())
        runs.ROOT = self.tmp
        step4 = self.tmp / "heart_ext" / "pg-1" / "step4"
        run = step4 / "20261127-180000-triage"
        run.mkdir(parents=True)
        (step4 / "latest").symlink_to(run.name)
        story = [{"id": "s1.c1", "story": "s1", "cause": "device_code", "why": "the rest stayed", "rules": [],
                  "code": [{"name": "rest_timer", "side": "device", "follows": "heart.rest", "text": "…"}]},
                 {"id": "s2.c1", "story": "s2", "cause": "translation", "why": "the trigger", "rules": ["sets.T1"]},
                 {"id": "s3.c1", "story": "s3", "cause": "agent", "why": "planned wrongly", "rules": []}]
        (run / "pg-1.story_triage.jsonl").write_text("".join(json.dumps(x) + "\n" for x in story), encoding="utf-8")
        twin = {"7": {"case": "7", "cause": "server_code", "why": "the message was not sent", "rules": []}}
        (run / "triage.json").write_text(json.dumps(twin), encoding="utf-8")

    def tearDown(self):
        import shutil  # noqa: PLC0415
        self.runs.ROOT = self._root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_server_and_device_causes_come_back_with_their_functions(self):
        found_in, found = deploy.code_findings("heart_ext", "pg-1")
        self.assertEqual(found_in, "20261127-180000-triage")
        self.assertEqual([(f["where"], f["side"], f["functions"]) for f in found],
                         [("s1.c1", "device", ["rest_timer"]), ("7", "server", [])])

    def test_no_step_4_run_sends_nothing(self):
        self.assertEqual(deploy.code_findings("heart_ext", "pg-2"), (None, []))


if __name__ == "__main__":
    unittest.main()
