"""Password hashes of wger 1.0, in the form wger.auth_user.password stores them.

wger 1.0 runs on Django 1.4 and keeps Django's password handling:
registration (`manager/views.py#registration`, `User.objects.create_user`),
sign-in (`manager/views.py#login`, `AuthenticationForm` -> `authenticate`)
and the password change (`manager/views.py#change_password`, which stores the
hash of the literal text 'new password').  Django 1.4's default hasher is
PBKDF2 with SHA-256, 10000 iterations and a 12-character salt; the stored form is
`pbkdf2_sha256$<iterations>$<salt>$<base64 hash>` (see the users in
`manager/fixtures/tests-user-data.json`).  Django 1.4 still checks the older
forms and, on a successful sign-in, rewrites a non-preferred form as
pbkdf2_sha256 (`django.contrib.auth.hashers.check_password` with the setter
`User.check_password` passes).

Standard library only.
"""

import base64
import hashlib
import hmac
import secrets
import string

PREFERRED_ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 10000
_SALT_CHARS = string.ascii_letters + string.digits

# The text auth_user.C2 stores, whatever the user typed as the new password.
CHANGED_PASSWORD_TEXT = "new password"


def make_salt(length=12):
    """Return a new random salt of `length` ASCII letters and digits.

    Basis: Django 1.4 `BasePasswordHasher.salt` -> `get_random_string()`
    (12 characters from a-z, A-Z, 0-9).  Called by the app.
    """
    return "".join(secrets.choice(_SALT_CHARS) for _ in range(length))


def _pbkdf2(raw, salt, iterations, digest):
    dk = hashlib.pbkdf2_hmac(digest, raw.encode("utf-8"), salt.encode("utf-8"), iterations)
    return base64.b64encode(dk).decode("ascii").strip()


def hash_password(raw, salt=None, iterations=DEFAULT_ITERATIONS):
    """Return the stored form of password `raw`.

    raw: the password text (any string).  salt: the salt to use, or None for a
    new one from make_salt().  iterations: PBKDF2 rounds, 10000 in Django 1.4.
    Returns 'pbkdf2_sha256$<iterations>$<salt>$<base64 of the 32-byte key>'.

    Basis: Django 1.4 `PBKDF2PasswordHasher.encode`, used by `set_password`
    in `manager/views.py#registration` (create_user) and
    `manager/views.py#change_password`.  Called by the app for auth_user.C1,
    auth_user.C2 (raw = CHANGED_PASSWORD_TEXT) and auth_user.C3.
    """
    if salt is None:
        salt = make_salt()
    if "$" in salt:
        raise ValueError("salt may not contain '$'")
    return "%s$%d$%s$%s" % (PREFERRED_ALGORITHM, iterations, salt,
                            _pbkdf2(raw, salt, iterations, "sha256"))


def check_password(raw, encoded):
    """Return True when password `raw` matches the stored value `encoded`.

    raw: the typed password.  encoded: the wger.auth_user.password value.
    Accepted forms (Django 1.4 default PASSWORD_HASHERS that the standard
    library can compute): pbkdf2_sha256$it$salt$hash, pbkdf2_sha1$it$salt$hash,
    sha1$salt$hexhash, md5$salt$hexhash, and a bare 32-hex unsalted md5.
    Returns False for None, '', an unusable value ('!') or another form
    (bcrypt and crypt hashes, which the release's default settings would only
    meet if an operator set them).  Comparison is constant-time.

    Basis: Django 1.4 `django.contrib.auth.hashers.check_password`, reached
    from `manager/views.py#login` (AuthenticationForm) and
    `manager/views.py#change_password` (PasswordChangeForm.clean_old_password).
    Called by the app for session.C1 and auth_user.C2.
    """
    if raw is None or not encoded or encoded == "!":
        return False
    if len(encoded) == 32 and "$" not in encoded:
        computed = hashlib.md5(raw.encode("utf-8")).hexdigest()
        return hmac.compare_digest(computed, encoded.lower())
    parts = encoded.split("$")
    algorithm = parts[0]
    if algorithm in ("pbkdf2_sha256", "pbkdf2_sha1") and len(parts) == 4:
        _, iterations, salt, stored = parts
        try:
            iterations = int(iterations)
        except ValueError:
            return False
        digest = "sha256" if algorithm == "pbkdf2_sha256" else "sha1"
        return hmac.compare_digest(_pbkdf2(raw, salt, iterations, digest), stored)
    if algorithm in ("sha1", "md5") and len(parts) == 3:
        _, salt, stored = parts
        computed = hashlib.new(algorithm, (salt + raw).encode("utf-8")).hexdigest()
        return hmac.compare_digest(computed, stored)
    return False


def needs_rehash(encoded):
    """Return True when a correct sign-in should rewrite `encoded` (auth_user.C3).

    encoded: the wger.auth_user.password value.  True when it is not in the
    preferred pbkdf2_sha256 form.  Django 1.4 compares only the algorithm, not
    the iteration count.

    Basis: Django 1.4 `check_password` (`must_update = hasher.algorithm !=
    preferred.algorithm`).  Called by the app after check_password succeeds.
    """
    return not (encoded or "").startswith(PREFERRED_ALGORITHM + "$")
