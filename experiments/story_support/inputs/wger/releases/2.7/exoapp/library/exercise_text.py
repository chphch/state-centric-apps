"""Texts of the shared exercise database in wger 2.7: Markdown rendering and HTML
sanitising of descriptions, the near-duplicate name check, and the language
check of descriptions and comments.
"""

import html
import re
from difflib import SequenceMatcher
from html.parser import HTMLParser

ALLOWED_TAGS = {'b', 'strong', 'i', 'em', 'ul', 'ol', 'li', 'p'}
SIMILARITY_THRESHOLD = 0.85


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        elif tag in ALLOWED_TAGS:
            self.out.append(f'<{tag}>')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = max(0, self.skip - 1)
        elif tag in ALLOWED_TAGS:
            self.out.append(f'</{tag}>')

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


def sanitize_html(text: str) -> str:
    """Keep only b, strong, i, em, ul, ol, li and p, without attributes; other
    tags are dropped with their text kept (script/style content removed).
    Basis: wger/utils/markdown.py#sanitize_html (nh3.clean with these tags)."""
    if not text:
        return ''
    p = _Sanitizer()
    p.feed(text)
    p.close()
    return ''.join(p.out)


def _inline(text: str) -> str:
    text = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: f'<strong>{m.group(1) or m.group(2)}</strong>', text)
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)|(?<!_)_(?!_)(.+?)(?<!_)_(?!_)',
                  lambda m: f'<em>{m.group(1) or m.group(2)}</em>', text)
    return text


def render_markdown(text: str) -> str:
    """The stored ``description`` of a translation: Markdown (paragraphs, line
    breaks, bullet and numbered lists, emphasis, strong; raw HTML allowed) to
    HTML, then sanitize_html. This covers the CommonMark subset whose output
    survives sanitising; other constructs keep their text.
    Basis: wger/utils/markdown.py#render_markdown (markdown-it 'commonmark',
    breaks and html on, then nh3 with ALLOWED_TAGS);
    wger/exercises/models/translation.py#Translation.save."""
    if not text:
        return ''
    blocks, para, lst, kind = [], [], [], None

    def flush_para():
        if para:
            blocks.append('<p>' + '<br />\n'.join(_inline(line) for line in para) + '</p>')
            para.clear()

    def flush_list():
        nonlocal kind
        if lst:
            items = ''.join(f'<li>{_inline(i)}</li>' for i in lst)
            blocks.append(f'<{kind}>{items}</{kind}>')
            lst.clear()
            kind = None

    for raw in text.splitlines():
        line = raw.strip()
        bullet = re.match(r'^[-*+]\s+(.*)$', line)
        number = re.match(r'^\d+[.)]\s+(.*)$', line)
        if not line:
            flush_para()
            flush_list()
        elif bullet or number:
            flush_para()
            new_kind = 'ul' if bullet else 'ol'
            if kind and kind != new_kind:
                flush_list()
            kind = new_kind
            lst.append((bullet or number).group(1))
        else:
            flush_list()
            para.append(line)
    flush_para()
    flush_list()
    return sanitize_html('\n'.join(blocks))


def stored_description(description_source: str, description: str) -> str:
    """What a translation write stores in ``description``: rendered source when
    given, else the sanitised existing HTML.
    Basis: wger/exercises/models/translation.py#Translation.save."""
    if description_source:
        return render_markdown(description_source)
    return sanitize_html(description) if description else description


def normalise_name(name: str) -> str:
    """Lower-cased name without spaces, hyphens and underscores.
    Basis: wger/exercises/api/serializers.py#_normalise_name."""
    return re.sub(r'[\s\-_]+', '', name.strip().lower())


def _trigrams(text: str) -> set:
    grams = set()
    for word in re.findall(r'[^\W_]+', text.lower()):
        padded = f'  {word} '
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return grams


def trigram_similarity(a: str, b: str) -> float:
    """PostgreSQL pg_trgm ``similarity``: shared trigrams over all trigrams of
    the words padded with two leading and one trailing space.
    Basis: wger/exercises/api/serializers.py#_check_duplicates (TrigramSimilarity)."""
    ta, tb = _trigrams(a), _trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def similar_name(name: str, other_names: list[str], postgres: bool = True) -> str | None:
    """The first existing name in the same language that is too similar
    (≥ 0.85), else None. With PostgreSQL the trigram similarity decides (best
    match first); otherwise candidates within ±4 characters match when equal
    after normalising or with a SequenceMatcher ratio ≥ 0.85.
    Called by SQL for rule exercises_translation.R4.
    Basis: wger/exercises/api/serializers.py#_check_duplicates."""
    if postgres:
        scored = sorted(((trigram_similarity(o, name), o) for o in other_names), reverse=True)
        return next((o for s, o in scored if s >= SIMILARITY_THRESHOLD), None)
    norm = normalise_name(name)
    for other in other_names:
        if not len(name) - 4 <= len(other) <= len(name) + 4:
            continue
        on = normalise_name(other)
        if on == norm or SequenceMatcher(None, norm, on).ratio() >= SIMILARITY_THRESHOLD:
            return other
    return None


def language_matches(text: str, language_short_name: str, detect) -> str | None:
    """None when the detected language of ``text`` is ``language_short_name``,
    else the refusal message. ``detect`` is the detector the host supplies:
    a function text -> ISO 639-1 code or None; the app uses the lingua
    detector over all languages, which the standard library cannot reproduce.
    Called by SQL for rules exercises_translation.R3 and exercises_exercisecomment.R2.
    Basis: wger/exercises/api/validators.py#validate_language_matches."""
    code = detect(text)
    if code is None:
        return 'Could not detect the language of the text'
    if code.lower() != language_short_name.lower():
        return f'The detected language is {code}, not {language_short_name}'
    return None
