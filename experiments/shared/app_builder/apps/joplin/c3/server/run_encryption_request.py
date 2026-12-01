"""`run_encryption_request` · server: follows joplin.encryption_requests (Joplin v0.10.65 EncryptionService and the
`e2ee` command).

A pending row reads the master password (profile_value of the keychain item `encryption.masterPassword`; one in the
device's password store is out of the server's reach) and fails with `No master password` when there is none.
- `generate_key`: 256 random bytes as hex, encrypted with the master password (SJCL, `_jpb_crypt`), added to
  master_keys (new id, source_application `net.cozic.joplin-cli`, enabled 1, both times now); the setting
  `encryption.activeMasterKeyId` is set to it when empty or missing; master_key_id written.
- `decrypt_items`: every row of notes, folders, tags, note_tags and resources whose encryption_applied is 1 is decrypted
  with the key its cipher text names; its columns come from the decrypted item text, encryption_cipher_text becomes ''
  and encryption_applied 0. Each resource file whose encryption_blob_encrypted is 1 is decrypted in place and the flag
  set to 0. Items whose key is missing or does not open are left as they are and named in error, one per line;
  items_decrypted counts the rows decrypted.
- `decrypt_text`: the decrypted input_text goes to output_text. `decrypt_file`: input_path decrypted to output_path.
The outcome is `done`, or `failed` with the error.
"""
from __future__ import annotations

import os
from typing import Any

import _jpb_crypt as crypt
from _common import device, failed as _failed, insert, new_id, now_ms, resources_dir
from _joplin_items import (ITEM_TABLES, resource_file_name, unserialize_item)

PENDING = "t.state = 'pending'"
SOURCE_APPLICATION = "net.cozic.joplin-cli"
BOOL_COLUMNS = {"encryption_blob_encrypted"}
NOT_COLUMNS = {"id", "type_", "encryption_cipher_text", "encryption_applied"}


def _fail(reason: str, **more: Any) -> dict[str, Any]:
    return {"columns": {"state": "failed", "error": reason[:2000], **more}}


def _master_password(db: Any) -> str | None:
    rows = db.query(f'SELECT stored_in, profile_value, value FROM {db.base}.keychain_items WHERE "key" = %s',
                    ["encryption.masterPassword"])
    value = rows[0]["profile_value"] if rows else None
    if rows and not value and rows[0].get("stored_in") is None:  # the device has not moved it yet: the row's own copy
        value = rows[0].get("value")
    return str(value) if value else None


class _Keys:
    """The master keys' plain texts, opened with the master password when first needed."""

    def __init__(self, db: Any, password: str):
        self.db, self.password, self.cache = db, password, {}

    def __call__(self, key_id: str) -> str | None:
        if key_id not in self.cache:
            rows = self.db.query(f"SELECT content FROM {self.db.base}.master_keys WHERE id = %s", [key_id])
            if not rows:
                self.cache[key_id] = None
            else:
                try:
                    self.cache[key_id] = crypt.decrypt_sjcl(self.password, rows[0]["content"])
                except crypt.DecryptError as e:
                    raise crypt.DecryptError(f"master key {key_id} does not open with the master password: {e}")
        return self.cache[key_id]


def _generate_key(row: dict[str, Any], db: Any, password: str) -> dict[str, Any]:
    key_id, now = new_id(), now_ms(db)
    plain = os.urandom(256).hex()
    content = crypt.encrypt_sjcl(crypt.DEFAULT_METHOD, password, plain)
    also = [insert(db, "master_keys", {"id": key_id, "created_time": now, "updated_time": now,
                                       "source_application": SOURCE_APPLICATION,
                                       "encryption_method": crypt.DEFAULT_METHOD, "content": content, "enabled": True})]
    active = db.query(f'SELECT value FROM {db.base}.settings WHERE "key" = %s', ["encryption.activeMasterKeyId"])
    if not active or not active[0]["value"]:
        also.append((f'INSERT INTO {db.base}.settings ("key", value) VALUES (%s, %s) '
                     f'ON CONFLICT ("key") DO UPDATE SET value = EXCLUDED.value',
                     ["encryption.activeMasterKeyId", key_id]))
    return {"columns": {"state": "done", "master_key_id": key_id, "error": None}, "also": also}


def _columns_of(db: Any, table: str) -> set[str]:
    rows = db.query("SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 "
                    "AND NOT attisdropped", [db.rel(table)])
    return {r["attname"] for r in rows}


def _decrypt_items(row: dict[str, Any], db: Any, keys: _Keys) -> dict[str, Any]:
    also: list[Any] = []
    problems: list[str] = []
    done = 0
    mimes: dict[str, str] = {}
    for _item_type, table in ITEM_TABLES:
        cols = _columns_of(db, table)
        rows = db.query(f"SELECT id, encryption_cipher_text FROM {db.base}.{table} WHERE encryption_applied = true "
                        "ORDER BY id")
        for r in rows:
            label = f"{table} {r['id']}"
            try:
                item = unserialize_item(crypt.decrypt_jed(r["encryption_cipher_text"] or "", keys))
            except crypt.DecryptError as e:
                problems.append(f"{label}: {e}")
                continue
            except (ValueError, KeyError) as e:
                problems.append(f"{label}: the decrypted text is not an item ({e})")
                continue
            values = {k: v for k, v in item.items() if k in cols and k not in NOT_COLUMNS}
            for k in values:  # boolean columns take a boolean, the item text writes 0 or 1
                if k in BOOL_COLUMNS:
                    values[k] = str(values[k]) in ("1", "True", "true")
            values.update({"encryption_cipher_text": "", "encryption_applied": False})
            setters = ", ".join(f'"{c}" = %s' for c in values)
            also.append((f"UPDATE {db.base}.{table} SET {setters} WHERE id = %s", [*values.values(), r["id"]]))
            done += 1
            if table == "resources":
                mimes[r["id"]] = str(item.get("mime") or "")
    for r in db.query(f"SELECT id, mime FROM {db.base}.resources WHERE encryption_blob_encrypted = true ORDER BY id"):
        mime = r["mime"] or mimes.get(r["id"], "")
        path = resources_dir() / resource_file_name(r["id"], mime)
        if not mime or not path.exists():
            problems.append(f"resources {r['id']}: its file is missing")
            continue
        try:
            data = path.read_bytes()
            if data.startswith(b"JED01"):
                path.write_bytes(crypt.decrypt_jed_bytes(data.decode("ascii"), keys))
        except (crypt.DecryptError, UnicodeDecodeError, ValueError) as e:
            problems.append(f"resources {r['id']}: {e}")
            continue
        also.append((f"UPDATE {db.base}.resources SET encryption_blob_encrypted = false WHERE id = %s", [r["id"]]))
    cols = {"state": "done", "items_decrypted": done, "error": "\n".join(problems) or None}
    return {"columns": cols, "also": also}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    password = _master_password(db)
    if password is None:
        return _fail("No master password")
    action = row["action"]
    keys = _Keys(db, password)
    try:
        if action == "generate_key":
            return _generate_key(row, db, password)
        if action == "decrypt_items":
            return _decrypt_items(row, db, keys)
        if action == "decrypt_text":
            text = crypt.decrypt_jed(row.get("input_text") or "", keys)
            return {"columns": {"state": "done", "output_text": text, "error": None}}
        if action == "decrypt_file":
            source = device(row["input_path"])
            if not source.exists():
                return _fail(f"Cannot access {row['input_path']}")
            data = crypt.decrypt_jed_bytes(source.read_text("ascii"), keys)
            target = device(row["output_path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return {"columns": {"state": "done", "error": None}}
    except crypt.DecryptError as e:
        return _fail(str(e))
    return _fail(f"Unknown action: {action}")


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
