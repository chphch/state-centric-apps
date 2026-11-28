"""reCAPTCHA check of wger 1.9.

Basis: the captcha.fields.ReCaptchaField (django-recaptcha 2.0.6) used in
app/wger/core/forms.py#RegistrationForm and #FeedbackAnonymousForm, with the
installation's RECAPTCHA_PRIVATE_KEY (app/wger/settings.tpl).
"""
import json
import urllib.parse
import urllib.request

VERIFY_URL = 'https://www.google.com/recaptcha/api/siteverify'


def verify(response_token, secret_key, remote_ip=None, timeout=10):
    """Ask Google whether a reCAPTCHA answer is valid.

    response_token: the 'g-recaptcha-response' value of the form;
    secret_key: RECAPTCHA_PRIVATE_KEY; remote_ip: the visitor's address.
    Returns True when Google answers success, False otherwise (also on a
    network error). Used for registration when USE_RECAPTCHA is true and the
    request is not from the Android/Amazon app, and for feedback from
    anonymous or guest users. Called by the app.
    """
    data = {'secret': secret_key, 'response': response_token}
    if remote_ip:
        data['remoteip'] = remote_ip
    body = urllib.parse.urlencode(data).encode()
    try:
        with urllib.request.urlopen(VERIFY_URL, data=body, timeout=timeout) as resp:
            return bool(json.loads(resp.read().decode()).get('success'))
    except Exception:
        return False
