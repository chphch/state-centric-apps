"""Account computations of wger 2.1, over values in their stored form.

Standard library only. Dates are ISO 8601 text (``YYYY-MM-DD``), moments are
ISO 8601 text in UTC, booleans are 0/1 integers, as stored in the tables of the
state schema (wger.auth_user, wger.core_userprofile, wger.authtoken_token).
"""

import base64
import binascii
import datetime
import hashlib
import hmac
import os
import re
import secrets
import string
import uuid
from difflib import SequenceMatcher

PBKDF2_ALGORITHM = 'pbkdf2_sha256'
PBKDF2_ITERATIONS = 260000  # Django 3.2 PBKDF2PasswordHasher.iterations
SALT_CHARS = string.ascii_letters + string.digits
SALT_LENGTH = 22  # Django 3.2: ceil(salt_entropy 128 / log2(62))


def _date(value):
    """Return a datetime.date from 'YYYY-MM-DD' (or a longer ISO 8601 text)."""
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.datetime):
        return value.date()
    return datetime.date.fromisoformat(str(value)[:10])


def hash_password(raw, salt=None, iterations=PBKDF2_ITERATIONS):
    """Return the stored form of a password: ``pbkdf2_sha256$<iterations>$<salt>$<b64>``.

    raw: the password text. salt: the salt text; when None, 22 random letters
    and digits. iterations: PBKDF2 rounds (Django 3.2 default 260000).

    Basis: Django 3.2 ``django.contrib.auth.hashers.PBKDF2PasswordHasher.encode``,
    the default hasher of the app (``wger/settings_global.py`` sets no
    PASSWORD_HASHERS); used by registration (``wger/core/views/user.py#registration``),
    guest accounts (``wger/core/demo.py#create_temporary_user``) and password change.
    Called by the app.
    """
    if salt is None:
        salt = ''.join(secrets.choice(SALT_CHARS) for _ in range(SALT_LENGTH))
    if '$' in salt:
        raise ValueError('salt must not contain $')
    digest = hashlib.pbkdf2_hmac('sha256', raw.encode('utf-8'), salt.encode('utf-8'), int(iterations))
    encoded = base64.b64encode(digest).decode('ascii').strip()
    return '%s$%d$%s$%s' % (PBKDF2_ALGORITHM, int(iterations), salt, encoded)


def check_password(raw, encoded):
    """Return True when ``raw`` is the password stored as ``encoded``.

    raw: the password text given at login, account deletion or password change.
    encoded: wger.auth_user.password. An unusable password (starting with ``!``)
    or another algorithm never matches.

    Basis: Django ``django.contrib.auth.hashers.check_password``; used by
    ``wger/core/forms.py#PasswordConfirmationForm.clean_password``, the login
    form and ``wger/utils/helpers.py#EmailAuthBackend.authenticate``. Called by the app.
    """
    if not encoded or encoded.startswith('!'):
        return False
    try:
        algorithm, iterations, salt, _hash = encoded.split('$', 3)
    except ValueError:
        return False
    if algorithm != PBKDF2_ALGORITHM:
        return False
    candidate = hash_password(raw, salt, int(iterations))
    return hmac.compare_digest(candidate.encode('ascii'), encoded.encode('ascii'))


def validate_password(raw, username='', email='', first_name='', last_name='',
                      common_passwords=None):
    """Return the list of error messages for a new password; empty means accepted.

    raw: the new password text. username, email, first_name, last_name: the
    account's values (wger.auth_user), compared for similarity.
    common_passwords: set of lowercase common passwords (Django ships
    ``django/contrib/auth/common-passwords.txt.gz``, 20 000 entries); when None
    that check is skipped because the list is not part of this library.

    The four checks are the validators in ``wger/settings_global.py#AUTH_PASSWORD_VALIDATORS``
    with Django 3.2 defaults: UserAttributeSimilarityValidator (max_similarity
    0.7 over username, first_name, last_name, email and their \\W-split parts,
    using difflib quick_ratio), MinimumLengthValidator (8), CommonPasswordValidator,
    NumericPasswordValidator. The web registration form runs them through
    UserCreationForm and the API through ``validate_password``
    (``wger/core/api/serializers.py#UserRegistrationSerializer``).
    Called by the agent and by SQL (rule auth_user.R3).
    """
    errors = []
    attributes = {'username': username, 'first_name': first_name,
                  'last_name': last_name, 'email': email}
    for name, value in attributes.items():
        if not value or not isinstance(value, str):
            continue
        parts = re.split(r'\W+', value) + [value]
        similar = False
        for part in parts:
            if SequenceMatcher(a=raw.lower(), b=part.lower()).quick_ratio() >= 0.7:
                similar = True
                break
        if similar:
            label = {'username': 'username', 'first_name': 'first name',
                     'last_name': 'last name', 'email': 'email address'}[name]
            errors.append('The password is too similar to the %s.' % label)
            break
    if len(raw) < 8:
        errors.append('This password is too short. It must contain at least 8 characters.')
    if common_passwords is not None and raw.lower().strip() in common_passwords:
        errors.append('This password is too common.')
    if raw.isdigit():
        errors.append('This password is entirely numeric.')
    return errors


def is_trustworthy(is_superuser, is_temporary, date_joined, email_verified, today):
    """Return True when the user may add and change exercise data.

    is_superuser: wger.auth_user.is_superuser (0/1). is_temporary and
    email_verified: wger.core_userprofile columns (0/1). date_joined:
    wger.auth_user.date_joined (ISO 8601 text). today: 'YYYY-MM-DD'.
    Superusers always; guests never; others when more than 21 days passed
    since the day joined and the email is verified.

    Basis: ``wger/core/models/profile.py#UserProfile.is_trustworthy``, read by
    ``wger/exercises/api/permissions.py#CanContributeExercises``. Called by the app.
    """
    if int(is_superuser):
        return True
    if int(is_temporary):
        return False
    days = (_date(today) - _date(date_joined)).days
    return days > 21 and bool(int(email_verified))


def age_from_birthdate(birthdate, today):
    """Return the age in whole years on ``today`` of someone born on ``birthdate``.

    Both arguments 'YYYY-MM-DD'. Basis: ``wger/core/signals.py#set_user_age``
    (runs before a profile save when age is NULL and birthdate is set).
    Called by SQL (change core_userprofile.C3).
    """
    b = _date(birthdate)
    t = _date(today)
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def birthdate_valid(birthdate, today):
    """Return True when ``today`` lies between the 10th and the 100th birthday.

    birthdate, today: 'YYYY-MM-DD'. A 29 February birthdate makes the app's
    validator raise (``date.replace`` to a non-leap year), so the write fails;
    this returns False in that case.

    Basis: ``wger/core/models/profile.py#birthdate_validator``.
    Called by SQL (rule core_userprofile.R2).
    """
    b = _date(birthdate)
    t = _date(today)
    try:
        max_year = b.replace(year=b.year + 100)
        min_year = b.replace(year=b.year + 10)
    except ValueError:
        return False
    return not (t > max_year or t < min_year)


def new_guest_credentials():
    """Return (username, password) for a guest account: each ``uuid4().hex[:-2]`` (30 hex chars).

    Basis: ``wger/core/demo.py#create_temporary_user``. Called by the app (change auth_user.C5).
    """
    return uuid.uuid4().hex[:-2], uuid.uuid4().hex[:-2]


def new_api_key():
    """Return a new API key: 40 lowercase hex characters from 20 random bytes.

    Basis: Django REST framework ``rest_framework.authtoken.models.Token.generate_key``,
    used by ``wger/utils/api_token.py#create_token``. Called by the app
    (changes authtoken_token.C1, C2).
    """
    return binascii.hexlify(os.urandom(20)).decode()
