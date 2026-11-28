"""Synchronisation of Joplin v0.10.65 — the sync run and its targets.

`synchronize` reproduces lib/synchronizer.js#start over a DB-API connection
(sqlite3) whose tables are the state schema's joplin.folders, notes, tags,
note_tags, resources, sync_items and deleted_items, named without the schema
(`notes`, ...). Callers keep joplin.sync_runs (state, cancelling, report) and
store the returned context in setting `sync.<target>.context`.

Basis paths are in the app repository; `lib/` is `ReactNativeClient/lib/`.
"""

import json
import os
import time as _time

from joplin_items import (
    FIELD_NAMES, ITEM_TABLES, TYPE_FOLDER, TYPE_NOTE, TYPE_RESOURCE,
    new_id, now_ms, resource_file_name, serialize_item, unserialize_item,
)

SYNC_TARGET_MEMORY, SYNC_TARGET_FILESYSTEM, SYNC_TARGET_ONEDRIVE = 1, 2, 3
SYNC_TARGETS = [SYNC_TARGET_MEMORY, SYNC_TARGET_FILESYSTEM, SYNC_TARGET_ONEDRIVE]

SYNC_DIR = ".sync"
RESOURCE_DIR = ".resource"

_TABLE = dict(ITEM_TABLES)


class SyncError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

def system_path(item_id):
    """Remote file name of an item. Basis: lib/models/base-item.js#systemPath."""
    return item_id + ".md"


def is_system_path(path):
    """Whether a remote name is an item file (`<32 chars>.md`). Basis: lib/models/base-item.js#isSystemPath."""
    if not path:
        return False
    p = path.split("/")[-1].split(".")
    if len(p) != 2:
        return False
    return len(p[0]) == 32 and p[1] == "md"


def path_to_id(path):
    """Basis: lib/models/base-item.js#pathToId."""
    return path.split("/")[-1].split(".")[0]


# --------------------------------------------------------------------------
# File API and drivers
# --------------------------------------------------------------------------

class FileApi:
    """Paths relative to a base directory, delegated to a driver.

    Basis: lib/file-api.js.
    """

    def __init__(self, base_dir, driver, sync_target):
        self.base_dir = base_dir
        self.driver = driver
        self.sync_target = sync_target

    def full_path(self, path):
        return self.base_dir + ("/" + path if path != "" else "")

    def set_timestamp(self, path, ms):
        return self.driver.set_timestamp(self.full_path(path), ms)

    def mkdir(self, path):
        return self.driver.mkdir(self.full_path(path))

    def stat(self, path):
        out = self.driver.stat(self.full_path(path))
        if out:
            out["path"] = path
        return out

    def get(self, path, target_file=None, encoding="utf8"):
        return self.driver.get(self.full_path(path), target_file=target_file, encoding=encoding)

    def put(self, path, content, source_file=None):
        return self.driver.put(self.full_path(path), content, source_file=source_file)

    def delete(self, path):
        return self.driver.delete(self.full_path(path))

    def delta(self, path, context, all_item_ids_handler):
        return self.driver.delta(self.full_path(path), context, all_item_ids_handler)


class MemoryDriver:
    """Target 1: files kept in this process only (lost when it exits).

    Basis: lib/file-api-driver-memory.js — note that overwriting a file sets
    its time to epoch *seconds* until set_timestamp runs, and delta returns at
    most 3 items per call from `fromTime` (inclusive).
    """

    def __init__(self):
        self.items = []
        self.deleted_items = []

    def _index(self, path):
        for i, it in enumerate(self.items):
            if it["path"] == path:
                return i
        return -1

    def _new_item(self, path, is_dir=False):
        now = now_ms()
        return {"path": path, "isDir": is_dir, "updated_time": now, "created_time": now, "content": ""}

    def stat(self, path):
        i = self._index(path)
        return dict(self.items[i]) if i >= 0 else None

    def set_timestamp(self, path, ms):
        i = self._index(path)
        if i < 0:
            raise SyncError("File not found: " + path)
        self.items[i]["updated_time"] = ms

    def get(self, path, target_file=None, encoding="utf8"):
        # The app ignores the 'file' target here: nothing is written locally.
        i = self._index(path)
        if i < 0:
            return None
        if self.items[i]["isDir"]:
            raise SyncError(path + " is a directory, not a file")
        return self.items[i]["content"]

    def mkdir(self, path):
        if self._index(path) >= 0:
            return
        self.items.append(self._new_item(path, True))

    def put(self, path, content, source_file=None):
        i = self._index(path)
        if i < 0:
            item = self._new_item(path)
            item["content"] = content
            self.items.append(item)
        else:
            self.items[i]["content"] = content
            self.items[i]["updated_time"] = int(_time.time())

    def delete(self, path):
        i = self._index(path)
        if i >= 0:
            item = dict(self.items[i])
            item["isDeleted"] = True
            item["updated_time"] = now_ms()
            self.deleted_items.append(item)
            del self.items[i]

    def delta(self, path, context, all_item_ids_handler):
        limit = 3
        from_time = context.get("fromTime", 0) if context else 0
        sorted_items = sorted(self.items + self.deleted_items, key=lambda it: it["updated_time"])
        has_more = False
        items = []
        max_time = 0
        for it in sorted_items:
            if it["updated_time"] >= from_time:
                it = dict(it)
                it["path"] = it["path"][len(path) + 1:]
                items.append(it)
                if it["updated_time"] > max_time:
                    max_time = it["updated_time"]
            if len(items) >= limit:
                has_more = True
                break
        return {"hasMore": has_more, "context": {"fromTime": max_time}, "items": items}


class LocalDriver:
    """Target 2: a directory on this machine (`sync.2.path`).

    Basis: lib/file-api-driver-local.js — times have second resolution (the
    file time is set to floor(ms / 1000) s); delta lists the directory and
    reports synced ids whose file is missing as deleted; `get` ignores the
    'file' target, so resource bytes are not written locally (questions Q23).
    """

    @staticmethod
    def _meta(path, st):
        birth = getattr(st, "st_birthtime", st.st_ctime)
        return {
            "path": path,
            "created_time": int(birth * 1000),
            "updated_time": st.st_mtime_ns // 1000000,
            "isDir": os.path.isdir(path),
        }

    def stat(self, path):
        try:
            st = os.stat(path)
        except FileNotFoundError:
            return None
        return self._meta(path, st)

    def set_timestamp(self, path, ms):
        t = ms // 1000
        os.utime(path, (t, t))

    def delta(self, path, context, all_item_ids_handler):
        item_ids = all_item_ids_handler()
        output = []
        for name in os.listdir(path):
            st = self.stat(path + "/" + name)
            if not st:
                continue
            st["path"] = name
            output.append(st)
        present = {path_to_id(it["path"]) for it in output}
        for item_id in item_ids:
            if item_id not in present:
                output.append({"path": system_path(item_id), "isDeleted": True})
        return {"hasMore": False, "context": None, "items": output}

    def get(self, path, target_file=None, encoding="utf8"):
        # Errors (including a file removed meanwhile) propagate (questions Q19).
        if encoding == "binary":
            with open(path, "rb") as f:
                return f.read()
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    def mkdir(self, path):
        if os.path.exists(path):
            return
        os.makedirs(path, exist_ok=True)

    def put(self, path, content, source_file=None):
        data = content.encode("utf-8") if isinstance(content, str) else (content or b"")
        with open(path, "wb") as f:
            f.write(data)

    def delete(self, path):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


class OneDriveDriver:
    """Target 3: the OneDrive app folder through Microsoft Graph.

    Basis: lib/file-api-driver-onedrive.js. `api` is a joplin_onedrive.OneDriveApi.
    """

    def __init__(self, api):
        self.api = api
        self.path_cache = {}

    @staticmethod
    def _filter():
        return {"select": "name,file,folder,fileSystemInfo,parentReference"}

    @staticmethod
    def _make_item(od):
        from joplin_items import iso_to_ms
        out = {"path": od["name"], "isDir": "folder" in od}
        if "deleted" in od:
            out["isDeleted"] = True
        else:
            out["created_time"] = iso_to_ms(od["fileSystemInfo"]["createdDateTime"])
            out["updated_time"] = iso_to_ms(od["fileSystemInfo"]["lastModifiedDateTime"])
        return out

    def _stat_raw(self, path):
        from joplin_onedrive import OneDriveError
        try:
            return self.api.exec_json("GET", path, self._filter())
        except OneDriveError as e:
            if e.code == "itemNotFound":
                return None
            raise

    def stat(self, path):
        item = self._stat_raw(path)
        return self._make_item(item) if item else None

    def set_timestamp(self, path, ms):
        from joplin_items import ms_to_iso
        body = {"fileSystemInfo": {"lastModifiedDateTime": ms_to_iso(ms)}}
        return self._make_item(self.api.exec_json("PATCH", path, None, body))

    def get(self, path, target_file=None, encoding="utf8"):
        from joplin_onedrive import OneDriveError
        try:
            if target_file:
                data = self.api.exec_bytes("GET", path + ":/content")
                with open(target_file, "wb") as f:
                    f.write(data)
                return data
            return self.api.exec_text("GET", path + ":/content")
        except OneDriveError as e:
            if e.code == "itemNotFound":
                return None
            raise

    def mkdir(self, path):
        item = self.stat(path)
        if item:
            return item
        parent = "/".join(path.split("/")[:-1])
        item = self.api.exec_json("POST", parent + ":/children", self._filter(),
                                  {"name": path.split("/")[-1], "folder": {}})
        return self._make_item(item)

    def put(self, path, content, source_file=None):
        if source_file:
            with open(source_file, "rb") as f:
                data = f.read()
            return self.api.exec("PUT", path + ":/content", None, data)
        return self.api.exec("PUT", path + ":/content", None, content,
                             headers={"Content-Type": "text/plain"})

    def delete(self, path):
        return self.api.exec("DELETE", path)

    def _path_details(self, path):
        if path not in self.path_cache:
            self.path_cache[path] = self.api.exec_json("GET", path)
        return self.path_cache[path]

    def delta(self, path, context, all_item_ids_handler):
        from joplin_onedrive import OneDriveError
        path_id = self._path_details(path)["id"]
        url = context.get("nextLink") if context else None
        query = None  # the app builds the select filter in an inner scope and never sends it (questions Q12)
        if not url:
            url = path + ":/delta"
        try:
            response = self.api.exec_json("GET", url, query)
        except OneDriveError as e:
            if e.code == "resyncRequired":
                url = e.headers.get("location") or e.headers.get("Location")
                response = self.api.exec_json("GET", url, query)
            else:
                raise
        items = [self._make_item(v) for v in response["value"] if v["parentReference"]["id"] == path_id]
        if response.get("@odata.nextLink"):
            next_link, has_more = response["@odata.nextLink"], True
        else:
            if not response.get("@odata.deltaLink"):
                raise SyncError("Delta link missing: " + json.dumps(response))
            next_link, has_more = response["@odata.deltaLink"], False
        seen, out = set(), []
        for it in reversed(items):
            if it["path"] in seen:
                continue
            out.insert(0, it)
            seen.add(it["path"])
        return {"hasMore": has_more, "context": {"nextLink": next_link}, "items": out}


_MEMORY_DRIVERS = {}


def make_file_api(sync_target, settings, onedrive_api=None):
    """File API of a target, as the app builds it.

    Basis: lib/registry.js#initSynchronizer_ — target 3 needs OneDrive auth
    ("User is not authentified") and uses the app folder; target 1 uses one
    memory store per process (base 'joplin'); target 2 needs setting
    `sync.2.path` and creates the directory (mode 755).
    """
    sync_target = int(sync_target)
    if sync_target == SYNC_TARGET_ONEDRIVE:
        if onedrive_api is None or not onedrive_api.auth:
            raise SyncError("User is not authentified")
        return FileApi(onedrive_api.app_directory(), OneDriveDriver(onedrive_api), sync_target)
    if sync_target == SYNC_TARGET_MEMORY:
        drv = _MEMORY_DRIVERS.setdefault(sync_target, MemoryDriver())
        return FileApi("joplin", drv, sync_target)
    if sync_target == SYNC_TARGET_FILESYSTEM:
        sync_dir = settings.get("sync.2.path") or ""
        if not sync_dir:
            raise SyncError('Please set the "sync.2.path" config value to the desired synchronisation destination.')
        os.makedirs(sync_dir, mode=0o755, exist_ok=True)
        return FileApi(sync_dir, LocalDriver(), sync_target)
    raise SyncError("Unknown sync target: %s" % sync_target)


# --------------------------------------------------------------------------
# Database helpers (BaseModel / BaseItem behaviour)
# --------------------------------------------------------------------------

def _rows(conn, sql, params=()):
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description] if cur.description else []
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _sync_time_queries(sync_target, item_type, item_id, sync_time):
    """Basis: lib/models/base-item.js#updateSyncTimeQueries."""
    return [
        ("DELETE FROM sync_items WHERE sync_target = ? AND item_type = ? AND item_id = ?",
         (sync_target, item_type, item_id)),
        ("INSERT INTO sync_items (sync_target, item_type, item_id, sync_time) VALUES (?, ?, ?, ?)",
         (sync_target, item_type, item_id, sync_time)),
    ]


def save_item(conn, item_type, item, is_new=None, auto_timestamp=True, next_queries=(),
              app_name="joplin", app_id="net.cozic.joplin-cli"):
    """Insert or update an item row as BaseModel.save does.

    Basis: lib/base-model.js#save, #saveQuery, #isNew; lib/models/note.js#save
    (new notes get source/source_application when empty). Unknown keys are
    dropped; with auto_timestamp updated_time and user_updated_time become now;
    a new row gets an id, created_time, user_created_time, user_updated_time.
    Returns the written values.
    """
    fields = FIELD_NAMES[item_type]
    o = {k: item[k] for k in fields if k in item}
    if is_new is None:
        is_new = not item.get("id")
    if item_type == TYPE_NOTE and is_new:
        if not o.get("source"):
            o["source"] = app_name
        if not o.get("source_application"):
            o["source_application"] = app_id
    now = now_ms()
    if auto_timestamp:
        o["updated_time"] = now
        o["user_updated_time"] = now
    if is_new:
        if not o.get("id"):
            o["id"] = new_id()
        if not o.get("created_time"):
            o["created_time"] = now
        if not o.get("user_created_time"):
            o["user_created_time"] = o["created_time"] or now
        if not o.get("user_updated_time"):
            o["user_updated_time"] = o.get("updated_time") or now
        cols = list(o.keys())
        sql = "INSERT INTO `%s` (%s) VALUES (%s)" % (
            _TABLE[item_type], ", ".join("`%s`" % c for c in cols), ", ".join("?" for _ in cols))
        conn.execute(sql, [o[c] for c in cols])
    else:
        cols = [c for c in o.keys() if c != "id"]
        if cols:
            sql = "UPDATE `%s` SET %s WHERE `id`=?" % (_TABLE[item_type], ", ".join("`%s`=?" % c for c in cols))
            conn.execute(sql, [o[c] for c in cols] + [o["id"]])
    for sql, params in next_queries:
        conn.execute(sql, params)
    conn.commit()
    return o


def delete_items(conn, item_type, ids, track_deleted=True):
    """Delete item rows; a tracked delete records them for every sync target.

    Basis: lib/models/base-item.js#batchDelete — conflict notes (is_conflict =
    1) are never recorded; one deleted_items row per target 1, 2, 3 otherwise.
    """
    if not ids:
        raise ValueError("Cannot delete object without an ID")
    table = _TABLE[item_type]
    marks = ",".join("?" for _ in ids)
    conflict_ids = set()
    if item_type == TYPE_NOTE:
        conflict_ids = {r["id"] for r in _rows(conn, "SELECT id FROM notes WHERE id IN (%s) AND is_conflict = 1" % marks, ids)}
    conn.execute("DELETE FROM `%s` WHERE id IN (%s)" % (table, marks), ids)
    if track_deleted:
        now = now_ms()
        for i in ids:
            if i in conflict_ids:
                continue
            for target in SYNC_TARGETS:
                conn.execute("INSERT INTO deleted_items (item_type, item_id, deleted_time, sync_target) VALUES (?, ?, ?, ?)",
                             (item_type, i, now, target))
    conn.commit()


def delete_folder(conn, folder_id, delete_children=True):
    """Basis: lib/models/folder.js#delete — non-conflict notes first, then the folder (tracked)."""
    if not _rows(conn, "SELECT id FROM folders WHERE id = ?", (folder_id,)):
        return
    if delete_children:
        for r in _rows(conn, "SELECT id FROM notes WHERE is_conflict = 0 AND parent_id = ?", (folder_id,)):
            delete_items(conn, TYPE_NOTE, [r["id"]])
    delete_items(conn, TYPE_FOLDER, [folder_id])


def _load_item(conn, item_id):
    """Basis: lib/models/base-item.js#loadItemById (tables in sync order)."""
    for item_type, table in ITEM_TABLES:
        rows = _rows(conn, "SELECT * FROM `%s` WHERE id = ?" % table, (item_id,))
        if rows:
            row = rows[0]
            row["type_"] = item_type
            return row
    return None


def items_that_need_sync(conn, sync_target, limit=100):
    """Items to push: never synced to the target, or changed since.

    Basis: lib/models/base-item.js#itemsThatNeedSync — tables in sync order,
    conflict notes excluded; returns (items, has_more) where each item carries
    `type_` and, for changed ones, `sync_time`.
    """
    for idx, (item_type, table) in enumerate(ITEM_TABLES):
        extra = "AND is_conflict = 0" if item_type == TYPE_NOTE else ""
        fields = ", ".join("items.`%s`" % f for f in FIELD_NAMES[item_type])
        never = _rows(conn, "SELECT %s FROM `%s` items WHERE id NOT IN (SELECT item_id FROM sync_items WHERE sync_target = %d) %s LIMIT %d"
                      % (fields, table, int(sync_target), extra, limit))
        changed = []
        new_limit = limit - len(never)
        if new_limit > 0:
            changed = _rows(conn, "SELECT %s, `sync_time` FROM `%s` items JOIN sync_items s ON s.item_id = items.id "
                                  "WHERE sync_target = %d AND s.sync_time < items.updated_time %s LIMIT %d"
                            % (fields, table, int(sync_target), extra, new_limit))
        items = never + changed
        for it in items:
            it["type_"] = item_type
        if idx >= len(ITEM_TABLES) - 1:
            return items, len(items) >= limit
        if items:
            return items, True
    raise RuntimeError("Unreachable")


def synced_item_ids(conn, sync_target):
    """Basis: lib/models/base-item.js#syncedItemIds."""
    return [r["item_id"] for r in _rows(conn, "SELECT item_id FROM sync_items WHERE sync_time > 0 AND sync_target = ?", (sync_target,))]


def delete_orphan_sync_items(conn):
    """Basis: lib/models/base-item.js#deleteOrphanSyncItems."""
    for item_type, table in ITEM_TABLES:
        select = "SELECT id FROM " + table + (" WHERE is_conflict = 0" if item_type == TYPE_NOTE else "")
        conn.execute("DELETE FROM sync_items WHERE item_type = %d AND item_id NOT IN (%s)" % (item_type, select))
    conn.commit()


# --------------------------------------------------------------------------
# The sync run
# --------------------------------------------------------------------------

def synchronize(conn, file_api, sync_target, context, resource_dir, cancel=None, on_progress=None,
                app_name="joplin", app_id="net.cozic.joplin-cli"):
    """One sync run to a target; returns the new context (sync_items.C3).

    Basis: lib/synchronizer.js#start. `cancel()` returning True stops the run
    at the next item (lib/synchronizer.js#cancel). Errors end the run and are
    put in report['errors'] (the run still finishes and returns a context).
    `on_progress(report)` is called after each operation (joplin.sync_runs.report).
    """
    cancel = cancel or (lambda: False)
    report = {"errors": []}
    last_context = context or {}
    output_context = dict(last_context)

    def log(action):
        report[action] = report.get(action, 0) + 1
        report["state"] = "in_progress"
        if on_progress:
            on_progress(dict(report))

    log("starting")
    try:
        file_api.mkdir(SYNC_DIR)
        file_api.mkdir(RESOURCE_DIR)

        # 1. Push local changes
        done_paths = []
        while True:
            if cancel():
                break
            locals_, has_more = items_that_need_sync(conn, sync_target)
            for local in locals_:
                if cancel():
                    break
                item_type = local["type_"]
                path = system_path(local["id"])
                if done_paths.index(path) > 0 if path in done_paths else False:
                    raise SyncError("Processing a path that has already been done: %s. sync_time was not updated?" % path)
                remote = file_api.stat(path)
                content = serialize_item(local, item_type)
                sync_time = local.get("sync_time")
                if not remote:
                    if not sync_time:
                        action = "createRemote"
                    else:
                        action = "noteConflict" if item_type == TYPE_NOTE else "itemConflict"
                else:
                    if sync_time is not None and int(remote["updated_time"]) > sync_time:
                        action = "noteConflict" if item_type == TYPE_NOTE else "itemConflict"
                    else:
                        action = "updateRemote"
                log(action)

                if item_type == TYPE_RESOURCE and (action == "createRemote" or (action == "itemConflict" and remote)):
                    local_path = os.path.join(resource_dir, resource_file_name(local["id"], local["mime"]))
                    try:
                        with open(local_path, "rb") as f:
                            resource_content = f.read()
                    except OSError as e:
                        report["errors"].append("Cannot read resource content: %s: %s" % (local["id"], e))
                        resource_content = b""
                    file_api.put(RESOURCE_DIR + "/" + local["id"], resource_content)

                if action in ("createRemote", "updateRemote"):
                    file_api.put(path, content)
                    file_api.set_timestamp(path, local["updated_time"])
                    for sql, params in _sync_time_queries(sync_target, item_type, local["id"], now_ms()):
                        conn.execute(sql, params)
                    conn.commit()
                elif action in ("itemConflict", "noteConflict"):
                    if action == "noteConflict":
                        conflicted = {k: v for k, v in local.items() if k not in ("id", "sync_time", "type_")}
                        conflicted["is_conflict"] = 1
                        save_item(conn, TYPE_NOTE, conflicted, is_new=True, auto_timestamp=False,
                                  app_name=app_name, app_id=app_id)
                    if remote:
                        remote_item = unserialize_item(file_api.get(path))
                        rtype = remote_item["type_"]
                        save_item(conn, rtype, remote_item, is_new=False, auto_timestamp=False,
                                  next_queries=_sync_time_queries(sync_target, rtype, remote_item["id"], now_ms()),
                                  app_name=app_name, app_id=app_id)
                    else:
                        if item_type == TYPE_FOLDER:
                            delete_folder(conn, local["id"])
                        else:
                            delete_items(conn, item_type, [local["id"]])
                done_paths.append(path)
            if not has_more:
                break

        # 2. Push local deletions
        for item in _rows(conn, "SELECT * FROM deleted_items WHERE sync_target = ?", (sync_target,)):
            if cancel():
                break
            log("deleteRemote")
            file_api.delete(system_path(item["item_id"]))
            conn.execute("DELETE FROM deleted_items WHERE item_id = ? AND sync_target = ?", (item["item_id"], sync_target))
            conn.commit()

        # 3. Pull remote changes
        delta_context = last_context.get("delta")
        new_delta_context = None
        folders_to_delete = []
        while True:
            if cancel():
                break
            result = file_api.delta("", delta_context, lambda: synced_item_ids(conn, sync_target))
            for remote in result["items"]:
                if cancel():
                    break
                if not is_system_path(remote.get("path")):
                    continue
                path = remote["path"]
                local = _load_item(conn, path_to_id(path))
                action = None
                if not local:
                    if not remote.get("isDeleted"):
                        action = "createLocal"
                else:
                    if remote.get("isDeleted"):
                        action = "deleteLocal"
                    elif int(remote["updated_time"]) > local["updated_time"]:
                        action = "updateLocal"
                if not action:
                    continue
                log(action)
                if action in ("createLocal", "updateLocal"):
                    content = file_api.get(path)
                    if content is None:
                        continue
                    item = unserialize_item(content)
                    rtype = item["type_"]
                    if rtype == TYPE_RESOURCE and action == "createLocal":
                        target = os.path.join(resource_dir, resource_file_name(item["id"], item["mime"]))
                        file_api.get(RESOURCE_DIR + "/" + item["id"], target_file=target, encoding="binary")
                    if not item.get("user_updated_time"):
                        item["user_updated_time"] = item.get("updated_time")
                    if not item.get("user_created_time"):
                        item["user_created_time"] = item.get("created_time")
                    save_item(conn, rtype, item, is_new=(action == "createLocal"), auto_timestamp=False,
                              next_queries=_sync_time_queries(sync_target, rtype, item["id"], now_ms()),
                              app_name=app_name, app_id=app_id)
                else:
                    if local["type_"] == TYPE_FOLDER:
                        folders_to_delete.append(local)
                        continue
                    delete_items(conn, local["type_"], [local["id"]], track_deleted=False)
            if not result["hasMore"]:
                new_delta_context = result["context"]
                break
            delta_context = result["context"]

        if new_delta_context:
            output_context["delta"] = new_delta_context
        elif "delta" in last_context and last_context["delta"] is not None:
            output_context["delta"] = last_context["delta"]
        else:
            output_context.pop("delta", None)

        # 4. Folders deleted remotely, last
        if not cancel():
            for folder in folders_to_delete:
                note_ids = _rows(conn, "SELECT id FROM notes WHERE is_conflict = 0 AND parent_id = ?", (folder["id"],))
                if note_ids:
                    conn.execute("UPDATE `notes` SET `is_conflict`=? WHERE `parent_id`=?", (1, folder["id"]))
                    conn.commit()
                delete_folder(conn, folder["id"], delete_children=False)  # tracked (questions Q10)

        if not cancel():
            delete_orphan_sync_items(conn)
    except Exception as e:  # the app logs and keeps the error in the report
        report["errors"].append(e)

    report["completedTime"] = now_ms()
    log("finished")
    return output_context


def run_scheduled_sync(conn, settings, resource_dir, onedrive_api=None, app_name="joplin",
                       app_id="net.cozic.joplin-cli", is_running=lambda target: False):
    """What a fired sync timer does (sync_schedule.C2).

    Basis: lib/registry.js#scheduleSync — nothing when the target is OneDrive
    without auth; a run in progress is left alone; else a run with the stored
    context, whose new context is returned as the new setting value
    (`sync.<target>.context`, JSON text). Returns (key, value) or None.
    """
    target = int(settings.get("sync.target", SYNC_TARGET_ONEDRIVE))
    if target == SYNC_TARGET_ONEDRIVE and (onedrive_api is None or not onedrive_api.auth):
        return None
    if is_running(target):
        return None
    key = "sync.%d.context" % target
    raw = settings.get(key) or ""
    ctx = json.loads(raw) if raw else {}
    file_api = make_file_api(target, settings, onedrive_api)
    new_ctx = synchronize(conn, file_api, target, ctx, resource_dir, app_name=app_name, app_id=app_id)
    return key, json.dumps(new_ctx)


def report_to_lines(report):
    """Lines the app shows for a sync report. Basis: lib/synchronizer.js#reportToLines."""
    lines = []
    for key, label in (("createLocal", "Created local items: %d."), ("updateLocal", "Updated local items: %d."),
                       ("createRemote", "Created remote items: %d."), ("updateRemote", "Updated remote items: %d."),
                       ("deleteLocal", "Deleted local items: %d."), ("deleteRemote", "Deleted remote items: %d.")):
        if report.get(key):
            lines.append(label % report[key])
    if not report.get("completedTime") and report.get("state"):
        lines.append('State: "%s".' % report["state"])
    if report.get("cancelling") and not report.get("completedTime"):
        lines.append("Cancelling...")
    if report.get("completedTime"):
        lines.append("Completed: %s" % _time.strftime("%d/%m/%Y %H:%M", _time.localtime(report["completedTime"] / 1000)))
    return lines


def status_report(conn, sync_target):
    """Sections of the Status screen / CLI `status`.

    Basis: lib/services/report.js#syncStatus, #status — synced/total per item
    class (conflict notes not counted in the totals), conflicted and to-delete
    counts, and the note count of each folder sorted by title without case.
    """
    names = {1: "Note", 2: "Folder", 4: "Resource", 5: "Tag", 6: "NoteTag"}
    body, total, synced = [], 0, 0
    conflicted = _rows(conn, "SELECT count(*) AS total FROM notes WHERE is_conflict = 1")[0]["total"]
    for item_type, table in ITEM_TABLES:
        t = _rows(conn, "SELECT count(*) AS total FROM `%s`" % table)[0]["total"]
        s = _rows(conn, "SELECT count(*) AS total FROM sync_items WHERE sync_target = ? AND item_type = ?",
                  (sync_target, item_type))[0]["total"]
        total += t
        synced += s
        if item_type == TYPE_NOTE:
            t -= conflicted
        body.append("%s: %d/%d" % (names[item_type], s, t))
    body.append("Total: %d/%d" % (synced, total - conflicted))
    body.append("")
    body.append("Conflicted: %d" % conflicted)
    to_delete = _rows(conn, "SELECT count(*) AS total FROM deleted_items WHERE sync_target = ?", (sync_target,))[0]["total"]
    body.append("To delete: %d" % to_delete)
    sections = [{"title": "Sync status (synced items / total items)", "body": body}]
    folders = _rows(conn, "SELECT * FROM folders ORDER BY title COLLATE NOCASE")
    fb = []
    for f in folders:
        n = _rows(conn, "SELECT count(*) AS total FROM notes WHERE is_conflict = 0 AND parent_id = ?", (f["id"],))[0]["total"]
        fb.append("%s: %d notes" % (f["title"], n))
    sections.append({"title": "Folders", "body": fb})
    return sections
