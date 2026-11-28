"""ISBN cleaning and hyphenation of Zotero 4.0.29.19.

Standard library only. The registrant ranges come from the app's generated
file chrome/content/zotero/xpcom/isbn.js (read with `load_isbn_ranges`).
"""

import json
import re

_DASHES_RE = re.compile("[-­‐-―⁃−]+")
_ISBN_RE = re.compile(r"\b(?:97[89]\s*(?:\d\s*){9}\d|(?:\d\s*){9}[\dX])\b", re.ASCII)


def clean_isbn(s, dont_validate=False):
    """First ISBN-10/13 in `s` whose check digit is right (digits and X, no
    dashes), or None. With `dont_validate`, the first ISBN-shaped run.

    basis: chrome/content/zotero/xpcom/utilities.js "cleanISBN"
    """
    s = _DASHES_RE.sub("", s.upper())
    pos = 0
    while True:
        m = _ISBN_RE.search(s, pos)
        if not m:
            return None
        isbn = re.sub(r"\s+", "", m.group(0))
        if dont_validate:
            return isbn
        if len(isbn) == 10:
            total = sum(int(isbn[i]) * (10 - i) for i in range(9))
            total += 10 if isbn[9] == "X" else int(isbn[9])
            if total % 11 == 0:
                return isbn
        else:
            total = sum(int(isbn[i]) for i in range(0, 12, 2))
            total += sum(int(isbn[i]) * 3 for i in range(1, 12, 2))
            total += int(isbn[12])
            if total % 10 == 0:
                return isbn
        pos = m.start() + 1


def load_isbn_ranges(isbn_js_path):
    """Ranges table {'978'|'979': {group: [lo, hi, lo, hi, ...]}} from
    isbn.js: the JSON literal plus the alias assignments that follow it
    (e.g. ranges['978']['4']=ranges['978']['0']).

    basis: chrome/content/zotero/xpcom/isbn.js
    """
    with open(isbn_js_path, encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"var ranges = (\{.*?\});\s*\n", src, re.DOTALL)
    ranges = json.loads(m.group(1))
    ref = re.compile(r"ranges\['(\d+)'\]\['(\d+)'\]")
    for stmt in src[m.end():].split(";"):
        refs = ref.findall(stmt)
        if len(refs) < 2:
            continue
        sp, sg = refs[-1]
        for p, g in refs[:-1]:
            ranges.setdefault(p, {})[g] = ranges[sp][sg]
    return ranges


def hyphenate_isbn(isbn, ranges, dont_validate=False):
    """ISBN with hyphens between prefix, group, registrant, publication and
    check digit; '' when invalid or outside the known ranges.

    basis: chrome/content/zotero/xpcom/utilities_internal.js "hyphenateISBN"
    """
    isbn = clean_isbn(isbn, dont_validate)
    if not isbn:
        return ""
    parts = []
    if len(isbn) == 10:
        ucc, i = "978", 0
    else:
        ucc = isbn[:3]
        if ucc not in ranges:
            return ""
        parts.append(ucc)
        i = 3
    group, found = "", False
    while i < len(isbn) - 3:
        group += isbn[i]
        if group in ranges[ucc]:
            parts.append(group)
            found = True
            break
        i += 1
    if not found:
        return ""
    reg = ranges[ucc][group]
    registrant, found = "", False
    i += 1
    while not found and i < len(isbn) - 2:
        registrant += isbn[i]
        j = 0
        while j < len(reg) and len(registrant) >= len(reg[j]):
            if len(registrant) == len(reg[j]) and reg[j] <= registrant <= reg[j + 1]:
                parts.append(registrant)
                found = True
                break
            j += 2
        i += 1
    if not found:
        return ""
    parts.append(isbn[i:len(isbn) - 1])
    parts.append(isbn[-1])
    return "-".join(parts)


def hyphenate_isbn_field(value, ranges):
    """Value stored in the ISBN field: each ISBN in the text (split on commas,
    semicolons or spaces) hyphenated and joined by single spaces, but only
    when every piece is a valid ISBN; otherwise the value as given.

    basis: chrome/content/zotero/xpcom/data/item.js#setField (ISBN branch)
    """
    pieces = re.split(r"\s*[,;]\s*|\s+", ("" + str(value)).strip())
    out = []
    for p in pieces:
        h = hyphenate_isbn(p, ranges)
        if not h:
            return value
        out.append(h)
    return " ".join(out)
