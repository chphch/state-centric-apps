"""Ids, object keys and delete-log keys of Zotero 4.0.29.19.

Standard library only. Paths in "basis" are inside the app repository.
"""

import hashlib
import random
import re

#: Alphabet of keys made by this release (no 'L', 'Y': "add 'L' and 'Y' after 3.0.11 cut-off").
OBJECT_KEY_CHARS = "23456789ABCDEFGHIJKMNPQRSTUVWXZ"

#: Pattern a creator key must match when set explicitly (accepts 'L' and 'Y').
CREATOR_KEY_RE = re.compile(r"^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$")

DEFAULT_RANDOM_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def random_string(length=8, chars=None):
    """`length` characters drawn at random from `chars` (default 0-9A-Za-z;
    a falsy length means 8).

    basis: chrome/content/zotero/xpcom/utilities.js "randomString"
    """
    if not chars:
        chars = DEFAULT_RANDOM_CHARS
    if not length:
        length = 8
    rnd = random.SystemRandom()
    return "".join(chars[rnd.randrange(len(chars))] for _ in range(length))


def generate_object_key():
    """A new 8-character key for an item, collection, creator, tag or saved
    search.

    basis: chrome/content/zotero/xpcom/utilities.js "generateObjectKey";
    xpcom/data/item.js#_generateKey, xpcom/data/collection.js#_generateKey,
    xpcom/data/creator.js#_generateKey, xpcom/data/tag.js#_generateKey,
    xpcom/search.js#_generateKey
    """
    return random_string(8, OBJECT_KEY_CHARS)


def generate_local_user_key():
    """Value of `settings` account/localUserKey, made the first time a local
    user URI is needed before the user has synced.

    basis: chrome/content/zotero/xpcom/zotero.js#getLocalUserKey (Zotero.randomString(8))
    """
    return random_string(8)


def is_valid_creator_key(key):
    """True when `key` may be stored as a creator key.

    basis: chrome/content/zotero/xpcom/data/creator.js#_isValidKey, #_checkValue
    """
    return isinstance(key, str) and bool(CREATOR_KEY_RE.match(key))


def next_id(current_max_id, issued_this_session=0):
    """The id the app gives the next new row of items, collections, creators,
    creatorData, itemDataValues, savedSearches or tags: the counter starts at
    COALESCE(MAX(id)+1, 1) when first used in a session and each call returns
    the counter after incrementing it (so the first new row gets MAX+2).

    `current_max_id` is MAX(id) at the first use in the session (None for an
    empty table); `issued_this_session` is how many ids were already issued.

    basis: chrome/content/zotero/xpcom/id.js#get, #_getNext
    """
    start = (current_max_id + 1) if current_max_id is not None else 1
    return start + issued_this_session + 1


def relation_key(subject, predicate, object_):
    """Key of a relation in `syncDeleteLog`: hex MD5 of the UTF-8 text
    "<subject>_<predicate>_<object>".

    basis: chrome/content/zotero/xpcom/data/relation.js#serialize;
    chrome/content/zotero/xpcom/sync.js EventListener#notify
    """
    return hashlib.md5(("%s_%s_%s" % (subject, predicate, object_)).encode("utf-8")).hexdigest()


def setting_delete_key(library_id, setting):
    """libraryID and key written to `syncDeleteLog` for a deleted synced
    setting: (libraryID or 0, setting); the notifier id is "<libraryID>/<setting>".

    basis: chrome/content/zotero/xpcom/syncedSettings.js#setSynchronous;
    chrome/content/zotero/xpcom/sync.js EventListener#notify (type 'setting')
    """
    return (int(library_id or 0), setting)
