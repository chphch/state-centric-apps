"""User, session, API key and permission logic of Grocy v4.7.1.

Standard library only.
"""

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime

ACCESS = 1
REMEMBER_ME = 2
EXPIRATION_SECONDS = {ACCESS: 864000, REMEMBER_ME: 15552000}  # 10 days, 180 days


def _b64(b):
    return base64.b64encode(b).decode().rstrip('=')


def _unb64(s):
    return base64.b64decode(s + '=' * (-len(s) % 4))


def password_hash(password):
    """Hash a password for grocy.users.password.

    The app uses PHP password_hash(PASSWORD_ARGON2ID); Python's standard library has no
    Argon2, so this stores scrypt in PHC form '$scrypt$ln=15,r=8,p=1$<salt>$<hash>'
    (questions file Q6).
    Basis: services/UsersService.php#CreateUser, #EditUser.
    """
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
    return f'$scrypt$ln=15,r=8,p=1${_b64(salt)}${_b64(dk)}'


def password_verify(password, stored):
    """Check a password against a stored hash (login).

    Supports the scrypt form of password_hash; argon2id hashes made by the PHP app
    cannot be checked with the standard library and raise NotImplementedError (Q6).
    Basis: middleware/Auth/DefaultAuthMiddleware.php#ProcessLogin (password_verify).
    """
    if stored.startswith('$scrypt$'):
        _e, _alg, params, salt, digest = stored.split('$')
        p = dict(kv.split('=') for kv in params.split(','))
        dk = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=2 ** int(p['ln']), r=int(p['r']),
                            p=int(p['p']), maxmem=64 * 1024 * 1024, dklen=len(_unb64(digest)))
        return hmac.compare_digest(dk, _unb64(digest))
    if stored.startswith('$argon2'):
        raise NotImplementedError('argon2id verification needs a non-standard library')
    return False


def display_name(user):
    """'first last' when both are set, else the one set, else the username.

    Basis: migrations/0125.sql#users_dto; helpers/extensions.php#GetUserDisplayName.
    """
    first, last = user.get('first_name') or '', user.get('last_name') or ''
    if not first and last:
        return last
    if not last and first:
        return first
    if first and last:
        return f'{first} {last}'
    return user['username']


def token_hash(token):
    """Lower-case hex SHA-256 of a session token; what grocy.sessions stores.

    Basis: services/SessionService.php#CreateToken, #ValidateToken.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def new_session_token(token_type, now_epoch):
    """A new session token: (token for the cookie, its hash, expires text).

    Token = 32 random bytes as 64 hex digits; expires = now + 10 days (access) or
    + 180 days (remember me), server local time 'YYYY-MM-DD HH:MM:SS'.
    Basis: services/SessionService.php#CreateToken.
    """
    token = secrets.token_hex(32)
    expires = datetime.fromtimestamp(now_epoch + EXPIRATION_SECONDS.get(token_type, 0)).strftime('%Y-%m-%d %H:%M:%S')
    return token, token_hash(token), expires


def new_api_key():
    """A new API key: 24 random bytes as 48 hex digits (expires '2999-12-31 23:59:59').

    Basis: services/ApiKeyService.php#CreateApiKey.
    """
    return secrets.token_hex(24)


def _subtree(node_id, hierarchy):
    children = {}
    for h in hierarchy:
        children.setdefault(h.get('parent'), []).append(h['id'])
    out, stack = set(), [node_id]
    while stack:
        n = stack.pop()
        if n in out:
            continue
        out.add(n)
        stack.extend(children.get(n, []))
    return out


def has_permission(user_id, permission, user_permissions, hierarchy):
    """True when the user holds the named permission: a granted node grants itself and
    every node below it in grocy.permission_hierarchy.

    Basis: migrations/0110.sql#permission_tree, #user_permissions_resolved;
    controllers/Users/User.php#HasPermission.
    """
    names = {h['id']: h['name'] for h in hierarchy}
    for up in user_permissions:
        if up['user_id'] != user_id:
            continue
        if any(names.get(n) == permission for n in _subtree(up['permission_id'], hierarchy)):
            return True
    return False


def default_permission_rows(user_id, hierarchy, default_permissions):
    """user_permissions rows of a new user: one per node named in config DEFAULT_PERMISSIONS.

    Basis: services/UsersService.php#CreateUser.
    """
    return [{'user_id': user_id, 'permission_id': h['id']} for h in hierarchy if h['name'] in default_permissions]
