"""A minimal PDF writer for the documents wger 1.9 lets users download.

The app renders its PDFs with reportlab (app/wger/utils/pdf.py, A4, margins
1 cm, OpenSans fonts, tables). This writer, standard library only, lays the
same content out as lines of text on A4 pages with the built-in Helvetica
fonts; it is used by exports.py.
"""

A4 = (595.27, 841.89)   # points
CM = 28.3465


def _escape(text):
    return (text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)'))


def _latin1(text):
    return text.encode('latin-1', 'replace').decode('latin-1')


def render_pdf(lines, title='', author='wger Workout Manager', subject=''):
    """Lay out lines of text into a PDF document.

    lines: list of (text, style) where style is 'header' (14 pt bold),
    'bold' (10 pt bold), 'normal' (10 pt) or 'small' (8 pt); text outside
    Latin-1 is replaced by '?'.
    Returns the PDF bytes. Called by exports.py.
    """
    sizes = {'header': 14, 'bold': 10, 'normal': 10, 'small': 8}
    fonts = {'header': 'F2', 'bold': 'F2', 'normal': 'F1', 'small': 'F1'}
    width, height = A4
    left, top, bottom = CM, height - 0.5 * CM, 0.5 * CM
    pages, current, y = [], [], top
    for text, style in lines:
        size = sizes.get(style, 10)
        if y - size * 1.2 < bottom:
            pages.append(current)
            current, y = [], top
        y -= size * 1.2
        current.append('BT /{0} {1} Tf {2:.2f} {3:.2f} Td ({4}) Tj ET'.format(
            fonts.get(style, 'F1'), size, left, y, _escape(_latin1(text))))
    pages.append(current)

    objects = []

    def add(body):
        objects.append(body)
        return len(objects)

    font1 = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    font2 = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>')
    pages_id = len(objects) + 1 + 2 * len(pages) + 1
    kids = []
    for content in pages:
        stream = '\n'.join(content)
        cid = add('<< /Length {0} >>\nstream\n{1}\nendstream'.format(len(stream.encode('latin-1')), stream))
        pid = add('<< /Type /Page /Parent {0} 0 R /MediaBox [0 0 {1} {2}] '
                  '/Resources << /Font << /F1 {3} 0 R /F2 {4} 0 R >> >> /Contents {5} 0 R >>'.format(
                      pages_id, width, height, font1, font2, cid))
        kids.append(pid)
    info = add('<< /Title ({0}) /Author ({1}) /Subject ({2}) >>'.format(
        _escape(_latin1(title)), _escape(_latin1(author)), _escape(_latin1(subject))))
    assert len(objects) + 1 == pages_id
    add('<< /Type /Pages /Kids [{0}] /Count {1} >>'.format(
        ' '.join('{0} 0 R'.format(k) for k in kids), len(kids)))
    catalog = add('<< /Type /Catalog /Pages {0} 0 R >>'.format(pages_id))

    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += '{0} 0 obj\n{1}\nendobj\n'.format(i, body).encode('latin-1')
    xref = len(out)
    out += 'xref\n0 {0}\n0000000000 65535 f \n'.format(len(objects) + 1).encode()
    for off in offsets:
        out += '{0:010d} 00000 n \n'.format(off).encode()
    out += 'trailer\n<< /Size {0} /Root {1} 0 R /Info {2} 0 R >>\nstartxref\n{3}\n%%EOF\n'.format(
        len(objects) + 1, catalog, info, xref).encode()
    return bytes(out)
