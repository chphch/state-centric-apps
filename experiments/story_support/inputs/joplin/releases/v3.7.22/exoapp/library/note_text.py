"""Computations Joplin v3.7.22 does on note text (stored `notes.title` / `notes.body`).

JavaScript strings count UTF-16 code units; where Joplin cuts or measures a
string, these functions do the same so that stored values match.
"""

import html
import html.entities
import json
import re
import time

from ids import is_item_id

# Characters removed by JavaScript String.prototype.trim().
_JS_WS = "\t\n\v\f\r                  　﻿"
_JS_WS_CLASS = "[" + re.escape(_JS_WS) + "]"


def js_trim(s: str) -> str:
    """JavaScript `String.prototype.trim()`."""
    return s.strip(_JS_WS)


def utf16_len(s: str) -> int:
    """Length of `s` in UTF-16 code units (JavaScript `s.length`)."""
    return sum(2 if ord(c) > 0xFFFF else 1 for c in s)


def utf16_substring(s: str, start: int, end: int) -> str:
    """JavaScript `s.substring(start, end)` counted in UTF-16 code units.

    A surrogate pair cut in two leaves a lone surrogate, as in JavaScript.
    """
    units = []
    for c in s:
        o = ord(c)
        if o > 0xFFFF:
            o -= 0x10000
            units.append(0xD800 + (o >> 10))
            units.append(0xDC00 + (o & 0x3FF))
        else:
            units.append(o)
    piece = units[max(0, start):max(0, end)]
    out = []
    i = 0
    while i < len(piece):
        u = piece[i]
        if 0xD800 <= u <= 0xDBFF and i + 1 < len(piece) and 0xDC00 <= piece[i + 1] <= 0xDFFF:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (piece[i + 1] - 0xDC00)))
            i += 2
        else:
            out.append(chr(u))
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------
# Titles
# ---------------------------------------------------------------------------

_LINK_IN_TITLE_RE = re.compile(r"!?\[([^\]]*)\]\(([^()\n]+(?:\([^()\n]*\)[^()\n]*)*)\)")
_FORMATTING_RES = [
    re.compile(r"(\*\*\*|___)(.*?)\1"),
    re.compile(r"(\*\*|__)(.*?)\1"),
    re.compile(r"(\*|_)(.*?)\1"),
    re.compile(r"(~~)(.*?)\1"),
    re.compile(r"(==)(.*?)\1"),
    re.compile(r"(\^)(.*?)\1"),
]
_LIST_MARKER_RE = re.compile(r"^" + _JS_WS_CLASS + r"*([-*+]|[0-9]+[.)])" + _JS_WS_CLASS + r"+(\[[ xX]\]" + _JS_WS_CLASS + r"+)?")
_RULE_LINE_RE = re.compile(r"^(~{2,}|={2,})\Z")
_LEADING_RE = re.compile(r"^[#>\-*`" + re.escape(_JS_WS) + r"=]+")
_TRAILING_RE = re.compile(r"[#>\-*`" + re.escape(_JS_WS) + r"=]+\Z")


def title_from_body(body: str) -> str:
    """Title the app gives a note that has none, from its body.

    Takes the first non-blank line, removes inline HTML tags ins/del/mark/sub/sup,
    replaces Markdown links/images by their text (or URL when the text is empty),
    removes emphasis markers (***, **, *, ___, __, _, ~~, ==, ^) until nothing
    changes, removes a leading list marker and checkbox, a line made only of
    ~~ or ==, and leading/trailing `# > - * ` = ` and spaces; trims; keeps the
    first 80 UTF-16 code units. `&nbsp;` counts as a space. Empty body → ''.

    Basis: lib/markdownUtils.ts#titleFromBody (used by lib/models/Note.ts#defaultTitle,
    lib/components/shared/note-screen-shared.ts#saveNoteButton_press and
    lib/models/ChatConversation.ts#saveForMessage).
    """
    if not body:
        return ""
    body = body.replace("&nbsp;", " ")
    title = ""
    for line in body.split("\n"):
        trimmed = js_trim(line)
        if trimmed:
            title = trimmed
            break
    title = re.sub(r"</?(ins|del|mark|sub|sup)>", "", title)
    title = _LINK_IN_TITLE_RE.sub(lambda m: m.group(1) or m.group(2), title)
    while True:
        prev = title
        for pattern in _FORMATTING_RES:
            title = pattern.sub(r"\2", title)
        if title == prev:
            break
    title = _LIST_MARKER_RE.sub("", title, count=1)
    title = _RULE_LINE_RE.sub("", title, count=1)
    title = _LEADING_RE.sub("", title, count=1)
    title = _TRAILING_RE.sub("", title, count=1)
    title = js_trim(title)
    return utf16_substring(title, 0, 80)


def find_unique_item_title(title: str, title_exists) -> str:
    """Title not yet used, made from `title` by adding " (n)".

    `title_exists(candidate) -> bool` tells whether an item with that title
    already exists (in the same parent when the caller passes one, else among
    all items of the table). Tries `title`, then `title (1)`, `title (2)`, …;
    from the 100th try the suffix is the current time in epoch ms; gives up
    (raises) at 1000 tries.

    Basis: lib/models/BaseItem.ts#findUniqueItemTitle (used by
    lib/models/Note.ts#duplicateMultipleNotes / #duplicate with uniqueTitle).
    """
    counter = 1
    candidate = title
    while True:
        if not title_exists(candidate):
            return candidate
        candidate = f"{title} ({counter})"
        counter += 1
        if counter >= 100:
            candidate = f"{title} ({int(time.time() * 1000)})"
        if counter >= 1000:
            raise ValueError("Cannot find unique title")


# ---------------------------------------------------------------------------
# Links from a note body to other items
# ---------------------------------------------------------------------------

_RESOURCE_URL_RE = re.compile(r'^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s".*?")\Z')
_MD_LINK_RE = re.compile(r"\]\((.*?)\)")
_MD_REF_RE = re.compile(r"\]:([^\n\r  ]*?)(?:[\n]|\Z)")
_HTML_IMG_RE = re.compile(r"""<img[\s\S]*?src=["']:/([a-zA-Z0-9]{32})["'][\s\S]*?>""", re.IGNORECASE)
_HTML_A_RE = re.compile(r"""<a[\s\S]*?href=["']:/([a-zA-Z0-9]{32})["'][\s\S]*?>""", re.IGNORECASE)


def parse_resource_url(url: str):
    """Item id (and decoded #hash) of an internal link `:/<id>` or `joplin://<id>`, else None.

    Basis: lib/urlUtils.ts#parseResourceUrl
    """
    m = _RESOURCE_URL_RE.match(url)
    if not m:
        return None
    hash_part = js_trim(m.group(3))
    if hash_part:
        # urlDecode = decodeURIComponent(s.replace(/\+/g, '%20')) (lib/string-utils.ts#urlDecode).
        # JavaScript throws on a malformed escape; here the raw text is kept instead.
        from urllib.parse import unquote
        raw = hash_part[1:].replace("+", "%20")
        try:
            hash_part = unquote(raw, errors="strict")
        except UnicodeDecodeError:
            hash_part = raw
    return {"itemId": m.group(2), "hash": hash_part}


def extract_resource_urls(text: str) -> list:
    """Internal links found in Markdown `](…)`, reference links `]: …`, `<img src=":/id">` and `<a href=":/id">`.

    Returns dicts {itemId, hash} in the order the app finds them (Markdown
    links, reference links, img tags, a tags), duplicates kept.

    Basis: lib/urlUtils.ts#extractResourceUrls
    """
    output = []
    for regex in (_MD_LINK_RE, _MD_REF_RE):
        for m in regex.finditer(text):
            info = parse_resource_url(js_trim(m.group(1)))
            if info:
                output.append(info)
    for regex in (_HTML_IMG_RE, _HTML_A_RE):
        for m in regex.finditer(text):
            output.append({"itemId": m.group(1), "hash": ""})
    return output


_WHITEBOARD_FENCE_RE = re.compile(
    r"^([\s\S]*?)```jsoncanvas[ \t]*\r?\n([\s\S]*?)\r?\n```[ \t]*(?:\r?\n|\Z)([\s\S]*)\Z"
)
_INTERNAL_REF_RE = re.compile(r"^:/([0-9a-f]{32})(?:#[^\n\r  ]*)?\Z", re.IGNORECASE)


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def whiteboard_file_refs(body: str) -> list:
    """Item ids referenced by `file` cards of the first ```jsoncanvas fence in a body.

    Only cards that pass the app's validation count (object with non-empty
    string id, string type, numeric x/y/width/height; a `file` card needs a
    string `file`). A file value `:/<32 hex>` (optionally `#…`) is an item
    reference; anything else is an external path and is ignored. Invalid JSON
    or no fence → [].

    Basis: lib/services/whiteboard/parse.ts#parseWhiteboard, #validateNode;
    lib/services/whiteboard/resolveRef.ts#resolveFileRef;
    lib/services/whiteboard/jsoncanvas.ts (fenceTag 'jsoncanvas').
    """
    if not body or "```jsoncanvas" not in body:
        return []
    m = _WHITEBOARD_FENCE_RE.match(body)
    if not m:
        return []
    try:
        parsed = json.loads(m.group(2))
    except ValueError:
        return []
    if not isinstance(parsed, dict):
        return []
    nodes = parsed.get("nodes")
    if not isinstance(nodes, list):
        nodes = []
    out = []
    for raw in nodes:
        if not isinstance(raw, dict):
            continue
        node_id = raw.get("id")
        if not isinstance(node_id, str) or not node_id:
            continue
        if not isinstance(raw.get("type"), str):
            continue
        if not all(_is_number(raw.get(k)) for k in ("x", "y", "width", "height")):
            continue
        if raw["type"] != "file" or not isinstance(raw.get("file"), str):
            continue
        ref = _INTERNAL_REF_RE.match(raw["file"])
        if ref:
            out.append(ref.group(1))
    return out


def linked_item_ids(body: str) -> list:
    """Ids of all items a note body links to, each once, in first-seen order.

    Empty when the body is empty or at most 32 UTF-16 units long. Includes
    Markdown/HTML internal links and whiteboard file cards. Whether an id is a
    note or an attachment is decided by looking it up (the caller joins with
    `notes` / `resources`).

    Basis: lib/models/Note.ts#linkedItemIds (feeds Note.linkedResourceIds,
    ResourceService.setAssociatedResources, Note.duplicate with resources,
    NoteLockNote.prepareForSave).
    """
    if not body or utf16_len(body) <= 32:
        return []
    ids = [link["itemId"] for link in extract_resource_urls(body)]
    ids.extend(whiteboard_file_refs(body))
    seen = set()
    out = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def serialize_extracted_resource_ids(resource_ids: list) -> str:
    """Stored form of `notes.extracted_resource_ids`: valid ids, trimmed, unique, joined by ','.

    Basis: lib/models/Note.ts#serializeExtractedResourceIds
    """
    out = []
    for rid in resource_ids:
        rid = js_trim(rid)
        if is_item_id(rid) and rid not in out:
            out.append(rid)
    return ",".join(out)


def unserialize_extracted_resource_ids(serialized: str) -> list:
    """Ids listed in `notes.extracted_resource_ids` ('' → []).

    Basis: lib/models/Note.ts#unserializeExtractedResourceIds
    """
    if not serialized:
        return []
    out = []
    for rid in serialized.split(","):
        rid = js_trim(rid)
        if is_item_id(rid) and rid not in out:
            out.append(rid)
    return out


def replace_item_id(body: str, old_id: str, new_id: str) -> str:
    """Replace every occurrence of `old_id` (case-insensitive) in a body by `new_id`.

    Used when an attachment is duplicated for a copied note or for sharing.

    Basis: lib/models/Note.ts#duplicateNoteResources (new RegExp(resourceId, 'gi'));
    lib/models/Folder.ts#updateResourceShareIds.
    """
    return re.sub(re.escape(old_id), lambda _m: new_id, body, flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# Attachment tags inserted into a body
# ---------------------------------------------------------------------------

_SUPPORTED_IMAGE_MIMES = ["image/jpg", "image/jpeg", "image/png", "image/gif", "image/svg+xml", "image/webp", "image/avif", "image/bmp"]


def is_supported_image_mime_type(mime: str) -> bool:
    """Basis: lib/models/utils/resourceUtils.ts#isSupportedImageMimeType"""
    return mime.lower() in _SUPPORTED_IMAGE_MIMES


def escape_title_text(text: str) -> str:
    """Escape [ and ] for a Markdown link text. Basis: lib/markdownUtils.ts#escapeTitleText"""
    return re.sub(r"(\[|\])", r"\\\1", text)


def _htmlentities(text: str) -> str:
    # html-entities AllHtmlEntities.encode: named entity for every character that has one.
    # Approximation: HTML 4 named entities (Python's codepoint2name) plus &quot; &amp; &lt; &gt;.
    out = []
    for c in text:
        name = html.entities.codepoint2name.get(ord(c))
        out.append(f"&{name};" if name else c)
    return "".join(out)


def resource_markup_tag(resource_id: str, title: str, mime: str, markup_language: int = 1, alt: str = None) -> str:
    """Text the app inserts in a body to show an attachment.

    Markdown (markup_language 1): `![alt](:/id)` for supported images, else
    `[alt](:/id)`, with [ ] escaped in alt. HTML (2): `<img src=":/id" alt="…"/>`
    or `<a href=":/id" alt="…">alt or id</a>`. alt defaults to the title.
    HTML entity encoding approximates the html-entities package with HTML 4
    named entities.

    Basis: lib/models/Resource.ts#markupTag; lib/shim-init-node.ts#attachFileToNoteBody.
    """
    tag_alt = alt if alt else (title or "")
    if is_supported_image_mime_type(mime):
        if markup_language == 1:
            return f"![{escape_title_text(tag_alt)}](:/{resource_id})"
        alt_html = f'alt="{_htmlentities(tag_alt)}"' if tag_alt else ""
        return f'<img src=":/{resource_id}" {alt_html}/>'
    if markup_language == 1:
        return f"[{escape_title_text(tag_alt)}](:/{resource_id})"
    alt_html = f'alt="{_htmlentities(tag_alt)}"' if tag_alt else ""
    return f'<a href=":/{resource_id}" {alt_html}>{_htmlentities(tag_alt if tag_alt else resource_id)}</a>'


def attach_to_body(body: str, tag: str, position: int = None) -> str:
    """Body with an attachment tag inserted at `position` (UTF-16 offset; default end).

    `attachFileToNote` (used by the REST API for `image_data_url`) passes
    `options.position ?? 0`, so it attaches at the start of the body.

    Basis: lib/shim-init-node.ts#attachFileToNoteBody, #attachFileToNote;
    lib/services/rest/routes/notes.ts#attachImageFromDataUrl.
    """
    body = body or ""
    if position is None:
        position = utf16_len(body)
    before = utf16_substring(body, 0, position) if (body and position) else ""
    after = utf16_substring(body, position, utf16_len(body)) if body else ""
    return before + tag + after


# ---------------------------------------------------------------------------
# Checkbox toggling in the viewer
# ---------------------------------------------------------------------------

def toggle_checkbox(ipc_message: str, body: str) -> str:
    """Body after the user ticks or unticks the checkbox on line N (message 'checkboxclick:…:N').

    Out-of-range line or a line without `- [ ] ` / `- [x] ` leaves the body
    unchanged. Ticks `- [ ] ` → `- [x] `; unticks `- [x] `/`- [X] ` → `- [ ] `;
    when both appear, the earlier one decides.

    Basis: lib/components/shared/note-screen-shared.ts#toggleCheckboxLine, #toggleCheckbox.
    """
    lines = body.split("\n")
    parts = ipc_message.split(":")
    try:
        line_index = int(float(parts[-1]))
    except ValueError:
        return body
    if line_index >= len(lines) or line_index < 0:
        return "\n".join(lines)
    line = lines[line_index]
    t = js_trim(line)
    no_cross = t.find("- [ ] ")
    cross = t.find("- [x] ")
    if cross < 0:
        cross = t.find("- [X] ")
    if no_cross < 0 and cross < 0:
        return "\n".join(lines)
    if no_cross >= 0 and cross >= 0:
        is_cross = cross < no_cross
    else:
        is_cross = cross >= 0
    if not is_cross:
        line = line.replace("- [ ] ", "- [x] ", 1)
    else:
        line = re.sub(r"- \[x\] ", "- [ ] ", line, count=1, flags=re.IGNORECASE)
    lines[line_index] = line
    return "\n".join(lines)
