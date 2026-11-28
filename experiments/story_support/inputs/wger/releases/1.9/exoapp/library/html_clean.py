"""HTML cleaning of exercise descriptions in wger 1.9.

Basis: app/wger/utils/generic_views.py#WgerFormMixin.form_valid (bleach.clean
with the whitelists of app/wger/utils/constants.py, strip=True) and
app/wger/exercises/models.py#Exercise.description_clean (bleach.clean with no
tags allowed, strip=True).
"""
from html import escape
from html.parser import HTMLParser

TAGS = ('strong', 'em', 'ul', 'ol', 'li', 'p')
STYLES = ('text-decoration',)


class _Cleaner(HTMLParser):
    def __init__(self, tags):
        super().__init__(convert_charrefs=True)
        self.tags = tags
        self.out = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.tags:
            return
        kept = []
        for name, value in attrs:
            if name == 'style' and value:
                decls = []
                for decl in value.split(';'):
                    if ':' in decl:
                        prop, val = decl.split(':', 1)
                        if prop.strip().lower() in STYLES:
                            decls.append('{0}: {1};'.format(prop.strip().lower(), val.strip()))
                if decls:
                    kept.append('style="{0}"'.format(escape(' '.join(decls))))
        self.out.append('<{0}{1}>'.format(tag, (' ' + ' '.join(kept)) if kept else ''))

    def handle_endtag(self, tag):
        if tag in self.tags:
            self.out.append('</{0}>'.format(tag))

    def handle_data(self, data):
        self.out.append(escape(data, quote=False))


def clean_description(html):
    """Exercise description as stored by the web form.

    Keeps the tags strong, em, ul, ol, li, p, keeps only a style attribute
    limited to text-decoration on them, removes every other tag but keeps its
    text, and escapes text. Returns text. Called by the app (exercise add and
    edit forms; the REST API stores the description unchanged).
    """
    p = _Cleaner(TAGS)
    p.feed(html or '')
    p.close()
    return ''.join(p.out)


def strip_tags(html):
    """The description with every tag removed (description_clean), used for
    plain-text display. Returns text. Called by the app."""
    p = _Cleaner(())
    p.feed(html or '')
    p.close()
    return ''.join(p.out)
