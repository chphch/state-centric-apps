"""Note history (joplin.revisions) of Joplin v1.0.180.

Revisions store diff-match-patch patch text (title_diff, body_diff) and a
JSON object patch (metadata_diff). This module contains a port of the parts
of Google's diff-match-patch the app uses (diff_main with its cleanups,
patch_make, patch_toText, patch_fromText, patch_apply), working on UTF-16
code units like the JavaScript library so that patch offsets match the ones
written by the app. Standard library only.

Basis: ReactNativeClient/lib/models/Revision.js; ReactNativeClient/lib/services/RevisionService.js;
the npm package diff-match-patch used by Revision.js.
"""

from __future__ import annotations

import copy
import json
import re
import struct
import time
import urllib.parse

from joplin_items import new_id

__all__ = [
    "create_text_patch", "apply_text_patch", "create_object_patch", "apply_object_patch",
    "note_metadata", "merge_diffs", "is_empty_revision", "make_note_revision",
    "prune_revisions", "revision_note", "patch_stats", "revision_patch_stats_text",
]

# ---------------------------------------------------------------------------
# UTF-16 code unit strings
# ---------------------------------------------------------------------------


def _to_units(s: str) -> str:
    b = s.encode("utf-16-le", "surrogatepass")
    return "".join(map(chr, struct.unpack("<%dH" % (len(b) // 2), b)))


def _from_units(u: str) -> str:
    b = struct.pack("<%dH" % len(u), *map(ord, u))
    return b.decode("utf-16-le", "surrogatepass")


# ---------------------------------------------------------------------------
# diff-match-patch (subset), JavaScript semantics
# ---------------------------------------------------------------------------

DIFF_DELETE, DIFF_INSERT, DIFF_EQUAL = -1, 1, 0
_DIFF_TIMEOUT = 1.0
_DIFF_EDIT_COST = 4
_MATCH_THRESHOLD = 0.5
_MATCH_DISTANCE = 1000
_PATCH_DELETE_THRESHOLD = 0.5
_PATCH_MARGIN = 4
_MATCH_MAX_BITS = 32

_BLANKLINE_END = re.compile(r"\n\r?\n$")
_BLANKLINE_START = re.compile(r"^\r?\n\r?\n")


def _common_prefix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def _common_suffix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[-1 - i] == b[-1 - i]:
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
        pattern = text1[text_length - length:]
        found = text2.find(pattern)
        if found == -1:
            return best
        length += found
        if found == 0 or text1[text_length - length:] == text2[:length]:
            best = length
            length += 1


def _diff_main(text1: str, text2: str, checklines: bool = True, deadline: float | None = None) -> list:
    if deadline is None:
        deadline = time.time() + _DIFF_TIMEOUT
    if text1 == text2:
        return [[DIFF_EQUAL, text1]] if text1 else []
    n = _common_prefix(text1, text2)
    prefix = text1[:n]
    text1, text2 = text1[n:], text2[n:]
    n = _common_suffix(text1, text2)
    suffix = ""
    if n:
        suffix = text1[len(text1) - n:]
        text1, text2 = text1[:len(text1) - n], text2[:len(text2) - n]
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
        longtext, shorttext = text2, text1
    i = longtext.find(shorttext)
    if i != -1:
        op = DIFF_DELETE if len(text1) > len(text2) else DIFF_INSERT
        return [[op, longtext[:i]], [DIFF_EQUAL, shorttext], [op, longtext[i + len(shorttext):]]]
    if len(shorttext) == 1:
        return [[DIFF_DELETE, text1], [DIFF_INSERT, text2]]
    hm = _half_match(text1, text2)
    if hm:
        t1a, t1b, t2a, t2b, mid = hm
        return _diff_main(t1a, t2a, checklines, deadline) + [[DIFF_EQUAL, mid]] + _diff_main(t1b, t2b, checklines, deadline)
    if checklines and len(text1) > 100 and len(text2) > 100:
        return _line_mode(text1, text2, deadline)
    return _bisect(text1, text2, deadline)


def _half_match(text1, text2):
    if _DIFF_TIMEOUT <= 0:
        return None
    if len(text1) > len(text2):
        longtext, shorttext = text1, text2
    else:
        longtext, shorttext = text2, text1
    if len(longtext) < 4 or len(shorttext) * 2 < len(longtext):
        return None

    def half_match_i(longtext, shorttext, i):
        seed = longtext[i:i + len(longtext) // 4]
        best_common = ""
        best = None
        j = shorttext.find(seed)
        while j != -1:
            prefix_length = _common_prefix(longtext[i:], shorttext[j:])
            suffix_length = _common_suffix(longtext[:i], shorttext[:j])
            if len(best_common) < suffix_length + prefix_length:
                best_common = shorttext[j - suffix_length:j] + shorttext[j:j + prefix_length]
                best = (longtext[:i - suffix_length], longtext[i + prefix_length:],
                        shorttext[:j - suffix_length], shorttext[j + prefix_length:])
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
        return hm
    t2a, t2b, t1a, t1b, mid = hm
    return (t1a, t1b, t2a, t2b, mid)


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
                line_array.append(line)
                line_hash[line] = len(line_array) - 1
                chars.append(chr(len(line_array) - 1))
            line_start = line_end + 1
        return "".join(chars)

    c1 = munge(text1, 40000)
    c2 = munge(text2, 65535)
    return c1, c2, line_array


def _line_mode(text1, text2, deadline):
    c1, c2, line_array = _lines_to_chars(text1, text2)
    diffs = _diff_main(c1, c2, False, deadline)
    for d in diffs:
        d[1] = "".join(line_array[ord(c)] for c in d[1])
    _cleanup_semantic(diffs)
    diffs.append([DIFF_EQUAL, ""])
    pointer = count_delete = count_insert = 0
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
        for k1 in range(-d + k1start, d + 1 - k1end, 2):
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
        for k2 in range(-d + k2start, d + 1 - k2end, 2):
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
    return [[DIFF_DELETE, text1], [DIFF_INSERT, text2]]


def _bisect_split(text1, text2, x, y, deadline):
    return _diff_main(text1[:x], text2[:y], False, deadline) + _diff_main(text1[x:], text2[y:], False, deadline)


def _cleanup_merge(diffs: list) -> None:
    diffs.append([DIFF_EQUAL, ""])
    pointer = count_delete = count_insert = 0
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
                        x = pointer - count_delete - count_insert - 1
                        if x >= 0 and diffs[x][0] == DIFF_EQUAL:
                            diffs[x][1] += text_insert[:n]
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
                new_ops = []
                if text_delete:
                    new_ops.append([DIFF_DELETE, text_delete])
                if text_insert:
                    new_ops.append([DIFF_INSERT, text_insert])
                pointer -= count_delete + count_insert
                diffs[pointer:pointer + count_delete + count_insert] = new_ops
                pointer += len(new_ops) + 1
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
            prev, cur, nxt = diffs[pointer - 1][1], diffs[pointer][1], diffs[pointer + 1][1]
            if cur.endswith(prev):
                if prev != "":
                    diffs[pointer][1] = prev + cur[:len(cur) - len(prev)]
                    diffs[pointer + 1][1] = prev + nxt
                    del diffs[pointer - 1]
                    changes = True
            elif cur.startswith(nxt):
                diffs[pointer - 1][1] = prev + nxt
                diffs[pointer][1] = cur[len(nxt):] + nxt
                del diffs[pointer + 1]
                changes = True
        pointer += 1
    if changes:
        _cleanup_merge(diffs)


def _is_non_alnum(c: str) -> bool:
    return not (("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9"))


def _semantic_score(one: str, two: str) -> int:
    if not one or not two:
        return 6
    c1, c2 = one[-1], two[0]
    na1, na2 = _is_non_alnum(c1), _is_non_alnum(c2)
    ws1 = na1 and c1.isspace()
    ws2 = na2 and c2.isspace()
    lb1 = ws1 and c1 in "\r\n"
    lb2 = ws2 and c2 in "\r\n"
    bl1 = lb1 and _BLANKLINE_END.search(one)
    bl2 = lb2 and _BLANKLINE_START.match(two)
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


def _cleanup_semantic_lossless(diffs: list) -> None:
    pointer = 1
    while pointer < len(diffs) - 1:
        if diffs[pointer - 1][0] == DIFF_EQUAL and diffs[pointer + 1][0] == DIFF_EQUAL:
            equality1, edit, equality2 = diffs[pointer - 1][1], diffs[pointer][1], diffs[pointer + 1][1]
            n = _common_suffix(equality1, edit)
            if n:
                common = edit[len(edit) - n:]
                equality1 = equality1[:len(equality1) - n]
                edit = common + edit[:len(edit) - n]
                equality2 = common + equality2
            best1, best_edit, best2 = equality1, edit, equality2
            best_score = _semantic_score(equality1, edit) + _semantic_score(edit, equality2)
            while edit and equality2 and edit[0] == equality2[0]:
                equality1 += edit[0]
                edit = edit[1:] + equality2[0]
                equality2 = equality2[1:]
                score = _semantic_score(equality1, edit) + _semantic_score(edit, equality2)
                if score >= best_score:
                    best_score = score
                    best1, best_edit, best2 = equality1, edit, equality2
            if diffs[pointer - 1][1] != best1:
                if best1:
                    diffs[pointer - 1][1] = best1
                else:
                    del diffs[pointer - 1]
                    pointer -= 1
                diffs[pointer][1] = best_edit
                if best2:
                    diffs[pointer + 1][1] = best2
                else:
                    del diffs[pointer + 1]
                    pointer -= 1
        pointer += 1


def _cleanup_semantic(diffs: list) -> None:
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
            deletion, insertion = diffs[pointer - 1][1], diffs[pointer][1]
            o1 = _common_overlap(deletion, insertion)
            o2 = _common_overlap(insertion, deletion)
            if o1 >= o2:
                if o1 >= len(deletion) / 2.0 or o1 >= len(insertion) / 2.0:
                    diffs.insert(pointer, [DIFF_EQUAL, insertion[:o1]])
                    diffs[pointer - 1][1] = deletion[:len(deletion) - o1]
                    diffs[pointer + 1][1] = insertion[o1:]
                    pointer += 1
            else:
                if o2 >= len(deletion) / 2.0 or o2 >= len(insertion) / 2.0:
                    diffs.insert(pointer, [DIFF_EQUAL, deletion[:o2]])
                    diffs[pointer - 1] = [DIFF_INSERT, insertion[:len(insertion) - o2]]
                    diffs[pointer + 1] = [DIFF_DELETE, deletion[o2:]]
                    pointer += 1
            pointer += 1
        pointer += 1


def _cleanup_efficiency(diffs: list) -> None:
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
            if last_equality and ((pre_ins and pre_del and post_ins and post_del) or
                                  (len(last_equality) < _DIFF_EDIT_COST / 2 and
                                   (int(pre_ins) + int(pre_del) + int(post_ins) + int(post_del)) == 3)):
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


def _x_index(diffs, loc):
    chars1 = chars2 = last1 = last2 = 0
    broke_at = None
    for x, (op, text) in enumerate(diffs):
        if op != DIFF_INSERT:
            chars1 += len(text)
        if op != DIFF_DELETE:
            chars2 += len(text)
        if chars1 > loc:
            broke_at = x
            break
        last1, last2 = chars1, chars2
    if broke_at is not None and diffs[broke_at][0] == DIFF_DELETE:
        return last2
    return last2 + (loc - last1)


def _text1(diffs):
    return "".join(t for op, t in diffs if op != DIFF_INSERT)


def _text2(diffs):
    return "".join(t for op, t in diffs if op != DIFF_DELETE)


def _levenshtein(diffs):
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


def _match_main(text, pattern, loc):
    loc = max(0, min(loc, len(text)))
    if text == pattern:
        return 0
    if not text:
        return -1
    if text[loc:loc + len(pattern)] == pattern:
        return loc
    return _match_bitap(text, pattern, loc)


def _js_last_index_of(text, pattern, from_index):
    return text.rfind(pattern, 0, max(0, from_index) + len(pattern))


def _match_bitap(text, pattern, loc):
    if len(pattern) > _MATCH_MAX_BITS:
        raise ValueError("Pattern too long for this browser.")
    s = {}
    for i, c in enumerate(pattern):
        s[c] = s.get(c, 0) | (1 << (len(pattern) - i - 1))

    def score(e, x):
        accuracy = float(e) / len(pattern)
        proximity = abs(loc - x)
        if not _MATCH_DISTANCE:
            return 1.0 if proximity else accuracy
        return accuracy + proximity / float(_MATCH_DISTANCE)

    threshold = _MATCH_THRESHOLD
    best_loc = text.find(pattern, loc)
    if best_loc != -1:
        threshold = min(score(0, best_loc), threshold)
        best_loc = _js_last_index_of(text, pattern, loc + len(pattern))
        if best_loc != -1:
            threshold = min(score(0, best_loc), threshold)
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
        rd[finish + 1] = (1 << d) - 1
        j = finish
        while j >= start:
            char_match = 0 if len(text) <= j - 1 else s.get(text[j - 1], 0)
            if d == 0:
                rd[j] = ((rd[j + 1] << 1) | 1) & char_match
            else:
                rd[j] = ((((rd[j + 1] << 1) | 1) & char_match) |
                         (((last_rd[j + 1] | last_rd[j]) << 1) | 1) | last_rd[j + 1])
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


class _Patch:
    def __init__(self):
        self.diffs = []
        self.start1 = None
        self.start2 = None
        self.length1 = 0
        self.length2 = 0

    def to_text(self) -> str:
        def coords(start, length):
            if length == 0:
                return "%d,0" % start
            if length == 1:
                return "%d" % (start + 1)
            return "%d,%d" % (start + 1, length)

        out = ["@@ -", coords(self.start1, self.length1), " +", coords(self.start2, self.length2), " @@\n"]
        for op, data in self.diffs:
            out.append({DIFF_INSERT: "+", DIFF_DELETE: "-", DIFF_EQUAL: " "}[op])
            raw = _from_units(data).encode("utf-8", "surrogatepass")
            out.append(urllib.parse.quote(raw, "!~*'();/?:@&=+$,# ") + "\n")
        return "".join(out)


def _patch_add_context(patch: _Patch, text: str) -> None:
    if not text:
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
    prepatch = postpatch = text1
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
        if op == DIFF_EQUAL and len(text) >= 2 * _PATCH_MARGIN:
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


_PATCH_HEADER = re.compile(r"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@$")


def _patch_from_text(textline: str) -> list:
    patches = []
    if not textline:
        return patches
    text = textline.split("\n")
    while text:
        m = _PATCH_HEADER.match(text[0])
        if not m:
            raise ValueError("Invalid patch string: " + text[0])
        patch = _Patch()
        patches.append(patch)
        patch.start1 = int(m.group(1))
        if m.group(2) == "":
            patch.start1 -= 1
            patch.length1 = 1
        elif m.group(2) == "0":
            patch.length1 = 0
        else:
            patch.start1 -= 1
            patch.length1 = int(m.group(2))
        patch.start2 = int(m.group(3))
        if m.group(4) == "":
            patch.start2 -= 1
            patch.length2 = 1
        elif m.group(4) == "0":
            patch.length2 = 0
        else:
            patch.start2 -= 1
            patch.length2 = int(m.group(4))
        del text[0]
        while text:
            sign = text[0][0] if text[0] else ""
            line = _to_units(urllib.parse.unquote(text[0][1:], errors="surrogatepass"))
            if sign == "+":
                patch.diffs.append([DIFF_INSERT, line])
            elif sign == "-":
                patch.diffs.append([DIFF_DELETE, line])
            elif sign == " ":
                patch.diffs.append([DIFF_EQUAL, line])
            elif sign == "@":
                break
            elif sign == "":
                pass
            else:
                raise ValueError("Invalid patch mode: '%s'\n%s" % (sign, line))
            del text[0]
    return patches


def _patch_add_padding(patches: list) -> str:
    plen = _PATCH_MARGIN
    null_padding = "".join(chr(x) for x in range(1, plen + 1))
    for p in patches:
        p.start1 += plen
        p.start2 += plen
    p = patches[0]
    diffs = p.diffs
    if not diffs or diffs[0][0] != DIFF_EQUAL:
        diffs.insert(0, [DIFF_EQUAL, null_padding])
        p.start1 -= plen
        p.start2 -= plen
        p.length1 += plen
        p.length2 += plen
    elif plen > len(diffs[0][1]):
        extra = plen - len(diffs[0][1])
        diffs[0][1] = null_padding[len(diffs[0][1]):] + diffs[0][1]
        p.start1 -= extra
        p.start2 -= extra
        p.length1 += extra
        p.length2 += extra
    p = patches[-1]
    diffs = p.diffs
    if not diffs or diffs[-1][0] != DIFF_EQUAL:
        diffs.append([DIFF_EQUAL, null_padding])
        p.length1 += plen
        p.length2 += plen
    elif plen > len(diffs[-1][1]):
        extra = plen - len(diffs[-1][1])
        diffs[-1][1] += null_padding[:extra]
        p.length1 += extra
        p.length2 += extra
    return null_padding


def _patch_split_max(patches: list) -> None:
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
            precontext = _text2(patch.diffs)
            precontext = precontext[len(precontext) - _PATCH_MARGIN:] if len(precontext) > _PATCH_MARGIN else precontext
            postcontext = _text1(big.diffs)[:_PATCH_MARGIN]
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


def _patch_apply(patches: list, text: str):
    if not patches:
        return text, []
    patches = copy.deepcopy(patches)
    null_padding = _patch_add_padding(patches)
    text = null_padding + text + null_padding
    _patch_split_max(patches)
    delta = 0
    results = []
    for patch in patches:
        expected = patch.start2 + delta
        text1 = _text1(patch.diffs)
        end_loc = -1
        if len(text1) > _MATCH_MAX_BITS:
            start_loc = _match_main(text, text1[:_MATCH_MAX_BITS], expected)
            if start_loc != -1:
                end_loc = _match_main(text, text1[len(text1) - _MATCH_MAX_BITS:], expected + len(text1) - _MATCH_MAX_BITS)
                if end_loc == -1 or start_loc >= end_loc:
                    start_loc = -1
        else:
            start_loc = _match_main(text, text1, expected)
        if start_loc == -1:
            results.append(False)
            delta -= patch.length2 - patch.length1
            continue
        results.append(True)
        delta = start_loc - expected
        if end_loc == -1:
            text2 = text[start_loc:start_loc + len(text1)]
        else:
            text2 = text[start_loc:end_loc + _MATCH_MAX_BITS]
        if text1 == text2:
            text = text[:start_loc] + _text2(patch.diffs) + text[start_loc + len(text1):]
        else:
            diffs = _diff_main(text1, text2, False)
            if len(text1) > _MATCH_MAX_BITS and _levenshtein(diffs) / float(len(text1)) > _PATCH_DELETE_THRESHOLD:
                results[-1] = False
            else:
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
    text = text[len(null_padding):len(text) - len(null_padding)]
    return text, results


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def create_text_patch(old: str, new: str) -> str:
    """Patch text turning ``old`` into ``new`` ("" when equal).

    Basis: ReactNativeClient/lib/models/Revision.js#createTextPatch
    (dmp.patch_toText(dmp.patch_make(oldText, newText))).
    """
    patches = _patch_make(_to_units(old or ""), _to_units(new or ""))
    return "".join(p.to_text() for p in patches)


def apply_text_patch(text: str, patch: str) -> str:
    """Apply patch text to ``text`` (fuzzy, as diff-match-patch); hunks that
    do not match are skipped.

    Basis: ReactNativeClient/lib/models/Revision.js#applyTextPatch.
    """
    patches = _patch_from_text(patch)
    out, _results = _patch_apply(patches, _to_units(text or ""))
    return _from_units(out)


def _js_equal(a, b) -> bool:
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, (dict, list)):
        return a is b
    return a == b


def create_object_patch(old, new: dict) -> str:
    """JSON ``{"new": {changed keys}, "deleted": [removed keys]}``.

    Basis: ReactNativeClient/lib/models/Revision.js#createObjectPatch.
    """
    old = old or {}
    out = {"new": {}, "deleted": []}
    for k, v in new.items():
        if k in old and _js_equal(old[k], v):
            continue
        out["new"][k] = v
    for k in old:
        if k not in new:
            out["deleted"].append(k)
    return json.dumps(out, separators=(",", ":"), ensure_ascii=False)


def apply_object_patch(obj: dict, patch: str) -> dict:
    """Apply an object patch.

    Basis: ReactNativeClient/lib/models/Revision.js#applyObjectPatch.
    """
    p = json.loads(patch)
    out = dict(obj)
    for k, v in p.get("new", {}).items():
        out[k] = v
    for k in p.get("deleted", []):
        out.pop(k, None)
    return out


_EXCLUDED_METADATA = ("type_", "title", "body", "created_time", "updated_time", "encryption_applied",
                      "encryption_cipher_text", "is_conflict")


def note_metadata(note: dict) -> dict:
    """The note fields a revision tracks besides title and body;
    user_updated_time / user_created_time are left out when equal to
    updated_time / created_time.

    Basis: ReactNativeClient/lib/services/RevisionService.js#noteMetadata_.
    """
    md = {k: v for k, v in note.items() if k not in _EXCLUDED_METADATA}
    if note.get("user_updated_time") == note.get("updated_time"):
        md.pop("user_updated_time", None)
    if note.get("user_created_time") == note.get("created_time"):
        md.pop("user_created_time", None)
    return md


def _move_revision_to_top(revision, revs):
    idx = -1
    for i in range(len(revs) - 1, -1, -1):
        if revs[i]["id"] == revision["id"]:
            idx = i
            break
    if idx < 0:
        raise ValueError("Could not find revision: %s" % revision["id"])
    if idx != len(revs) - 1:
        revs = revs[:]
        top = revs.pop(idx)
        revs.append(top)
    return revs


class RevisionEncryptedError(Exception):
    """A revision needed to rebuild the note is still encrypted (code revision_encrypted)."""


def merge_diffs(revision: dict, revisions: list) -> dict:
    """Title, body and metadata of a revision, rebuilt by applying the chain
    of its parents in order. ``revisions`` are the revisions of the same item
    (any order; those with a later item_updated_time are ignored).

    Basis: ReactNativeClient/lib/models/Revision.js#mergeDiffs.
    """
    if revision.get("encryption_applied", None) is None or revision.get("encryption_applied"):
        raise RevisionEncryptedError("Target revision is encrypted")
    revs = [r for r in revisions
            if r.get("item_type") == revision.get("item_type") and r.get("item_id") == revision.get("item_id")
            and r["item_updated_time"] <= revision["item_updated_time"]]
    if not any(r["id"] == revision["id"] for r in revs):
        revs.append(revision)
    revs.sort(key=lambda r: r["item_updated_time"])
    revs = _move_revision_to_top(revision, revs)
    out = {"title": "", "body": "", "metadata": {}}
    indexes = [len(revs) - 1]
    parent_id = revision.get("parent_id")
    for i in range(len(revs) - 2, -1, -1):
        if revs[i]["id"] != parent_id:
            continue
        parent_id = revs[i].get("parent_id")
        indexes.append(i)
    indexes.reverse()
    for i in indexes:
        rev = revs[i]
        if rev.get("encryption_applied"):
            raise RevisionEncryptedError('Revision "%s" is encrypted' % rev["id"])
        out["title"] = apply_text_patch(out["title"], rev.get("title_diff") or "")
        out["body"] = apply_text_patch(out["body"], rev.get("body_diff") or "")
        out["metadata"] = apply_object_patch(out["metadata"], rev.get("metadata_diff") or '{"new":{},"deleted":[]}')
    return out


def is_empty_revision(rev: dict) -> bool:
    """True when a revision changes nothing.

    Basis: ReactNativeClient/lib/services/RevisionService.js#isEmptyRevision_.
    """
    if rev.get("title_diff"):
        return False
    if rev.get("body_diff"):
        return False
    md = json.loads(rev.get("metadata_diff") or "{}")
    if md.get("new"):
        return False
    if md.get("deleted"):
        return False
    return True


def make_note_revision(note: dict, item_revisions: list, now: int, interval_between_revisions: int):
    """The revision row to insert for ``note`` (or None). Its parent is the
    note's latest revision (highest item_updated_time) among
    ``item_revisions``; none is made when that parent was saved less than
    ``interval_between_revisions`` ms ago or when nothing changed. A note
    without revisions gets a full revision.

    Basis: ReactNativeClient/lib/services/RevisionService.js#createNoteRevision_.
    """
    parent = None
    for r in item_revisions:
        if r.get("item_id") == note["id"] and r.get("item_type", 1) == 1:
            if parent is None or r["item_updated_time"] > parent["item_updated_time"]:
                parent = r
    out = {"parent_id": "", "item_type": 1, "item_id": note["id"], "item_updated_time": note.get("updated_time")}
    md = note_metadata(note)
    title = note.get("title") or ""
    body = note.get("body") or ""
    if parent is None:
        out["title_diff"] = create_text_patch("", title)
        out["body_diff"] = create_text_patch("", body)
        out["metadata_diff"] = create_object_patch({}, md)
    else:
        if now - parent["updated_time"] < interval_between_revisions:
            return None
        merged = merge_diffs(parent, item_revisions)
        out["parent_id"] = parent["id"]
        out["title_diff"] = create_text_patch(merged["title"], title)
        out["body_diff"] = create_text_patch(merged["body"], body)
        out["metadata_diff"] = create_object_patch(merged["metadata"], md)
    if is_empty_revision(out):
        return None
    out.update({"id": new_id(), "encryption_cipher_text": "", "encryption_applied": 0,
                "created_time": now, "updated_time": now})
    return out


def prune_revisions(revisions: list, now: int, ttl_ms: int) -> dict:
    """Writes that delete revisions older than ``ttl_ms`` (item_updated_time
    before ``now - ttl_ms``): ``{"delete": [ids], "update": {kept revision id:
    {title_diff, body_diff, metadata_diff}}, "skipped": [item ids]}``. Per
    note, the oldest kept revision becomes a full revision; a note whose
    revisions to delete or merge include an encrypted one is skipped.

    Basis: ReactNativeClient/lib/models/Revision.js#deleteOldRevisions.
    """
    cut_off = now - ttl_ms
    result = {"delete": [], "update": {}, "skipped": []}
    old = sorted([r for r in revisions if r["item_updated_time"] < cut_off], key=lambda r: r["item_updated_time"], reverse=True)
    done = set()
    for rev in old:
        key = (rev["item_type"], rev["item_id"])
        if key in done:
            continue
        done.add(key)
        same_item = [r for r in revisions if r["item_id"] == rev["item_id"]]
        to_delete = [r for r in same_item if r["item_updated_time"] < cut_off]
        kept = sorted([r for r in same_item if r["item_updated_time"] >= cut_off and r["item_type"] == rev["item_type"]],
                      key=lambda r: r["item_updated_time"])
        try:
            if not kept:
                if any(r.get("encryption_applied") for r in to_delete):
                    raise RevisionEncryptedError("One of the revision to be deleted is encrypted")
                result["delete"].extend(r["id"] for r in to_delete)
            else:
                k = kept[0]
                merged = merge_diffs(k, [r for r in same_item if r["item_type"] == rev["item_type"]])
                result["delete"].extend(r["id"] for r in to_delete)
                result["update"][k["id"]] = {
                    "title_diff": create_text_patch("", merged["title"]),
                    "body_diff": create_text_patch("", merged["body"]),
                    "metadata_diff": create_object_patch({}, merged["metadata"]),
                }
        except RevisionEncryptedError:
            result["skipped"].append(rev["item_id"])
    return result


def revision_note(revisions: list, index: int) -> dict:
    """The note as it was at ``revisions[index]`` (revisions of one note in
    item_updated_time order): merged title, body and fields, with
    updated_time / created_time taken from the user_* times.

    Basis: ReactNativeClient/lib/services/RevisionService.js#revisionNote.
    """
    if index < 0 or index >= len(revisions):
        raise IndexError("Invalid revision index: %d" % index)
    merged = merge_diffs(revisions[index], revisions)
    out = {"title": merged["title"], "body": merged["body"]}
    out.update(merged["metadata"])
    out["updated_time"] = out.get("user_updated_time")
    out["created_time"] = out.get("user_created_time")
    out["type_"] = 1
    return out


def _js_unescape(s: str) -> str:
    def repl(m):
        g = m.group(0)
        return chr(int(g[2:], 16)) if g[1] == "u" else chr(int(g[1:], 16))
    return re.sub(r"%u[0-9a-fA-F]{4}|%[0-9a-fA-F]{2}", repl, s)


def patch_stats(patch: str) -> dict:
    """Characters added and removed by a patch (shown in the history list).

    Basis: ReactNativeClient/lib/models/Revision.js#patchStats.
    """
    added = removed = 0
    for line in (patch or "").split("\n"):
        if line.startswith("-"):
            removed += len(_to_units(_js_unescape(line))) - 1
        elif line.startswith("+"):
            added += len(_to_units(_js_unescape(line))) - 1
    return {"added": added, "removed": removed}


def revision_patch_stats_text(rev: dict) -> str:
    """``-removed, +added`` summary of a revision.

    Basis: ReactNativeClient/lib/models/Revision.js#revisionPatchStatsText.
    """
    t = patch_stats(rev.get("title_diff") or "")
    b = patch_stats(rev.get("body_diff") or "")
    removed = t["removed"] + b["removed"]
    added = t["added"] + b["added"]
    out = []
    if removed:
        out.append("-%d" % removed)
    out.append("+%d" % added)
    return ", ".join(out)
