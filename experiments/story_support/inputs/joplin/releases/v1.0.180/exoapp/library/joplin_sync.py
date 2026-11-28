"""Synchronisation of Joplin v1.0.180 with a sync target.

The remote side is outside the app state: a directory tree with one
``<id>.md`` file per synced item, ``.resource/<id>`` attachment files,
``.sync/version.txt`` and ``.lock/<clientId>_<ms>.lock`` files.

- ``FilesystemTarget`` and ``WebDavTarget`` (also used for Nextcloud) are the
  targets without a delta API; both use ``basic_delta``.
- ``SqliteStore`` reads and writes the stored tables of the joplin state
  schema in an SQLite database (optionally an attached schema ``joplin``),
  applying the side effects the app applies when sync writes (item changes,
  deleted items, sync records, resource files).
- ``synchronize`` runs one sync (upload, remote deletions, delta) and returns
  the new context to store in setting ``sync.<target>.context``.

Standard library only. Basis: ReactNativeClient/lib/synchronizer.js; lib/file-api.js;
lib/file-api-driver-local.js; lib/file-api-driver-webdav.js; lib/WebDavApi.js; lib/models/BaseItem.js;
lib/services/ResourceFetcher.js; lib/JoplinServerApi.ts.
"""

from __future__ import annotations

import base64
import bisect
import json
import math
import os
import shutil
import sqlite3
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import joplin_items as items
from joplin_crypto import serialize_for_sync, encrypt_file, MasterKeyNotLoadedError
from joplin_resources import resource_filename, FETCH_STATUS_IDLE, FETCH_STATUS_STARTED, FETCH_STATUS_DONE, FETCH_STATUS_ERROR

__all__ = [
    "SyncError", "FilesystemTarget", "WebDavTarget", "basic_delta", "check_lock",
    "check_sync_target_version", "SqliteStore", "synchronize", "download_resource",
    "nextcloud_api_base_url", "nextcloud_setup_sync_target", "nextcloud_share_note",
    "SYNC_ITEM_LOCATION_LOCAL", "SYNC_ITEM_LOCATION_REMOTE",
]

SYNC_ITEM_LOCATION_LOCAL = 1
SYNC_ITEM_LOCATION_REMOTE = 2
SOURCE_UNSPECIFIED = 1
SOURCE_SYNC = 2
SYNC_TARGET_IDS = [2, 3, 4, 5, 6, 7]  # Setting.enumOptionValues('sync.target')
_SYNC_CLASS_ORDER = [items.TYPE_NOTE, items.TYPE_FOLDER, items.TYPE_RESOURCE, items.TYPE_TAG,
                     items.TYPE_NOTE_TAG, items.TYPE_MASTER_KEY, items.TYPE_REVISION]


class SyncError(Exception):
    """An error with the app's code (``failSafe``, ``processingPathTwice``,
    ``rejectedByTarget``, ``fileNotFound``, ``unknownItemType``, ``alreadyStarted``, HTTP status...)."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Basic delta
# ---------------------------------------------------------------------------

def basic_delta(stats, synced_item_ids: list, context, wipe_out_fail_safe: bool, now: int | None = None) -> dict:
    """One page of remote changes for targets without a delta API.

    ``stats`` (list of ``{"path", "updated_time", "isDir"}`` for the root, or
    a callable returning it) is used only when the context has no
    ``statsCache``. Up to 50 files changed since ``context["timestamp"]``
    (files exactly at it are skipped when listed in ``filesAtTimestamp``),
    then — once per pass — every synced local id missing remotely as
    ``{"path": "<id>.md", "isDeleted": True}``. Raises SyncError("failSafe")
    when the fail-safe is on and 90 % or more of the synced items would be
    deleted. Returns ``{"hasMore", "context", "items"}``.

    Basis: ReactNativeClient/lib/file-api.js#basicDelta; file-api.js#basicDeltaContextFromOptions_.
    """
    output_limit = 50
    ctx = {"timestamp": 0, "filesAtTimestamp": [], "statsCache": None, "statIdsCache": None, "deletedItemsProcessed": False}
    if context:
        ts = context.get("timestamp")
        ctx["timestamp"] = ts if isinstance(ts, (int, float)) and not isinstance(ts, bool) else 0
        ctx["filesAtTimestamp"] = list(context.get("filesAtTimestamp") or []) if isinstance(context.get("filesAtTimestamp"), list) else []
        ctx["statsCache"] = context.get("statsCache") or None
        ctx["statIdsCache"] = context.get("statIdsCache") or None
        ctx["deletedItemsProcessed"] = context.get("deletedItemsProcessed", False)
    new = dict(ctx)
    new["filesAtTimestamp"] = list(ctx["filesAtTimestamp"])
    if new["statsCache"] is None:
        st = stats() if callable(stats) else stats
        new["statsCache"] = sorted(st, key=lambda s: s["updated_time"])
        new["statIdsCache"] = sorted(items.path_to_id(s["path"]) for s in new["statsCache"] if items.is_system_path(s["path"]))
    output = []
    for stat in new["statsCache"]:
        if stat.get("isDir"):
            continue
        if stat["updated_time"] < ctx["timestamp"]:
            continue
        if stat["updated_time"] == ctx["timestamp"] and stat["path"] in ctx["filesAtTimestamp"]:
            continue
        if stat["updated_time"] > new["timestamp"]:
            new["timestamp"] = stat["updated_time"]
            new["filesAtTimestamp"] = []
        new["filesAtTimestamp"].append(stat["path"])
        output.append(stat)
        if len(output) >= output_limit:
            break
    if not new["deletedItemsProcessed"]:
        ids_cache = new["statIdsCache"] or []
        deleted = []
        for item_id in synced_item_ids:
            i = bisect.bisect_left(ids_cache, item_id)
            if not (i < len(ids_cache) and ids_cache[i] == item_id):
                deleted.append({"path": items.system_path(item_id), "isDeleted": True})
        pct = len(deleted) / len(synced_item_ids) if synced_item_ids else 0
        if wipe_out_fail_safe and pct >= 0.90:
            raise SyncError("Fail-safe: Sync was interrupted because %d%% of the data (%d items) is about to be deleted. "
                            "To override this behaviour disable the fail-safe in the sync settings." % (round(pct * 100), len(deleted)), "failSafe")
        output.extend(deleted)
    new["deletedItemsProcessed"] = True
    has_more = len(output) >= output_limit
    if not has_more:
        new["statsCache"] = None
        new["statIdsCache"] = None
        del new["deletedItemsProcessed"]
    return {"hasMore": has_more, "context": new, "items": output}


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

class FilesystemTarget:
    """Sync target 2: a local directory (setting ``sync.2.path``).

    Basis: ReactNativeClient/lib/file-api-driver-local.js; ReactNativeClient/lib/fs-driver-node.js.
    """

    def __init__(self, base_dir: str):
        self.base_dir = base_dir

    def _full(self, path: str) -> str:
        return os.path.join(self.base_dir, path) if path else self.base_dir

    @staticmethod
    def _stat_of(full: str, path: str):
        st = os.stat(full)
        import stat as _st
        return {"path": path, "updated_time": st.st_mtime_ns // 1_000_000, "isDir": _st.S_ISDIR(st.st_mode)}

    def stat(self, path: str):
        full = self._full(path)
        if not os.path.exists(full):
            return None
        return self._stat_of(full, path)

    def get(self, path: str, target_file: str | None = None):
        full = self._full(path)
        try:
            if target_file:
                shutil.copyfile(full, target_file)
                return True
            with open(full, "r", encoding="utf-8", newline="") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def put(self, path: str, content: str | None = None, source_file: str | None = None) -> None:
        full = self._full(path)
        if source_file is not None:
            if not os.path.exists(source_file):
                raise SyncError("File not found: %s" % source_file, "fileNotFound")
            shutil.copyfile(source_file, full)
            return
        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(content or "")

    def delete(self, path: str) -> None:
        try:
            os.unlink(self._full(path))
        except FileNotFoundError:
            pass

    def mkdir(self, path: str) -> None:
        full = self._full(path)
        if not os.path.exists(full):
            os.makedirs(full)

    def list(self, path: str = "", include_hidden: bool = False) -> dict:
        full = self._full(path)
        out = []
        for name in os.listdir(full):
            if not include_hidden and name.startswith("."):
                continue
            out.append(self._stat_of(os.path.join(full, name), name))
        return {"items": out, "hasMore": False, "context": None}

    def delta(self, path: str, synced_item_ids: list, context, wipe_out_fail_safe: bool) -> dict:
        def stats():
            full = self._full(path)
            return [self._stat_of(os.path.join(full, n), n) for n in os.listdir(full)]
        return basic_delta(stats, synced_item_ids, context, wipe_out_fail_safe)


_DAV = "{DAV:}"


class WebDavTarget:
    """Sync targets 6 (WebDAV) and 5 (Nextcloud, through its WebDAV URL).

    Basis: ReactNativeClient/lib/file-api-driver-webdav.js; ReactNativeClient/lib/WebDavApi.js.
    """

    def __init__(self, base_url: str, username: str, password: str, ignore_tls_errors: bool = False):
        self.base_url = base_url.rstrip("/\\")
        self.username = username
        self.password = password
        self.context = ssl._create_unverified_context() if ignore_tls_errors else None
        parsed = urllib.parse.urlparse(self.base_url)
        self.relative_base_url = parsed.path + (("?" + parsed.query) if parsed.query else "")

    def _exec(self, method: str, path: str, body=None, headers=None, target_file=None, repeat: int = 3):
        url = self.base_url + "/" + path.lstrip("/") if path else self.base_url + "/"
        if path == "":
            url = self.base_url + "/" if method in ("PROPFIND", "MKCOL") else self.base_url
        hdrs = dict(headers or {})
        if self.username and self.password:
            token = base64.b64encode(("%s:%s" % (self.username, self.password)).encode("latin-1")).decode("ascii")
            hdrs["Authorization"] = "Basic " + token
        data = body.encode("utf-8") if isinstance(body, str) else body
        attempt = 0
        while True:
            req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
            try:
                with urllib.request.urlopen(req, context=self.context, timeout=120) as resp:
                    if target_file:
                        with open(target_file, "wb") as f:
                            shutil.copyfileobj(resp, f)
                        return True
                    return resp.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "replace") if e.fp else ""
                raise SyncError("%s %s: %s (%d)" % (method, path, text[:8192] or e.reason, e.code), e.code)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt >= repeat:
                    raise SyncError("%s %s: %s" % (method, path, e))
                attempt += 1
                time.sleep(1 + attempt * 3)

    def _propfind(self, path: str, depth: int):
        body = ('<?xml version="1.0" encoding="UTF-8"?><d:propfind xmlns:d="DAV:"><d:prop xmlns:oc="http://owncloud.org/ns">'
                "<d:getlastmodified/><d:resourcetype/></d:prop></d:propfind>")
        text = self._exec("PROPFIND", path, body, {"Depth": str(depth), "Content-Type": "text/xml"})
        return ET.fromstring(text)

    def _stat_from_response(self, resp, path: str):
        is_dir = resp.find(".//" + _DAV + "resourcetype/" + _DAV + "collection") is not None
        lm = resp.find(".//" + _DAV + "getlastmodified")
        lm_text = lm.text.strip() if lm is not None and lm.text else None
        if not lm_text and not is_dir:
            raise SyncError("Could not get lastModified date for resource: %s" % path)
        if lm_text:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(lm_text)
            updated = int(dt.timestamp() * 1000)
        else:
            updated = int(time.time() * 1000)
        return {"path": path, "updated_time": updated, "isDir": is_dir}

    def _href_to_relative(self, href: str) -> str:
        if href.startswith(self.base_url):
            out = href[len(self.base_url):]
        elif href.startswith(self.relative_base_url):
            out = href[len(self.relative_base_url):]
        else:
            raise SyncError("href %s not in baseUrl %s nor relativeBaseUrl %s" % (href, self.base_url, self.relative_base_url))
        return out.strip("/").rstrip("\\")

    def stat(self, path: str):
        try:
            root = self._propfind(path, 0)
        except SyncError as e:
            if e.code == 404:
                return None
            raise
        resp = root.find(_DAV + "response")
        return self._stat_from_response(resp, path)

    def list(self, path: str = "", include_hidden: bool = False) -> dict:
        p = path if path.endswith("/") else path + "/"
        root = self._propfind(p if path else "", 1)
        out = []
        for resp in root.findall(_DAV + "response"):
            href = resp.find(_DAV + "href").text or ""
            rel = self._href_to_relative(href)
            if path:
                prefix = path.strip("/") + "/"
                if rel.startswith(prefix):
                    rel = rel[len(prefix):]
                elif rel == path.strip("/"):
                    rel = ""
            if rel == "":
                continue
            if not include_hidden and rel.split("/")[-1].startswith("."):
                continue
            out.append(self._stat_from_response(resp, rel))
        return {"items": out, "hasMore": False, "context": None}

    def get(self, path: str, target_file: str | None = None):
        try:
            res = self._exec("GET", path, target_file=target_file)
        except SyncError as e:
            if e.code == 404:
                return None
            raise
        if res == "The specified file doesn't exist.":
            return None
        return res

    def put(self, path: str, content: str | None = None, source_file: str | None = None) -> None:
        if source_file is not None:
            if not os.path.exists(source_file):
                raise SyncError("File not found: %s" % source_file, "fileNotFound")
            with open(source_file, "rb") as f:
                data = f.read()
            self._exec("PUT", path, data)
        else:
            self._exec("PUT", path, content or "")

    def delete(self, path: str) -> None:
        try:
            self._exec("DELETE", path)
        except SyncError as e:
            if e.code != 404:
                raise

    def mkdir(self, path: str) -> None:
        try:
            self._exec("MKCOL", path if path.endswith("/") else path + "/")
        except SyncError as e:
            if e.code == 405:
                return
            if e.code == 409 and self.stat(path):
                return
            raise

    def delta(self, path: str, synced_item_ids: list, context, wipe_out_fail_safe: bool) -> dict:
        return basic_delta(lambda: self.list(path, include_hidden=True)["items"], synced_item_ids, context, wipe_out_fail_safe)


# ---------------------------------------------------------------------------
# Lock and version
# ---------------------------------------------------------------------------

def check_lock(api, client_id: str) -> None:
    """Refuse to sync when another client's lock file is in ``.lock`` (own
    locks are removed).

    Basis: ReactNativeClient/lib/synchronizer.js#checkLock_; synchronizer.js#parseLockFilePath.
    """
    files = api.list(".lock")["items"]
    if not files:
        return
    first = files[0]["path"]
    name = first.split("/")[-1]
    name = name.rsplit(".", 1)[0] if "." in name else name
    parts = name.split("_")
    if len(parts) != 2:
        raise SyncError("Sync target appears to be locked but lock filename is invalid: .lock/%s. Please delete it on the sync target to continue." % first)
    if parts[0] == client_id:
        for f in files:
            n = f["path"].split("/")[-1].rsplit(".", 1)[0].split("_")
            if len(n) == 2 and n[0] == client_id:
                api.delete(".lock/" + f["path"])
    else:
        raise SyncError('The sync target was locked by client %s and cannot be accessed. If no app is currently operating on the sync target, you can delete the files in the ".lock" directory on the sync target to resume.' % parts[0])


def check_sync_target_version(api, supported: int = 1) -> None:
    """Write ``.sync/version.txt`` = supported version; refuse a newer target.

    Basis: ReactNativeClient/lib/synchronizer.js#checkSyncTargetVersion_.
    """
    v = api.get(".sync/version.txt")
    if v and float(v) > supported:
        raise SyncError("Sync version of the target (%d) does not match sync version supported by client (%d). Please upgrade your client." % (int(float(v)), supported))
    api.put(".sync/version.txt", str(supported))


# ---------------------------------------------------------------------------
# Store over the stored tables
# ---------------------------------------------------------------------------

class SqliteStore:
    """The stored tables of the joplin state schema in SQLite.

    ``conn`` holds tables named as in the schema (``notes``, ``folders`` ...),
    in the attached database ``schema`` when given. ``loaded_master_keys``
    (id → plaintext) is the runtime joplin.loaded_master_keys. ``alarm_hook``
    (note_id, is_deleted) is called after a note is written or deleted
    (notes.C6). Writes apply notes.C3 (item changes), notes.C8 / deleted_items.C1,
    sync_items.C1 and resources.C2.

    Basis: ReactNativeClient/lib/BaseModel.js#save; lib/models/BaseItem.js; lib/models/Note.js#save;
    lib/models/Note.js#batchDelete; lib/models/Folder.js#delete; lib/models/Resource.js#batchDelete.
    """

    def __init__(self, conn: sqlite3.Connection, schema: str = "joplin", app_name: str = "joplin-desktop",
                 app_id: str = "net.cozic.joplin-desktop", resource_dir: str = ".", mime_table: list | None = None,
                 loaded_master_keys: dict | None = None, alarm_hook=None):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.schema = schema
        self.app_name = app_name
        self.app_id = app_id
        self.resource_dir = resource_dir
        self.mime_table = mime_table or []
        self.loaded_master_keys = loaded_master_keys if loaded_master_keys is not None else {}
        self.alarm_hook = alarm_hook

    # -- helpers --------------------------------------------------------
    def t(self, table: str) -> str:
        return '%s."%s"' % (self.schema, table) if self.schema else '"%s"' % table

    def q(self, sql: str, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def setting(self, key: str, default=None):
        rows = self.q("SELECT value FROM %s WHERE key = ?" % self.t("settings"), (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value_text: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO %s (key, value) VALUES (?, ?)" % self.t("settings"), (key, value_text))

    def client_id(self) -> str:
        return self.setting("clientId", "") or ""

    def encryption_enabled(self) -> bool:
        return (self.setting("encryption.enabled", "0") or "0") in ("1", "true")

    def active_master_key_id(self):
        return self.setting("encryption.activeMasterKeyId", "") or None

    # -- reads ------------------------------------------------------------
    def load_item(self, item_type: int, item_id: str):
        rows = self.q("SELECT * FROM %s WHERE id = ?" % self.t(items.TABLE_BY_TYPE[item_type]), (item_id,))
        if not rows:
            return None
        r = rows[0]
        r["type_"] = item_type
        return r

    def load_item_by_id(self, item_id: str):
        for t in _SYNC_CLASS_ORDER:
            r = self.load_item(t, item_id)
            if r:
                return r
        return None

    def master_key_count(self) -> int:
        return self.q("SELECT count(*) AS n FROM %s" % self.t("master_keys"))[0]["n"]

    def items_that_need_sync(self, sync_target: int, limit: int = 100) -> dict:
        """Basis: ReactNativeClient/lib/models/BaseItem.js#itemsThatNeedSync."""
        for idx, item_type in enumerate(_SYNC_CLASS_ORDER):
            table = self.t(items.TABLE_BY_TYPE[item_type])
            extra = []
            if item_type == items.TYPE_NOTE:
                extra.append("is_conflict = 0")
            if item_type == items.TYPE_RESOURCE:
                extra.append("encryption_blob_encrypted = 0")
            if item_type != items.TYPE_MASTER_KEY:
                extra.append("encryption_applied = 0")
            extra_sql = (" AND " + " AND ".join(extra)) if extra else ""
            never = self.q("SELECT items.* FROM %s items WHERE id NOT IN (SELECT item_id FROM %s WHERE sync_target = ?)%s LIMIT %d"
                           % (table, self.t("sync_items"), extra_sql, limit), (sync_target,))
            changed = []
            if limit - len(never) > 0:
                changed = self.q("SELECT items.*, s.sync_time FROM %s items JOIN %s s ON s.item_id = items.id WHERE s.sync_target = ? "
                                 "AND (s.sync_time < items.updated_time OR s.force_sync = 1) AND s.sync_disabled = 0%s LIMIT %d"
                                 % (table, self.t("sync_items"), extra_sql, limit - len(never)), (sync_target,))
            found = never + changed
            for r in found:
                r["type_"] = item_type
            if idx >= len(_SYNC_CLASS_ORDER) - 1:
                return {"hasMore": len(found) >= limit, "items": found}
            if found:
                return {"hasMore": True, "items": found}
        return {"hasMore": False, "items": []}

    def synced_item_ids(self, sync_target: int) -> list:
        return [r["item_id"] for r in self.q("SELECT item_id FROM %s WHERE sync_time > 0 AND sync_target = ?" % self.t("sync_items"), (sync_target,))]

    def deleted_items(self, sync_target: int) -> list:
        return self.q("SELECT * FROM %s WHERE sync_target = ?" % self.t("deleted_items"), (sync_target,))

    def resource_local_state(self, resource_id: str) -> dict:
        rows = self.q("SELECT * FROM %s WHERE resource_id = ?" % self.t("resource_local_states"), (resource_id,))
        return rows[0] if rows else {"resource_id": resource_id, "fetch_status": FETCH_STATUS_DONE, "fetch_error": ""}

    def resource_path(self, resource: dict, encrypted_blob: bool = False) -> str:
        return os.path.join(self.resource_dir, resource_filename(resource, self.mime_table, encrypted_blob))

    def folder_note_ids(self, folder_id: str) -> list:
        return [r["id"] for r in self.q("SELECT id FROM %s WHERE is_conflict = 0 AND parent_id = ?" % self.t("notes"), (folder_id,))]

    # -- writes -----------------------------------------------------------
    def sync_time_queries(self, sync_target: int, item: dict, sync_time: int, disabled: bool = False, reason: str = "", location: int = SYNC_ITEM_LOCATION_LOCAL):
        """Basis: ReactNativeClient/lib/models/BaseItem.js#updateSyncTimeQueries."""
        return [
            ("DELETE FROM %s WHERE sync_target = ? AND item_type = ? AND item_id = ?" % self.t("sync_items"), (sync_target, item["type_"], item["id"])),
            ("INSERT INTO %s (sync_target, item_type, item_id, item_location, sync_time, sync_disabled, sync_disabled_reason) VALUES (?, ?, ?, ?, ?, ?, ?)" % self.t("sync_items"),
             (sync_target, item["type_"], item["id"], location, sync_time, 1 if disabled else 0, str(reason))),
        ]

    def save_sync_time(self, sync_target: int, item: dict, sync_time: int) -> None:
        with self.conn:
            for sql, p in self.sync_time_queries(sync_target, item, sync_time):
                self.conn.execute(sql, p)

    def save_sync_disabled(self, sync_target: int, item: dict, reason: str, location: int = SYNC_ITEM_LOCATION_LOCAL) -> None:
        with self.conn:
            for sql, p in self.sync_time_queries(sync_target, item, item.get("sync_time") or 0, True, reason, location):
                self.conn.execute(sql, p)

    def remote_deleted_item(self, sync_target: int, item_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM %s WHERE item_id = ? AND sync_target = ?" % self.t("deleted_items"), (item_id, sync_target))

    def _add_item_change(self, item_id: str, change_type: int, source: int, before: str = "") -> None:
        self.conn.execute("DELETE FROM %s WHERE item_id = ?" % self.t("item_changes"), (item_id,))
        self.conn.execute("INSERT INTO %s (item_type, item_id, type, source, created_time, before_change_item) VALUES (?, ?, ?, ?, ?, ?)" % self.t("item_changes"),
                          (items.TYPE_NOTE, item_id, change_type, source, items.now_ms(), before or ""))

    def save_item(self, item: dict, is_new: bool = False, old_item: dict | None = None, sync_target: int | None = None,
                  sync_time: int | None = None, change_source: int = SOURCE_SYNC, auto_timestamp: bool = False) -> dict:
        """Insert or update an item without changing its timestamps (sync and
        decryption), writing its sync record in the same transaction when
        ``sync_target`` is given.

        Basis: ReactNativeClient/lib/BaseModel.js#save; BaseModel.js#saveQuery; lib/models/Note.js#save.
        """
        item_type = item["type_"]
        names = [n for n, _ in items.ITEM_FIELDS[item_type]]
        o = items.filter_item(dict(item))
        if not is_new and old_item is not None:
            o = {k: v for k, v in o.items() if k in ("id", "type_") or k not in old_item or old_item[k] != v}
        o = {k: v for k, v in o.items() if k in names}
        now = items.now_ms()
        if auto_timestamp:
            o["updated_time"] = now
            if "user_updated_time" in names:
                o["user_updated_time"] = now
        exists = bool(self.q("SELECT 1 AS x FROM %s WHERE id = ?" % self.t(items.TABLE_BY_TYPE[item_type]), (o["id"],)))
        is_new = is_new or not exists
        before_json = ""
        if item_type == items.TYPE_NOTE:
            if is_new:
                if not o.get("source"):
                    o["source"] = self.app_name
                if not o.get("source_application"):
                    o["source_application"] = self.app_id
            else:
                old_interval = int(self.setting("revisionService.oldNoteInterval", None) or 1000 * 60 * 60 * 24 * 7)
                prev = self.load_item(items.TYPE_NOTE, o["id"])
                if prev and prev["updated_time"] < now - old_interval:
                    before_json = json.dumps(items.filter_item(prev), separators=(",", ":"), ensure_ascii=False)
        if is_new:
            if not o.get("created_time") and "created_time" in names:
                o["created_time"] = now
            if not o.get("user_created_time") and "user_created_time" in names:
                o["user_created_time"] = o.get("created_time") or now
            if not o.get("user_updated_time") and "user_updated_time" in names:
                o["user_updated_time"] = o.get("updated_time") or now
            cols = list(o.keys())
            sql = "INSERT INTO %s (%s) VALUES (%s)" % (self.t(items.TABLE_BY_TYPE[item_type]), ", ".join('"%s"' % c for c in cols), ", ".join("?" for _ in cols))
            params = [o[c] for c in cols]
        else:
            cols = [c for c in o.keys() if c != "id"]
            sql = "UPDATE %s SET %s WHERE id = ?" % (self.t(items.TABLE_BY_TYPE[item_type]), ", ".join('"%s" = ?' % c for c in cols))
            params = [o[c] for c in cols] + [o["id"]]
        with self.conn:
            if cols:
                self.conn.execute(sql, params)
            if sync_target is not None:
                for s, p in self.sync_time_queries(sync_target, {"type_": item_type, "id": o["id"]}, sync_time if sync_time is not None else now):
                    self.conn.execute(s, p)
            if item_type == items.TYPE_NOTE:
                self._add_item_change(o["id"], 1 if is_new else 2, change_source, before_json)
        if item_type == items.TYPE_NOTE and self.alarm_hook:
            self.alarm_hook(o["id"], False)
        saved = dict(old_item or {})
        saved.update(o)
        saved["type_"] = item_type
        return saved

    def delete_item(self, item_type: int, item_id: str, track_deleted: bool = True, change_source: int = SOURCE_UNSPECIFIED,
                    delete_children: bool = True) -> None:
        """Delete an item with the app's side effects.

        Basis: ReactNativeClient/lib/models/BaseItem.js#batchDelete; lib/models/Note.js#batchDelete;
        lib/models/Folder.js#delete; lib/models/Resource.js#batchDelete.
        """
        table = self.t(items.TABLE_BY_TYPE[item_type])
        if item_type == items.TYPE_FOLDER:
            if not self.load_item(items.TYPE_FOLDER, item_id):
                return
            if delete_children:
                for nid in self.folder_note_ids(item_id):
                    self.delete_item(items.TYPE_NOTE, nid)
                for r in self.q("SELECT id FROM %s WHERE parent_id = ?" % table, (item_id,)):
                    self.delete_item(items.TYPE_FOLDER, r["id"])
        before = ""
        is_conflict = False
        resource = None
        if item_type == items.TYPE_NOTE:
            n = self.load_item(items.TYPE_NOTE, item_id)
            if n:
                is_conflict = n.get("is_conflict") == 1
                before = json.dumps(items.filter_item(n), separators=(",", ":"), ensure_ascii=False)
        if item_type == items.TYPE_RESOURCE:
            resource = self.load_item(items.TYPE_RESOURCE, item_id)
            if not resource:
                return
            try:
                os.unlink(self.resource_path(resource))
            except FileNotFoundError:
                pass
        now = items.now_ms()
        with self.conn:
            self.conn.execute("DELETE FROM %s WHERE id = ?" % table, (item_id,))
            if track_deleted and not is_conflict:
                for target in SYNC_TARGET_IDS:
                    self.conn.execute("INSERT INTO %s (item_type, item_id, deleted_time, sync_target) VALUES (?, ?, ?, ?)" % self.t("deleted_items"),
                                      (item_type, item_id, now, target))
            if item_type == items.TYPE_NOTE:
                self._add_item_change(item_id, 3, change_source, before)
            if item_type == items.TYPE_RESOURCE:
                self.conn.execute("DELETE FROM %s WHERE resource_id = ?" % self.t("note_resources"), (item_id,))
                self.conn.execute("DELETE FROM %s WHERE resource_id = ?" % self.t("resource_local_states"), (item_id,))
        if item_type == items.TYPE_NOTE and self.alarm_hook:
            self.alarm_hook(item_id, True)

    def set_resource_local_state(self, resource_id: str, fetch_status: int, fetch_error: str = "") -> None:
        """Basis: ReactNativeClient/lib/models/ResourceLocalState.js#save."""
        with self.conn:
            self.conn.execute("DELETE FROM %s WHERE resource_id = ?" % self.t("resource_local_states"), (resource_id,))
            self.conn.execute("INSERT INTO %s (resource_id, fetch_status, fetch_error) VALUES (?, ?, ?)" % self.t("resource_local_states"),
                              (resource_id, fetch_status, fetch_error))

    def mark_notes_as_conflict(self, folder_id: str) -> None:
        """Basis: ReactNativeClient/lib/models/Folder.js#markNotesAsConflict."""
        with self.conn:
            self.conn.execute("UPDATE %s SET is_conflict = 1 WHERE parent_id = ?" % self.t("notes"), (folder_id,))

    def delete_orphan_sync_items(self) -> None:
        """Basis: ReactNativeClient/lib/models/BaseItem.js#deleteOrphanSyncItems."""
        with self.conn:
            for item_type in _SYNC_CLASS_ORDER:
                table = self.t(items.TABLE_BY_TYPE[item_type])
                sel = "SELECT id FROM %s" % table + (" WHERE is_conflict = 0" if item_type == items.TYPE_NOTE else "")
                self.conn.execute("DELETE FROM %s WHERE item_location = %d AND item_type = %d AND item_id NOT IN (%s)"
                                  % (self.t("sync_items"), SYNC_ITEM_LOCATION_LOCAL, item_type, sel))

    def enable_encryption_with(self, master_key_id: str) -> None:
        """Basis: ReactNativeClient/lib/services/EncryptionService.js#enableEncryption (no password)."""
        with self.conn:
            self.set_setting("encryption.enabled", "1")
            self.set_setting("encryption.activeMasterKeyId", master_key_id)
            for item_type in _SYNC_CLASS_ORDER:
                if item_type == items.TYPE_MASTER_KEY:
                    continue
                table = self.t(items.TABLE_BY_TYPE[item_type])
                self.conn.execute("UPDATE %s SET force_sync = 1 WHERE item_id IN (SELECT id FROM %s WHERE encryption_applied = 0)" % (self.t("sync_items"), table))


# ---------------------------------------------------------------------------
# Synchronizer
# ---------------------------------------------------------------------------

def _full_path_for_sync_upload(store: SqliteStore, resource: dict):
    plain = store.resource_path(resource)
    if not store.encryption_enabled():
        if resource.get("encryption_blob_encrypted"):
            raise SyncError("Trying to access encrypted resource but encryption is currently disabled")
        return plain, resource
    enc_path = store.resource_path(resource, True)
    if resource.get("encryption_blob_encrypted"):
        return enc_path, resource
    mk_id = store.active_master_key_id()
    if not mk_id or mk_id not in store.loaded_master_keys:
        raise MasterKeyNotLoadedError(mk_id)
    if not os.path.exists(plain):
        raise SyncError("File not found:%s" % plain, "fileNotFound")
    encrypt_file(plain, enc_path, mk_id, store.loaded_master_keys[mk_id])
    copy = dict(resource)
    copy["encryption_blob_encrypted"] = 1
    return enc_path, copy


def synchronize(store: SqliteStore, api, sync_target_id: int, context: dict | None, options: dict | None = None) -> dict:
    """Run one synchronisation and return the new context.

    Steps (``options["sync_steps"]``, default all): update_remote (upload
    changed items, resolve conflicts: a note changed on both sides keeps a
    local conflict copy when title/body differ, other items take the remote
    version), delete_remote (apply joplin.deleted_items), delta (apply remote
    creations, updates and deletions; deleted notebooks that still hold notes
    turn those notes into conflicts). ``options``: ``app_type`` ("mobile"
    refuses resources of 10 MB or more), ``wipe_out_fail_safe`` (setting
    sync.wipeOutFailSafe), ``save_context`` (callable called after each
    delta page with ``{"delta": …}`` without the stats caches),
    ``report`` (dict filled with the counts of joplin.sync_status.report),
    ``throw_on_error``.

    Basis: ReactNativeClient/lib/synchronizer.js#start.
    """
    options = options or {}
    steps = options.get("sync_steps") or ["update_remote", "delete_remote", "delta"]
    max_resource_size = 10 * 1000 * 1000 if options.get("app_type") == "mobile" else math.inf
    wipe_out_fail_safe = options.get("wipe_out_fail_safe", True)
    report = options.get("report", {})
    report.setdefault("errors", [])
    last_context = context or {}
    output_context = dict(last_context)
    master_keys_before = store.master_key_count()
    has_auto_enabled_encryption = False

    def log(action, n=1):
        report[action] = report.get(action, 0) + n

    def cannot_sync(item, reason, location=SYNC_ITEM_LOCATION_LOCAL):
        store.save_sync_disabled(sync_target_id, item, reason, location)
        report["hasDisabledSyncItems"] = True

    try:
        api.mkdir(".sync")
        api.mkdir(".lock")
        api.mkdir(".resource")
        check_lock(api, store.client_id())
        check_sync_target_version(api)

        if "update_remote" in steps:
            done_paths = []
            while True:
                result = store.items_that_need_sync(sync_target_id)
                for local in result["items"]:
                    path = items.system_path(local)
                    if path in done_paths:
                        raise SyncError("Processing a path that has already been done: %s. sync_time was not updated? Remote item has an updated_time in the future?" % path, "processingPathTwice")
                    remote = api.stat(path)
                    remote_content = None
                    if not remote:
                        if not local.get("sync_time"):
                            action = "createRemote"
                        else:
                            action = "noteConflict" if local["type_"] == items.TYPE_NOTE else "itemConflict"
                    else:
                        text = api.get(path)
                        if not text:
                            raise SyncError("Got metadata for path but could not fetch content: %s" % path)
                        remote_content = items.unserialize_item(text)
                        if remote_content.get("updated_time", 0) > (local.get("sync_time") or 0):
                            action = "noteConflict" if local["type_"] == items.TYPE_NOTE else "itemConflict"
                        else:
                            action = "updateRemote"
                    log(action)

                    if local["type_"] == items.TYPE_RESOURCE and (action in ("createRemote", "updateRemote") or (action == "itemConflict" and remote)):
                        if store.resource_local_state(local["id"])["fetch_status"] != FETCH_STATUS_DONE:
                            action = None
                        else:
                            try:
                                file_path, local = _full_path_for_sync_upload(store, local)
                                api.put(".resource/" + local["id"], source_file=file_path)
                            except SyncError as e:
                                if e.code in ("rejectedByTarget", "fileNotFound"):
                                    cannot_sync(local, str(e))
                                    action = None
                                else:
                                    raise

                    if action in ("createRemote", "updateRemote"):
                        content = serialize_for_sync(local, store.encryption_enabled(), store.active_master_key_id(), store.loaded_master_keys)
                        can_sync = True
                        try:
                            api.put(path, content)
                        except SyncError as e:
                            if e.code == "rejectedByTarget":
                                cannot_sync(local, str(e))
                                can_sync = False
                            else:
                                raise
                        if can_sync:
                            store.save_sync_time(sync_target_id, local, local["updated_time"])
                    elif action == "itemConflict":
                        if remote:
                            store.save_item(remote_content, sync_target=sync_target_id, sync_time=items.now_ms())
                        else:
                            store.delete_item(local["type_"], local["id"], change_source=SOURCE_SYNC)
                    elif action == "noteConflict":
                        must = items.must_handle_conflict(local, remote_content) if remote_content else True
                        if must:
                            conflicted = dict(local)
                            conflicted.pop("id", None)
                            conflicted.pop("sync_time", None)
                            conflicted["id"] = items.new_id()
                            conflicted["is_conflict"] = 1
                            store.save_item(conflicted, is_new=True)
                        if remote:
                            store.save_item(remote_content, sync_target=sync_target_id, sync_time=items.now_ms())
                        else:
                            store.delete_item(items.TYPE_NOTE, local["id"], change_source=SOURCE_SYNC)
                    done_paths.append(path)
                if not result["hasMore"]:
                    break

        if "delete_remote" in steps:
            for row in store.deleted_items(sync_target_id):
                log("deleteRemote")
                api.delete(items.system_path(row["item_id"]))
                if row["item_type"] == items.TYPE_RESOURCE:
                    api.delete(".resource/" + row["item_id"])
                store.remote_deleted_item(sync_target_id, row["item_id"])

        if "delta" in steps:
            delta_context = last_context.get("delta")
            new_delta_context = None
            folders_to_delete = []
            while True:
                page = api.delta("", store.synced_item_ids(sync_target_id), delta_context, wipe_out_fail_safe)
                log("fetchingTotal", len(page["items"]))
                for remote in page["items"]:
                    log("fetchingProcessed")
                    path = remote["path"]
                    if not items.is_system_path(path):
                        continue
                    local = store.load_item_by_id(items.path_to_id(path))
                    action = None
                    content = None
                    if not local:
                        if remote.get("isDeleted") is not True:
                            action = "createLocal"
                            text = api.get(path)
                            content = items.unserialize_item(text) if text else None
                    else:
                        if remote.get("isDeleted"):
                            action = "deleteLocal"
                        else:
                            text = api.get(path)
                            content = items.unserialize_item(text) if text else None
                            if content and content.get("updated_time", 0) > local.get("updated_time", 0):
                                action = "updateLocal"
                    if not action:
                        continue
                    log(action)
                    if action in ("createLocal", "updateLocal"):
                        if content is None:
                            continue
                        content = items.filter_item(content)
                        if not content.get("user_updated_time"):
                            content["user_updated_time"] = content.get("updated_time")
                        if not content.get("user_created_time"):
                            content["user_created_time"] = content.get("created_time")
                        creating_resource = content["type_"] == items.TYPE_RESOURCE and action == "createLocal"
                        if creating_resource:
                            if (content.get("size") or 0) >= max_resource_size:
                                cannot_sync(content, 'File "%s" is larger than allowed %s bytes. Beyond this limit, the mobile app would crash.' % (content.get("title"), max_resource_size), SYNC_ITEM_LOCATION_REMOTE)
                                continue
                            store.set_resource_local_state(content["id"], FETCH_STATUS_IDLE)
                        store.save_item(content, is_new=(action == "createLocal"), old_item=(local if action == "updateLocal" else None),
                                        sync_target=sync_target_id, sync_time=items.now_ms())
                        if (not has_auto_enabled_encryption and content["type_"] == items.TYPE_MASTER_KEY and not master_keys_before):
                            has_auto_enabled_encryption = True
                            store.enable_encryption_with(content["id"])
                        if content.get("encryption_applied"):
                            report["gotEncryptedItem"] = True
                    elif action == "deleteLocal":
                        if local["type_"] == items.TYPE_FOLDER:
                            folders_to_delete.append(local)
                            continue
                        store.delete_item(local["type_"], local["id"], track_deleted=False, change_source=SOURCE_SYNC)
                if options.get("save_context"):
                    to_save = dict(page["context"])
                    to_save.pop("statsCache", None)
                    to_save.pop("statIdsCache", None)
                    options["save_context"]({"delta": to_save})
                if not page["hasMore"]:
                    new_delta_context = page["context"]
                    break
                delta_context = page["context"]
            output_context["delta"] = new_delta_context if new_delta_context else last_context.get("delta")
            for folder in folders_to_delete:
                if store.folder_note_ids(folder["id"]):
                    store.mark_notes_as_conflict(folder["id"])
                store.delete_item(items.TYPE_FOLDER, folder["id"], track_deleted=False, change_source=SOURCE_SYNC, delete_children=False)
            store.delete_orphan_sync_items()
    except Exception as error:
        if options.get("throw_on_error"):
            raise
        report["errors"].append(str(error))
    report["completedTime"] = items.now_ms()
    return output_context


def download_resource(store: SqliteStore, api, resource_id: str, resource_dir: str, mime_table: list) -> int:
    """Download one attachment file from ``.resource/<id>`` into the resource
    directory (the ``.crypted`` name when the file is encrypted); sets the
    local state to 1, then 2 or 3 with the error; fills an unknown size.
    Returns the final fetch_status.

    Basis: ReactNativeClient/lib/services/ResourceFetcher.js#startDownload_;
    lib/services/ResourceService.js#autoSetFileSizes.
    """
    resource = store.load_item(items.TYPE_RESOURCE, resource_id)
    if not resource:
        return FETCH_STATUS_DONE
    if store.resource_local_state(resource_id)["fetch_status"] == FETCH_STATUS_DONE:
        return FETCH_STATUS_DONE
    target = os.path.join(resource_dir, resource_filename(resource, mime_table, bool(resource.get("encryption_blob_encrypted"))))
    store.set_resource_local_state(resource_id, FETCH_STATUS_STARTED)
    try:
        ok = api.get(".resource/" + resource_id, target_file=target)
        if ok is None:
            raise SyncError("Not found: .resource/%s" % resource_id, 404)
    except Exception as e:
        store.set_resource_local_state(resource_id, FETCH_STATUS_ERROR, str(e))
        return FETCH_STATUS_ERROR
    store.set_resource_local_state(resource_id, FETCH_STATUS_DONE)
    if (resource.get("size") is None or resource.get("size") < 0) and not resource.get("encryption_blob_encrypted"):
        with store.conn:
            store.conn.execute('UPDATE %s SET "size" = ? WHERE id = ?' % store.t("resources"), (os.path.getsize(target), resource_id))
    return FETCH_STATUS_DONE


# ---------------------------------------------------------------------------
# Nextcloud Joplin app
# ---------------------------------------------------------------------------

def nextcloud_api_base_url(webdav_url: str) -> str:
    """``https://host/remote.php/webdav/…`` → ``https://host/index.php/apps/joplin/api``.

    Basis: ReactNativeClient/lib/JoplinServerApi.ts#baseUrlFromNextcloudWebDavUrl.
    """
    parts = webdav_url.split("/remote.php/webdav")
    if len(parts) != 2:
        raise ValueError("Unsupported WebDAV URL format: %s" % webdav_url)
    return parts[0] + "/index.php/apps/joplin/api"


def _nextcloud_exec(webdav_url: str, username: str, password: str, method: str, path: str, body: dict):
    url = nextcloud_api_base_url(webdav_url).rstrip("/") + "/" + path
    data = json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if username and password:
        headers["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % (username, password)).encode("latin-1")).decode("ascii")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(text).get("error") or text[:8192]
        except ValueError:
            msg = "Unknown error: " + text[:8192]
        raise SyncError("%s %s: %s (%d)" % (method, path, msg, e.code), e.code)
    return json.loads(text) if text else None


def nextcloud_setup_sync_target(webdav_url: str, username: str, password: str) -> dict:
    """Register the WebDAV URL with the Nextcloud Joplin app; the answer
    (``{"uuid": …}``) is stored under ``sync.5.syncTargets[webdav_url]``.

    Basis: ReactNativeClient/lib/JoplinServerApi.ts#setupSyncTarget;
    ReactNativeClient/lib/components/shared/config-shared.js#checkNextcloudApp.
    """
    return _nextcloud_exec(webdav_url, username, password, "POST", "sync_targets", {"webDavUrl": webdav_url})


def nextcloud_share_note(webdav_url: str, username: str, password: str, sync_target_uuid: str, note_id: str) -> dict:
    """Create a public share of a synced note; the answer's ``_url`` is the link.
    A 404 means the note is not on the server yet (the app syncs and retries).

    Basis: ElectronClient/app/gui/ShareNoteDialog.tsx#shareLinkButton_click; JoplinServerApi.ts#exec.
    """
    return _nextcloud_exec(webdav_url, username, password, "POST", "shares", {"syncTargetId": sync_target_uuid, "noteId": note_id})
