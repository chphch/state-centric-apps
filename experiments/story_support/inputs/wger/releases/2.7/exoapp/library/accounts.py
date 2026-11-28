"""Account rules and helpers of wger 2.7: guest credentials, API keys, the
mobile-app hand-off, password and email checks, profile values derived from or
checked against today, and exercise-contribution trust.
"""

import datetime
import re
import secrets
import uuid
from difflib import SequenceMatcher
from urllib.parse import quote
from zoneinfo import available_timezones

MIN_ACCOUNT_AGE_TO_TRUST = 21
REFRESH_TOKEN_LIFETIME_DAYS = 120
_STATE_RE = re.compile(r'\A[A-Za-z0-9_\-]+\Z')


def guest_credentials() -> tuple[str, str]:
    """(username, password) of a new guest account: each a uuid4 hex without its
    last two characters (30 characters). Basis: wger/core/demo.py#create_temporary_user."""
    return uuid.uuid4().hex[:-2], uuid.uuid4().hex[:-2]


def new_api_key() -> str:
    """A new API key: 40 random hexadecimal characters (DRF authtoken).
    Basis: wger/utils/api_token.py#create_token."""
    return secrets.token_hex(20)


def app_auth_redirect(token: str, state: str = '') -> str:
    """The hand-off redirect to the mobile app: 'wger://app-auth#token=<token>'
    plus '&state=<state>' when state is 1–128 characters of A-Za-z0-9_- (else
    dropped). Basis: wger/core/views/user.py#app_auth_handoff."""
    if state and (len(state) > 128 or not _STATE_RE.match(state)):
        state = ''
    fragment = f'token={quote(token, safe="")}'
    if state:
        fragment += f'&state={quote(state, safe="")}'
    return f'wger://app-auth#{fragment}'


def refresh_session_expiry(created: datetime.datetime) -> datetime.datetime:
    """When a long-lived refresh token's session expires: 120 days after it was made.
    Basis: wger/utils/headless_long_lived.py#mint_long_lived_refresh_token; settings HEADLESS_JWT_REFRESH_TOKEN_EXPIRES_IN."""
    return created + datetime.timedelta(days=REFRESH_TOKEN_LIFETIME_DAYS)


def password_problems(password: str, user_attributes: list[str], common_passwords: set[str]) -> list[str]:
    """Refusals of a new password (empty list = accepted): shorter than 8;
    entirely numeric; in ``common_passwords`` (the list Django ships, supplied by
    the host); a SequenceMatcher ratio ≥ 0.7 with the username, email (and its
    parts) or a name. Called by the app for rule auth_user.R3.
    Basis: settings/settings_global.py#AUTH_PASSWORD_VALIDATORS (Django validators)."""
    problems = []
    if len(password) < 8:
        problems.append('This password is too short. It must contain at least 8 characters.')
    if password.isdigit():
        problems.append('This password is entirely numeric.')
    if password.lower().strip() in common_passwords:
        problems.append('This password is too common.')
    pw = password.lower()
    for attr in user_attributes:
        if not attr:
            continue
        parts = re.split(r'\W+', attr.lower()) + [attr.lower()]
        if any(p and SequenceMatcher(a=pw, b=p).quick_ratio() >= 0.7
               and SequenceMatcher(a=pw, b=p).ratio() >= 0.7 for p in parts):
            problems.append('The password is too similar to the account data.')
            break
    return problems


def email_taken(email: str, own_user_id: int, accounts: list[dict]) -> bool:
    """Rule auth_user.R2 / account_emailaddress.R1: a non-empty email that another
    account uses as its email or holds as an address, compared case-insensitively.
    ``accounts`` is [{'user_id', 'emails': [all its addresses incl. auth_user.email]}].
    Basis: wger/core/forms.py#UserEmailForm.clean_email."""
    if not email:
        return False
    e = email.lower()
    return any(a['user_id'] != own_user_id and e in [x.lower() for x in a['emails'] if x]
               for a in accounts)


def age_from_birthdate(birthdate: datetime.date, today: datetime.date) -> int:
    """Full years from birthdate to today, stored when age is NULL.
    Basis: wger/core/signals.py#set_user_age."""
    return today.year - birthdate.year - ((today.month, today.day) < (birthdate.month, birthdate.day))


def birthdate_ok(birthdate: datetime.date, today: datetime.date) -> bool:
    """Rule core_userprofile.R3: today lies between the 10th and the 100th
    birthday (a 29 February birthday raises like the app's date.replace).
    Basis: wger/core/models/profile.py#birthdate_validator."""
    oldest = birthdate.replace(year=birthdate.year + 100)
    youngest = birthdate.replace(year=birthdate.year + 10)
    return youngest <= today <= oldest


def time_zone_ok(name: str) -> bool:
    """Rule core_userprofile.R7: '' or an IANA zone name.
    Basis: wger/core/models/profile.py#validate_timezone."""
    return name == '' or name in available_timezones()


def is_trustworthy(is_temporary: bool, date_joined: datetime.datetime, email_verified: bool,
                   today: datetime.date) -> bool:
    """Whether a (non-admin) account may add and change exercise data: not a
    guest, joined more than 21 days ago, and its email verified.
    Called by SQL for the rules exercises_*.R1.
    Basis: wger/core/models/profile.py#UserProfile.is_trustworthy."""
    if is_temporary:
        return False
    return (today - date_joined.date()).days > MIN_ACCOUNT_AGE_TO_TRUST and email_verified


def guest_expired(date_joined: datetime.datetime, now: datetime.datetime) -> bool:
    """A guest account the delete-temp-users job deletes: joined 7 days ago or more.
    Basis: wger/core/management/commands/delete-temp-users.py#Command.handle."""
    return now - date_joined >= datetime.timedelta(days=7)


def notification_language(request_language: str | None, known_codes: set[str]) -> str:
    """The language code stored as notification language at registration: the
    first part of the request language when the instance knows it, else 'en'.
    Basis: wger/utils/language.py#load_language; wger/core/account_adapter.py#WgerAccountAdapter.save_user."""
    code = (request_language or 'en').split('-')[0]
    return code if code in known_codes else 'en'
