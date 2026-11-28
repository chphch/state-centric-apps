"""HTML cleaning of exercise descriptions in wger 2.1. Standard library only."""

from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = ('b', 'i', 'strong', 'em', 'ul', 'ol', 'li', 'p')
ALLOWED_STYLES = ('text-decoration',)


def _clean_style(value):
    kept = []
    for decl in value.split(';'):
        if ':' not in decl:
            continue
        prop, val = decl.split(':', 1)
        prop = prop.strip().lower()
        if prop in ALLOWED_STYLES and val.strip():
            kept.append('%s: %s;' % (prop, val.strip()))
    return ' '.join(kept)


class _Cleaner(HTMLParser):

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            return
        parts = [tag]
        for name, value in attrs:
            if name == 'style' and value is not None:
                parts.append('style="%s"' % escape(_clean_style(value), quote=True))
        self.out.append('<%s>' % ' '.join(parts))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in ALLOWED_TAGS:
            self.out.append('</%s>' % tag)

    def handle_data(self, data):
        self.out.append(escape(data, quote=False))

    def handle_comment(self, data):
        pass


def clean_description(html):
    """Return the description with only the allowed markup.

    html: the description as sent. Keeps the tags b, i, strong, em, ul, ol, li
    and p; on them only a style attribute, reduced to its text-decoration
    declarations; drops every other tag but keeps its text; drops comments;
    escapes &, < and > in text. This follows ``bleach.clean(..., strip=True)``
    with the app's whitelists; bleach's exact serialisation (attribute order,
    quoting, entity spelling) may differ in detail.

    Basis: ``wger/exercises/api/views.py#ExerciseTranslationViewSet.perform_create`` and
    ``#perform_update``; ``wger/utils/constants.py#HTML_TAG_WHITELIST``.
    Called by the app (exercises_exercise.C1, C2).
    """
    cleaner = _Cleaner()
    cleaner.feed(html)
    cleaner.close()
    return ''.join(cleaner.out)
