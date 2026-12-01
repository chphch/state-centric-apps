"""A small Markdown renderer (a helper of `render_note_html`), standard library only.

Renders: ATX and setext headings, paragraphs (a line break inside a paragraph is `<br>`, as the app's markdown-it runs
with `breaks`), fenced and indented code, block quotes, horizontal rules, bulleted and numbered lists (nested by
indentation), and inline code, strong, emphasis, links, images and bare http(s) links. A link or image whose address is
`:/<32 hex>` goes through `resource_url(id)` (the resource's file; None leaves it as written). Raw HTML in the text is
escaped, not passed through. Not rendered: tables, task-list check boxes, footnotes, `~~strike~~`, math, reference
links, entities beyond the escaping of & < > ".
"""
from __future__ import annotations

import html
import re
from typing import Callable, Optional

ResourceUrl = Callable[[str], Optional[str]]
FENCE = re.compile(r"^(\s{0,3})(`{3,}|~{3,})\s*([^`\s]*)")
HR = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
ATX = re.compile(r"^\s{0,3}(#{1,6})(?:\s+(.*?))?(?:\s+#+)?\s*$")
ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
RESOURCE = re.compile(r"^:/([0-9a-f]{32})$")


def _inline(text: str, resource_url: ResourceUrl) -> str:
    codes: list[str] = []

    def stash(m: re.Match) -> str:
        codes.append("<code>" + html.escape(m.group(2).strip(), quote=False) + "</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"(`+)(.+?)\1", stash, text)
    links: list[str] = []

    def target(url: str) -> str:
        m = RESOURCE.match(url)
        if m:
            resolved = resource_url(m.group(1))
            if resolved:
                return resolved
        return url

    def keep(markup: str) -> str:
        links.append(markup)
        return f"\x01{len(links) - 1}\x01"

    def image(m: re.Match) -> str:
        return keep(f'<img src="{html.escape(target(m.group(2)), quote=True)}" alt="{html.escape(m.group(1))}">')

    def link(m: re.Match) -> str:
        label = _emphasis(html.escape(m.group(1), quote=False))
        return keep(f'<a href="{html.escape(target(m.group(2)), quote=True)}">') + label + keep("</a>")

    text = re.sub(r"!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)", image, text)
    text = re.sub(r"\[([^\]]+)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)", link, text)
    text = re.sub(r"(?<![\"=\x01])\bhttps?://[^\s<>)\x00\x01]+",
                  lambda m: keep(f'<a href="{html.escape(m.group(0), quote=True)}">{html.escape(m.group(0), quote=False)}</a>'),
                  text)
    out = _emphasis(html.escape(text, quote=False))
    out = re.sub(r"\x01(\d+)\x01", lambda m: links[int(m.group(1))], out)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], out)


def _emphasis(text: str) -> str:
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"<strong>\2</strong>", text)
    return re.sub(r"(?<![\w*])([*_])(?=\S)(.+?)(?<=\S)\1(?![\w*])", r"<em>\2</em>", text)


def _list(lines: list[str], i: int, resource_url: ResourceUrl) -> tuple[str, int]:
    first = ITEM.match(lines[i])
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    items: list[list[str]] = []
    while i < len(lines):
        m = ITEM.match(lines[i])
        if m and len(m.group(1)) == base and m.group(2)[0].isdigit() == ordered:
            items.append([m.group(3)])
            i += 1
        elif items and lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) > base:
            items[-1].append(lines[i])
            i += 1
        elif items and not lines[i].strip() and i + 1 < len(lines) and ITEM.match(lines[i + 1]) \
                and len(ITEM.match(lines[i + 1]).group(1)) == base:
            i += 1
        else:
            break
    tag = "ol" if ordered else "ul"
    out = [f"<{tag}>"]
    for item in items:
        inner, rest = [item[0]], item[1:]
        nested = [ln for ln in rest]
        text = _inline(item[0], resource_url)
        body = ""
        if nested:
            indent = min(len(ln) - len(ln.lstrip()) for ln in nested)
            body = "\n" + render_blocks([ln[indent:] for ln in nested], resource_url)
        out.append(f"<li>{text}{body}</li>")
    out.append(f"</{tag}>")
    return "\n".join(out), i


def render_blocks(lines: list[str], resource_url: ResourceUrl) -> str:
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = FENCE.match(line)
        if m:
            fence, lang, code = m.group(2), m.group(3), []
            i += 1
            while i < len(lines) and not (lines[i].strip().startswith(fence[0] * len(fence))
                                          and set(lines[i].strip()) == {fence[0]}):
                code.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>" + html.escape("\n".join(code) + ("\n" if code else ""), quote=False)
                       + "</code></pre>")
            continue
        m = ATX.match(line)
        if m:
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2) or '', resource_url)}</h{n}>")
            i += 1
            continue
        if HR.match(line):
            out.append("<hr>")
            i += 1
            continue
        if line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote>\n" + render_blocks(quote, resource_url) + "\n</blockquote>")
            continue
        if ITEM.match(line):
            block, i = _list(lines, i, resource_url)
            out.append(block)
            continue
        if line.startswith(("    ", "\t")):
            code = []
            while i < len(lines) and (lines[i].startswith(("    ", "\t")) or not lines[i].strip()):
                code.append(re.sub(r"^(    |\t)", "", lines[i]))
                i += 1
            while code and not code[-1].strip():
                code.pop()
            out.append("<pre><code>" + html.escape("\n".join(code) + "\n", quote=False) + "</code></pre>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not (para and (FENCE.match(lines[i]) or ATX.match(lines[i])
                                                                        or HR.match(lines[i]) and not re.match(r"^\s*-+\s*$", lines[i])
                                                                        or lines[i].startswith(">") or ITEM.match(lines[i]))):
            if para and re.match(r"^\s*(=+|-+)\s*$", lines[i]):
                n = 1 if lines[i].strip()[0] == "=" else 2
                out.append(f"<h{n}>{_inline(' '.join(p.strip() for p in para), resource_url)}</h{n}>")
                para = []
                i += 1
                break
            para.append(lines[i].strip())
            i += 1
        if para:
            out.append("<p>" + "<br>\n".join(_inline(p, resource_url) for p in para) + "</p>")
    return "\n".join(out)


def render(markdown: str, resource_url: ResourceUrl = lambda _id: None) -> str:
    return render_blocks((markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"), resource_url)
