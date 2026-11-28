"""Ids, keys and URIs of Zotero 3.0.8 objects.

Standard library only.
"""
import hashlib as _hashlib
import random as _random
import re as _re

# basis: xpcom/id.js#getKey (note: no L, no O, and 'XTZ' — there is no Y)
KEY_ALPHABET = "23456789ABCDEFGHIJKMNPQRSTUVWXTZ"
# basis: xpcom/utilities.js#randomString default alphabet
RANDOM_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz"
_CREATOR_KEY_RE = _re.compile(r"^[23456789ABCDEFGHIJKMNPQRSTUVWXTZ]{8}$")  # basis: data/creator.js#_checkValue
_STORAGE_KEY_RE = _re.compile(r"^[A-Z0-9]{8}$")  # basis: attachments.js#getStorageDirectoryByKey
BASE_URI = "http://zotero.org/"  # basis: xpcom/zotero.js ZOTERO_CONFIG.BASE_URI


def random_string(length=8, chars=None, rng=None):
    """basis: xpcom/utilities.js#randomString"""
    chars = chars or RANDOM_ALPHABET
    rng = rng or _random
    return "".join(chars[int(rng.random() * len(chars))] for _ in range(length or 8))


def generate_key(rng=None):
    """Key the app gives a new item, collection, creator, saved search or tag.

    basis: xpcom/id.js#getKey; data/item.js#_generateKey; collection.js, creator.js, tag.js, search.js #_generateKey
    """
    return random_string(8, KEY_ALPHABET, rng)


def generate_local_user_key(rng=None):
    """settings account/localUserKey, created the first time a local user URI is needed.

    basis: xpcom/zotero.js#getLocalUserKey (Zotero.randomString(8))
    """
    return random_string(8, None, rng)


def is_valid_creator_key(key):
    """basis: xpcom/data/creator.js#_checkValue (case 'key')"""
    return bool(_CREATOR_KEY_RE.match(key or ""))


def is_valid_storage_key(key):
    """basis: xpcom/attachments.js#getStorageDirectoryByKey"""
    return isinstance(key, str) and bool(_STORAGE_KEY_RE.match(key))


def free_id(used_ids):
    """Primary key the app picks for a new items/creators/creatorData/collections/savedSearches/
    tags/itemDataValues row: the lowest unused id counting up from 1 (the app scans ranges of
    10000 ids from the lowest it has not handed out this session and falls back to MAX()+1).

    basis: xpcom/id.js#get, #_getNextAvailable, #_loadAvailable, #_getNext
    """
    used = set(used_ids)
    i = 1
    while i in used:
        i += 1
    return i


def library_key_hash(library_id, key):
    """'<libraryID or 0>_<key>' — the form saved-search conditions use for collections and searches.

    basis: xpcom/data/dataObjects.js#makeLibraryKeyHash
    """
    return "%s_%s" % (library_id if library_id else 0, key)


def parse_library_key_hash(value):
    """basis: xpcom/data/dataObjects.js#parseLibraryKeyHash"""
    parts = (value or "").split("_")
    if len(parts) < 2 or not parts[1]:
        return None
    try:
        lib = int(parts[0])
    except ValueError:
        lib = 0
    return {"libraryID": lib or None, "key": parts[1]}


def library_uri(library_id, user_id, local_user_key, group_id_for_library):
    """URI of a library: personal -> users/<userID> or users/local/<localUserKey>; group -> groups/<groupID>.

    `group_id_for_library` maps libraryID -> groupID (zotero.groups).
    basis: xpcom/uri.js#getCurrentUserURI, #getLibraryURI, #getLibraryPath
    """
    if library_id:
        return BASE_URI + "groups/" + str(group_id_for_library[library_id])
    if user_id:
        return BASE_URI + "users/" + str(user_id)
    return BASE_URI + "users/local/" + local_user_key


def item_uri(library_id, key, user_id, local_user_key, group_id_for_library):
    """basis: xpcom/uri.js#getItemURI"""
    return library_uri(library_id, user_id, local_user_key, group_id_for_library) + "/items/" + key


def collection_uri(library_id, key, user_id, local_user_key, group_id_for_library):
    """basis: xpcom/uri.js#getCollectionURI"""
    return library_uri(library_id, user_id, local_user_key, group_id_for_library) + "/collections/" + key


def relation_key(subject, predicate, obj):
    """Key a relation has in sync data and in syncDeleteLog: md5 of 'subject_predicate_object'.

    basis: xpcom/data/relation.js#serialize
    """
    return _hashlib.md5((subject + "_" + predicate + "_" + obj).encode("utf-8")).hexdigest()
