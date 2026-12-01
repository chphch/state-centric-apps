"""Evernote (.enex) import of Joplin v0.10.65 — reading the file and converting notes.

Basis: CliClient/app/import-enex.js (file reading, note fields) and
CliClient/app/import-enex-md-gen.js (ENML -> markdown). The app parses with
sax-js in strict mode; this uses the standard library's expat SAX parser and
reproduces sax-js's text events (text is delivered as one piece at the next
tag; CDATA is delivered separately).

`read_enex_notes` returns the rows to write (notes.C11, resources.C3,
tags.C3, note_tags.C3); it writes nothing itself.
"""

import base64
import datetime
import io
import re
import uuid
import xml.sax
import xml.sax.handler

from _joplin_items import round_coordinates

BLOCK_OPEN = "[[BLOCK_OPEN]]"
BLOCK_CLOSE = "[[BLOCK_CLOSE]]"
NEWLINE = "[[NEWLINE]]"
NEWLINE_MERGED = "[[MERGED]]"
SPACE = "[[SPACE]]"


class EnexError(Exception):
    pass


# --------------------------------------------------------------------------
# sax-js-like event source
# --------------------------------------------------------------------------

_LexicalBase = getattr(xml.sax.handler, "LexicalHandler", object)  # Python < 3.10 has no class, same protocol


class _SaxJsAdapter(xml.sax.handler.ContentHandler, _LexicalBase):
    """Turns expat callbacks into sax-js style events: opentag(name, attrs),
    closetag(name), text(text) (accumulated until the next tag), cdata(data).
    An entity that is not one of XML's five is an error, as in sax-js strict
    mode (the app's conversion then fails; questions Q24)."""

    def __init__(self, on_open, on_close, on_text, on_cdata):
        super().__init__()
        self.on_open, self.on_close, self.on_text, self.on_cdata = on_open, on_close, on_text, on_cdata
        self.buf = []
        self.cdata = None
        self.depth = 0

    def _flush(self):
        if self.buf:
            text = "".join(self.buf)
            self.buf = []
            if self.depth > 0:
                self.on_text(text)

    def startElement(self, name, attrs):
        self._flush()
        self.depth += 1
        self.on_open(name, dict(attrs))

    def endElement(self, name):
        self._flush()
        self.on_close(name)
        self.depth -= 1

    def characters(self, content):
        if self.cdata is not None:
            self.cdata.append(content)
        else:
            self.buf.append(content)

    def startCDATA(self):
        self._flush()
        self.cdata = []

    def endCDATA(self):
        data = "".join(self.cdata or [])
        self.cdata = None
        self.on_cdata(data)

    def skippedEntity(self, name):
        raise EnexError("Invalid character entity: &%s;" % name)

    def endDocument(self):
        self._flush()

    # LexicalHandler methods not used
    def comment(self, content):
        pass

    def startDTD(self, name, public_id, system_id):
        pass

    def endDTD(self):
        pass


def _parse(source, adapter):
    parser = xml.sax.make_parser()
    parser.setFeature(xml.sax.handler.feature_namespaces, False)
    parser.setFeature(xml.sax.handler.feature_external_ges, False)
    parser.setFeature(xml.sax.handler.feature_external_pes, False)
    parser.setContentHandler(adapter)
    parser.setProperty(xml.sax.handler.property_lexical_handler, adapter)
    if isinstance(source, str):
        # sax-js accepts whitespace before `<?xml ...?>` (common in ENEX CDATA); expat does not.
        parser.parse(io.BytesIO(source.lstrip().encode("utf-8")))
    else:
        parser.parse(source)


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

def enex_date_to_ms(s, zero_if_invalid=False):
    """ENEX time ('YYYYMMDDTHHmmssZ') -> epoch ms.

    Basis: CliClient/app/import-enex.js#dateToTimestamp (moment, non-strict:
    'Z' or an offset is honoured, no offset means local time). An absent or
    unreadable value gives 0 when zero_if_invalid, else raises "Invalid date".
    """
    m = re.match(r"^\s*(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z|[+-]\d{2}:?\d{2})?", s or "")
    if not m:
        if zero_if_invalid:
            return 0
        raise EnexError("Invalid date: " + str(s))
    y, mo, d, h, mi, se, tz = m.groups()
    try:
        if tz:
            dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), tzinfo=datetime.timezone.utc)
            if tz != "Z":
                sign = 1 if tz[0] == "+" else -1
                dt -= sign * datetime.timedelta(hours=int(tz[1:3]), minutes=int(tz[-2:]))
        else:
            dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(se)).astimezone()
    except ValueError:
        if zero_if_invalid:
            return 0
        raise EnexError("Invalid date: " + s)
    return int(dt.timestamp() * 1000)


# --------------------------------------------------------------------------
# ENML -> markdown (import-enex-md-gen.js)
# --------------------------------------------------------------------------

def _is_new_line_block(s):
    return s == BLOCK_OPEN or s == BLOCK_CLOSE


def _js_join_token(v):
    return v if isinstance(v, str) else "[object Object]"


def process_md_array_new_lines(md):
    """Basis: CliClient/app/import-enex-md-gen.js#processMdArrayNewLines."""
    md = list(md)
    while md and md[0] == BLOCK_OPEN:
        md.pop(0)
    while md and md[-1] == BLOCK_CLOSE:
        md.pop()

    temp, last = [], ""
    for v in md:
        if _is_new_line_block(last) and _is_new_line_block(v) and last == v:
            pass
        else:
            temp.append(v)
        last = v
    md = temp

    temp, last = [], ""
    for v in md:
        if last == BLOCK_CLOSE and v == BLOCK_OPEN:
            temp.pop()
            temp.append(NEWLINE_MERGED)
        else:
            temp.append(v)
        last = v
    md = temp

    temp, last = [], ""
    for v in md:
        if last == NEWLINE and (v == NEWLINE_MERGED or v == BLOCK_CLOSE):
            pass
        else:
            temp.append(v)
        last = v
    md = temp

    temp, last = [], ""
    for v in md:
        if last == NEWLINE and (v == NEWLINE_MERGED or v == BLOCK_OPEN):
            pass
        else:
            temp.append(v)
        last = v
    md = temp

    if len(md) > 2:
        if md[-2] == NEWLINE_MERGED and md[-1] == NEWLINE:
            md.pop()

    output, previous, start = "", "", True
    for v in md:
        if v in (BLOCK_CLOSE, BLOCK_OPEN, NEWLINE, NEWLINE_MERGED):
            add = "\n"
        elif v == SPACE:
            # The app compares the previous *added* text with the SPACE token,
            # which never matches, so only newlines and the start drop a space.
            if previous == SPACE or previous == "\n" or start:
                continue
            add = " "
        else:
            add = _js_join_token(v)
        start = False
        output += add
        previous = add

    if not output.strip():
        return ""
    return output


def _is_white(c):
    return c in ("\n", "\r", "\v", "\f", "\t", " ")


def _simplify(s):
    out, prev = [], False
    for c in s:
        w = _is_white(c)
        if not (prev and w):
            out.append(c)
        prev = w
    out = "".join(out)
    while out and _is_white(out[0]):
        out = out[1:]
    while out and _is_white(out[-1]):
        out = out[:-1]
    return out


def _collapse_and_append(lines, state, text):
    if state["inCode"]:
        lines.append("\t" + text)
        return lines
    while text and text[0] in ("\n", "\r"):
        text = text[1:]
    while text and text[-1] in ("\n", "\r"):
        text = text[:-1]
    space_left = bool(text) and text[0] == " "
    space_right = bool(text) and text[-1] == " "
    text = _simplify(text)
    if not space_left and not space_right and text == "":
        return lines
    if space_left:
        lines.append(SPACE)
    lines.append(text)
    if space_right:
        lines.append(SPACE)
    return lines


_ENEX_IMAGE_MIMES = ["image/cgm", "image/fits", "image/g3fax", "image/gif", "image/ief", "image/jp2", "image/jpeg",
                     "image/jpm", "image/jpx", "image/naplps", "image/png", "image/prs.btif", "image/prs.pti",
                     "image/t38", "image/tiff", "image/tiff-fx", "image/vnd.adobe.photoshop", "image/vnd.cns.inf2",
                     "image/vnd.djvu", "image/vnd.dwg", "image/vnd.dxf", "image/vnd.fastbidsheet", "image/vnd.fpx",
                     "image/vnd.fst", "image/vnd.fujixerox.edmics-mmr", "image/vnd.fujixerox.edmics-rlc",
                     "image/vnd.globalgraphics.pgb", "image/vnd.microsoft.icon", "image/vnd.mix",
                     "image/vnd.ms-modi", "image/vnd.net-fpx", "image/vnd.sealed.png",
                     "image/vnd.sealedmedia.softseal.gif", "image/vnd.sealedmedia.softseal.jpg", "image/vnd.svf",
                     "image/vnd.wap.wbmp", "image/vnd.xiff"]


def _js_id(value):
    """A resource id as JavaScript's string concatenation writes it: a missing id is `undefined`."""
    return "undefined" if value is None else str(value)


def _add_resource_tag(lines, resource, alt=""):
    """Basis: import-enex-md-gen.js#addResourceTag (no escaping; `alt == ""` uses resource.alt)."""
    tag_alt = resource.get("alt") if alt == "" else alt
    if not tag_alt:
        tag_alt = ""
    if resource.get("mime") in _ENEX_IMAGE_MIMES:
        lines += ["![", tag_alt, "](:/" + _js_id(resource.get("id")) + ")"]
    else:
        lines += ["[", tag_alt, "](:/" + _js_id(resource.get("id")) + ")"]
    return lines


_BLOCK = ("div", "p", "dl", "dd", "center")
_STRONG = ("strong", "b")
_EM = ("em", "i", "u")
_IGNORED_END = ("en-note", "en-todo", "span", "body", "html", "font", "br", "hr", "s", "tbody")
_LIST = ("ol", "ul")
_NEWLINE_ONLY_END = ("div", "p", "li", "h1", "h2", "h3", "h4", "h5", "dl", "dd", "center")
_CODE = ("pre", "code")


def _enex_xml_to_md_array(xml_text, resources):
    """Basis: import-enex-md-gen.js#enexXmlToMdArray. `resources` dicts are
    shared with the caller (a resource without id can receive the en-media
    hash as its id)."""
    resources = list(resources)
    state = {"inCode": False, "lists": [], "anchorAttributes": []}
    root = {"type": "text", "lines": [], "parent": None}
    cur = {"s": root}

    def on_text(text):
        _collapse_and_append(cur["s"]["lines"], state, text)

    def on_open(name, attrs):
        n = name.lower()
        section = cur["s"]
        lines = section["lines"]
        if n == "en-note":
            pass
        elif n in _BLOCK:
            lines.append(BLOCK_OPEN)
        elif n == "table":
            new = {"type": "table", "lines": [], "parent": section}
            lines.append(new)
            cur["s"] = new
        elif n == "tbody":
            pass
        elif n == "tr":
            if section["type"] != "table":
                raise EnexError("Found a <tr> tag outside of a table")
            new = {"type": "tr", "lines": [], "parent": section, "isHeader": False}
            lines.append(new)
            cur["s"] = new
        elif n in ("td", "th"):
            if section["type"] != "tr":
                raise EnexError("Found a <td> tag outside of a <tr>")
            if n == "th":
                section["isHeader"] = True
            new = {"type": "td", "lines": [], "parent": section}
            lines.append(new)
            cur["s"] = new
        elif n in _LIST:
            lines.append(BLOCK_OPEN)
            state["lists"].append({"tag": n, "counter": 1})
        elif n == "li":
            lines.append(BLOCK_OPEN)
            if not state["lists"]:
                raise EnexError("Found <li> tag without being inside a list")
            container = state["lists"][-1]
            if container["tag"] == "ul":
                lines.append("- ")
            else:
                lines.append("%d. " % container["counter"])
                container["counter"] += 1
        elif n in _STRONG:
            lines.append("**")
        elif n == "s":
            pass
        elif n == "a":
            state["anchorAttributes"].append(attrs)
            lines.append("[")
        elif n in _EM:
            lines.append("*")
        elif n == "en-todo":
            checked = attrs.get("checked")
            x = "X" if checked and checked.lower() == "true" else " "
            lines.append("- [" + x + "] ")
        elif n == "hr":
            lines += [NEWLINE, "----------------------------------------", NEWLINE, NEWLINE]
        elif n in ("h1", "h2", "h3", "h4", "h5", "h6"):
            lines += [BLOCK_OPEN, "#" * int(n[1]) + " "]
        elif n in _CODE:
            lines.append(BLOCK_OPEN)
            state["inCode"] = True
        elif n == "br":
            lines.append(NEWLINE)
        elif n == "en-media":
            h = attrs.get("hash")
            resource = None
            for i, r in enumerate(resources):
                if r.get("id") == h:
                    resource = r
                    del resources[i]
                    break
            if not resource:
                for r in resources:
                    if not r.get("id"):
                        r["id"] = h
                        break
            else:
                if resource.get("id"):
                    _add_resource_tag(lines, resource, attrs.get("alt"))
        else:
            pass  # span, font and unsupported tags are ignored

    def on_close(n):
        section = cur["s"]
        lines = section["lines"]
        if n == "en-note":
            pass
        elif n in _NEWLINE_ONLY_END:
            lines.append(BLOCK_CLOSE)
        elif n in ("td", "th", "tr", "table"):
            cur["s"] = section["parent"]
        elif n in _IGNORED_END:
            pass
        elif n in _LIST:
            lines.append(BLOCK_CLOSE)
            state["lists"].pop()
        elif n in _STRONG:
            lines.append("**")
        elif n in _EM:
            lines.append("*")
        elif n in _CODE:
            state["inCode"] = False
            lines.append(BLOCK_CLOSE)
        elif n == "a":
            attributes = state["anchorAttributes"].pop() if state["anchorAttributes"] else None
            url = attributes.get("href") if attributes and attributes.get("href") else ""
            if len(lines) < 1:
                raise EnexError("Invalid anchor tag closing")
            previous = lines[-1]
            if previous == "[":
                lines.pop()
                lines.append(url)
            elif not previous or previous == url:
                lines.pop()
                if lines:
                    lines.pop()
                lines.append(url)
            else:
                lines.append("](" + url + ")")
        else:
            pass  # en-media and unsupported end tags

    if xml_text and xml_text.strip():  # sax-js ends at once on empty input; expat would fail
        _parse(xml_text, _SaxJsAdapter(on_open, on_close, on_text, lambda data: None))
    return root, resources


def _set_table_cell_content(table):
    for tr in table["lines"]:
        if not isinstance(tr, dict):
            continue
        for td in tr["lines"]:
            if not isinstance(td, dict):
                continue
            c = process_md_array_new_lines(td["lines"])
            for seq in ("\n\n\n\n\n", "\n\n\n\n", "\n\n\n", "\n\n", "\n"):
                c = c.replace(seq, " ")
            td["content"] = c
    return table


def _col_widths(table):
    out = []
    for tr in table["lines"]:
        if not isinstance(tr, dict):
            continue
        for i, td in enumerate([t for t in tr["lines"] if isinstance(t, dict)]):
            w = max(len(l) for l in td["content"].split("\n"))
            if len(out) <= i:
                out.append(0)
            if w > out[i]:
                out[i] = w
    return out


def _draw_table(table, widths):
    lines = []
    header_done = False
    for tr in [t for t in table["lines"] if isinstance(t, dict)]:
        tds = [t for t in tr["lines"] if isinstance(t, dict)]
        is_header = tr.get("isHeader")
        line, header_line, empty_header = [], [], None
        for i, cw in enumerate(widths):
            width = max(3, cw)
            cell = tds[i]["content"] if i < len(tds) else ""
            line.append(cell.ljust(width, " "))
            if not header_done:
                if not is_header:
                    if empty_header is None:
                        empty_header = []
                    empty_header.append(" ".ljust(width, " ") if width else "")
                header_line.append("-" * width)
        if empty_header:
            lines.append("| " + " | ".join(empty_header) + " |")
            lines.append("| " + " | ".join(header_line) + " |")
            header_done = True
        lines.append("| " + " | ".join(line) + " |")
        if not header_done:
            lines.append("| " + " | ".join(header_line) + " |")
            header_done = True
    out = []
    for i, l in enumerate(lines):
        if i:
            out.append(NEWLINE)
        out.append(l)
    return out


def enex_xml_to_md(xml_text, resources):
    """Markdown body of an ENEX note's `<content>`.

    Basis: CliClient/app/import-enex-md-gen.js#enexXmlToMd — ENML blocks,
    lists, emphasis, links, check boxes (`- [X] ` / `- [ ] `), headings,
    code, tables (padded markdown tables), `<en-media>` as resource links;
    resources not placed by `<en-media>` are appended at the end, each on its
    own line with its file name as link text.
    """
    root, remaining = _enex_xml_to_md_array(xml_text, resources)
    md = []
    for line in root["lines"]:
        if isinstance(line, dict):
            table = _set_table_cell_content(line)
            md.append(BLOCK_OPEN)
            md += _draw_table(table, _col_widths(table))
            md.append(BLOCK_CLOSE)
        else:
            md.append(line)
    first = True
    for r in remaining:
        if first:
            md.append(NEWLINE)
        md.append(NEWLINE)
        _add_resource_tag(md, r, r.get("filename") if r.get("filename") is not None else None)
        first = False
    return process_md_array_new_lines(md)


# --------------------------------------------------------------------------
# The ENEX file
# --------------------------------------------------------------------------

def _decode_resource(res, errors):
    """Basis: import-enex.js (closetag 'resource'): base64 data decoded; other
    encodings reported and kept as their text."""
    if res.get("dataEncoding") == "base64":
        data = re.sub(r"[^A-Za-z0-9+/=_-]", "", res.get("data") or "")
        data = data.split("=")[0]
        data += "=" * (-len(data) % 4)
        try:
            return base64.b64decode(data.replace("-", "+").replace("_", "/"))
        except Exception as e:  # pragma: no cover - Buffer.from is lenient
            errors.append(e)
            return b""
    errors.append(EnexError("Cannot decode resource with encoding: %s" % res.get("dataEncoding")))
    d = res.get("data")
    return d.encode("utf-8") if isinstance(d, str) else d


def read_enex_notes(path, parent_folder_id):
    """Notes of an ENEX file, ready to write; returns (notes, errors).

    Basis: CliClient/app/import-enex.js#importEnex, #saveNoteToStorage,
    #saveNoteResources, #saveNoteTags. Each note dict has the notes columns
    the import sets — id (new uuid), parent_id, title, body (markdown),
    created_time, updated_time (created_time when absent; None when both are
    absent, which the app then fails to insert, questions Q21), latitude,
    longitude, altitude (8/8/4 decimals when present), author, is_todo (1 when
    `reminder-order` is present), todo_due, todo_completed, order, source
    (`evernote` or `evernote.<source>`) — plus `tags` (titles) and
    `resources` (dicts: id, data bytes, mime, title, filename). Writing them
    follows notes.C11: resources whose id has no row (file first), tags by
    title (created when missing) and their links, then the note, not stamped;
    new notes without source/source_application get joplin.constants
    appName/appId (lib/models/note.js#save).
    """
    notes = []
    errors = []
    st = {"note": None, "attrs": None, "res": None, "res_attrs": None, "reco": None, "nodes": []}

    def cur_name():
        return st["nodes"][-1][0] if st["nodes"] else None

    def cur_attrs():
        return st["nodes"][-1][1] if st["nodes"] else {}

    def on_text(text):
        n = cur_name()
        if st["attrs"] is not None:
            st["attrs"][n] = text
        elif st["res_attrs"] is not None:
            st["res_attrs"][n] = text
        elif st["res"] is not None:
            if n == "data":
                st["res"]["dataEncoding"] = cur_attrs().get("encoding")
            st["res"][n] = text
        elif st["note"] is not None:
            if n == "title":
                st["note"]["title"] = text
            elif n == "created":
                st["note"]["created_time"] = enex_date_to_ms(text)
            elif n == "updated":
                st["note"]["updated_time"] = enex_date_to_ms(text)
            elif n == "tag":
                st["note"]["tags"].append(text)

    def on_open(name, attrs):
        n = name.lower()
        st["nodes"].append((name, attrs))
        if n == "note":
            st["note"] = {"resources": [], "tags": []}
        elif n == "resource-attributes":
            st["res_attrs"] = {}
        elif n == "recognition":
            if st["res"] is not None:
                st["reco"] = {}
        elif n == "note-attributes":
            st["attrs"] = {}
        elif n == "resource":
            st["res"] = {}

    def on_cdata(data):
        if st["reco"] is not None:
            m = re.search(r'objID="(.*?)"', data)
            st["reco"]["objID"] = m.group(1) if m else None
        elif st["note"] is not None and cur_name() == "content":
            st["note"]["bodyXml"] = data

    def on_close(n):
        st["nodes"].pop()
        if n == "note":
            note = {k: v for k, v in st["note"].items() if v is not None}
            notes.append(note)
            st["note"] = None
        elif n == "recognition" and st["res"] is not None:
            st["res"]["id"] = (st["reco"] or {}).get("objID")
            st["reco"] = None
        elif n == "resource-attributes":
            st["res"]["filename"] = st["res_attrs"].get("file-name")
            st["res_attrs"] = None
        elif n == "note-attributes":
            a, note = st["attrs"], st["note"]
            for k in ("latitude", "longitude", "altitude", "author"):
                note[k] = a.get(k)
            note["is_todo"] = 1 if a.get("reminder-order") else 0
            note["todo_due"] = enex_date_to_ms(a.get("reminder-time"), True)
            note["todo_completed"] = enex_date_to_ms(a.get("reminder-done-time"), True)
            note["order"] = enex_date_to_ms(a.get("reminder-order"), True)
            note["source"] = "evernote." + a["source"] if a.get("source") else "evernote"
            st["attrs"] = None
        elif n == "resource":
            res = st["res"]
            fn = res.get("filename")
            st["note"]["resources"].append({
                "id": res.get("id"),
                "data": _decode_resource(res, errors),
                "mime": res.get("mime"),
                "title": fn if fn else "",
                "filename": fn if fn else "",
            })
            st["res"] = None

    with open(path, "rb") as f:
        _parse(f, _SaxJsAdapter(on_open, on_close, on_text, on_cdata))

    out = []
    for note in notes:
        body = enex_xml_to_md(note.pop("bodyXml", "") or "", note["resources"])
        note["id"] = uuid.uuid4().hex
        note["parent_id"] = parent_folder_id
        note["body"] = body
        if not note.get("updated_time"):
            note["updated_time"] = note.get("created_time")
        if any(k in note for k in ("latitude", "longitude", "altitude")):
            lat, lon, alt = round_coordinates(note.get("latitude"), note.get("longitude"), note.get("altitude"))
            for k, v in (("latitude", lat), ("longitude", lon), ("altitude", alt)):
                if k in note:
                    note[k] = v
        out.append(note)
    return out, errors
