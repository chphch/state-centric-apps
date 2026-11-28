"""Text handling of wger 1.7.

Basis: wger/utils/generic_views.py#WgerFormMixin.form_valid with wger/utils/constants.py
(HTML_TAG_WHITELIST, HTML_ATTRIBUTES_WHITELIST, HTML_STYLES_WHITELIST) and bleach.clean(strip=True);
wger/exercises/models.py#Exercise.description_clean; wger/core/templatetags/wger_extras.py#format_username.
Standard library only (html.parser in place of bleach).
"""

from html import escape
from html.parser import HTMLParser

TAGS = ('strong', 'em', 'ul', 'ol', 'li', 'p')
STYLES = ('text-decoration',)


class _Cleaner(HTMLParser):
    def __init__(self, keep_tags):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.keep = keep_tags
        self.out = []

    def _style(self, value):
        kept = []
        for decl in (value or '').split(';'):
            if ':' in decl:
                name, val = decl.split(':', 1)
                if name.strip().lower() in STYLES:
                    kept.append('%s: %s;' % (name.strip().lower(), val.strip()))
        return ' '.join(kept)

    def handle_starttag(self, tag, attrs):
        if tag in self.keep:
            style = None
            for name, value in attrs:
                if name == 'style':
                    style = self._style(value)
            if style:
                self.out.append('<%s style="%s">' % (tag, escape(style, quote=True)))
            else:
                self.out.append('<%s>' % tag)

    def handle_endtag(self, tag):
        if tag in self.keep:
            self.out.append('</%s>' % tag)

    def handle_data(self, data):
        self.out.append(escape(data, quote=False))


def clean_html(text):
    """Keep only the whitelisted HTML of exercise descriptions.

    Basis: WgerFormMixin.form_valid: bleach.clean(text, tags=('strong','em','ul','ol','li','p'),
    attributes={'*': 'style'}, styles=('text-decoration',), strip=True). Other tags are removed
    with their markup but their text is kept; other attributes and CSS properties are dropped.
    text: the submitted description.
    Returns the cleaned text.
    Called by the app on web writes of exercises_exercise.description (C1, C2); the REST API
    does not clean.
    """
    parser = _Cleaner(TAGS)
    parser.feed(text or '')
    parser.close()
    return ''.join(parser.out)


def strip_html(text):
    """The description with every tag removed.

    Basis: wger/exercises/models.py#Exercise.description_clean (bleach.clean(strip=True) with
    no allowed tag).
    Returns text.
    Called by the app (exercise page og:description).
    """
    parser = _Cleaner(())
    parser.feed(text or '')
    parser.close()
    return ''.join(parser.out)


def format_username(first_name, last_name, email, username):
    """Name the app shows for an account.

    Basis: wger/core/templatetags/wger_extras.py#format_username (User.get_full_name is
    '<first> <last>' stripped).
    Returns the full name when not empty, else the email when not empty, else the username.
    Called by the app (gym member lists, notes, contracts, inactive-members email).
    """
    full = ('%s %s' % (first_name or '', last_name or '')).strip()
    if full:
        return full
    if email:
        return email
    return username
