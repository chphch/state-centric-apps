"""Account secrets and checks of wger 1.9 (Django 3.0 behaviour).

Basis: Django 3.0 auth as configured in app/wger/settings_global.py
(PBKDF2 hasher, AUTH_PASSWORD_VALIDATORS, default_token_generator),
app/wger/utils/helpers.py (make_uid, make_token, check_token,
password_generator), app/wger/core/demo.py#create_temporary_user,
app/wger/core/views/user.py#api_key (DRF Token), app/wger/core/forms.py,
app/wger/gym/forms.py#GymUserAddForm.
"""
import base64
import binascii
import datetime
import hashlib
import hmac
import os
import random
import re
import secrets
import string
import uuid
from difflib import SequenceMatcher

ITERATIONS = 180000          # Django 3.0 PBKDF2PasswordHasher
TOKEN_KEY_SALT = 'django.contrib.auth.tokens.PasswordResetTokenGenerator'


# ------------------------------------------------------------ passwords ---

def make_password(password, salt=None):
    """auth_user.password for a plain password.

    Returns 'pbkdf2_sha256$180000$<salt>$<base64 hash>' with a random
    12-character salt. Called by the app (registration, password change,
    reset, gym reset, new members, guests).
    """
    salt = salt or ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), ITERATIONS)
    return 'pbkdf2_sha256${0}${1}${2}'.format(ITERATIONS, salt, base64.b64encode(dk).decode().strip())


def check_password(password, encoded):
    """True when the plain password matches auth_user.password (pbkdf2_sha256
    hashes of any iteration count). Called by the app (login, account deletion
    confirmation, password change)."""
    try:
        algorithm, iterations, salt, hashed = encoded.split('$', 3)
    except ValueError:
        return False
    if algorithm != 'pbkdf2_sha256':
        return False
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(base64.b64encode(dk).decode().strip(), hashed)


def validate_password(password, username='', first_name='', last_name='', email='',
                      common_passwords=frozenset()):
    """Check of auth_user.R4; returns the list of failed checks (empty = ok).

    Checks, in Django's order: 'too_similar' (quick_ratio >= 0.7 between the
    lower-cased password and any user attribute or any of its \\W-separated
    parts), 'too_short' (< 8 characters), 'too_common' (in common_passwords —
    pass Django's list of 20 000 common passwords; it is data, not code),
    'numeric' (only digits).
    Called by the app on registration, password change and reset.
    """
    errors = []
    for value in (username, first_name, last_name, email):
        if not value:
            continue
        parts = re.split(r'\W+', value) + [value]
        for part in parts:
            if SequenceMatcher(a=password.lower(), b=part.lower()).quick_ratio() >= 0.7:
                errors.append('too_similar')
                break
        if 'too_similar' in errors:
            break
    if len(password) < 8:
        errors.append('too_short')
    if password.lower().strip() in common_passwords:
        errors.append('too_common')
    if password.isdigit():
        errors.append('numeric')
    return errors


def generate_password(length=15):
    """Random password without the look-alike characters I 1 l O 0 o.

    Used when a gym manager adds a member or resets a password. Returns text.
    Basis: wger/utils/helpers.py#password_generator. Called by the app.
    """
    chars = string.ascii_letters + string.digits
    for c in ('I', '1', 'l', 'O', '0', 'o'):
        chars = chars.replace(c, '')
    return ''.join(random.choice(chars) for _ in range(length))


def temporary_credentials():
    """Username and password of a guest account: two independent
    uuid4().hex[:-2] values (30 hex characters each).
    Basis: wger/core/demo.py#create_temporary_user. Called by the app."""
    return uuid.uuid4().hex[:-2], uuid.uuid4().hex[:-2]


def valid_username(username, context='registration'):
    """Check of auth_user.R2.

    context: 'registration' (1–150 of letters, digits, @ . + - _) or
    'gym_member' (same characters, 1–30). Returns True/False.
    Basis: Django UnicodeUsernameValidator; GymUserAddForm.username.
    Called by the app and SQL.
    """
    limit = 150 if context == 'registration' else 30
    return 1 <= len(username) <= limit and re.fullmatch(r'[\w.@+-]+', username) is not None


def new_api_key():
    """A new authtoken_token.key: 40 lowercase hex characters.
    Basis: rest_framework.authtoken Token.generate_key. Called by the app."""
    return binascii.hexlify(os.urandom(20)).decode()


# ------------------------------------------------- shared-link tokens ---

def encode_uid(user_id):
    """URL-safe base64 of the account id without padding ('1' -> 'MQ').
    Basis: wger/utils/helpers.py#make_uid."""
    return base64.urlsafe_b64encode(str(user_id).encode()).rstrip(b'\n=').decode()


def decode_uid(uidb64):
    """Inverse of encode_uid; returns an int or None when it is not one."""
    try:
        raw = base64.urlsafe_b64decode(uidb64.encode() + b'=' * (-len(uidb64) % 4))
        return int(raw)
    except (ValueError, binascii.Error):
        return None


def _int_to_base36(i):
    chars = '0123456789abcdefghijklmnopqrstuvwxyz'
    if i < 36:
        return chars[i]
    out = ''
    while i:
        i, n = divmod(i, 36)
        out = chars[n] + out
    return out


def _token(user_id, password_hash, last_login, days, secret_key):
    login = '' if last_login is None else \
        datetime.datetime.fromisoformat(last_login.replace('Z', '+00:00')).replace(
            microsecond=0, tzinfo=None).isoformat(' ')
    value = str(user_id) + password_hash + login + str(days)
    key = hashlib.sha1((TOKEN_KEY_SALT + secret_key).encode()).digest()
    digest = hmac.new(key, msg=value.encode(), digestmod=hashlib.sha1).hexdigest()[::2]
    return '{0}-{1}'.format(_int_to_base36(days), digest)


def make_token(user_id, password_hash, last_login, today, secret_key):
    """The (uidb64, token) pair of the shared PDF/iCal links of an account.

    password_hash: auth_user.password; last_login: auth_user.last_login
    (ISO text or None); today: 'YYYY-MM-DD'; secret_key: settings SECRET_KEY.
    Basis: make_token with Django 3.0 default_token_generator (days since
    2001-01-01, HMAC-SHA1). Called by the app (workout, schedule, plan pages).
    """
    days = (datetime.date.fromisoformat(today) - datetime.date(2001, 1, 1)).days
    return encode_uid(user_id), _token(user_id, password_hash, last_login, days, secret_key)


def check_token(token, user_id, password_hash, last_login, today, secret_key, timeout_days=3):
    """True when a shared-link token is valid for the account given by uidb64.

    The token is valid when it matches the account's current password hash
    and last login and is at most timeout_days (PASSWORD_RESET_TIMEOUT_DAYS)
    old. The app then serves the requested workout, schedule or plan whatever
    its owner. Basis: wger/utils/helpers.py#check_token. Called by the app.
    """
    try:
        ts_b36, _ = token.split('-')
        days = int(ts_b36, 36)
    except ValueError:
        return False
    if not hmac.compare_digest(_token(user_id, password_hash, last_login, days, secret_key), token):
        return False
    now = (datetime.date.fromisoformat(today) - datetime.date(2001, 1, 1)).days
    return now - days <= timeout_days
