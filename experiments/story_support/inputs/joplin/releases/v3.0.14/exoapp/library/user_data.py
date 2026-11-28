"""Plugin user data of Joplin v3.0.14 (``user_data`` column of joplin.notes,
joplin.folders, joplin.tags, joplin.resources).

Stored form: '' or JSON ``{namespace: {key: {"v": value, "t": epoch ms, "d": 1?}}}``.
"""

import json


def unserialize(s: str) -> dict:
    """Parse the stored text ('' gives {}).

    Basis: packages/lib/models/utils/userData.ts#unserializeUserData.
    """
    return json.loads(s) if s else {}


def serialize(d: dict) -> str:
    """Stored text ('' for no data).

    Basis: packages/lib/models/utils/userData.ts#serializeUserData.
    """
    return json.dumps(d, ensure_ascii=False, separators=(',', ':')) if d else ''


def set_user_data(user_data: dict, namespace: str, key: str, value, now_ms: int,
                  deleted: bool = False) -> dict:
    """User data after setting ``namespace/key``: unchanged when the same value
    is already there; else ``{"v": value, "t": now}`` plus ``"d": 1`` for a
    delete. The item is then saved with updated_time = now and user times kept.

    Basis: packages/lib/models/utils/userData.ts#setUserData, #setItemUserData,
    #deleteItemUserData (deletion stores v = 0, d = 1).
    """
    ud = {k: dict(v) for k, v in user_data.items()}
    ns = ud.setdefault(namespace, {})
    if key in ns and ns[key].get('v') == value:
        return user_data
    entry = {'v': value, 't': now_ms}
    if deleted:
        entry['d'] = 1
    ns[key] = entry
    return ud


def get_user_data(user_data: dict, namespace: str, key: str):
    """Value of ``namespace/key``, or None when absent or deleted.

    Basis: packages/lib/models/utils/userData.ts#getUserData, #hasUserData.
    """
    e = user_data.get(namespace, {}).get(key)
    if not e or e.get('d'):
        return None
    return e.get('v')


def merge_user_data(target: dict, source: dict) -> dict:
    """Merge two user data objects key by key, keeping the entry with the
    larger ``t`` (ours on a tie).

    Basis: packages/lib/models/utils/userData.ts#mergeUserData (used when a
    sync conflict is resolved).
    """
    out = {k: dict(v) for k, v in target.items()}
    for ns_name, ns in source.items():
        if ns_name not in out:
            out[ns_name] = dict(ns)
        for k, v in ns.items():
            if out[ns_name].get(k) and out[ns_name][k].get('t', 0) >= v.get('t', 0):
                continue
            out[ns_name][k] = dict(v)
    return out
