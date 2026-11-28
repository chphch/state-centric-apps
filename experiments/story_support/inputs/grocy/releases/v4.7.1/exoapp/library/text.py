"""Text helpers of Grocy v4.7.1 that the state schema cannot express.

Standard library only. Values are in their stored form (text, numbers).
"""

from html import escape
from html.parser import HTMLParser
import re
import time

# HTMLPurifier configuration of BaseApiController#GetParsedAndFilteredRequestBody
_ALLOWED_TAGS = {
    'div': set(), 'b': set(), 'strong': set(), 'i': set(), 'em': set(), 'u': set(),
    'a': {'href', 'title', 'target'},
    'iframe': {'src', 'width', 'height', 'frameborder'},
    'ul': set(), 'ol': set(), 'li': set(), 'p': {'style'}, 'br': set(),
    'span': {'style'}, 'img': {'style', 'width', 'height', 'alt', 'src'},
    'table': {'border', 'width', 'style'}, 'tbody': set(), 'tr': set(), 'td': set(), 'th': set(),
    'blockquote': set(), 'h1': set(), 'h2': set(), 'h3': set(), 'h4': set(), 'h5': set(), 'h6': set(),
}
_GLOBAL_ATTRS = {'style', 'class', 'id'}
_VOID_TAGS = {'br', 'img'}
_DROP_CONTENT = {'script', 'style'}
_CSS_ALLOWED = {
    'font', 'font-size', 'font-weight', 'font-style', 'font-family', 'text-decoration',
    'padding-left', 'color', 'background-color', 'text-align', 'width', 'height',
}
_URI_ATTRS = {'href', 'src'}
_URI_SCHEMES = {'data', 'http', 'https'}


def _clean_style(value):
    kept = []
    for decl in value.split(';'):
        if ':' not in decl:
            continue
        prop, val = decl.split(':', 1)
        prop = prop.strip().lower()
        if prop in _CSS_ALLOWED and 'expression' not in val.lower() and 'url(' not in val.lower():
            kept.append(f'{prop}:{val.strip()};')
    return ''.join(kept)


def _clean_uri(value):
    m = re.match(r'^\s*([A-Za-z][A-Za-z0-9+.-]*):', value)
    if m and m.group(1).lower() not in _URI_SCHEMES:
        return None
    return value


class _Purifier(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open = []
        self.drop_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_CONTENT:
            self.drop_depth += 1
            return
        if self.drop_depth or tag not in _ALLOWED_TAGS:
            return
        allowed = _ALLOWED_TAGS[tag] | _GLOBAL_ATTRS
        parts = []
        for name, value in attrs:
            if name not in allowed or value is None:
                continue
            if name == 'style':
                value = _clean_style(value)
                if not value:
                    continue
            if name in _URI_ATTRS:
                value = _clean_uri(value)
                if value is None:
                    continue
            parts.append(f' {name}="{escape(value, quote=True)}"')
        if tag in _VOID_TAGS:
            self.out.append(f'<{tag}{"".join(parts)} />')
        else:
            self.out.append(f'<{tag}{"".join(parts)}>')
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS and self.open and self.open[-1] == tag:
            self.open.pop()
            self.out.append(f'</{tag}>')

    def handle_endtag(self, tag):
        if tag in _DROP_CONTENT:
            self.drop_depth = max(0, self.drop_depth - 1)
            return
        if self.drop_depth or tag not in self.open:
            return
        while self.open:
            t = self.open.pop()
            self.out.append(f'</{t}>')
            if t == tag:
                break

    def handle_data(self, data):
        if not self.drop_depth:
            self.out.append(escape(data, quote=False))

    def result(self):
        while self.open:
            self.out.append(f'</{self.open.pop()}>')
        return ''.join(self.out)


def sanitize_html(value):
    """Filter one request body value as Grocy stores it.

    Booleans and lists are kept as they are; everything else is made a string
    (None -> '', numbers -> their text, as PHP's purify() casts), stripped of
    tags/attributes/CSS/URI schemes outside the app's allow-list, and finally
    '&amp;', '&gt;', '&lt;' are turned back into '&', '>', '<'.

    Basis: controllers/Api/BaseApiController.php#GetParsedAndFilteredRequestBody
    (HTMLPurifier with HTML.Allowed, CSS.AllowedProperties, URI.AllowedSchemes,
    HTML.SafeIframe with any source).
    """
    if isinstance(value, (bool, list, dict)):
        return value
    if value is None:
        text = ''
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    p = _Purifier()
    p.feed(text)
    p.close()
    out = p.result()
    return out.replace('&amp;', '&').replace('&gt;', '>').replace('&lt;', '<')


def unique_id(prefix=''):
    """PHP uniqid(): prefix + 8 hex digits of seconds + 5 hex digits of microseconds.

    Used for stock_id ('x' prefix for label-per-unit entries), transaction_id and
    correlation_id. Basis: services/StockService.php#AddProduct, #ConsumeProduct,
    #TransferProduct, #EditStockEntry (uniqid()).
    """
    t = time.time()
    sec = int(t)
    usec = int((t - sec) * 1_000_000)
    return f'{prefix}{sec:08x}{usec:05x}'


_FILE_NAME_RE = re.compile(r'^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$')


def is_valid_file_name(name):
    """True when a stored file name is acceptable: no / ? * ; : { } \\ and a dot
    with at least one character on both sides.

    Basis: helpers/extensions.php#IsValidFileName.
    """
    return bool(_FILE_NAME_RE.match(name or ''))


GROCYCODE_TYPES = ('p', 'b', 'c', 'r')  # product, battery, chore, recipe


def grocycode(type_, object_id, extra=()):
    """Build a Grocycode 'grcy:<type>:<id>[:<extra>...]'.

    Basis: helpers/Grocycode.php#__toString, #setFromData.
    """
    if type_ not in GROCYCODE_TYPES:
        raise ValueError('Unknown Grocycode type')
    return ':'.join(['grcy', type_, str(object_id)] + [str(e) for e in extra])


def parse_grocycode(code):
    """Parse a Grocycode; returns (type, id, extra) or None when it is not one.

    A product Grocycode with extra data names a stock entry: extra[0] is its stock_id.
    Basis: helpers/Grocycode.php#setFromCode, #Validate;
    services/StockService.php#GetProductIdFromBarcode.
    """
    parts = code.split(':')
    if len(parts) < 2 or parts[0] != 'grcy' or parts[1] not in GROCYCODE_TYPES:
        return None
    object_id = parts[2] if len(parts) > 2 else None
    return parts[1], object_id, parts[3:]
