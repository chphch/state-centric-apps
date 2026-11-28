"""Share tokens and generated secrets of wger 1.7.

Basis: wger/utils/helpers.py (make_uid, make_token, check_token, password_generator),
wger/core/demo.py#create_temporary_user, and Django 1.8's
django.contrib.auth.tokens.PasswordResetTokenGenerator (default_token_generator), which the
app uses for read-only share links of PDFs and iCal files and for password reset links.
Standard library only.
"""

import base64
import datetime
import hashlib
import hmac
import random
import string
import uuid

KEY_SALT = "django.contrib.auth.tokens.PasswordResetTokenGenerator"
_EPOCH = datetime.date(2001, 1, 1)
_B36 = '0123456789abcdefghijklmnopqrstuvwxyz'


def _int_to_base36(i):
    if i < 36:
        return _B36[i]
    out = ''
    while i:
        i, n = divmod(i, 36)
        out = _B36[n] + out
    return out


def _base36_to_int(s):
    if len(s) > 13:
        raise ValueError('base36 too long')
    return int(s, 36)


def _salted_hmac(key_salt, value, secret):
    key = hashlib.sha1((key_salt + secret).encode('utf-8')).digest()
    return hmac.new(key, msg=value.encode('utf-8'), digestmod=hashlib.sha1)


def make_uid(user_id):
    """URL-safe base64 of the account id without padding.

    Basis: wger/utils/helpers.py#make_uid (django.utils.http.urlsafe_base64_encode).
    Returns text, e.g. make_uid(1) == 'MQ'.
    Called by the app (share links).
    """
    return base64.urlsafe_b64encode(str(user_id).encode('utf-8')).rstrip(b'\n=').decode('ascii')


def _make_token_with_timestamp(user_id, password_hash, last_login, timestamp, secret_key):
    ts_b36 = _int_to_base36(timestamp)
    login_timestamp = '' if last_login is None else last_login.replace(microsecond=0, tzinfo=None)
    value = str(user_id) + password_hash + str(login_timestamp) + str(timestamp)
    digest = _salted_hmac(KEY_SALT, value, secret_key).hexdigest()[::2]
    return '%s-%s' % (ts_b36, digest)


def make_token(user_id, password_hash, last_login, secret_key, today=None):
    """Share/reset token of an account.

    Basis: wger/utils/helpers.py#make_token; PasswordResetTokenGenerator.make_token (Django 1.8):
    '<days since 2001-01-01 in base36>-<every second hex char of HMAC-SHA1>' over
    id + password hash + last_login (seconds, naive) + days.
    user_id, password_hash: auth_user.id and auth_user.password; last_login a datetime or None;
    secret_key: the SECRET_KEY setting; today: the current date.
    Returns the token text. A password change or a new login makes older tokens invalid.
    Called by the app (share links on workout, schedule and plan pages; password reset).
    """
    today = today or datetime.date.today()
    return _make_token_with_timestamp(user_id, password_hash, last_login,
                                      (today - _EPOCH).days, secret_key)


def check_token(uidb64, token, users, secret_key, today=None, timeout_days=3):
    """Validate a share token from a URL.

    Basis: wger/utils/helpers.py#check_token; PasswordResetTokenGenerator.check_token.
    uidb64: the uid part of the URL; token: the token part.
    users: dict user_id -> (password_hash, last_login).
    timeout_days: PASSWORD_RESET_TIMEOUT_DAYS (Django default 3).
    Returns True when the token belongs to that account and is not older than timeout_days.
    Note: the app then serves the requested object by id without checking that it belongs to
    that account (wger/manager/views/pdf.py, ical.py, schedule.py, nutrition/views/plan.py).
    Called by the app.
    """
    today = today or datetime.date.today()
    if uidb64 is None or token is None:
        return False
    try:
        pad = '=' * (-len(uidb64) % 4)
        uid = int(base64.urlsafe_b64decode((uidb64 + pad).encode('ascii')).decode('utf-8'))
    except (ValueError, TypeError):
        return False
    if uid not in users:
        return False
    password_hash, last_login = users[uid]
    try:
        ts_b36, _hash = token.split('-')
        ts = _base36_to_int(ts_b36)
    except ValueError:
        return False
    expected = _make_token_with_timestamp(uid, password_hash, last_login, ts, secret_key)
    if not hmac.compare_digest(expected, token):
        return False
    return ((today - _EPOCH).days - ts) <= timeout_days


def password_generator(length=15):
    """Random password for members added by gym staff and password resets by staff.

    Basis: wger/utils/helpers.py#password_generator: letters and digits without
    'I', '1', 'l', 'O', '0', 'o'.
    Returns text of `length` characters.
    Called by the app (auth_user.C9, C10).
    """
    chars = string.ascii_letters + string.digits
    for ch in ('I', '1', 'l', 'O', '0', 'o'):
        chars = chars.replace(ch, '')
    rng = random.SystemRandom()
    return ''.join(rng.choice(chars) for _ in range(length))


def temporary_credentials():
    """Username and password of a guest account.

    Basis: wger/core/demo.py#create_temporary_user: uuid4().hex without its last two
    characters, for both.
    Returns (username, password), 30 hex characters each.
    Called by the app (auth_user.C2).
    """
    return uuid.uuid4().hex[:-2], uuid.uuid4().hex[:-2]
