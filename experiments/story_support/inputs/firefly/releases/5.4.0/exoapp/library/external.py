"""HTTP calls Firefly III 5.4.0 makes (effects outside the app). Standard library only."""
import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime


def password_is_pwned(password: str, timeout: float = 3.1415) -> bool:
    """Have I Been Pwned range check: GET https://api.pwnedpasswords.com/range/<first 5 hex of sha1>
    with headers User-Agent 'Firefly III v5.4.0' and Add-Padding 'true'; the password is pwned when the
    rest of the hash appears (case-insensitive) in the body. Any error, a 404 or a missing body counts
    as not pwned (the app lets the password through).
    Basis: ``app/Services/Password/PwndVerifierV2.php#validPassword``; ``app/Validation/FireflyValidator.php#validateSecurePassword``.
    """
    digest = hashlib.sha1(password.encode('utf-8')).hexdigest()
    prefix, rest = digest[:5], digest[5:]
    request = urllib.request.Request('https://api.pwnedpasswords.com/range/%s' % prefix,
                                     headers={'User-Agent': 'Firefly III v5.4.0', 'Add-Padding': 'true'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status == 404:
                return False
            body = response.read().decode('utf-8', 'replace')
    except Exception:
        return False
    return rest.lower() in body.lower()


def _version_parts(version: str) -> list:
    special = {'dev': 0, 'alpha': 1, 'a': 1, 'beta': 2, 'b': 2, 'RC': 3, 'rc': 3, '#': 4, 'pl': 5, 'p': 5}
    text = re.sub(r'[-_+]', '.', version)
    text = re.sub(r'(?<=\d)(?=[^\d.])|(?<=[^\d.])(?=\d)', '.', text)
    parts = []
    for part in text.split('.'):
        if part == '':
            continue
        if part.isdigit():
            parts.append((10, int(part)))
        else:
            parts.append((special.get(part, -1), 0))
    return parts


def version_compare(a: str, b: str) -> int:
    """PHP version_compare(a, b): -1, 0 or 1 (numbers compared numerically, dev < alpha < beta < RC < pl)."""
    pa, pb = _version_parts(a), _version_parts(b)
    for index in range(max(len(pa), len(pb))):
        left = pa[index] if index < len(pa) else (10, 0)
        right = pb[index] if index < len(pb) else (10, 0)
        if left != right:
            return -1 if left < right else 1
    return 0


def fetch_latest_release(channel: str, current_version: str, today: date,
                         endpoint: str = 'https://version.firefly-iii.org/index.json', minimum_age: int = 6) -> dict:
    """Ask the version server which release is newest on `channel` and phrase the result as the app does.

    GET endpoint with User-Agent 'FireflyIII/<version>/<channel>', timeout 3.1415 s; reads
    json['firefly_iii'][channel] {'version', 'date' (Y-m-d), 'is_beta', 'is_alpha'}. Returns
    {'level': 'error'|'info'|'success', 'message_key': translation key, 'params': {...}}:
    errors → level error; latest older than current → update_newer_version_alert; equal →
    update_current_version_alert; newer but released ≤ minimum_age days ago → just_new_release (info);
    else update_new_version_alert (success) with update_version_beta / update_version_alpha appended.
    Basis: ``app/Services/FireflyIIIOrg/Update/UpdateRequest.php#getUpdateInformation/#contactServer/#parseResult``;
    ``config/firefly.php`` (update_endpoint, update_minimum_age).
    """
    request = urllib.request.Request(endpoint, headers={'User-Agent': 'FireflyIII/%s/%s' % (current_version, channel)})
    try:
        with urllib.request.urlopen(request, timeout=3.1415) as response:
            if response.status != 200:
                return {'level': 'error', 'message_key': None, 'params': {'message': 'Error: %d' % response.status}}
            body = response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        return {'level': 'error', 'message_key': None, 'params': {'message': 'Error: %d' % error.code}}
    except Exception as error:
        return {'level': 'error', 'message_key': None, 'params': {'message': 'Guzzle: %s' % error}}
    try:
        data = json.loads(body)
    except ValueError:
        return {'level': 'error', 'message_key': None, 'params': {'message': 'Invalid JSON :('}}
    info = (data.get('firefly_iii') or {}).get(channel)
    if info is None:
        return {'level': 'error', 'message_key': None, 'params': {'message': 'Unknown update channel "%s" :(' % channel}}
    latest = info['version']
    released = datetime.strptime(info['date'], '%Y-%m-%d').date()
    compare = version_compare(latest, current_version)
    if compare == -1:
        return {'level': 'info', 'message_key': 'firefly.update_newer_version_alert',
                'params': {'your_version': current_version, 'new_version': latest}}
    if compare == 0:
        return {'level': 'info', 'message_key': 'firefly.update_current_version_alert', 'params': {'version': current_version}}
    if abs((today - released).days) <= minimum_age:
        return {'level': 'info', 'message_key': 'firefly.just_new_release',
                'params': {'version': latest, 'date': released.isoformat(), 'days': minimum_age}}
    extra = []
    if info.get('is_beta'):
        extra.append('firefly.update_version_beta')
    if info.get('is_alpha'):
        extra.append('firefly.update_version_alpha')
    return {'level': 'success', 'message_key': 'firefly.update_new_version_alert',
            'params': {'your_version': current_version, 'new_version': latest, 'date': released.isoformat()},
            'append': extra}
