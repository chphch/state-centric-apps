"""Users and permissions of Grocy v4.2.0.

Rows are dicts with the column names of grocy.users,
grocy.permission_hierarchy and grocy.user_permissions. Standard library only.
"""


def display_name(user) -> str:
    """Display name of a user: "first last" when both are set, the one that
    is set, else the username.

    Basis: ``app/migrations/0125.sql#users_dto``; used for chore assignment
    order, calendar texts and journals.
    """
    first = user.get("first_name") or ""
    last = user.get("last_name") or ""
    if first == "" and last != "":
        return last
    if last == "" and first != "":
        return first
    if last != "" and first != "":
        return first + " " + last
    return user["username"]


def resolve_permissions(hierarchy, user_permissions, user_id) -> set:
    """Names of every permission the user has: each granted permission and
    everything below it in the hierarchy.

    Basis: ``app/migrations/0110.sql#permission_tree`` (recursive: a
    permission's subtree via ``parent``) and ``#user_permissions_resolved``;
    checked by ``app/controllers/Users/User.php#checkPermission`` before
    every write that names a permission.
    """
    children = {}
    for h in hierarchy:
        children.setdefault(h.get("parent"), []).append(h)
    by_id = {h["id"]: h for h in hierarchy}
    granted = [up["permission_id"] for up in user_permissions if up["user_id"] == user_id]
    names = set()
    stack = [by_id[g] for g in granted if g in by_id]
    seen = set()
    while stack:
        h = stack.pop()
        if h["id"] in seen:
            continue
        seen.add(h["id"])
        names.add(h["name"])
        stack.extend(children.get(h["id"], []))
    return names


def has_permission(hierarchy, user_permissions, user_id, permission: str) -> bool:
    """True when ``permission`` is among ``resolve_permissions``.

    Basis: ``app/controllers/Users/User.php#hasPermission``.
    """
    return permission in resolve_permissions(hierarchy, user_permissions, user_id)
