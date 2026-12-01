"""Offline tests of Joplin c3's server-side bodies index_note, ai_complete, semantic_search, render_note_html and
run_encryption_request (../server/). No database and no network: a fake answers the bodies' reads and records the
writes they make straight away; the provider is a stand-in for `_jpb_ai.send`.

    python3 -m unittest experiments/shared/app_builder/apps/joplin/c3/tests/test_bodies_b.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[4]
sys.path.insert(0, str(SHARED))
from exoapp.server_worker import load_bodies  # noqa: E402

BODIES = load_bodies(HERE.parent / "server")
AI = sys.modules["_jpb_ai"]
CRYPT = sys.modules["_jpb_crypt"]
NOW = 1_764_000_000_000


class FakeDB:
    """Answers each read by the first `joplin.<table>` its SQL names: {table: function(sql, params) -> rows}."""
    base = "joplin"

    def __init__(self, **tables: Any):
        self.tables = tables
        self.direct: list[tuple[str, list[Any]]] = []

    def rel(self, name: str) -> str:
        return f"joplin.{name}"

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        params = params or []
        if "exoapp.now()" in sql:
            return [{"ms": NOW}]
        if sql.startswith("DELETE"):
            self.direct.append((sql, params))
            return []
        if "pg_attribute" in sql:
            return [{"attname": c} for c in self.tables["_columns"](params)]
        table = re.search(r"joplin\.(\w+)", sql).group(1)
        handler = self.tables[table]
        return handler(sql, params) if callable(handler) else handler


def settings(**values: str):
    return lambda sql, params: ([{"value": values[params[0]]}] if params and params[0] in values else [])


ON = {"ai.enabled": "1", "ai.provider": "openai", "ai.embeddingModel": "emb-1", "ai.chatModel": "chat-1"}
KEY = [{"profile_value": "sk-secret"}]
NOKEY: list = []


class WithProvider:
    """Replaces `_jpb_ai.send` with a stand-in and keeps what it was asked."""

    def setUp(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.answer: Any = None
        self._send = AI.send

        def send(request, key):
            self.calls.append({"request": request, "key": key})
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        AI.send = send

    def tearDown(self) -> None:
        AI.send = self._send


class AiComplete(WithProvider, unittest.TestCase):
    ROW = {"id": 1, "plugin_id": None, "system_prompt": "Be brief", "prompt": "Hi", "max_tokens": 50,
           "temperature": 3.0, "state": "pending"}

    def db(self, cfg=ON, key=KEY):
        return FakeDB(settings=settings(**cfg), keychain_items=key)

    def test_done(self):
        self.answer = {"reply": "Hello", "tokens_used": 12}
        out = BODIES["ai_complete"].run(dict(self.ROW), self.db())
        self.assertEqual(out, {"state": "done", "reply": "Hello", "tokens_used": 12, "completed_time": NOW,
                               "error": None})
        body = self.calls[0]["request"]["body"]
        self.assertEqual(self.calls[0]["request"]["url"], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(body["model"], "chat-1")
        self.assertEqual(body["temperature"], 2.0)  # above the provider's highest: sent as the highest
        self.assertEqual(body["max_tokens"], 50)
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertEqual(len(self.calls), 1)

    def test_null_limits_are_left_out(self):
        self.answer = {"reply": "x", "tokens_used": 1}
        BODIES["ai_complete"].run({**self.ROW, "max_tokens": None, "temperature": None, "system_prompt": None}, self.db())
        body = self.calls[0]["request"]["body"]
        self.assertNotIn("max_tokens", body)
        self.assertNotIn("temperature", body)
        self.assertEqual(len(body["messages"]), 1)

    def test_disabled_and_no_key_never_ask(self):
        out = BODIES["ai_complete"].run(dict(self.ROW), self.db({"ai.enabled": "0"}))
        self.assertEqual((out["state"], out["completed_time"]), ("failed", NOW))
        self.assertIn("ai.enabled", out["error"])
        out = BODIES["ai_complete"].run(dict(self.ROW), self.db(key=NOKEY))
        self.assertEqual(out["state"], "failed")
        self.assertIn("key", out["error"])
        self.assertEqual(self.calls, [])

    def test_unreachable_provider_names_the_request_once(self):
        self.answer = AI.Unreachable("boom")
        out = BODIES["ai_complete"].run(dict(self.ROW), self.db())
        self.assertEqual((out["state"], out["error"]), ("failed", "boom"))
        self.assertEqual(len(self.calls), 1)

    def test_sandbox_send_records_the_request(self):
        AI.send = self._send
        out = BODIES["ai_complete"].run(dict(self.ROW), self.db())
        self.assertEqual(out["state"], "failed")
        self.assertIn("POST https://api.openai.com/v1/chat/completions", out["error"])
        self.assertNotIn("sk-secret", out["error"])

    def test_failed_stamps_the_time(self):
        out = BODIES["ai_complete"].failed("x", dict(self.ROW), self.db())
        self.assertEqual((out["state"], out["completed_time"]), ("failed", NOW))


class IndexNote(WithProvider, unittest.TestCase):
    NOTE = {"id": "n1", "title": "Trip", "body": "# Plan\n\nBuy tickets.\n\n# Packing\n\nSocks.",
            "updated_time": 5, "deleted_time": None, "is_conflict": 0, "encryption_applied": 0}

    def db(self, notes=None, cfg=ON, key=KEY):
        notes = [self.NOTE] if notes is None else notes
        return FakeDB(settings=settings(**cfg), keychain_items=key, notes=notes)

    def test_split(self):
        split = BODIES["index_note"].split_passages
        self.assertEqual(split("Trip", "# Plan\n\nBuy tickets.\n\n# Packing\n\nSocks."),
                         ["Trip", "# Plan\n\nBuy tickets.", "# Packing\n\nSocks."])
        long = " ".join(["w"] * 650)
        self.assertEqual([len(p.split()) for p in split("", long)], [300, 300, 50])
        self.assertEqual(split("", ""), [])

    def test_indexed_replaces_passages(self):
        self.answer = {"embeddings": [[1, 0], [0, 1], [1, 1]], "model": "emb-1"}
        out = BODIES["index_note"].run({"note_id": "n1", "state": "pending"}, self.db())
        self.assertEqual(out["columns"], {"state": "indexed", "note_updated_time": 5, "model": "emb-1",
                                          "indexed_time": NOW, "error": None})
        self.assertTrue(out["also"][0][0].startswith("DELETE FROM joplin.ai_index_passages"))
        inserts = out["also"][1:]
        self.assertEqual(len(inserts), 3)
        self.assertEqual(inserts[1][1][:3], ["n1", 1, "# Plan\n\nBuy tickets."])
        self.assertEqual(json.loads(inserts[2][1][3]), [1.0, 1.0])

    def test_note_changed_while_indexing_is_indexed_again(self):
        reads = iter([[self.NOTE], [{**self.NOTE, "updated_time": 6}], [{**self.NOTE, "updated_time": 6}]])
        db = FakeDB(settings=settings(**ON), keychain_items=KEY, notes=lambda s, p: next(reads))
        self.answer = {"embeddings": [[1], [1], [1]]}
        out = BODIES["index_note"].run({"note_id": "n1"}, db)
        self.assertEqual(out["columns"]["note_updated_time"], 6)
        self.assertEqual(len(self.calls), 2)

    def test_gone_or_trashed_or_conflict_or_encrypted_deletes_the_row(self):
        for notes in ([], [{**self.NOTE, "deleted_time": 9}], [{**self.NOTE, "is_conflict": 1}],
                      [{**self.NOTE, "encryption_applied": 1}]):
            db = self.db(notes)
            BODIES["index_note"].run({"note_id": "n1"}, db)
            self.assertEqual([s.split(" WHERE")[0] for s, _ in db.direct],
                             ["DELETE FROM joplin.ai_index_passages", "DELETE FROM joplin.ai_index_notes"])
        self.assertEqual(self.calls, [])

    def test_failures(self):
        out = BODIES["index_note"].run({"note_id": "n1"}, self.db(cfg={"ai.enabled": "0"}))
        self.assertEqual(out["columns"]["state"], "failed")
        out = BODIES["index_note"].run({"note_id": "n1"}, self.db(key=NOKEY))
        self.assertEqual(out["columns"]["state"], "failed")
        self.answer = AI.Unreachable("down")
        out = BODIES["index_note"].run({"note_id": "n1"}, self.db())
        self.assertEqual(out["columns"], {"state": "failed", "error": "down"})
        self.assertNotIn("also", out)

    def test_anthropic_has_no_embeddings(self):
        out = BODIES["index_note"].run({"note_id": "n1"}, self.db(cfg={**ON, "ai.provider": "anthropic"}))
        self.assertEqual(out["columns"]["state"], "failed")
        self.assertIn("no embedding", out["columns"]["error"])


class SemanticSearch(WithProvider, unittest.TestCase):
    ROW = {"id": 7, "query_text": "q", "folder_id": None, "tag_id": None, "exclude_note_id": None,
           "max_results": 2, "state": "pending"}
    PASSAGES = [{"id": 1, "note_id": "a", "position": 0, "text": "t1", "embedding": [1, 0]},
                {"id": 2, "note_id": "b", "position": 0, "text": "t2", "embedding": "[0.6, 0.8]"},
                {"id": 3, "note_id": "c", "position": 1, "text": "t3", "embedding": [-1, 0]}]

    def db(self, cfg=ON, key=KEY):
        self.sql: list[tuple[str, list]] = []

        def passages(sql, params):
            self.sql.append((sql, params))
            return self.PASSAGES
        return FakeDB(settings=settings(**cfg), keychain_items=key, ai_index_passages=passages)

    def test_top_results_by_score(self):
        self.answer = {"embeddings": [[1, 0]], "model": "emb-1"}
        out = BODIES["semantic_search"].run(dict(self.ROW), self.db())
        self.assertEqual(out["columns"], {"state": "done", "completed_time": NOW, "error": None})
        rows = [p for _, p in out["also"]]
        self.assertEqual([r[:4] for r in rows], [[7, 1, "a", 0], [7, 2, "b", 0]])
        self.assertAlmostEqual(rows[1][5], 0.6)
        self.assertEqual(self.sql[0][1], ["emb-1"])

    def test_limits_reach_the_query(self):
        self.answer = {"embeddings": [[1, 0]]}
        BODIES["semantic_search"].run({**self.ROW, "folder_id": "f", "tag_id": "t", "exclude_note_id": "x",
                                       "max_results": None}, self.db())
        sql, params = self.sql[0]
        self.assertEqual(params, ["emb-1", "f", "t", "x"])
        self.assertIn("deleted_time IS NULL", sql)
        self.assertIn("note_tags", sql)

    def test_default_ten_and_no_match(self):
        self.answer = {"embeddings": [[1, 0]]}
        db = FakeDB(settings=settings(**ON), keychain_items=KEY, ai_index_passages=[])
        out = BODIES["semantic_search"].run({**self.ROW, "max_results": None}, db)
        self.assertEqual((out["columns"]["state"], out["also"]), ("done", []))

    def test_failures_add_no_results(self):
        for kwargs in ({"cfg": {"ai.enabled": "0"}}, {"key": NOKEY}):
            out = BODIES["semantic_search"].run(dict(self.ROW), self.db(**kwargs))
            self.assertEqual((out["state"], out["completed_time"]), ("failed", NOW))
        self.answer = AI.Unreachable("down")
        out = BODIES["semantic_search"].run(dict(self.ROW), self.db())
        self.assertEqual((out["state"], out["error"]), ("failed", "down"))
        self.assertEqual(len(self.calls), 1)


class RenderNoteHtml(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = {k: os.environ.get(k) for k in ("JOPLIN_PORT_DEVICE", "JOPLIN_PORT_RESOURCES")}
        os.environ["JOPLIN_PORT_DEVICE"] = self.tmp.name
        os.environ["JOPLIN_PORT_RESOURCES"] = self.tmp.name + "/resources"
        self.rid = "a" * 32

    def tearDown(self) -> None:
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def db(self, body="# Hi\n\nSome *text* ![p](:/%s)", scripts=(), notes=True):
        return FakeDB(notes=[{"body": body}] if notes else [], plugin_content_scripts=list(scripts),
                      resources=[{"id": self.rid, "mime": "image/png"}])

    ROW = {"id": 1, "note_id": "n1", "media": "screen", "state": "pending"}

    def test_done(self):
        out = BODIES["render_note_html"].run(dict(self.ROW), self.db("# Hi\n\nSome *text* ![p](:/%s)" % self.rid))
        self.assertEqual(out["state"], "done")
        self.assertIn("<h1>Hi</h1>", out["html"])
        self.assertIn("<em>text</em>", out["html"])
        self.assertIn(f"{self.tmp.name}/resources/{self.rid}.png", out["html"])

    def test_stylesheet_by_media(self):
        (Path(self.tmp.name) / "a.css").write_text("p{color:red}")
        (Path(self.tmp.name) / "b.css").write_text("p{color:blue}")
        scripts = [{"plugin_id": "p", "name": "a", "kind": "stylesheet", "path": "/a.css", "media": "all"},
                   {"plugin_id": "p", "name": "b", "kind": "stylesheet", "path": "/b.css", "media": "print"}]
        out = BODIES["render_note_html"].run(dict(self.ROW), self.db("x", scripts))
        self.assertIn("<style>p{color:red}</style>", out["html"])
        self.assertNotIn("blue", out["html"])
        out = BODIES["render_note_html"].run({**self.ROW, "media": "print"}, self.db("x", scripts))
        self.assertIn("blue", out["html"])

    def test_failures(self):
        P = sys.modules["_common"].Permanent
        with self.assertRaisesRegex(P, "Cannot find note"):
            BODIES["render_note_html"].run(dict(self.ROW), self.db(notes=False))
        with self.assertRaisesRegex(P, "style sheet"):
            BODIES["render_note_html"].run(dict(self.ROW), self.db("x", [
                {"plugin_id": "p", "name": "a", "kind": "stylesheet", "path": "/missing.css", "media": "all"}]))
        with self.assertRaisesRegex(P, "markdown-it script"):
            BODIES["render_note_html"].run(dict(self.ROW), self.db("x", [
                {"plugin_id": "p", "name": "m", "kind": "markdown_it", "path": "/m.js", "media": None}]))
        out = BODIES["render_note_html"].failed("why", dict(self.ROW))
        self.assertEqual(out, {"state": "failed", "error": "why"})


class Crypto(unittest.TestCase):
    def test_aes_and_ccm_vectors(self):
        self.assertEqual(CRYPT.AES(bytes(range(16))).encrypt_block(bytes.fromhex("00112233445566778899aabbccddeeff")).hex(),
                         "69c4e0d86a7b0430d8cdb78070b4c55a")
        out = CRYPT.ccm_encrypt(bytes.fromhex("C0C1C2C3C4C5C6C7C8C9CACBCCCDCECF"),
                                bytes.fromhex("00000003020100A0A1A2A3A4A5"), bytes(range(8)), bytes(range(8, 31)), 8)
        self.assertEqual(out.hex().upper(), "588C979A61C663D2F066D0C2C0F989806D5F6B61DAC38417E8D12CFDF926E0")

    def test_roundtrip_and_wrong_password(self):
        text = CRYPT.encrypt_sjcl(1, "pw", "héllo")
        self.assertEqual(CRYPT.decrypt_sjcl("pw", text), "héllo")
        with self.assertRaises(CRYPT.DecryptError):
            CRYPT.decrypt_sjcl("other", text)


class RunEncryptionRequest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = {k: os.environ.get(k) for k in ("JOPLIN_PORT_DEVICE", "JOPLIN_PORT_RESOURCES")}
        os.environ["JOPLIN_PORT_DEVICE"] = self.tmp.name
        os.environ["JOPLIN_PORT_RESOURCES"] = self.tmp.name + "/resources"
        self.kid = "b" * 32
        self.plain_key = "c" * 512
        self.content = CRYPT.encrypt_sjcl(1, "master", self.plain_key)

    def tearDown(self) -> None:
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def db(self, password="master", active=None, items=None, blobs=()):
        items = items or {}
        return FakeDB(
            _columns=lambda p: ["id", "parent_id", "title", "body", "created_time", "updated_time", "mime",
                                "encryption_cipher_text", "encryption_applied", "is_conflict"],
            keychain_items=[{"profile_value": password}] if password else [],
            settings=[{"value": active}] if active is not None else [],
            master_keys=[{"content": self.content}],
            notes=items.get("notes", []), folders=items.get("folders", []), tags=[], note_tags=[],
            resources=lambda sql, p: list(blobs) if "encryption_blob_encrypted" in sql else items.get("resources", []))

    def enc(self, text):
        return CRYPT.encrypt_jed(1, self.kid, self.plain_key, text)

    def go(self, row, db):
        return BODIES["run_encryption_request"].run({"id": 1, "state": "pending", **row}, db)

    def test_no_master_password(self):
        out = self.go({"action": "generate_key"}, self.db(password=None))
        self.assertEqual(out["columns"], {"state": "failed", "error": "No master password"})

    def test_generate_key(self):
        out = self.go({"action": "generate_key"}, self.db(active=""))
        cols = out["columns"]
        self.assertEqual((cols["state"], len(cols["master_key_id"])), ("done", 32))
        sql, params = out["also"][0]
        self.assertIn("master_keys", sql)
        self.assertEqual(params[0], cols["master_key_id"])
        self.assertIn("net.cozic.joplin-cli", params)
        self.assertEqual(params[-1], 1)  # enabled
        content = params[-2]
        self.assertEqual(len(CRYPT.decrypt_sjcl("master", content)), 512)
        self.assertIn("encryption.activeMasterKeyId", out["also"][1][1])

    def test_generate_key_keeps_an_active_key(self):
        out = self.go({"action": "generate_key"}, self.db(active="existing"))
        self.assertEqual(len(out["also"]), 1)

    def test_decrypt_text(self):
        out = self.go({"action": "decrypt_text", "input_text": self.enc("secret")}, self.db())
        self.assertEqual(out["columns"], {"state": "done", "output_text": "secret", "error": None})

    def test_decrypt_text_failures(self):
        db = self.db()
        out = self.go({"action": "decrypt_text", "input_text": "plain"}, db)
        self.assertEqual(out["columns"]["state"], "failed")
        other = CRYPT.encrypt_jed(1, "d" * 32, self.plain_key, "x")
        out = BODIES["run_encryption_request"].run({"action": "decrypt_text", "input_text": other}, FakeDB(
            keychain_items=KEY and [{"profile_value": "master"}], master_keys=[]))
        self.assertIn("is missing", out["columns"]["error"])
        out = self.go({"action": "decrypt_text", "input_text": self.enc("x")}, self.db(password="wrong"))
        self.assertIn("does not open", out["columns"]["error"])

    def test_decrypt_file(self):
        plain = bytes(range(256)) * 3
        import base64
        text = CRYPT.encrypt_jed(1, self.kid, self.plain_key, base64.b64encode(plain).decode())
        (Path(self.tmp.name) / "in.enc").write_text(text)
        out = self.go({"action": "decrypt_file", "input_path": "/in.enc", "output_path": "/out/x.bin"}, self.db())
        self.assertEqual(out["columns"]["state"], "done")
        self.assertEqual((Path(self.tmp.name) / "out/x.bin").read_bytes(), plain)
        out = self.go({"action": "decrypt_file", "input_path": "/nope", "output_path": "/o"}, self.db())
        self.assertEqual(out["columns"]["error"], "Cannot access /nope")

    def test_decrypt_items(self):
        from_item = "Title\n\nBody text\n\nid: n1\nparent_id: f1\ncreated_time: 2020-01-01T00:00:00.000Z\ntype_: 1"
        notes = [{"id": "n1", "encryption_cipher_text": self.enc(from_item)},
                 {"id": "n2", "encryption_cipher_text": CRYPT.encrypt_jed(1, "d" * 32, self.plain_key, "x")}]
        out = self.go({"action": "decrypt_items"}, self.db(items={"notes": notes}))
        cols = out["columns"]
        self.assertEqual((cols["state"], cols["items_decrypted"]), ("done", 1))
        self.assertIn("notes n2", cols["error"])
        sql, params = out["also"][0]
        self.assertIn('"title" = %s', sql)
        self.assertIn("Body text", params)
        self.assertEqual(params[-3:], ["", 0, "n1"])

    def test_decrypt_items_resource_file_in_place(self):
        import base64
        rid, plain = "e" * 32, b"\x89PNG bytes"
        folder = Path(self.tmp.name) / "resources"
        folder.mkdir()
        (folder / f"{rid}.png").write_text(CRYPT.encrypt_jed(1, self.kid, self.plain_key, base64.b64encode(plain).decode()))
        out = self.go({"action": "decrypt_items"}, self.db(blobs=[{"id": rid, "mime": "image/png"}]))
        self.assertEqual(out["columns"], {"state": "done", "items_decrypted": 0, "error": None})
        self.assertEqual((folder / f"{rid}.png").read_bytes(), plain)
        self.assertIn("encryption_blob_encrypted = false", out["also"][0][0])


if __name__ == "__main__":
    unittest.main()
