"""Object keys, object URIs, default names and group permissions of Zotero 6.0.0.

Standard library only. Every function works on values in their stored form
(keys as text, ids as integers, URIs as text).
"""

import re
import secrets

KEY_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
URI_PREFIX = "http://zotero.org/"
_KEY_RE = re.compile(r"^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$")
_URI_RE = re.compile(
    "^" + re.escape(URI_PREFIX)
    + r"(users|groups)/(local/)?(\w+)(?:/(publications|feeds/\w+))?"
    + r"(?:/(items|collections)/(\w+))?"
)


def generate_object_key():
    """Return a new 8-character object key.

    Basis: chrome/content/zotero/xpcom/data/dataObject.js#_generateKey calls
    Zotero.Utilities.generateObjectKey (submodule not in this folder); the
    alphabet is the one test/content/support.js#zoteroObjectKeyRe checks
    ("based on Zotero.Utilities::generateObjectKey()").
    """
    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(8))


def is_valid_object_key(key):
    """Return True when `key` is a valid item/collection/search key.

    Basis: chrome/content/zotero/xpcom/data/dataObjectUtilities.js#checkKey
    (Zotero.Utilities.isValidObjectKey) and test/content/support.js#zoteroObjectKeyRe.
    """
    return isinstance(key, str) and bool(_KEY_RE.match(key))


def random_string(length=8, chars="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"):
    """Return a random string, as used for setting account/localUserKey.

    Basis: chrome/content/zotero/xpcom/users.js#init (Zotero.randomString(8)).
    """
    return "".join(secrets.choice(chars) for _ in range(length))


def library_uri(library_type, *, user_id=None, local_user_key=None, group_id=None, feed_library_id=None):
    """Return the URI of a library.

    user: http://zotero.org/users/<userID>, or users/local/<localUserKey> before an
    account is linked; group: http://zotero.org/groups/<groupID>; feed:
    http://zotero.org/users/local/<localUserKey>/feeds/<libraryID>.
    Basis: chrome/content/zotero/xpcom/uri.js#getLibraryPath, #getLocalUserURI.
    """
    if library_type == "user":
        if user_id:
            return URI_PREFIX + "users/" + str(user_id)
        return URI_PREFIX + "users/local/" + local_user_key
    if library_type == "group":
        return URI_PREFIX + "groups/" + str(group_id)
    if library_type == "feed":
        return URI_PREFIX + "users/local/" + local_user_key + "/feeds/" + str(feed_library_id)
    raise ValueError("Unsupported library type " + repr(library_type))


def item_uri(library_uri_value, key):
    """Return the URI of an item: <library URI>/items/<key>.

    Basis: chrome/content/zotero/xpcom/uri.js#getItemURI, #_getObjectURI.
    """
    return library_uri_value + "/items/" + key


def collection_uri(library_uri_value, key):
    """Return the URI of a collection: <library URI>/collections/<key>.

    Basis: chrome/content/zotero/xpcom/uri.js#_getObjectURI.
    """
    return library_uri_value + "/collections/" + key


def parse_object_uri(uri):
    """Split a Zotero URI into its parts, or return None when it is not one.

    Returns {"libraryType": "users"|"groups", "local": bool, "id": str,
    "sub": "publications"|"feeds/<n>"|None, "objectType": "items"|"collections"|None,
    "key": str|None}. Basis: chrome/content/zotero/xpcom/uri.js (the URI regexp).
    """
    m = _URI_RE.match(uri or "")
    if not m:
        return None
    return {
        "libraryType": m.group(1),
        "local": bool(m.group(2)),
        "id": m.group(3),
        "sub": m.group(4),
        "objectType": m.group(5),
        "key": m.group(6),
    }


def next_name(name, existing_names, trim=False):
    """Return the first free numbered name ("Untitled", "Untitled 1", ...).

    Given 'Foo' and ['Foo'] returns 'Foo 1'; ['Foo', 'Foo 1'] -> 'Foo 2';
    ['Foo', 'Foo 2'] -> 'Foo 1'; with trim, 'Foo 1' and ['Foo', 'Foo 1'] -> 'Foo 2'.
    Basis: chrome/content/zotero/xpcom/utilities_internal.js#getNextName;
    chrome/content/zotero/zoteroPane.js#newCollection, #newSearch.
    """
    if trim:
        m = re.match(r"^(.+) \d+$", name)
        if m:
            name = m.group(1).strip()
    if name not in existing_names:
        return name
    # The callers pass only names that start with `name` (zoteroPane.js filters
    # with startsWith); like the app, the suffix is taken by position.
    suffixes = []
    for other in existing_names:
        m = re.match(r"^ (\d+)$", other[len(name):])
        if m:
            suffixes.append(int(m.group(1)))
    suffixes.sort()
    if not suffixes:
        return name + " 1"
    num = 1
    i = 0
    while i < len(suffixes) and suffixes[i] == num:
        while i + 1 < len(suffixes) and suffixes[i] == suffixes[i + 1]:
            i += 1
        i += 1
        num += 1
    return name + " " + str(num)


def group_permissions(group_json, user_id):
    """Return (editable, filesEditable) of a group library for the current user.

    Owner or admin: editable; files editable unless fileEditing is 'none'.
    Member: editable when libraryEditing is 'members'; files when fileEditing is
    'members' too. Others: neither.
    Basis: chrome/content/zotero/xpcom/data/groups.js#getPermissionsFromJSON.
    """
    if not group_json.get("owner"):
        raise ValueError("Invalid JSON provided for group data")
    if not user_id:
        raise ValueError("userID not provided")
    editable = False
    files_editable = False
    admins = group_json.get("admins") or []
    members = group_json.get("members") or []
    if group_json["owner"] == user_id or user_id in admins:
        editable = True
        if group_json.get("fileEditing") != "none":
            files_editable = True
    elif user_id in members:
        if group_json.get("libraryEditing") == "members":
            editable = True
            if group_json.get("fileEditing") == "members":
                files_editable = True
    return editable, files_editable
