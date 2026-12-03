"""A minimal PDF writer for the export bodies (a helper module, server_worker.load_bodies): A4 pages of text in
Helvetica and Helvetica-Bold, with ∞ drawn from the Symbol font, and straight lines; standard library only. The app's
own PDF code uses reportlab, which casablanca's Python does not have; these bodies lay out the same content as plain
rows instead of reportlab's table styles.

    doc = Document(); page = doc.page(); page.text(x, y, "…", size=10, bold=False); page.line(x1, y1, x2, y2)
    doc.bytes() -> the PDF file
"""
from __future__ import annotations

A4 = (595.28, 841.89)  # points
SYMBOL_INFINITY = b"\xa5"  # the infinity sign in the Symbol font's encoding


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _runs(text: str) -> list[tuple[str, bytes]]:
    """The text as runs of (font, bytes): WinAnsi bytes for Helvetica, the Symbol font for ∞; a character neither has
    becomes '?'."""
    out: list[tuple[str, bytes]] = []
    for ch in text:
        if ch == "∞":
            font, raw = "sym", SYMBOL_INFINITY
        else:
            try:
                font, raw = "txt", ch.encode("cp1252")
            except UnicodeEncodeError:
                font, raw = "txt", b"?"
        if out and out[-1][0] == font:
            out[-1] = (font, out[-1][1] + raw)
        else:
            out.append((font, raw))
    return out


class Page:
    def __init__(self) -> None:
        self.ops: list[bytes] = []

    def text(self, x: float, y: float, text: str, size: float = 10, bold: bool = False) -> None:
        parts = [b"BT", f"{x:.2f} {y:.2f} Td".encode()]
        for font, raw in _runs(text):
            name = b"/F3" if font == "sym" else (b"/F2" if bold else b"/F1")
            parts.append(name + f" {size:g} Tf".encode())
            parts.append(b"(" + _escape(raw) + b") Tj")
        parts.append(b"ET")
        self.ops.append(b" ".join(parts))

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 0.5) -> None:
        self.ops.append(f"{width:g} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S".encode())


class Document:
    def __init__(self) -> None:
        self.pages: list[Page] = []

    def page(self) -> Page:
        p = Page()
        self.pages.append(p)
        return p

    def bytes(self) -> bytes:
        pages = self.pages or [Page()]
        objects: list[bytes] = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"",  # the page tree, written below once the pages have numbers
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Symbol >>",
        ]
        kids = []
        for p in pages:
            stream = b"\n".join(p.ops)
            objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
            content = len(objects)
            objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                           b"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>" % (*A4, content))
            kids.append(len(objects))
        objects[1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids)
                      + b"] /Count %d >>" % len(kids))
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
        return bytes(out)
