"""`user_data` column (notes, folders, tags, resources) of Joplin v3.7.22.

Stored form: '' or JSON {namespace: {key: {"v": value, "t": epoch ms, "d": 1 when deleted}}}.
Only plugins write it in this release (plugin API userData); sync merges it.
"""

import json
import time


def unserialize_user_data(s: str) -> dict:
    """'' → {}; otherwise the JSON object. Basis: lib/models/utils/userData.ts#unserializeUserData"""
    if not s:
        return {}
    return json.loads(s)


def serialize_user_data(d: dict) -> str:
    """None → '', otherwise the JSON text (an empty object is written as '{}'). Basis: lib/models/utils/userData.ts#serializeUserData"""
    if d is None:
        return ""
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def set_user_data(user_data: dict, namespace: str, key: str, value, deleted: bool = False, now_ms: int = None) -> dict:
    """New user data with one key set (or marked deleted); unchanged when the value is the same.

    The value records the time of the change in "t" and, when deleted, "d": 1.
    Writing it also sets the item's updated_time to now without changing
    user_updated_time.

    Basis: lib/models/utils/userData.ts#setUserData, #setItemUserData.
    """
    ns = user_data.get(namespace, {})
    if key in ns and ns[key].get("v") == value:
        return user_data
    entry = {"v": value, "t": now_ms if now_ms is not None else int(time.time() * 1000)}
    if deleted:
        entry["d"] = 1
    out = dict(user_data)
    out[namespace] = dict(ns)
    out[namespace][key] = entry
    return out


def get_user_data(user_data: dict, namespace: str, key: str):
    """Value of a key, or None when absent or marked deleted. Basis: lib/models/utils/userData.ts#getUserData"""
    entry = user_data.get(namespace, {}).get(key)
    if not entry or entry.get("d"):
        return None
    return entry.get("v")


def merge_user_data(target: dict, source: dict) -> dict:
    """Merge two user-data objects key by key; the entry with the later "t" wins, ties keep target.

    Basis: lib/models/utils/userData.ts#mergeUserData.
    """
    out = dict(target)
    for ns_name, ns in source.items():
        if ns_name not in out:
            out[ns_name] = ns
        for key, value in ns.items():
            if out[ns_name].get(key) and out[ns_name][key]["t"] >= value["t"]:
                continue
            out[ns_name][key] = dict(value)
    return out
