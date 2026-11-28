"""Location lookup of Joplin v2.8.6 (effect outside the app: HTTP requests).

Standard library only.
"""

import json
import time
import urllib.request

_GEOIP_SERVICES = [
    ('ipwhois', 'https://ipwho.is/'),
    ('geoplugin', 'http://www.geoplugin.net/json.gp'),
]


def _fetch_json(url: str, timeout: float):
    with urllib.request.urlopen(url, timeout=timeout) as r:  # non-2xx raises HTTPError
        return json.loads(r.read().decode('utf-8'))


def current_position(timeout: float = 10.0) -> dict:
    """Return the device's approximate position from its IP address.

    Tries ipwho.is (``latitude``/``longitude``), then geoplugin.net
    (``geoplugin_latitude``/``geoplugin_longitude``, numeric strings); altitude
    is always 0. Returns ``{'timestamp': ms, 'coords': {'latitude',
    'longitude', 'altitude'}}``; raises RuntimeError when no service answers
    with a position.

    The caller (note creation) keeps a result for 10 minutes and writes it to
    the note's ``latitude``/``longitude``/``altitude`` only when the setting
    ``trackLocation`` is 1; on failure nothing is written.

    Basis: packages/lib/geolocation-node.ts#currentPosition (services
    ``ipwhois`` then ``geoplugin``); packages/lib/models/Note.ts#updateGeolocation.
    """
    errors = []
    for name, url in _GEOIP_SERVICES:
        try:
            r = _fetch_json(url, timeout)
            if name == 'ipwhois':
                if 'latitude' not in r or 'longitude' not in r:
                    raise ValueError('Invalid geolocation response: %s' % json.dumps(r))
                lat, lon = r['latitude'], r['longitude']
            else:
                if 'geoplugin_latitude' not in r or 'geoplugin_longitude' not in r:
                    raise ValueError('Invalid geolocation response: %s' % json.dumps(r))
                lat, lon = float(r['geoplugin_latitude']), float(r['geoplugin_longitude'])
            return {
                'timestamp': int(time.time() * 1000),
                'coords': {'longitude': lon, 'altitude': 0, 'latitude': lat},
            }
        except Exception as error:  # the app logs and tries the next service
            errors.append('%s: %s' % (name, error))
    raise RuntimeError('Could not get geolocation from any of the services: %s' % '; '.join(errors))
