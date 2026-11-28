"""Users, passwords, sessions and API keys of Grocy v2.1.0 (commit e69346089472).

Rows are dicts keyed by the state schema's column names, values in their
stored form (moments as text 'YYYY-MM-DD HH:MM:SS', server local time).
Standard library only. Paths are relative to the app repository.
"""

import hmac
import re
import secrets
import warnings
from datetime import datetime, timedelta

ALPHANUMERIC = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'

try:  # the crypt module is the standard library's only bcrypt (removed in Python 3.13)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DeprecationWarning)
        import crypt as _crypt
except ImportError:  # pragma: no cover - depends on the Python version
    _crypt = None


def random_string(length: int, allowed_chars: str = ALPHANUMERIC) -> str:
    """A random text of `length` characters from allowed_chars.

    Session keys and API keys are random_string(50). The app draws with PHP
    rand(), which is not a secure source; this uses `secrets` with the same
    alphabet and length.
    basis: helpers/extensions.php#RandomString; services/SessionService.php#GenerateSessionKey; services/ApiKeyService.php#GenerateApiKey.
    """
    return ''.join(secrets.choice(allowed_chars) for _ in range(int(length)))


def hash_password(password: str) -> str:
    """The stored form of a password: a bcrypt hash like PHP password_hash.

    PHP's PASSWORD_DEFAULT in PHP 7 is bcrypt with cost 10, written
    '$2y$10$<22 salt chars><31 hash chars>'. This uses the crypt module's
    Blowfish method where the platform offers it and writes the '$2y$'
    prefix (the same algorithm as '$2b$'); it raises NotImplementedError
    where there is no bcrypt in the standard library.
    basis: services/UsersService.php#CreateUser; services/UsersService.php#EditUser; migrations/0027.php.
    """
    if _crypt is None or not hasattr(_crypt, 'METHOD_BLOWFISH'):
        raise NotImplementedError('bcrypt is not available in this Python standard library')
    salt = _crypt.mksalt(_crypt.METHOD_BLOWFISH, rounds=1024)
    hashed = _crypt.crypt(password, salt)
    if not hashed or not hashed.startswith('$2'):
        raise NotImplementedError('the platform crypt() has no bcrypt')
    return '$2y$' + hashed[4:]


def verify_password(password: str, hashed: str) -> bool:
    """PHP password_verify for the bcrypt hashes the app stores.

    Tries the stored '$2y$' prefix and the equivalent '$2b$' with crypt();
    False for anything that does not verify. Raises NotImplementedError
    where there is no bcrypt in the standard library.
    basis: controllers/LoginController.php#ProcessLogin.
    """
    if not hashed:
        return False
    if _crypt is None:
        raise NotImplementedError('bcrypt is not available in this Python standard library')
    candidates = [hashed]
    if hashed.startswith('$2y$'):
        candidates.append('$2b$' + hashed[4:])
    for candidate in candidates:
        result = _crypt.crypt(password, candidate)
        if result and hmac.compare_digest(result[4:], candidate[4:]) and len(result) == len(candidate):
            return True
    return False


def password_needs_rehash(hashed: str) -> bool:
    """PHP password_needs_rehash(hash, PASSWORD_DEFAULT) in PHP 7.

    True unless the hash is bcrypt with cost 10 ('$2y$10$...'). The app then
    stores a fresh hash after a successful sign-in.
    basis: controllers/LoginController.php#ProcessLogin.
    """
    return re.match(r'^\$2y\$10\$[./A-Za-z0-9]{53}$', hashed or '') is None


def session_expires(now: datetime, stay_logged_in: bool) -> str:
    """When a new session expires: now + 30 days, or + 31220640000 s ("forever").

    stay_logged_in is the sign-in form's checkbox (`stay_logged_in == 'on'`).
    basis: services/SessionService.php#CreateSession; controllers/LoginController.php#ProcessLogin.
    """
    seconds = 31220640000 if stay_logged_in is True else 2592000
    return (now + timedelta(seconds=seconds)).strftime('%Y-%m-%d %H:%M:%S')


def is_valid_session(sessions: list, session_key, now: datetime):
    """The session row a cookie key signs in, or None.

    None for an empty key or when no row has that session_key with expires
    later than now (text comparison of 'YYYY-MM-DD HH:MM:SS'). The app then
    stamps the row's last_used (not kept in this schema).
    basis: services/SessionService.php#IsValidSession.
    """
    if not session_key:
        return None
    stamp = now.strftime('%Y-%m-%d %H:%M:%S')
    return next((s for s in sessions if s.get('session_key') == session_key
                 and s.get('expires') is not None and str(s['expires']) > stamp), None)


def is_valid_api_key(api_keys: list, api_key, now: datetime, key_type: str = 'default'):
    """The api_keys row a key lets in for key_type, or None.

    None for an empty key or when no row has that api_key, expires later
    than now and the key_type. The caller then sets its last_used to now
    (api_keys.C4).
    basis: services/ApiKeyService.php#IsValidApiKey.
    """
    if not api_key:
        return None
    stamp = now.strftime('%Y-%m-%d %H:%M:%S')
    return next((k for k in api_keys if k.get('api_key') == api_key and k.get('key_type') == key_type
                 and k.get('expires') is not None and str(k['expires']) > stamp), None)


def _php_empty(value):
    return value is None or value == '' or value == '0' or value == 0


def user_display_name(user: dict) -> str:
    """How the app names a user.

    "first last" when both are non-empty, the one that is non-empty when only
    one is, else the username. Empty follows PHP empty(): None, '' and '0'.
    basis: helpers/extensions.php#GetUserDisplayName.
    """
    first, last = user.get('first_name'), user.get('last_name')
    if _php_empty(first) and not _php_empty(last):
        return last
    if _php_empty(last) and not _php_empty(first):
        return first
    if not _php_empty(last) and not _php_empty(first):
        return '%s %s' % (first, last)
    return user.get('username')


def users_as_dto(users: list) -> list:
    """The users GET /api/users answers: each row without password, with display_name.

    basis: services/UsersService.php#GetUsersAsDto.
    """
    result = []
    for u in users:
        row = {k: v for k, v in u.items() if k != 'password'}
        row['display_name'] = user_display_name(u)
        result.append(row)
    return result
