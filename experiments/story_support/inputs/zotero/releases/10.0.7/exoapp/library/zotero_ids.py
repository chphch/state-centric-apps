"""Object keys of Zotero 10.0.7 (items, collections, saved searches).

Standard library only.
"""

import re
import secrets

KEY_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
_KEY_RE = re.compile(r"^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$")


def generate_object_key() -> str:
    """Return a new object key: 8 random characters from KEY_ALPHABET.

    Basis: `chrome/content/zotero/xpcom/data/dataObject.js#_generateKey` calls
    `Zotero.Utilities.generateObjectKey()`, which lives in the `xpcom/utilities`
    submodule (not in this checkout); the key form is the one the app's tests
    assert, `test/content/support.js` `zoteroObjectKeyRe =
    /^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$/` ("based on
    Zotero.Utilities::generateObjectKey()").
    """
    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(8))


def is_valid_object_key(key: str) -> bool:
    """True when `key` is 8 characters from KEY_ALPHABET.

    Basis: `chrome/content/zotero/xpcom/data/dataObjectUtilities.js#checkKey`
    (throws "key is not valid" when `Zotero.Utilities.isValidObjectKey` fails);
    form from `test/content/support.js` `zoteroObjectKeyRe`. Note that the
    storage-folder check `attachments.js#getStorageDirectoryByLibraryAndKey`
    is looser (`^[A-Z0-9]{8}$`).
    """
    return isinstance(key, str) and bool(_KEY_RE.match(key))
