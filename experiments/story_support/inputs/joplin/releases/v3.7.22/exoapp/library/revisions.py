"""Note history (`revisions` rows) of Joplin v3.7.22.

A revision stores three diffs against its parent revision (`parent_id`), or
against empty values when it has no parent:
  - `title_diff`, `body_diff`: diff-match-patch patches as JSON
    `[{"diffs":[[op,text],…],"start1":…,"start2":…,"length1":…,"length2":…},…]`
    (op −1 delete, 0 keep, 1 insert), or legacy GNU-style patch text
    starting with `@@`; '' or '[]' means no change.
  - `metadata_diff`: JSON `{"new":{field: value,…},"deleted":[field,…]}`.

Joplin computes the patches with the npm package diff-match-patch 1.0.5 on
JavaScript strings (UTF-16 code units). This module ports the parts of that
package Joplin uses (patch_make, patch_apply, patch_fromText) with the same
defaults (Diff_Timeout 1 s, Diff_EditCost 4, Match_Threshold 0.5,
Match_Distance 1000, Patch_DeleteThreshold 0.5, Patch_Margin 4,
Match_MaxBits 32) and works on UTF-16 code units so offsets and lengths match.

Basis: lib/models/Revision.ts; lib/services/RevisionService.ts; package
diff-match-patch@1.0.5 (app/yarn.lock).
"""

import json
import math
import re
import time
from urllib.parse import unquote

DIFF_DELETE = -1
DIFF_INSERT = 1
DIFF_EQUAL = 0

_DIFF_TIMEOUT = 1.0
_DIFF_EDIT_COST = 4
_MATCH_THRESHOLD = 0.5
_MATCH_DISTANCE = 1000
_PATCH_DELETE_THRESHOLD = 0.5
_PATCH_MARGIN = 4
_MATCH_MAX_BITS = 32


# ---------------------------------------------------------------------------
# UTF-16 helpers and JSON.stringify
# ---------------------------------------------------------------------------

def to_units(s: str) -> str:
    """String whose characters are the UTF-16 code units of `s` (astral chars become two surrogates)."""
    out = []
    for c in s:
        o = ord(c)
        if o > 0xFFFF:
            o -= 0x10000
            out.append(chr(0xD800 + (o >> 10)))
            out.append(chr(0xDC00 + (o & 0x3FF)))
        else:
            out.append(c)
    return "".join(out)


def from_units(u: str) -> str:
    """Inverse of to_units: valid surrogate pairs become one character; lone surrogates stay."""
    out = []
    i = 0
    n = len(u)
    while i < n:
        c = ord(u[i])
        if 0xD800 <= c <= 0xDBFF and i + 1 < n and 0xDC00 <= ord(u[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((c - 0xD800) << 10) + (ord(u[i + 1]) - 0xDC00)))
            i += 2
        else:
            out.append(u[i])
            i += 1
    return "".join(out)


_SHORT_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _js_string(s: str) -> str:
    u = to_units(s)
    out = ['"']
    i = 0
    n = len(u)
    while i < n:
        ch = u[i]
        c = ord(ch)
        if ch in _SHORT_ESCAPES:
            out.append(_SHORT_ESCAPES[ch])
        elif c < 0x20:
            out.append("\\u%04x" % c)
        elif 0xD800 <= c <= 0xDBFF and i + 1 < n and 0xDC00 <= ord(u[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((c - 0xD800) << 10) + (ord(u[i + 1]) - 0xDC00)))
            i += 1
        elif 0xD800 <= c <= 0xDFFF:
            out.append("\\u%04x" % c)
        else:
            out.append(ch)
        i += 1
    out.append('"')
    return "".join(out)


def _js_number(x) -> str:
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if math.isnan(x) or math.isinf(x):
        return "null"
    if x == int(x) and abs(x) < 1e21:
        return str(int(x))
    r = repr(x)
    if "e" in r:
        mant, exp = r.split("e")
        sign = "-" if exp.startswith("-") else "+"
        r = f"{mant}e{sign}{int(exp.lstrip('+-'))}"
    return r


def js_json_stringify(value) -> str:
    """JSON.stringify(value) without spacing, as JavaScript writes it.

    Dict key order is kept; lone surrogates are written as \\uXXXX; numbers
    use JavaScript's shortest form (1.0 → 1).
    """
    if value is None:
        return "null"
    if isinstance(value, (bool, int, float)):
        return _js_number(value)
    if isinstance(value, str):
        return _js_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(js_json_stringify(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(_js_string(str(k)) + ":" + js_json_stringify(v) for k, v in value.items()) + "}"
    raise TypeError(f"Cannot stringify {type(value)}")


# ---------------------------------------------------------------------------
# diff-match-patch 1.0.5 port (all strings are UTF-16 unit strings)
# ---------------------------------------------------------------------------

class _Patch:
    def __init__(self):
        self.diffs = []
        self.start1 = None
        self.start2 = None
        self.length1 = 0
        self.length2 = 0


def _common_prefix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def _common_suffix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[len(a) - 1 - i] == b[len(b) - 1 - i]:
        i += 1
    return i


def _common_overlap(text1: str, text2: str) -> int:
    l1, l2 = len(text1), len(text2)
    if l1 == 0 or l2 == 0:
        return 0
    if l1 > l2:
        text1 = text1[l1 - l2:]
    elif l1 < l2:
        text2 = text2[:l1]
    text_length = min(l1, l2)
    if text1 == text2:
        return text_length
    best = 0
    length = 1
    while True:
        pattern = text1[max(0, text_length - length):]
        found = text2.find(pattern)
        if found == -1:
            return best
        length += found
        if found == 0 or text1[max(0, text_length - length):] == text2[:length]:
            best = length
            length += 1


def _diff_main(text1: str, text2: str, checklines: bool = True, deadline: float = None) -> list:
    if deadline is None:
        deadline = time.time() + _DIFF_TIMEOUT
    if text1 == text2:
        return [[DIFF_EQUAL, text1]] if text1 else []
    n = _common_prefix(text1, text2)
    prefix = text1[:n]
    text1 = text1[n:]
    text2 = text2[n:]
    n = _common_suffix(text1, text2)
    suffix = text1[len(text1) - n:] if n else ""
    if n:
        text1 = text1[:len(text1) - n]
        text2 = text2[:len(text2) - n]
    diffs = _diff_compute(text1, text2, checklines, deadline)
    if prefix:
        diffs.insert(0, [DIFF_EQUAL, prefix])
    if suffix:
        diffs.append([DIFF_EQUAL, suffix])
    _cleanup_merge(diffs)
    return diffs


def _diff_compute(text1, text2, checklines, deadline):
    if not text1:
        return [[DIFF_INSERT, text2]]
    if not text2:
        return [[DIFF_DELETE, text1]]
    if len(text1) > len(text2):
        longtext, shorttext = text1, text2
    else:
        shorttext, longtext = text1, text2
    i = longtext.find(shorttext)
    if i != -1:
        diffs = [[DIFF_INSERT, longtext[:i]], [DIFF_EQUAL, shorttext], [DIFF_INSERT, longtext[i + len(shorttext):]]]
        if len(text1) > len(text2):
            diffs[0][0] = DIFF_DELETE
            diffs[2][0] = DIFF_DELETE
        return diffs
    if len(shorttext) == 1:
        return [[DIFF_DELETE, text1], [DIFF_INSERT, text2]]
    hm = _half_match(text1, text2)
    if hm:
        t1a, t1b, t2a, t2b, mid = hm
        return _diff_main(t1a, t2a, checklines, deadline) + [[DIFF_EQUAL, mid]] + _diff_main(t1b, t2b, checklines, deadline)
    if checklines and len(text1) > 100 and len(text2) > 100:
        return _line_mode(text1, text2, deadline)
    return _bisect(text1, text2, deadline)


def _lines_to_chars(text1, text2):
    line_array = [""]
    line_hash = {}

    def munge(text, max_lines):
        chars = []
        line_start = 0
        line_end = -1
        while line_end < len(text) - 1:
            line_end = text.find("\n", line_start)
            if line_end == -1:
                line_end = len(text) - 1
            line = text[line_start:line_end + 1]
            if line in line_hash:
                chars.append(chr(line_hash[line]))
            else:
                if len(line_array) == max_lines:
                    line = text[line_start:]
                    line_end = len(text)
                chars.append(chr(len(line_array)))
                line_hash[line] = len(line_array)
                line_array.append(line)
            line_start = line_end + 1
        return "".join(chars)

    chars1 = munge(text1, 40000)
    chars2 = munge(text2, 65535)
    return chars1, chars2, line_array


def _line_mode(text1, text2, deadline):
    t1, t2, line_array = _lines_to_chars(text1, text2)
    diffs = _diff_main(t1, t2, False, deadline)
    for d in diffs:
        d[1] = "".join(line_array[ord(c)] for c in d[1])
    _cleanup_semantic(diffs)
    diffs.append([DIFF_EQUAL, ""])
    pointer = 0
    count_delete = count_insert = 0
    text_delete = text_insert = ""
    while pointer < len(diffs):
        op = diffs[pointer][0]
        if op == DIFF_INSERT:
            count_insert += 1
            text_insert += diffs[pointer][1]
        elif op == DIFF_DELETE:
            count_delete += 1
            text_delete += diffs[pointer][1]
        else:
            if count_delete >= 1 and count_insert >= 1:
                sub = _diff_main(text_delete, text_insert, False, deadline)
                start = pointer - count_delete - count_insert
                diffs[start:pointer] = sub
                pointer = start + len(sub)
            count_insert = count_delete = 0
            text_delete = text_insert = ""
        pointer += 1
    diffs.pop()
    return diffs


def _bisect(text1, text2, deadline):
    l1, l2 = len(text1), len(text2)
    max_d = (l1 + l2 + 1) // 2
    v_offset = max_d
    v_length = 2 * max_d
    v1 = [-1] * v_length
    v1[v_offset + 1] = 0
    v2 = v1[:]
    delta = l1 - l2
    front = delta % 2 != 0
    k1start = k1end = k2start = k2end = 0
    for d in range(max_d):
        if time.time() > deadline:
            break
        k1 = -d + k1start
        while k1 <= d - k1end:
            k1_offset = v_offset + k1
            if k1 == -d or (k1 != d and v1[k1_offset - 1] < v1[k1_offset + 1]):
                x1 = v1[k1_offset + 1]
            else:
                x1 = v1[k1_offset - 1] + 1
            y1 = x1 - k1
            while x1 < l1 and y1 < l2 and text1[x1] == text2[y1]:
                x1 += 1
                y1 += 1
            v1[k1_offset] = x1
            if x1 > l1:
                k1end += 2
            elif y1 > l2:
                k1start += 2
            elif front:
                k2_offset = v_offset + delta - k1
                if 0 <= k2_offset < v_length and v2[k2_offset] != -1:
                    x2 = l1 - v2[k2_offset]
                    if x1 >= x2:
                        return _bisect_split(text1, text2, x1, y1, deadline)
            k1 += 2
        k2 = -d + k2start
        while k2 <= d - k2end:
            k2_offset = v_offset + k2
            if k2 == -d or (k2 != d and v2[k2_offset - 1] < v2[k2_offset + 1]):
                x2 = v2[k2_offset + 1]
            else:
                x2 = v2[k2_offset - 1] + 1
            y2 = x2 - k2
            while x2 < l1 and y2 < l2 and text1[l1 - x2 - 1] == text2[l2 - y2 - 1]:
                x2 += 1
                y2 += 1
            v2[k2_offset] = x2
            if x2 > l1:
                k2end += 2
            elif y2 > l2:
                k2start += 2
            elif not front:
                k1_offset = v_offset + delta - k2
                if 0 <= k1_offset < v_length and v1[k1_offset] != -1:
                    x1 = v1[k1_offset]
                    y1 = v_offset + x1 - k1_offset
                    x2 = l1 - x2
                    if x1 >= x2:
                        return _bisect_split(text1, text2, x1, y1, deadline)
            k2 += 2
    return [[DIFF_DELETE, text1], [DIFF_INSERT, text2]]


def _bisect_split(text1, text2, x, y, deadline):
    return _diff_main(text1[:x], text2[:y], False, deadline) + _diff_main(text1[x:], text2[y:], False, deadline)


def _half_match(text1, text2):
    if _DIFF_TIMEOUT <= 0:
        return None
    if len(text1) > len(text2):
        longtext, shorttext = text1, text2
    else:
        shorttext, longtext = text1, text2
    if len(longtext) < 4 or len(shorttext) * 2 < len(longtext):
        return None

    def half_match_i(longtext, shorttext, i):
        seed = longtext[i:i + len(longtext) // 4]
        best = None
        best_common = ""
        j = shorttext.find(seed)
        while j != -1:
            prefix_len = _common_prefix(longtext[i:], shorttext[j:])
            suffix_len = _common_suffix(longtext[:i], shorttext[:j])
            if len(best_common) < suffix_len + prefix_len:
                best_common = shorttext[j - suffix_len:j] + shorttext[j:j + prefix_len]
                best = (longtext[:i - suffix_len], longtext[i + prefix_len:], shorttext[:j - suffix_len], shorttext[j + prefix_len:])
            j = shorttext.find(seed, j + 1)
        if len(best_common) * 2 >= len(longtext):
            return best + (best_common,)
        return None

    hm1 = half_match_i(longtext, shorttext, (len(longtext) + 3) // 4)
    hm2 = half_match_i(longtext, shorttext, (len(longtext) + 1) // 2)
    if not hm1 and not hm2:
        return None
    if not hm2:
        hm = hm1
    elif not hm1:
        hm = hm2
    else:
        hm = hm1 if len(hm1[4]) > len(hm2[4]) else hm2
    if len(text1) > len(text2):
        t1a, t1b, t2a, t2b, mid = hm
    else:
        t2a, t2b, t1a, t1b, mid = hm
    return t1a, t1b, t2a, t2b, mid


def _cleanup_semantic(diffs):
    changes = False
    equalities = []
    last_equality = None
    pointer = 0
    ins1 = del1 = ins2 = del2 = 0
    while pointer < len(diffs):
        if diffs[pointer][0] == DIFF_EQUAL:
            equalities.append(pointer)
            ins1, ins2 = ins2, 0
            del1, del2 = del2, 0
            last_equality = diffs[pointer][1]
        else:
            if diffs[pointer][0] == DIFF_INSERT:
                ins2 += len(diffs[pointer][1])
            else:
                del2 += len(diffs[pointer][1])
            if last_equality and len(last_equality) <= max(ins1, del1) and len(last_equality) <= max(ins2, del2):
                diffs.insert(equalities[-1], [DIFF_DELETE, last_equality])
                diffs[equalities[-1] + 1][0] = DIFF_INSERT
                equalities.pop()
                if equalities:
                    equalities.pop()
                pointer = equalities[-1] if equalities else -1
                ins1 = del1 = ins2 = del2 = 0
                last_equality = None
                changes = True
        pointer += 1
    if changes:
        _cleanup_merge(diffs)
    _cleanup_semantic_lossless(diffs)
    pointer = 1
    while pointer < len(diffs):
        if diffs[pointer - 1][0] == DIFF_DELETE and diffs[pointer][0] == DIFF_INSERT:
            deletion = diffs[pointer - 1][1]
            insertion = diffs[pointer][1]
            o1 = _common_overlap(deletion, insertion)
            o2 = _common_overlap(insertion, deletion)
            if o1 >= o2:
                if o1 >= len(deletion) / 2 or o1 >= len(insertion) / 2:
                    diffs.insert(pointer, [DIFF_EQUAL, insertion[:o1]])
                    diffs[pointer - 1][1] = deletion[:len(deletion) - o1]
                    diffs[pointer + 1][1] = insertion[o1:]
                    pointer += 1
            else:
                if o2 >= len(deletion) / 2 or o2 >= len(insertion) / 2:
                    diffs.insert(pointer, [DIFF_EQUAL, deletion[:o2]])
                    diffs[pointer - 1] = [DIFF_INSERT, insertion[:len(insertion) - o2]]
                    diffs[pointer + 1] = [DIFF_DELETE, deletion[o2:]]
                    pointer += 1
            pointer += 1
        pointer += 1


_JS_WS = set("\t\n\v\f\r                  　﻿")
_BLANKLINE_END = re.compile(r"\n\r?\n\Z")
_BLANKLINE_START = re.compile(r"^\r?\n\r?\n")


def _is_ascii_alnum(c: str) -> bool:
    return ("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9")


def _semantic_score(one: str, two: str) -> int:
    if not one or not two:
        return 6
    c1 = one[-1]
    c2 = two[0]
    na1 = not _is_ascii_alnum(c1)
    na2 = not _is_ascii_alnum(c2)
    ws1 = na1 and c1 in _JS_WS
    ws2 = na2 and c2 in _JS_WS
    lb1 = ws1 and c1 in "\r\n"
    lb2 = ws2 and c2 in "\r\n"
    bl1 = lb1 and bool(_BLANKLINE_END.search(one))
    bl2 = lb2 and bool(_BLANKLINE_START.match(two))
    if bl1 or bl2:
        return 5
    if lb1 or lb2:
        return 4
    if na1 and not ws1 and ws2:
        return 3
    if ws1 or ws2:
        return 2
    if na1 or na2:
        return 1
    return 0


def _cleanup_semantic_lossless(diffs):
    pointer = 1
    while pointer < len(diffs) - 1:
        if diffs[pointer - 1][0] == DIFF_EQUAL and diffs[pointer + 1][0] == DIFF_EQUAL:
            eq1 = diffs[pointer - 1][1]
            edit = diffs[pointer][1]
            eq2 = diffs[pointer + 1][1]
            off = _common_suffix(eq1, edit)
            if off:
                common = edit[len(edit) - off:]
                eq1 = eq1[:len(eq1) - off]
                edit = common + edit[:len(edit) - off]
                eq2 = common + eq2
            best_eq1, best_edit, best_eq2 = eq1, edit, eq2
            best_score = _semantic_score(eq1, edit) + _semantic_score(edit, eq2)
            while edit and eq2 and edit[0] == eq2[0]:
                eq1 += edit[0]
                edit = edit[1:] + eq2[0]
                eq2 = eq2[1:]
                score = _semantic_score(eq1, edit) + _semantic_score(edit, eq2)
                if score >= best_score:
                    best_score = score
                    best_eq1, best_edit, best_eq2 = eq1, edit, eq2
            if diffs[pointer - 1][1] != best_eq1:
                if best_eq1:
                    diffs[pointer - 1][1] = best_eq1
                else:
                    del diffs[pointer - 1]
                    pointer -= 1
                diffs[pointer][1] = best_edit
                if best_eq2:
                    diffs[pointer + 1][1] = best_eq2
                else:
                    del diffs[pointer + 1]
                    pointer -= 1
        pointer += 1


def _cleanup_efficiency(diffs):
    changes = False
    equalities = []
    last_equality = None
    pointer = 0
    pre_ins = pre_del = post_ins = post_del = False
    while pointer < len(diffs):
        if diffs[pointer][0] == DIFF_EQUAL:
            if len(diffs[pointer][1]) < _DIFF_EDIT_COST and (post_ins or post_del):
                equalities.append(pointer)
                pre_ins, pre_del = post_ins, post_del
                last_equality = diffs[pointer][1]
            else:
                equalities = []
                last_equality = None
            post_ins = post_del = False
        else:
            if diffs[pointer][0] == DIFF_DELETE:
                post_del = True
            else:
                post_ins = True
            if last_equality and ((pre_ins and pre_del and post_ins and post_del) or (len(last_equality) < _DIFF_EDIT_COST / 2 and (int(pre_ins) + int(pre_del) + int(post_ins) + int(post_del)) == 3)):
                diffs.insert(equalities[-1], [DIFF_DELETE, last_equality])
                diffs[equalities[-1] + 1][0] = DIFF_INSERT
                equalities.pop()
                last_equality = None
                if pre_ins and pre_del:
                    post_ins = post_del = True
                    equalities = []
                else:
                    if equalities:
                        equalities.pop()
                    pointer = equalities[-1] if equalities else -1
                    post_ins = post_del = False
                changes = True
        pointer += 1
    if changes:
        _cleanup_merge(diffs)


def _cleanup_merge(diffs):
    diffs.append([DIFF_EQUAL, ""])
    pointer = 0
    count_delete = count_insert = 0
    text_delete = text_insert = ""
    while pointer < len(diffs):
        op = diffs[pointer][0]
        if op == DIFF_INSERT:
            count_insert += 1
            text_insert += diffs[pointer][1]
            pointer += 1
        elif op == DIFF_DELETE:
            count_delete += 1
            text_delete += diffs[pointer][1]
            pointer += 1
        else:
            if count_delete + count_insert > 1:
                if count_delete != 0 and count_insert != 0:
                    n = _common_prefix(text_insert, text_delete)
                    if n != 0:
                        x = pointer - count_delete - count_insert
                        if x > 0 and diffs[x - 1][0] == DIFF_EQUAL:
                            diffs[x - 1][1] += text_insert[:n]
                        else:
                            diffs.insert(0, [DIFF_EQUAL, text_insert[:n]])
                            pointer += 1
                        text_insert = text_insert[n:]
                        text_delete = text_delete[n:]
                    n = _common_suffix(text_insert, text_delete)
                    if n != 0:
                        diffs[pointer][1] = text_insert[len(text_insert) - n:] + diffs[pointer][1]
                        text_insert = text_insert[:len(text_insert) - n]
                        text_delete = text_delete[:len(text_delete) - n]
                pointer -= count_delete + count_insert
                del diffs[pointer:pointer + count_delete + count_insert]
                if text_delete:
                    diffs.insert(pointer, [DIFF_DELETE, text_delete])
                    pointer += 1
                if text_insert:
                    diffs.insert(pointer, [DIFF_INSERT, text_insert])
                    pointer += 1
                pointer += 1
            elif pointer != 0 and diffs[pointer - 1][0] == DIFF_EQUAL:
                diffs[pointer - 1][1] += diffs[pointer][1]
                del diffs[pointer]
            else:
                pointer += 1
            count_insert = count_delete = 0
            text_delete = text_insert = ""
    if diffs[-1][1] == "":
        diffs.pop()
    changes = False
    pointer = 1
    while pointer < len(diffs) - 1:
        if diffs[pointer - 1][0] == DIFF_EQUAL and diffs[pointer + 1][0] == DIFF_EQUAL:
            prev_t = diffs[pointer - 1][1]
            cur_t = diffs[pointer][1]
            next_t = diffs[pointer + 1][1]
            # JavaScript substring() clamps a negative start to 0.
            if cur_t[max(0, len(cur_t) - len(prev_t)):] == prev_t:
                diffs[pointer][1] = prev_t + cur_t[:len(cur_t) - len(prev_t)]
                diffs[pointer + 1][1] = prev_t + next_t
                del diffs[pointer - 1]
                changes = True
            elif cur_t[:len(next_t)] == next_t:
                diffs[pointer - 1][1] += next_t
                diffs[pointer][1] = cur_t[len(next_t):] + next_t
                del diffs[pointer + 1]
                changes = True
        pointer += 1
    if changes:
        _cleanup_merge(diffs)


def _diff_text1(diffs) -> str:
    return "".join(t for op, t in diffs if op != DIFF_INSERT)


def _diff_text2(diffs) -> str:
    return "".join(t for op, t in diffs if op != DIFF_DELETE)


def _x_index(diffs, loc):
    chars1 = chars2 = last1 = last2 = 0
    x = 0
    while x < len(diffs):
        op, text = diffs[x]
        if op != DIFF_INSERT:
            chars1 += len(text)
        if op != DIFF_DELETE:
            chars2 += len(text)
        if chars1 > loc:
            break
        last1, last2 = chars1, chars2
        x += 1
    if len(diffs) != x and diffs[x][0] == DIFF_DELETE:
        return last2
    return last2 + (loc - last1)


def _levenshtein(diffs) -> int:
    lev = ins = dels = 0
    for op, data in diffs:
        if op == DIFF_INSERT:
            ins += len(data)
        elif op == DIFF_DELETE:
            dels += len(data)
        else:
            lev += max(ins, dels)
            ins = dels = 0
    return lev + max(ins, dels)


def _js_last_index_of(text, pattern, from_index):
    # JavaScript String.prototype.lastIndexOf(pattern, fromIndex)
    from_index = max(0, min(from_index, len(text)))
    return text.rfind(pattern, 0, from_index + len(pattern))


def _match_main(text, pattern, loc):
    loc = max(0, min(loc, len(text)))
    if text == pattern:
        return 0
    if not text:
        return -1
    if text[loc:loc + len(pattern)] == pattern:
        return loc
    return _match_bitap(text, pattern, loc)


def _match_bitap(text, pattern, loc):
    s = {}
    for c in pattern:
        s[c] = 0
    for i, c in enumerate(pattern):
        s[c] |= 1 << (len(pattern) - i - 1)

    def score(e, x):
        accuracy = e / len(pattern)
        proximity = abs(loc - x)
        if not _MATCH_DISTANCE:
            return accuracy if proximity == 0 else 1.0
        return accuracy + proximity / _MATCH_DISTANCE

    threshold = _MATCH_THRESHOLD
    best_loc = text.find(pattern, loc)
    if best_loc != -1:
        threshold = min(score(0, best_loc), threshold)
        best_loc = _js_last_index_of(text, pattern, loc + len(pattern))
        if best_loc != -1:
            threshold = min(score(0, best_loc), threshold)
    mask32 = 0xFFFFFFFF
    matchmask = 1 << (len(pattern) - 1)
    best_loc = -1
    bin_max = len(pattern) + len(text)
    last_rd = None
    for d in range(len(pattern)):
        bin_min = 0
        bin_mid = bin_max
        while bin_min < bin_mid:
            if score(d, loc + bin_mid) <= threshold:
                bin_min = bin_mid
            else:
                bin_max = bin_mid
            bin_mid = (bin_max - bin_min) // 2 + bin_min
        bin_max = bin_mid
        start = max(1, loc - bin_mid + 1)
        finish = min(loc + bin_mid, len(text)) + len(pattern)
        rd = [0] * (finish + 2)
        rd[finish + 1] = ((1 << d) - 1) & mask32
        j = finish
        while j >= start:
            char_match = 0 if len(text) <= j - 1 else s.get(text[j - 1], 0)
            if d == 0:
                rd[j] = (((rd[j + 1] << 1) | 1) & char_match) & mask32
            else:
                rd[j] = ((((rd[j + 1] << 1) | 1) & char_match) | (((last_rd[j + 1] | last_rd[j]) << 1) | 1) | last_rd[j + 1]) & mask32
            if rd[j] & matchmask:
                sc = score(d, j - 1)
                if sc <= threshold:
                    threshold = sc
                    best_loc = j - 1
                    if best_loc > loc:
                        start = max(1, 2 * loc - best_loc)
                    else:
                        break
            j -= 1
        if score(d + 1, loc) > threshold:
            break
        last_rd = rd
    return best_loc


def _patch_add_context(patch: _Patch, text: str):
    if len(text) == 0:
        return
    pattern = text[patch.start2:patch.start2 + patch.length1]
    padding = 0
    while text.find(pattern) != text.rfind(pattern) and len(pattern) < _MATCH_MAX_BITS - _PATCH_MARGIN - _PATCH_MARGIN:
        padding += _PATCH_MARGIN
        pattern = text[max(0, patch.start2 - padding):patch.start2 + patch.length1 + padding]
    padding += _PATCH_MARGIN
    prefix = text[max(0, patch.start2 - padding):patch.start2]
    if prefix:
        patch.diffs.insert(0, [DIFF_EQUAL, prefix])
    suffix = text[patch.start2 + patch.length1:patch.start2 + patch.length1 + padding]
    if suffix:
        patch.diffs.append([DIFF_EQUAL, suffix])
    patch.start1 -= len(prefix)
    patch.start2 -= len(prefix)
    patch.length1 += len(prefix) + len(suffix)
    patch.length2 += len(prefix) + len(suffix)


def _patch_make(text1: str, text2: str) -> list:
    diffs = _diff_main(text1, text2, True)
    if len(diffs) > 2:
        _cleanup_semantic(diffs)
        _cleanup_efficiency(diffs)
    patches = []
    if not diffs:
        return patches
    patch = _Patch()
    count1 = count2 = 0
    prepatch = text1
    postpatch = text1
    for x, (op, text) in enumerate(diffs):
        if not patch.diffs and op != DIFF_EQUAL:
            patch.start1 = count1
            patch.start2 = count2
        if op == DIFF_INSERT:
            patch.diffs.append([op, text])
            patch.length2 += len(text)
            postpatch = postpatch[:count2] + text + postpatch[count2:]
        elif op == DIFF_DELETE:
            patch.length1 += len(text)
            patch.diffs.append([op, text])
            postpatch = postpatch[:count2] + postpatch[count2 + len(text):]
        elif len(text) <= 2 * _PATCH_MARGIN and patch.diffs and len(diffs) != x + 1:
            patch.diffs.append([op, text])
            patch.length1 += len(text)
            patch.length2 += len(text)
        elif len(text) >= 2 * _PATCH_MARGIN:
            # JavaScript 1.0.5 uses `else if` here (the Python port does not).
            if patch.diffs:
                _patch_add_context(patch, prepatch)
                patches.append(patch)
                patch = _Patch()
                prepatch = postpatch
                count1 = count2
        if op != DIFF_INSERT:
            count1 += len(text)
        if op != DIFF_DELETE:
            count2 += len(text)
    if patch.diffs:
        _patch_add_context(patch, prepatch)
        patches.append(patch)
    return patches


def _patch_add_padding(patches) -> str:
    pad_len = _PATCH_MARGIN
    null_padding = "".join(chr(x) for x in range(1, pad_len + 1))
    for p in patches:
        p.start1 += pad_len
        p.start2 += pad_len
    p = patches[0]
    diffs = p.diffs
    if not diffs or diffs[0][0] != DIFF_EQUAL:
        diffs.insert(0, [DIFF_EQUAL, null_padding])
        p.start1 -= pad_len
        p.start2 -= pad_len
        p.length1 += pad_len
        p.length2 += pad_len
    elif pad_len > len(diffs[0][1]):
        extra = pad_len - len(diffs[0][1])
        diffs[0][1] = null_padding[len(diffs[0][1]):] + diffs[0][1]
        p.start1 -= extra
        p.start2 -= extra
        p.length1 += extra
        p.length2 += extra
    p = patches[-1]
    diffs = p.diffs
    if not diffs or diffs[-1][0] != DIFF_EQUAL:
        diffs.append([DIFF_EQUAL, null_padding])
        p.length1 += pad_len
        p.length2 += pad_len
    elif pad_len > len(diffs[-1][1]):
        extra = pad_len - len(diffs[-1][1])
        diffs[-1][1] += null_padding[:extra]
        p.length1 += extra
        p.length2 += extra
    return null_padding


def _patch_split_max(patches):
    size = _MATCH_MAX_BITS
    x = 0
    while x < len(patches):
        if patches[x].length1 <= size:
            x += 1
            continue
        big = patches[x]
        del patches[x]
        x -= 1
        start1, start2 = big.start1, big.start2
        precontext = ""
        while big.diffs:
            patch = _Patch()
            empty = True
            patch.start1 = start1 - len(precontext)
            patch.start2 = start2 - len(precontext)
            if precontext:
                patch.length1 = patch.length2 = len(precontext)
                patch.diffs.append([DIFF_EQUAL, precontext])
            while big.diffs and patch.length1 < size - _PATCH_MARGIN:
                op, text = big.diffs[0]
                if op == DIFF_INSERT:
                    patch.length2 += len(text)
                    start2 += len(text)
                    patch.diffs.append(big.diffs.pop(0))
                    empty = False
                elif op == DIFF_DELETE and len(patch.diffs) == 1 and patch.diffs[0][0] == DIFF_EQUAL and len(text) > 2 * size:
                    patch.length1 += len(text)
                    start1 += len(text)
                    empty = False
                    patch.diffs.append([op, text])
                    del big.diffs[0]
                else:
                    text = text[:size - patch.length1 - _PATCH_MARGIN]
                    patch.length1 += len(text)
                    start1 += len(text)
                    if op == DIFF_EQUAL:
                        patch.length2 += len(text)
                        start2 += len(text)
                    else:
                        empty = False
                    patch.diffs.append([op, text])
                    if text == big.diffs[0][1]:
                        del big.diffs[0]
                    else:
                        big.diffs[0][1] = big.diffs[0][1][len(text):]
            precontext = _diff_text2(patch.diffs)
            precontext = precontext[max(0, len(precontext) - _PATCH_MARGIN):]
            postcontext = _diff_text1(big.diffs)[:_PATCH_MARGIN]
            if postcontext:
                patch.length1 += len(postcontext)
                patch.length2 += len(postcontext)
                if patch.diffs and patch.diffs[-1][0] == DIFF_EQUAL:
                    patch.diffs[-1][1] += postcontext
                else:
                    patch.diffs.append([DIFF_EQUAL, postcontext])
            if not empty:
                x += 1
                patches.insert(x, patch)
        x += 1


def _patch_apply(patches, text: str) -> str:
    if not patches:
        return text
    copies = []
    for p in patches:
        c = _Patch()
        c.diffs = [[op, t] for op, t in p.diffs]
        c.start1, c.start2, c.length1, c.length2 = p.start1, p.start2, p.length1, p.length2
        copies.append(c)
    patches = copies
    null_padding = _patch_add_padding(patches)
    text = null_padding + text + null_padding
    _patch_split_max(patches)
    delta = 0
    for patch in patches:
        expected_loc = patch.start2 + delta
        text1 = _diff_text1(patch.diffs)
        end_loc = -1
        if len(text1) > _MATCH_MAX_BITS:
            start_loc = _match_main(text, text1[:_MATCH_MAX_BITS], expected_loc)
            if start_loc != -1:
                end_loc = _match_main(text, text1[len(text1) - _MATCH_MAX_BITS:], expected_loc + len(text1) - _MATCH_MAX_BITS)
                if end_loc == -1 or start_loc >= end_loc:
                    start_loc = -1
        else:
            start_loc = _match_main(text, text1, expected_loc)
        if start_loc == -1:
            delta -= patch.length2 - patch.length1
            continue
        delta = start_loc - expected_loc
        if end_loc == -1:
            text2 = text[start_loc:start_loc + len(text1)]
        else:
            text2 = text[start_loc:end_loc + _MATCH_MAX_BITS]
        if text1 == text2:
            text = text[:start_loc] + _diff_text2(patch.diffs) + text[start_loc + len(text1):]
        else:
            diffs = _diff_main(text1, text2, False)
            if len(text1) > _MATCH_MAX_BITS and _levenshtein(diffs) / len(text1) > _PATCH_DELETE_THRESHOLD:
                continue
            _cleanup_semantic_lossless(diffs)
            index1 = 0
            index2 = 0
            for op, data in patch.diffs:
                if op != DIFF_EQUAL:
                    index2 = _x_index(diffs, index1)
                if op == DIFF_INSERT:
                    text = text[:start_loc + index2] + data + text[start_loc + index2:]
                elif op == DIFF_DELETE:
                    text = text[:start_loc + index2] + text[start_loc + _x_index(diffs, index1 + len(data)):]
                if op != DIFF_DELETE:
                    index1 += len(data)
    return text[len(null_padding):len(text) - len(null_padding)]


_PATCH_HEADER = re.compile(r"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@$")


def _patch_from_text(textline: str) -> list:
    patches = []
    if not textline:
        return patches
    lines = textline.split("\n")
    i = 0
    while i < len(lines):
        m = _PATCH_HEADER.match(lines[i])
        if not m:
            raise ValueError("Invalid patch string: " + lines[i])
        p = _Patch()
        patches.append(p)
        p.start1 = int(m.group(1))
        if m.group(2) == "":
            p.start1 -= 1
            p.length1 = 1
        elif m.group(2) == "0":
            p.length1 = 0
        else:
            p.start1 -= 1
            p.length1 = int(m.group(2))
        p.start2 = int(m.group(3))
        if m.group(4) == "":
            p.start2 -= 1
            p.length2 = 1
        elif m.group(4) == "0":
            p.length2 = 0
        else:
            p.start2 -= 1
            p.length2 = int(m.group(4))
        i += 1
        while i < len(lines):
            sign = lines[i][0] if lines[i] else ""
            line = to_units(unquote(lines[i][1:]))
            if sign == "-":
                p.diffs.append([DIFF_DELETE, line])
            elif sign == "+":
                p.diffs.append([DIFF_INSERT, line])
            elif sign == " ":
                p.diffs.append([DIFF_EQUAL, line])
            elif sign == "@":
                break
            elif sign == "":
                pass
            else:
                raise ValueError(f"Invalid patch mode '{sign}' in: {line}")
            i += 1
    return patches


# ---------------------------------------------------------------------------
# Joplin's revision functions
# ---------------------------------------------------------------------------

def _is_legacy_patch(patch: str) -> bool:
    return bool(patch) and patch.startswith("@@")


def _is_new_patch(patch: str) -> bool:
    if not patch:
        return True
    return patch.startswith("[{") or patch == "[]"


def create_text_patch(old_text: str, new_text: str) -> str:
    """Stored form of `title_diff`/`body_diff` turning `old_text` into `new_text`.

    JSON.stringify(dmp.patch_make(old, new)); '[]' when equal.

    Basis: lib/models/Revision.ts#createTextPatch.
    """
    patches = _patch_make(to_units(old_text or ""), to_units(new_text or ""))
    return js_json_stringify([
        {"diffs": [[op, t] for op, t in p.diffs], "start1": p.start1, "start2": p.start2, "length1": p.length1, "length2": p.length2}
        for p in patches
    ])


def apply_text_patch(text: str, patch: str) -> str:
    """`text` with a stored patch applied (new JSON form, legacy `@@` form, '' = no change).

    Hunks that cannot be placed are skipped, as diff-match-patch does.

    Basis: lib/models/Revision.ts#applyTextPatch, #applyTextPatchLegacy, #parsePatch.
    """
    if _is_legacy_patch(patch):
        patches = _patch_from_text(patch)
    else:
        raw = json.loads(patch) if patch else []
        patches = []
        for item in raw:
            p = _Patch()
            p.diffs = [[d[0], to_units(d[1])] for d in item.get("diffs", [])]
            p.start1 = item.get("start1")
            p.start2 = item.get("start2")
            p.length1 = item.get("length1", 0)
            p.length2 = item.get("length2", 0)
            patches.append(p)
    return from_units(_patch_apply(patches, to_units(text or "")))


def _js_strict_equal(a, b) -> bool:
    # JavaScript `===` for the primitive values notes hold.
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if a is None and b is None:
        return True
    return a is b


def _js_unescape(s: str) -> str:
    # JavaScript global unescape(): %uXXXX and %XX (as a Latin-1 code unit).
    s = re.sub(r"%u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return re.sub(r"%([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)


def _js_trim(s: str) -> str:
    return s.strip("".join(_JS_WS))


def create_object_patch(old_object: dict, new_object: dict) -> str:
    """Stored form of `metadata_diff`: changed/added fields under "new", removed field names under "deleted".

    Basis: lib/models/Revision.ts#createObjectPatch.
    """
    old_object = old_object or {}
    new = {}
    for k, v in new_object.items():
        if k in old_object and _js_strict_equal(old_object[k], v):
            continue
        new[k] = v
    deleted = [k for k in old_object if k not in new_object]
    return js_json_stringify({"new": new, "deleted": deleted})


def apply_object_patch(obj: dict, patch: str) -> dict:
    """`obj` with a stored metadata patch applied (newlines in the patch are dropped first).

    Basis: lib/models/Revision.ts#applyObjectPatch, #sanitizeObjectPatch.
    """
    parsed = json.loads(re.sub(r"[\n\r]", "", patch))
    out = dict(obj)
    for k, v in parsed.get("new", {}).items():
        out[k] = v
    for k in parsed.get("deleted", []):
        out.pop(k, None)
    return out


def is_empty_revision(title_diff: str, body_diff: str, metadata_diff: str) -> bool:
    """True when a revision changes nothing (such revisions are not saved).

    Basis: lib/models/Revision.ts#isEmptyRevision.
    """
    if _is_legacy_patch(title_diff) and title_diff:
        return False
    if _is_legacy_patch(body_diff) and body_diff:
        return False
    if _is_new_patch(title_diff) and title_diff and title_diff != "[]":
        return False
    if _is_new_patch(body_diff) and body_diff and body_diff != "[]":
        return False
    md = json.loads(metadata_diff) if metadata_diff else {}
    if md.get("new"):
        return False
    if md.get("deleted"):
        return False
    return True


NOTE_METADATA_EXCLUDED = ["type_", "title", "body", "created_time", "updated_time", "encryption_applied", "encryption_cipher_text", "is_conflict", "user_data"]


def note_metadata(note: dict) -> dict:
    """Note fields a revision tracks as metadata.

    Every field of the loaded note except type_, title, body, created_time,
    updated_time, encryption_applied, encryption_cipher_text, is_conflict and
    user_data; user_updated_time is dropped when equal to updated_time and
    user_created_time when equal to created_time. Field order is the note's.

    Basis: lib/services/RevisionService.ts#noteMetadata_.
    """
    md = {k: v for k, v in note.items() if k not in NOTE_METADATA_EXCLUDED}
    if note.get("user_updated_time") == note.get("updated_time"):
        md.pop("user_updated_time", None)
    if note.get("user_created_time") == note.get("created_time"):
        md.pop("user_created_time", None)
    return md


def merge_diffs(target: dict, revisions: list) -> dict:
    """Title, body and metadata of the note as of revision `target`.

    `revisions`: the item's revisions with item_updated_time ≤ target's,
    sorted by item_updated_time ascending (as the app selects them). Walks
    the parent chain back from `target` and applies each revision's diffs
    from empty values. Raises when a revision in the chain is encrypted.

    Basis: lib/models/Revision.ts#mergeDiffs, #moveRevisionToTop.
    """
    if "encryption_applied" not in target or target["encryption_applied"]:
        raise ValueError("revision_encrypted: Target revision is encrypted")
    revs = list(revisions)
    idx = next((i for i in range(len(revs) - 1, -1, -1) if revs[i]["id"] == target["id"]), -1)
    if idx >= 0:
        if idx != len(revs) - 1:
            revs.append(revs.pop(idx))
    else:
        revs.append(target)
    indexes = [len(revs) - 1]
    parent_id = target.get("parent_id")
    for i in range(len(revs) - 2, -1, -1):
        if revs[i]["id"] != parent_id:
            continue
        parent_id = revs[i].get("parent_id")
        indexes.append(i)
    indexes.reverse()
    out = {"title": "", "body": "", "metadata": {}}
    for i in indexes:
        rev = revs[i]
        if rev.get("encryption_applied"):
            raise ValueError(f"revision_encrypted: Revision \"{rev['id']}\" is encrypted")
        out["title"] = apply_text_patch(out["title"], rev.get("title_diff") or "")
        out["body"] = apply_text_patch(out["body"], rev.get("body_diff") or "")
        out["metadata"] = apply_object_patch(out["metadata"], rev.get("metadata_diff") or "{}")
    return out


def new_note_revision(note: dict, parent: dict = None, parent_merged: dict = None) -> dict:
    """Fields of the revision RevisionService records for a note, or None when it would be empty.

    Without a parent: diffs from empty title/body/metadata. With a parent
    revision (`parent_merged` = merge_diffs of it): diffs from that state and
    parent_id = parent id. item_type 1, item_id = note id, item_updated_time
    = note updated_time. The caller checks the interval rule before calling
    (see revision_due) and saves the row with a new id and created/updated
    time = now.

    Basis: lib/services/RevisionService.ts#createNoteRevision_.
    """
    md = note_metadata(note)
    title = note.get("title") or ""
    body = note.get("body") or ""
    if parent is None:
        rev = {
            "parent_id": "",
            "title_diff": create_text_patch("", title),
            "body_diff": create_text_patch("", body),
            "metadata_diff": create_object_patch({}, md),
        }
    else:
        rev = {
            "parent_id": parent["id"],
            "title_diff": create_text_patch(parent_merged["title"], title),
            "body_diff": create_text_patch(parent_merged["body"], body),
            "metadata_diff": create_object_patch(parent_merged["metadata"], md),
        }
    if is_empty_revision(rev["title_diff"], rev["body_diff"], rev["metadata_diff"]):
        return None
    rev.update({"item_type": 1, "item_id": note["id"], "item_updated_time": note.get("updated_time")})
    return rev


def revision_due(parent_updated_time: int, now_ms: int, interval_ms: int, bypass_interval: bool = False) -> bool:
    """Whether a new revision may follow its parent: `revisionService.intervalBetweenRevisions` has passed since the parent's updated_time.

    Basis: lib/services/RevisionService.ts#createNoteRevision_.
    """
    return bypass_interval or now_ms - parent_updated_time >= interval_ms


def squash_kept_revision(merged: dict) -> dict:
    """New diffs for the oldest kept revision when older ones are deleted: full content from empty, parent_id ''.

    Basis: lib/models/Revision.ts#deleteOldRevisions.
    """
    return {
        "title_diff": create_text_patch("", merged["title"]),
        "body_diff": create_text_patch("", merged["body"]),
        "metadata_diff": create_object_patch({}, merged["metadata"]),
        "parent_id": "",
    }


def revision_note(merged: dict) -> dict:
    """Note fields rebuilt from a merged revision (for display or restore).

    title, body, then the metadata fields; updated_time = user_updated_time,
    created_time = user_created_time; markup_language 1 when missing.

    Basis: lib/services/RevisionService.ts#revisionNote.
    """
    out = {"title": merged["title"], "body": merged["body"]}
    out.update(merged["metadata"])
    out["updated_time"] = out.get("user_updated_time")
    out["created_time"] = out.get("user_created_time")
    out.setdefault("markup_language", 1)
    return out


def patch_stats(patch: str) -> dict:
    """Characters added and removed by a patch, for the history list ("-n, +m").

    Basis: lib/models/Revision.ts#patchStats, #newPatchToDiffFormat.
    """
    if _is_new_patch(patch):
        try:
            lines = []
            for item in (json.loads(patch) if patch else []):
                for op, t in item["diffs"]:
                    if op != 0:
                        lines.append(("-" + re.sub(r"[\n\r]", " ", t)) if op < 0 else ("+" + re.sub(r"[\n\r]", " ", _js_trim(t))))
            patch = "\n".join(lines)
        except (ValueError, KeyError, TypeError):
            return {"added": 0, "removed": 0}
    added = removed = 0
    for line in patch.split("\n"):
        if line.startswith("-"):
            removed += len(to_units(_js_unescape(line))) - 1
        elif line.startswith("+"):
            added += len(to_units(_js_unescape(line))) - 1
    return {"added": added, "removed": removed}
