import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("restore_grade_inputs", Path(__file__).resolve().parents[1] /
                                             "scripts/restore_grade_inputs.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RestoreInputs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dest, self.source = self.root / "merged", self.root / "old"
        self.grade = {"cid": "U1-001", "seed": 100, "verdict": "incorrect",
                      "paths": {"conversation": "U1-001/seed100/run.json"}}
        for folder in (self.dest, self.source):
            folder.mkdir()
            (folder / "grades.jsonl").write_text(json.dumps(self.grade) + "\n")
        self.run = self.source / "input/U1-001/seed100"
        self.run.mkdir(parents=True)
        for name in ("run.json", "record.json"):
            (self.run / name).write_text("{}")

    def test_restores_exact_source_and_keeps_provenance_on_repeat(self):
        self.assertEqual(module.restore(self.dest, [self.source])["restored_now"], 1)
        link = self.dest / "input/U1-001/seed100"
        self.assertEqual(link.resolve(), self.run.resolve())
        before = (self.dest / "restored_inputs.json").read_bytes()
        self.assertEqual(module.restore(self.dest, [self.source])["restored_now"], 0)
        self.assertEqual((self.dest / "restored_inputs.json").read_bytes(), before)

    def test_rejects_different_grade_without_creating_links(self):
        (self.source / "grades.jsonl").write_text(json.dumps(self.grade | {"verdict": "correct"}))
        with self.assertRaises(ValueError):
            module.restore(self.dest, [self.source])
        self.assertFalse((self.dest / "input").exists())

    def test_rejects_unrecorded_source(self):
        (self.run / "record.json").unlink()
        with self.assertRaises(ValueError):
            module.restore(self.dest, [self.source])

    def test_keeps_incomplete_destination_untouched(self):
        link = self.dest / "input/U1-001/seed100"
        link.mkdir(parents=True)
        with self.assertRaises(ValueError):
            module.restore(self.dest, [self.source])
        self.assertTrue(link.is_dir())


if __name__ == "__main__":
    unittest.main()