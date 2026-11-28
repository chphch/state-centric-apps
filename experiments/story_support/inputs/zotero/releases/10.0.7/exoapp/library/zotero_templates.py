"""File-renaming templates and attachment titles of Zotero 10.0.7.

The template engine is a port of `chrome/content/zotero/modules/templates.mjs`;
the file base name is a port of
`chrome/content/zotero/xpcom/attachments.js#getFileBaseNameFromItem`.
Standard library only.
"""

import re

from zotero_files import valid_file_name

DEFAULT_ATTACHMENT_RENAME_TEMPLATE = (
    '{{ firstCreator suffix=" - " }}{{ year suffix=" - " }}{{ title truncate="100" }}'
)
DEFAULT_AUTO_RENAME_FILE_TYPES = "application/pdf,application/epub+zip"

LINK_MODE_IMPORTED_FILE = 0
LINK_MODE_IMPORTED_URL = 1
LINK_MODE_LINKED_FILE = 2
LINK_MODE_LINKED_URL = 3
LINK_MODE_EMBEDDED_IMAGE = 4


# ---------------------------------------------------------------------------
# Template engine (modules/templates.mjs)
# ---------------------------------------------------------------------------

def _quoted_body(quote: str) -> str:
    return "[^%s]*" % quote


def _match_quoted_string(s: str, i: int):
    quote = s[i]
    return re.match("^" + _quoted_body(quote) + quote, s[i + 1:])


def _scan_template_structure(s: str, quotes_at_depth_zero: bool = False):
    depth = 0
    text_start = 0
    i = 0
    while i < len(s):
        if (quotes_at_depth_zero or depth > 0) and s[i] in "\"'":
            if i > text_start:
                yield ("text", text_start, i, depth)
            m = _match_quoted_string(s, i)
            end = i + len(m.group(0)) + 1 if m else len(s)
            yield ("string", i, end, depth)
            i = end
            text_start = i
        elif s[i:i + 2] == "{{":
            if i > text_start:
                yield ("text", text_start, i, depth)
            yield ("open", i, i + 2, depth)
            depth += 1
            i += 2
            text_start = i
        elif s[i:i + 2] == "}}":
            if i > text_start:
                yield ("text", text_start, i, depth)
            depth -= 1
            yield ("close", i, i + 2, depth)
            i += 2
            text_start = i
        else:
            i += 1
    if len(s) > text_start:
        yield ("text", text_start, len(s), depth)


def parse_template_brackets(text: str) -> list:
    """Split a template into literal text and top-level `{{ … }}` statements.

    Basis: `chrome/content/zotero/modules/templates.mjs#parseTemplateBrackets`.
    """
    result = []
    start = 0
    for kind, s, e, depth in _scan_template_structure(text):
        if kind == "open" and depth == 0:
            result.append(text[start:s])
            start = s
        elif kind == "close" and depth == 0:
            result.append(text[start:e])
            start = e
    if start < len(text):
        result.append(text[start:])
    return result


def _parse_string_literal(statement: str):
    statement = statement.strip()
    if not statement or statement[0] not in "\"'":
        return None
    q = statement[0]
    m = re.match("^%s(%s)%s$" % (q, _quoted_body(q), q), statement)
    return m.group(1) if m else None


def _hyphen_to_camel(name: str) -> str:
    return re.sub(r"-(.)", lambda m: m.group(1).upper(), name)


def _first_token(statement: str) -> str:
    return re.split(r"\s+", statement, maxsplit=1)[0] if statement else ""


def generate_from_template(template: str, vars: dict) -> str:
    """Render a Zotero template.

    `{{ name attr="v" }}` prints `vars[name]` (called with the attributes as a
    dict when callable; lists are joined with ','; unknown names print '');
    `{{ "text" }}` prints the literal; `{{if cond}}…{{elseif cond}}…{{else}}…
    {{endif}}` nest; conditions compare with == != <= >= < > (numbers when both
    sides are numeric, else case-insensitive strings) or test truthiness.

    Basis: `chrome/content/zotero/modules/templates.mjs#generateHTMLFromTemplate`.
    """
    attrs_re = re.compile(r"""([\w-]*) *=+ *(?:"([^"]*)"|'([^']*)')""")

    def get_attributes(part):
        attrs = {}
        for m in attrs_re.finditer(part):
            attrs[_hyphen_to_camel(m.group(1))] = m.group(2) if m.group(2) is not None else m.group(3)
        return attrs

    def evaluate_identifier(ident, args=None):
        if not isinstance(ident, str):
            return ""
        ident = _hyphen_to_camel(ident)
        if ident not in vars:
            return ""
        v = vars[ident]
        v = v(args or {}) if callable(v) else v
        if isinstance(v, list):
            return ",".join(v) if v else ""
        if not isinstance(v, str):
            raise ValueError('Identifier "%s" does not evaluate to a string' % ident)
        return v

    def evaluate_statement(statement):
        statement = statement.strip()
        lit = _parse_string_literal(statement)
        if lit is not None:
            return lit
        op = _first_token(statement)
        args = statement[len(op):].strip()
        return evaluate_identifier(op, get_attributes(args))

    def split_statement(statement):
        statement = statement[2:-2].strip()
        op = _first_token(statement)
        return op, statement[len(op):].strip()

    def as_number(s):
        if isinstance(s, (int, float)):
            return s
        if isinstance(s, str) and re.match(r"^[+-]?\d+(\.\d+)?$", s.strip()):
            return float(s.strip())
        return None

    def evaluate_operand(operand):
        operand = operand.strip()
        if operand.startswith("{{") and operand.endswith("}}"):
            return evaluate_statement(operand[2:-2])
        lit = _parse_string_literal(operand)
        if lit is not None:
            return lit
        n = as_number(operand)
        return n if n is not None else evaluate_identifier(operand)

    comparators = ["==", "!=", "<=", ">=", "<", ">"]

    def split_condition(cond):
        for kind, s, e, depth in _scan_template_structure(cond, quotes_at_depth_zero=True):
            if kind != "text" or depth != 0:
                continue
            for i in range(s, e):
                for comp in comparators:
                    if cond.startswith(comp, i):
                        return cond[:i], comp, cond[i + len(comp):]
        return None

    def evaluate_condition(cond):
        cond = cond.strip()
        wrapping = parse_template_brackets(cond)
        while len(wrapping) == 2 and wrapping[1] == cond and split_condition(cond[2:-2].strip()):
            cond = cond[2:-2].strip()
            wrapping = parse_template_brackets(cond)
        split = split_condition(cond)
        if not split:
            if cond.startswith("{{"):
                return bool(evaluate_statement(cond[2:-2]))
            return bool(evaluate_identifier(cond))
        left = evaluate_operand(split[0])
        right = evaluate_operand(split[2])
        ln, rn = as_number(left), as_number(right)
        if ln is not None and rn is not None:
            lv, rv = ln, rn
        else:
            lv = (left if isinstance(left, str) else _num_to_str(left)).lower()
            rv = (right if isinstance(right, str) else _num_to_str(right)).lower()
        comp = split[1]
        return {"==": lv == rv, "!=": lv != rv, ">=": lv >= rv, "<=": lv <= rv,
                ">": lv > rv, "<": lv < rv}[comp]

    out = ""
    levels = [{"condition": True}]
    for part in parse_template_brackets(template):
        level = levels[-1]
        if part.startswith("{{"):
            op, args = split_statement(part)
            if op == "if":
                level = {"condition": False, "executed": False, "parent": levels[-1]["condition"]}
                levels.append(level)
            if op in ("if", "elseif"):
                if not level.get("executed"):
                    level["condition"] = level.get("parent", True) and evaluate_condition(args)
                    level["executed"] = level["condition"]
                else:
                    level["condition"] = False
                continue
            if op == "else":
                level["condition"] = level.get("parent", True) and not level.get("executed")
                level["executed"] = level["condition"]
                continue
            if op == "endif":
                if len(levels) > 1:
                    levels.pop()
                continue
            if level["condition"]:
                lit = _parse_string_literal(part[2:-2])
                if lit is not None:
                    out += lit
                else:
                    out += evaluate_identifier(op, get_attributes(part))
        elif level["condition"]:
            out += part
    return out


def _num_to_str(n):
    if isinstance(n, float) and n.is_integer():
        return str(int(n))
    return str(n)


def is_template_valid(template) -> bool:
    """True when the template's `{{`/`}}` and `{{if}}`/`{{endif}}` are balanced.

    Basis: `chrome/content/zotero/modules/templates.mjs#isTemplateValid`.
    """
    if not isinstance(template, str):
        return False
    depth = 0
    statement_start = 0
    levels = []
    for kind, s, e, d in _scan_template_structure(template):
        if kind == "open":
            if depth == 0:
                statement_start = s
            depth += 1
        elif kind == "close":
            if depth == 0:
                return False
            depth -= 1
            if depth > 0:
                continue
            statement = template[statement_start + 2:s].strip()
            op = _first_token(statement)
            level = levels[-1] if levels else None
            if op == "if":
                levels.append({"seenElse": False})
            elif op == "elseif":
                if not level or level["seenElse"]:
                    return False
            elif op == "else":
                if not level or level["seenElse"]:
                    return False
                level["seenElse"] = True
            elif op == "endif":
                if not level:
                    return False
                levels.pop()
            elif statement[:1] in ("\"", "'") and _parse_string_literal(statement) is None:
                return False
    return depth == 0 and not levels


def normalize_rename_template(template: str) -> str:
    """Remove line breaks and trim.

    Basis: `chrome/content/zotero/xpcom/attachments.js#normalizeRenameTemplate`.
    """
    return re.sub(r"\r?\n|\r", "", template).strip()


def resolve_rename_template(setting_value) -> str:
    """Template to use for a library given its `attachmentRenameTemplate` value.

    None, a non-string, an empty template or an invalid one gives the default.

    Basis: `chrome/content/zotero/xpcom/attachments.js#getAttachmentRenameTemplate`.
    """
    fmt = setting_value if setting_value is not None else DEFAULT_ATTACHMENT_RENAME_TEMPLATE
    normalized = normalize_rename_template(fmt) if isinstance(fmt, str) else ""
    if not normalized or not is_template_valid(normalized):
        return DEFAULT_ATTACHMENT_RENAME_TEMPLATE
    return fmt


# ---------------------------------------------------------------------------
# File base name from an item (attachments.js#getFileBaseNameFromItem)
# ---------------------------------------------------------------------------

def _to_int(v, default=None):
    if v is None or v == "":
        return default
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _capitalize_title(s: str) -> str:
    # Zotero.Utilities.capitalizeTitle is in the absent utilities submodule;
    # approximation: capitalize each word, keep short English function words
    # lower-case except at the start.
    small = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
             "nor", "of", "on", "or", "over", "the", "to", "up", "with"}
    words = s.split(" ")
    out = []
    for i, w in enumerate(words):
        if i and w.lower() in small:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def _js_regex(pattern: str, flags: str):
    f = re.IGNORECASE if "i" in flags else 0
    if "m" in flags:
        f |= re.MULTILINE
    if "s" in flags:
        f |= re.DOTALL
    return re.compile(pattern, f)


def file_base_name_from_item(item: dict, template=None, attachment_title: str = "") -> str:
    """File name (without extension) the rename template gives for `item`.

    `item` is the parent item with:
      - `itemType` (type name) and optional `itemTypeLocalized`;
      - `fields`: {field name: value as displayed for the item's type — the
        type-specific field for a base field name, dates in their entered form};
      - `date`: the stored multipart date (`YYYY-MM-DD …`) or '';
      - `accessDate`: the stored `YYYY-MM-DD HH:MM:SS` (UTC) or '';
      - `creators`: [{creatorType, firstName, lastName, fieldMode}] in order;
      - `primaryCreatorType`: the type's primary role (e.g. 'author');
      - `firstCreator`: the item's Creator text without bidi isolates.
    `template` None means the default template; callers resolve a library's
    template with resolve_rename_template.

    Template variables: every field (`title`, `publisher`, …), `year`,
    `itemType` (attribute `localize`), `firstCreator`, `authors`/`editors`/
    `creators` (attributes `max`, `name` family|given|full|full-reversed|…,
    `namePartSeparator`, `join`, `initialize`, `initializeWith`) and their
    `…Count`, `attachmentTitle`, `accessDate` (attribute `timeZone`). Every
    variable accepts `start`, `truncate`, `prefix`, `suffix`, `match`,
    `replaceFrom`/`replaceTo`, `regexOpts`, `case` (upper, lower, sentence,
    title, hyphen, snake, camel, pascal). A repeated prefix/suffix created by
    affixing is collapsed; the result has tags removed and is cleaned with
    `zotero_files.valid_file_name`.

    Basis: `chrome/content/zotero/xpcom/attachments.js#getFileBaseNameFromItem`;
    `chrome/content/zotero/modules/templates.mjs#generateHTMLFromTemplate`.
    Two helpers are in the absent `utilities` submodule and are approximated
    here: `Zotero.Utilities.capitalizeTitle` (case="title") and
    `Zotero.Utilities.cleanTags` (removes `<…>` tags).
    """
    fmt = template if template else DEFAULT_ATTACHMENT_RENAME_TEMPLATE
    fmt = normalize_rename_template(fmt)
    chunks = []
    protected = []  # ordered set of literal strings used as regex alternatives

    creators = item.get("creators") or []

    def sliced_creators(kind, sl):
        if kind == "authors":
            types = [item.get("primaryCreatorType")]
        elif kind == "editors":
            types = ["editor", "seriesEditor"]
        else:
            types = None
        matching = creators if types is None else [c for c in creators if c.get("creatorType") in types]
        # `max` arrives as an attribute string; the app's `slice === 0` test never
        # matches a string, so "0" (like a missing or non-numeric value) keeps all
        if sl is None or sl == 0:
            return list(matching)
        if sl > 0:
            return list(matching[:sl])
        out = list(matching[sl:])
        out.reverse()
        return out

    def common(value, args=None):
        a = dict(args or {})
        if value == "" or value is None:
            return ""
        prefix = a.get("prefix", "") or ""
        suffix = a.get("suffix", "") or ""
        match = a.get("match", "") or ""
        replace_from = a.get("replaceFrom", "") or ""
        replace_to = a.get("replaceTo", "") or ""
        regex_opts = a.get("regexOpts", "vi")
        text_case = a.get("case", "") or ""
        start = _to_int(a.get("start"))
        truncate = _to_int(a.get("truncate"))
        if prefix in ("\\", "/"):
            prefix = ""
        if suffix in ("\\", "/"):
            suffix = ""
        if match:
            try:
                m = _js_regex(match, regex_opts).search(value)
                return m.group(0) if m else ""
            except re.error:
                return ""
        if protected:
            value = re.sub("(" + "|".join(protected) + ")", lambda m: "\\" + m.group(1) + "//", value)
        if start:
            value = value[start:]
        if truncate:
            value = value[:truncate]
        value = value.strip()
        raw_value = value
        affixed = False
        if replace_from:
            try:
                value = _js_regex(replace_from, regex_opts).sub(
                    replace_to, value, count=0 if "g" in regex_opts else 1)
            except re.error:
                pass
        if prefix and not value.startswith(prefix):
            value = prefix + value
            affixed = True
        if suffix and not value.endswith(suffix):
            value += suffix
            affixed = True
        if affixed:
            chunks.append({"value": value, "rawValue": raw_value, "suffix": suffix, "prefix": prefix})
        if text_case == "upper":
            value = value.upper()
        elif text_case == "lower":
            value = value.lower()
        elif text_case == "sentence":
            value = value[:1].upper() + value[1:]
        elif text_case == "title":
            value = _capitalize_title(value)
        elif text_case == "hyphen":
            value = re.sub(r"\s+-", "-", value)
            value = re.sub(r"-\s+", "-", value)
            value = re.sub(r"\s+", "-", value.lower())
        elif text_case == "snake":
            value = re.sub(r"\s+_", "_", value)
            value = re.sub(r"_\s+", "_", value)
            value = re.sub(r"\s+", "_", value.lower())
        elif text_case in ("camel", "pascal"):
            value = re.sub(r"[\W_]+(.)", lambda m: m.group(1).upper(), value.lower())
            if text_case == "pascal":
                value = value[:1].upper() + value[1:]
        return value

    def initialize_fn(name, should, initialize_with):
        return (name[:1].upper() + initialize_with) if should else name

    def transform_name(c, name, sep, initialize, initialize_with):
        first, last = c.get("firstName", "") or "", c.get("lastName", "") or ""
        first_last = ["full", "given-family", "first-last"]
        last_first = ["full-reversed", "family-given", "last-first"]
        given = ["given", "first"]
        family = ["family", "last"]
        if name in first_last:
            return (initialize_fn(first, initialize in ["full"] + given, initialize_with) + sep
                    + initialize_fn(last, initialize in ["full"] + family, initialize_with))
        if name in last_first:
            return (initialize_fn(last, initialize in ["full"] + family, initialize_with) + sep
                    + initialize_fn(first, initialize in ["full"] + given, initialize_with))
        if name in given:
            return initialize_fn(first, initialize in ["full"] + given, initialize_with)
        return initialize_fn(last, initialize in ["full"] + family, initialize_with)

    def common_creators(kind, a):
        mx = _to_int(a.get("max"))
        return a.get("join", ", ").join(
            transform_name(c, a.get("name", "family"), a.get("namePartSeparator", " "),
                           a.get("initialize", ""), a.get("initializeWith", "."))
            for c in sliced_creators(kind, mx)
        )

    vars = {}
    for fname, fval in (item.get("fields") or {}).items():
        if fname == "accessDate":
            continue
        vars[fname] = (lambda v: (lambda a: common(v, a)))(fval or "")

    def year_fn(a):
        v = item.get("date") or ""
        if v:
            v = v[:4]
            if v == "0000":
                v = ""
        return common(v, a)

    def item_type_fn(a):
        a = dict(a)
        localize = a.pop("localize", "")
        v = item.get("itemTypeLocalized", item.get("itemType", "")) if localize else item.get("itemType", "")
        return common(v, a)

    for kind in ("authors", "editors", "creators"):
        vars[kind] = (lambda k: (lambda a: common(common_creators(k, a), a)))(kind)
        vars[kind + "Count"] = (lambda k: (lambda a: common(str(len(sliced_creators(k, None))), a)))(kind)

    def access_date_fn(a):
        a = dict(a)
        tz = a.pop("timeZone", None)
        v = item.get("accessDate") or ""
        if not tz or not v:
            return common(v, a)
        try:
            from datetime import datetime, timezone
            from zoneinfo import ZoneInfo
            d = datetime.strptime(v, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            return common(d.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S"), a)
        except Exception:
            return common(v, a)

    vars.update({
        "attachmentTitle": lambda a: common(attachment_title or "", a),
        "firstCreator": lambda a: common(item.get("firstCreator", "") or "", a),
        "itemType": item_type_fn,
        "year": year_fn,
        "accessDate": access_date_fn,
    })

    formatted = generate_from_template(fmt, vars)
    replace_pairs = {}
    for ch in chunks:
        if ch["suffix"]:
            twice = ch["rawValue"] + ch["suffix"] + ch["suffix"]
            if twice in formatted:
                if twice not in protected:
                    protected.append(twice)
                replace_pairs[twice] = ch["rawValue"] + ch["suffix"]
        if ch["prefix"]:
            twice = ch["prefix"] + ch["prefix"] + ch["rawValue"]
            if twice in formatted:
                if twice not in protected:
                    protected.append(twice)
                replace_pairs[twice] = ch["prefix"] + ch["rawValue"]
    if protected:
        fmt = re.sub("(" + "|".join(protected) + ")", lambda m: "\\" + m.group(1) + "//", fmt)
    chunks.clear()
    formatted = generate_from_template(fmt, vars)
    if replace_pairs:
        pat = "(" + "|".join(r"(?<!\\)" + k + "(?!//)" for k in replace_pairs) + ")"
        formatted = re.sub(pat, lambda m: replace_pairs.get(m.group(0), m.group(0)), formatted)
    formatted = re.sub(r"<[^>]+>", "", formatted)
    return valid_file_name(formatted)


# ---------------------------------------------------------------------------
# Rename eligibility and default titles
# ---------------------------------------------------------------------------

def should_auto_rename(link_mode: int, content_type: str, is_user_library: bool,
                       prefs: dict, library_settings: dict) -> bool:
    """Whether the app may rename this attachment's file automatically.

    `prefs` holds zotero.prefs values (`autoRenameFiles`,
    `autoRenameFiles.linked`, `autoRenameFiles.fileTypes`; missing keys take
    their defaults); `library_settings` holds the library's
    zotero.syncedSettings values (`autoRenameFiles`, `autoRenameFilesFileTypes`).

    Basis: `chrome/content/zotero/xpcom/attachments.js#shouldAutoRenameAttachment`,
    `#isAutoRenameFilesEnabledForLibrary`, `#shouldAutoRenameFile`,
    `#isRenameAllowedForType`.
    """
    if is_user_library:
        enabled = prefs.get("autoRenameFiles", True)
    else:
        v = library_settings.get("autoRenameFiles")
        enabled = True if v is None else v
    if not enabled:
        return False
    if link_mode == LINK_MODE_LINKED_FILE:
        if not (is_user_library and prefs.get("autoRenameFiles.linked", False)):
            return False
    if is_user_library:
        raw = prefs.get("autoRenameFiles.fileTypes", DEFAULT_AUTO_RENAME_FILE_TYPES)
        prefixes = [p for p in raw.split(",") if p] if isinstance(raw, str) else []
    else:
        raw = library_settings.get("autoRenameFilesFileTypes")
        if not isinstance(raw, str):
            raw = DEFAULT_AUTO_RENAME_FILE_TYPES
        prefixes = [p for p in raw.split(",") if p]
    if not any((content_type or "").startswith(p) for p in prefixes):
        return False
    is_snapshot = link_mode == LINK_MODE_IMPORTED_URL and content_type == "text/html"
    return not is_snapshot


_DEFAULT_TITLES = {
    "application/pdf": "PDF",
    "application/epub+zip": "Ebook",
    "text/html": "Webpage",
}


def default_attachment_title(content_type: str, filename: str, first_of_type: bool):
    """Title given to a file attachment imported without one, or None.

    When it is its parent's only file attachment of its content type, "PDF",
    "Ebook", "Webpage", "Image", "Audio" or "Video" by content type (English
    strings of `file-type-*`); otherwise, or for other types, the filename
    without its last extension (None when that is empty).

    Basis: `chrome/content/zotero/xpcom/data/item.js#setAutoAttachmentTitle`,
    `#_getDefaultTitleForAttachmentContentType`;
    `chrome/locale/en-US/zotero/zotero.ftl` (`file-type-*`).
    """
    if first_of_type and content_type:
        if content_type in _DEFAULT_TITLES:
            return _DEFAULT_TITLES[content_type]
        for pfx, title in (("image/", "Image"), ("audio/", "Audio"), ("video/", "Video")):
            if content_type.startswith(pfx):
                return title
    if filename:
        title = re.sub(r"\.[^.]+$", "", filename)
        if title:
            return title
    return None
