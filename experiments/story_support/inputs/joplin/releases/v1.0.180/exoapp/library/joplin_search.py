"""Search of Joplin v1.0.180 over joplin.notes_normalized and joplin.notes.

The app searches with an SQLite FTS4 table (``notes_fts``) built over
``notes_normalized`` and ranks the matches itself. This module reproduces the
match (FTS4 "simple" tokenizer: ASCII letters and digits and every non-ASCII
character form tokens, ASCII case folded; implicit AND of terms, ``"phrases"``,
``prefix*``, ``column:term``) and the app's ranking, and the substring
fallback used when FTS is off or for Chinese, Japanese, Korean and Thai
queries. Standard library only.
"""

from __future__ import annotations

import functools
import re
import unicodedata

__all__ = ["normalize_text", "remove_diacritics", "script_type", "parse_query",
           "calculate_weight", "search_notes", "basic_search"]

# Diacritics map of ReactNativeClient/lib/string-utils.js#defaultDiacriticsRemovalMap
# (the same table as the npm "diacritics" package the search engine uses).
_DIACRITICS = [
    ("A", "AⒶＡÀÁÂẦẤẪẨÃĀĂẰẮẴẲȦǠÄǞẢÅǺǍȀȂẠẬẶḀĄȺⱯ"),
    ("AA", "Ꜳ"), ("AE", "ÆǼǢ"), ("AO", "Ꜵ"), ("AU", "Ꜷ"),
    ("AV", "ꜸꜺ"), ("AY", "Ꜽ"),
    ("B", "BⒷＢḂḄḆɃƂƁ"),
    ("C", "CⒸＣĆĈĊČÇḈƇȻꜾ"),
    ("D", "DⒹＤḊĎḌḐḒḎĐƋƊƉꝹ"),
    ("DZ", "ǱǄ"), ("Dz", "ǲǅ"),
    ("E", "EⒺＥÈÉÊỀẾỄỂẼĒḔḖĔĖËẺĚȄȆẸỆȨḜĘḘḚƐƎ"),
    ("F", "FⒻＦḞƑꝻ"),
    ("G", "GⒼＧǴĜḠĞĠǦĢǤƓꞠꝽꝾ"),
    ("H", "HⒽＨĤḢḦȞḤḨḪĦⱧⱵꞍ"),
    ("I", "IⒾＩÌÍÎĨĪĬİÏḮỈǏȈȊỊĮḬƗ"),
    ("J", "JⒿＪĴɈ"),
    ("K", "KⓀＫḰǨḲĶḴƘⱩꝀꝂꝄꞢ"),
    ("L", "LⓁＬĿĹĽḶḸĻḼḺŁȽⱢⱠꝈꝆꞀ"),
    ("LJ", "Ǉ"), ("Lj", "ǈ"),
    ("M", "MⓂＭḾṀṂⱮƜ"),
    ("N", "NⓃＮǸŃÑṄŇṆŅṊṈȠƝꞐꞤ"),
    ("NJ", "Ǌ"), ("Nj", "ǋ"),
    ("O", "OⓄＯÒÓÔỒỐỖỔÕṌȬṎŌṐṒŎȮȰÖȪỎŐǑȌȎƠỜỚỠỞỢỌỘǪǬØǾƆƟꝊꝌ"),
    ("OI", "Ƣ"), ("OO", "Ꝏ"), ("OU", "Ȣ"),
    ("P", "PⓅＰṔṖƤⱣꝐꝒꝔ"),
    ("Q", "QⓆＱꝖꝘɊ"),
    ("R", "RⓇＲŔṘŘȐȒṚṜŖṞɌⱤꝚꞦꞂ"),
    ("S", "SⓈＳẞŚṤŜṠŠṦṢṨȘŞⱾꞨꞄ"),
    ("T", "TⓉＴṪŤṬȚŢṰṮŦƬƮȾꞆ"),
    ("TZ", "Ꜩ"),
    ("U", "UⓊＵÙÚÛŨṸŪṺŬÜǛǗǕǙỦŮŰǓȔȖƯỪỨỮỬỰỤṲŲṶṴɄ"),
    ("V", "VⓋＶṼṾƲꝞɅ"),
    ("VY", "Ꝡ"),
    ("W", "WⓌＷẀẂŴẆẄẈⱲ"),
    ("X", "XⓍＸẊẌ"),
    ("Y", "YⓎＹỲÝŶỸȲẎŸỶỴƳɎỾ"),
    ("Z", "ZⓏＺŹẐŻŽẒẔƵȤⱿⱫꝢ"),
    ("a", "aⓐａẚàáâầấẫẩãāăằắẵẳȧǡäǟảåǻǎȁȃạậặḁąⱥɐ"),
    ("aa", "ꜳ"), ("ae", "æǽǣ"), ("ao", "ꜵ"), ("au", "ꜷ"),
    ("av", "ꜹꜻ"), ("ay", "ꜽ"),
    ("b", "bⓑｂḃḅḇƀƃɓ"),
    ("c", "cⓒｃćĉċčçḉƈȼꜿↄ"),
    ("d", "dⓓｄḋďḍḑḓḏđƌɖɗꝺ"),
    ("dz", "ǳǆ"),
    ("e", "eⓔｅèéêềếễểẽēḕḗĕėëẻěȅȇẹệȩḝęḙḛɇɛǝ"),
    ("f", "fⓕｆḟƒꝼ"),
    ("g", "gⓖｇǵĝḡğġǧģǥɠꞡᵹꝿ"),
    ("h", "hⓗｈĥḣḧȟḥḩḫẖħⱨⱶɥ"),
    ("hv", "ƕ"),
    ("i", "iⓘｉìíîĩīĭïḯỉǐȉȋịįḭɨı"),
    ("j", "jⓙｊĵǰɉ"),
    ("k", "kⓚｋḱǩḳķḵƙⱪꝁꝃꝅꞣ"),
    ("l", "lⓛｌŀĺľḷḹļḽḻſłƚɫⱡꝉꞁꝇ"),
    ("lj", "ǉ"),
    ("m", "mⓜｍḿṁṃɱɯ"),
    ("n", "nⓝｎǹńñṅňṇņṋṉƞɲŉꞑꞥ"),
    ("nj", "ǌ"),
    ("o", "oⓞｏòóôồốỗổõṍȭṏōṑṓŏȯȱöȫỏőǒȍȏơờớỡởợọộǫǭøǿɔꝋꝍɵ"),
    ("oi", "ƣ"), ("ou", "ȣ"), ("oo", "ꝏ"),
    ("p", "pⓟｐṕṗƥᵽꝑꝓꝕ"),
    ("q", "qⓠｑɋꝗꝙ"),
    ("r", "rⓡｒŕṙřȑȓṛṝŗṟɍɽꝛꞧꞃ"),
    ("s", "sⓢｓßśṥŝṡšṧṣṩșşȿꞩꞅẛ"),
    ("t", "tⓣｔṫẗťṭțţṱṯŧƭʈⱦꞇ"),
    ("tz", "ꜩ"),
    ("u", "uⓤｕùúûũṹūṻŭüǜǘǖǚủůűǔȕȗưừứữửựụṳųṷṵʉ"),
    ("v", "vⓥｖṽṿʋꝟʌ"),
    ("vy", "ꝡ"),
    ("w", "wⓦｗẁẃŵẇẅẘẉⱳ"),
    ("x", "xⓧｘẋẍ"),
    ("y", "yⓨｙỳýŷỹȳẏÿỷẙỵƴɏỿ"),
    ("z", "zⓩｚźẑżžẓẕƶȥɀⱬꝣ"),
]

# The JavaScript removes in table order (each regex replaced in turn); a
# character belongs to a single entry, so a single mapping is equivalent.
_DIACRITIC_MAP = {}
for _base, _letters in _DIACRITICS:
    for _c in _letters:
        _DIACRITIC_MAP.setdefault(_c, _base)


def remove_diacritics(text: str) -> str:
    """Replace accented and variant Latin letters by their base letters.

    Basis: ReactNativeClient/lib/services/SearchEngine.js#normalizeText_
    (npm diacritics.remove); ReactNativeClient/lib/string-utils.js#removeDiacritics.
    """
    return "".join(_DIACRITIC_MAP.get(c, c) for c in text)


def normalize_text(text: str) -> str:
    """Search form of a text: Unicode NFC, lowercased, diacritics removed
    (joplin.notes_normalized title and body, and the query).

    Basis: ReactNativeClient/lib/services/SearchEngine.js#normalizeText_.
    """
    return remove_diacritics(unicodedata.normalize("NFC", text or "").lower())


_RE_ZH = re.compile("[一-鿿㐀-䶿\U00020000-\U0002a6df\U0002a700-\U0002b73f\U0002b740-\U0002b81f\U0002b820-\U0002ceaf豈-﫿㌀-㏿︰-﹏\U0002f800-\U0002fa1f]")
_RE_JA = re.compile("[　-〿぀-ゟ゠-ヿ＀-ﾟ一-龯㐀-䶿]")
_RE_KO = re.compile("[가-힯ᄀ-ᇿ㄰-㆏ꥠ-꥿ힰ-퟿]")
_RE_TH = re.compile("[฀-๿]")


def script_type(s: str) -> str:
    """``zh``, ``ja``, ``ko``, ``th`` or ``en`` depending on the characters.

    Basis: ReactNativeClient/lib/string-utils.js#scriptType.
    """
    if _RE_ZH.search(s):
        return "zh"
    if _RE_JA.search(s):
        return "ja"
    if _RE_KO.search(s):
        return "ko"
    if _RE_TH.search(s):
        return "th"
    return "en"


def _preg_quote(s: str) -> str:
    return re.sub(r"[.\\+*?\[\^\]$(){}=!<>|:\-]", lambda m: "\\" + m.group(0), s)


def _query_term_to_regex(term: str) -> str:
    while term.startswith("*"):
        term = term[1:]
    rx = _preg_quote(term)
    if rx.endswith("*"):
        rx = rx[:-2] + "[^" + _preg_quote(" \t\n\r,.,+-*?!={}<>|:\"'()[]") + "]*?"
    return rx


def parse_query(query: str) -> dict:
    """Split a query into terms per column (``_`` for any column): quoted
    phrases, ``col:term``, ``*`` terms dropped, terms with ``*`` kept as
    regex terms. Returns ``{"termCount", "keys", "terms"}``.

    Basis: ReactNativeClient/lib/services/SearchEngine.js#parseQuery.
    """
    terms = {"_": []}
    in_quote = False
    current_col = "_"
    current_term = ""
    for c in query:
        if c == '"':
            if in_quote:
                terms[current_col].append(current_term)
                current_term = ""
                in_quote = False
            else:
                in_quote = True
            continue
        if c == " " and not in_quote:
            if not current_term:
                continue
            terms[current_col].append(current_term)
            current_col = "_"
            current_term = ""
            continue
        if c == ":" and not in_quote:
            current_col = current_term
            terms.setdefault(current_col, [])
            current_term = ""
            continue
        current_term += c
    if current_term:
        terms[current_col].append(current_term)
    term_count = 0
    keys = []
    for col in list(terms.keys()):
        if not terms[col]:
            del terms[col]
            continue
        out = []
        for term in terms[col]:
            if term == "*":
                continue
            if "*" in term:
                out.append({"type": "regex", "value": term, "scriptType": script_type(term), "valueRegex": _query_term_to_regex(term)})
            else:
                out.append({"type": "text", "value": term, "scriptType": script_type(term)})
        terms[col] = out
        term_count += len(out)
        keys.append(col)
    return {"termCount": term_count, "keys": keys, "terms": terms}


def calculate_weight(offsets: list, term_count: int) -> float:
    """Rank of a match from its FTS offsets (column, term, byte offset, size
    per occurrence): with one query term the number of occurrences; with
    several, occurrences divided by the spread of their byte offsets.

    Basis: ReactNativeClient/lib/services/SearchEngine.js#calculateWeight_.
    """
    occurrences = len(offsets) // 4
    if term_count == 1:
        return float(occurrences)
    spread = 0
    previous = None
    for i in range(occurrences):
        dist = offsets[i * 4 + 2]
        if previous is not None:
            spread += dist - previous
        previous = dist
    if spread == 0:
        return float("inf") if occurrences else float("nan")
    return occurrences / spread


# --- FTS4 emulation ---------------------------------------------------------

def _tokens(text: str):
    """(token, byte offset, byte size) with the FTS4 simple tokenizer."""
    data = text.encode("utf-8")
    out = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        is_tok = b >= 0x80 or (48 <= b <= 57) or (65 <= b <= 90) or (97 <= b <= 122)
        if not is_tok:
            i += 1
            continue
        j = i
        while j < n:
            b2 = data[j]
            if b2 >= 0x80 or (48 <= b2 <= 57) or (65 <= b2 <= 90) or (97 <= b2 <= 122):
                j += 1
            else:
                break
        tok = data[i:j].decode("utf-8", "replace").translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))
        out.append((tok, i, j - i))
        i = j
    return out


def _fts_query(query: str):
    """Parse an FTS4 standard query into a list of (column or None, [tokens], prefix)."""
    items = []
    pos = 0
    q = query
    while pos < len(q):
        while pos < len(q) and q[pos] == " ":
            pos += 1
        if pos >= len(q):
            break
        col = None
        m = re.match(r"([A-Za-z0-9_]+):", q[pos:])
        if m:
            col = m.group(1).lower()
            pos += m.end()
        if pos < len(q) and q[pos] == '"':
            end = q.find('"', pos + 1)
            if end < 0:
                end = len(q)
            phrase = q[pos + 1:end]
            pos = end + 1
            prefix = phrase.endswith("*")
            toks = [t[0] for t in _tokens(phrase.rstrip("*"))]
            if toks:
                items.append((col, toks, prefix))
            continue
        end = q.find(" ", pos)
        if end < 0:
            end = len(q)
        word = q[pos:end]
        pos = end
        prefix = word.endswith("*")
        toks = [t[0] for t in _tokens(word.rstrip("*"))]
        if toks:
            items.append((col, toks, prefix))
    return items


def _phrase_hits(tokens, phrase, prefix):
    hits = []
    n = len(phrase)
    for i in range(len(tokens) - n + 1):
        ok = True
        for k in range(n):
            t = tokens[i + k][0]
            want = phrase[k]
            if k == n - 1 and prefix:
                if not t.startswith(want):
                    ok = False
                    break
            elif t != want:
                ok = False
                break
        if ok:
            hits.append([tokens[i + k] for k in range(n)])
    return hits


def search_notes(query: str, normalized_rows: list, notes_by_id: dict, fts_enabled: bool = True) -> list:
    """Notes matching a search query, best first.

    The query is normalized (normalize_text) and ``-`` replaced by spaces.
    With FTS (``fts_enabled`` and a non-CJK/Thai query) every query item must
    match the title or body of a joplin.notes_normalized row (or the named
    column); rows are ranked by calculate_weight, then completed to-dos go
    after, then newest user_updated_time first. Without FTS, basic_search is
    used on joplin.notes. Returns dicts with id, title, user_updated_time,
    is_todo, todo_completed, parent_id (from ``notes_by_id``), weight and offsets.

    Basis: ReactNativeClient/lib/services/SearchEngine.js#search; SearchEngine.js#orderResults_;
    ReactNativeClient/lib/services/SearchEngineUtils.js#notesForQuery.
    """
    query = normalize_text(query).replace("-", " ")
    st = script_type(query)
    if not fts_enabled or st in ("ja", "zh", "ko", "th"):
        return basic_search(query, list(notes_by_id.values()))
    parsed = parse_query(query)
    items = _fts_query(query)
    if not items:
        return []
    rows = []
    for nr in normalized_rows:
        cols = {"title": _tokens(nr.get("title") or ""), "body": _tokens(nr.get("body") or "")}
        col_index = {"title": 1, "body": 2}
        offsets = []
        matched_all = True
        for term_no, (col, phrase, prefix) in enumerate(items):
            any_hit = False
            for cname in ("title", "body"):
                if col is not None and col != cname:
                    continue
                for hit in _phrase_hits(cols[cname], phrase, prefix):
                    any_hit = True
                    for tok in hit:
                        offsets.append((col_index[cname], term_no, tok[1], tok[2]))
            if not any_hit:
                matched_all = False
                break
        if not matched_all:
            continue
        offsets.sort(key=lambda o: (o[0], o[2], o[1]))
        flat = [v for o in offsets for v in o]
        note = notes_by_id.get(nr["id"], {}) or {}
        rows.append({
            "id": nr["id"],
            "normalized_title": nr.get("title"),
            "offsets": " ".join(str(v) for v in flat),
            "title": note.get("title"),
            "user_updated_time": note.get("user_updated_time"),
            "is_todo": note.get("is_todo"),
            "todo_completed": note.get("todo_completed"),
            "parent_id": note.get("parent_id"),
            "weight": calculate_weight(flat, parsed["termCount"]),
        })

    def compare(a, b):
        if a["weight"] < b["weight"]:
            return 1
        if a["weight"] > b["weight"]:
            return -1
        if a.get("is_todo") and a.get("todo_completed"):
            return 1
        if b.get("is_todo") and b.get("todo_completed"):
            return -1
        au, bu = a.get("user_updated_time") or 0, b.get("user_updated_time") or 0
        if au < bu:
            return 1
        if au > bu:
            return -1
        return 0

    rows.sort(key=functools.cmp_to_key(compare))
    return rows


def _like_to_regex(pattern: str):
    out = []
    for c in pattern:
        if c == "%":
            out.append(".*")
        elif c == "_":
            out.append(".")
        else:
            out.append(re.escape(c))
    return re.compile("^" + "".join(out) + "$", re.S)


def _ascii_lower(s: str) -> str:
    return s.translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))


def basic_search(query: str, notes: list) -> list:
    """Substring search used without FTS: the first ``*`` of the query is
    removed; for the first term of each column the notes whose title or body
    (``_``), title (``title:``) or body (``body:``) contain it (SQL LIKE,
    ASCII case-insensitive, ``%``/``_`` wildcards) are kept; non-conflict
    notes only; newest user_updated_time first, then user_created_time,
    title, id descending.

    Basis: ReactNativeClient/lib/services/SearchEngine.js#basicSearch;
    ReactNativeClient/lib/models/Note.js#previews; ReactNativeClient/lib/BaseModel.js#search.
    """
    query = query.replace("*", "", 1)
    parsed = parse_query(query)
    patterns = {}
    for key in parsed["keys"]:
        term = parsed["terms"][key][0]["value"]
        if key in ("_", "title", "body"):
            patterns[key] = _like_to_regex(_ascii_lower("%" + term.replace("*", "%") + "%"))
    out = []
    for n in notes:
        if n.get("is_conflict"):
            continue
        title = _ascii_lower(n.get("title") or "")
        body = _ascii_lower(n.get("body") or "")
        ok = True
        if "_" in patterns and not (patterns["_"].match(title) or patterns["_"].match(body)):
            ok = False
        if "title" in patterns and not patterns["title"].match(title):
            ok = False
        if "body" in patterns and not patterns["body"].match(body):
            ok = False
        if ok:
            out.append(n)
    out.sort(key=lambda n: (n.get("user_updated_time") or 0, n.get("user_created_time") or 0, n.get("title") or "", n.get("id") or ""), reverse=True)
    return out
