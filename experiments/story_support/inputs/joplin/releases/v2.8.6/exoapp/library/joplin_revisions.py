"""Note history (revisions) of Joplin v2.8.6.

Standard library only. Revisions are dicts with the stored columns of
joplin.revisions; notes are joplin.notes rows. Text patches are
diff-match-patch patches: the current form is the JSON of a list of patch
objects ``{"diffs": [[op, text], ...], "start1", "start2", "length1",
"length2"}`` (op -1 delete, 0 equal, 1 insert); the legacy form is
diff-match-patch's ``patch_toText`` text starting with ``@@``. Offsets and
lengths count UTF-16 code units, as in JavaScript; this module works in that
unit space internally.

Differences from the app (see questions Q7, Q8, Q20): patches written here
come from Python's difflib, so they are valid diff-match-patch patches with
the same effect but not byte-identical to ``dmp.patch_make``; patches are
applied exactly at their offsets (falling back to the nearest exact
occurrence of their context), without diff-match-patch's fuzzy matching.
"""

import difflib
import json
import re

from joplin_ids import new_item_id

DIFF_DELETE = -1
DIFF_INSERT = 1
DIFF_EQUAL = 0
PATCH_MARGIN = 4      # diff_match_patch.Patch_Margin
MATCH_MAX_BITS = 32   # diff_match_patch.Match_MaxBits


class RevisionEncryptedError(Exception):
    """Raised where the app throws JoplinError code 'revision_encrypted'."""


# ---------------------------------------------------------------------------
# UTF-16 unit space
# ---------------------------------------------------------------------------

def _to_units(s: str) -> str:
    """Return ``s`` with every non-BMP character split into its two surrogates."""
    out = []
    for ch in s:
        o = ord(ch)
        if o > 0xFFFF:
            o -= 0x10000
            out.append(chr(0xD800 + (o >> 10)))
            out.append(chr(0xDC00 + (o & 0x3FF)))
        else:
            out.append(ch)
    return ''.join(out)


def _from_units(s: str) -> str:
    """Join surrogate pairs back into characters; lone surrogates are kept."""
    out = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        o = ord(c)
        if 0xD800 <= o <= 0xDBFF and i + 1 < n and 0xDC00 <= ord(s[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((o - 0xD800) << 10) + (ord(s[i + 1]) - 0xDC00)))
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def _js_json(value) -> str:
    """JSON text as JavaScript ``JSON.stringify`` writes it (no spaces, non-ASCII
    kept, lone surrogates escaped)."""
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return re.sub('[\ud800-\udfff]', lambda m: '\\u%04x' % ord(m.group()), text)


# ---------------------------------------------------------------------------
# Diffs and patches (unit space)
# ---------------------------------------------------------------------------

def _diff(a: str, b: str) -> list:
    """Character diff of two unit-space strings as diff-match-patch tuples."""
    if a == b:
        return [(DIFF_EQUAL, a)] if a else []
    # Common prefix / suffix, as diff_main does.
    p = 0
    m = min(len(a), len(b))
    while p < m and a[p] == b[p]:
        p += 1
    s = 0
    while s < m - p and a[len(a) - 1 - s] == b[len(b) - 1 - s]:
        s += 1
    prefix = a[:p]
    suffix = a[len(a) - s:] if s else ''
    a_mid = a[p:len(a) - s]
    b_mid = b[p:len(b) - s]
    diffs = []
    if prefix:
        diffs.append((DIFF_EQUAL, prefix))
    sm = difflib.SequenceMatcher(None, a_mid, b_mid, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            diffs.append((DIFF_EQUAL, a_mid[i1:i2]))
        elif tag == 'delete':
            diffs.append((DIFF_DELETE, a_mid[i1:i2]))
        elif tag == 'insert':
            diffs.append((DIFF_INSERT, b_mid[j1:j2]))
        else:
            diffs.append((DIFF_DELETE, a_mid[i1:i2]))
            diffs.append((DIFF_INSERT, b_mid[j1:j2]))
    if suffix:
        diffs.append((DIFF_EQUAL, suffix))
    # Merge consecutive operations of the same kind (DELETE before INSERT).
    merged = []
    for op, text in diffs:
        if not text:
            continue
        if merged and merged[-1][0] == op:
            merged[-1] = (op, merged[-1][1] + text)
        else:
            merged.append((op, text))
    return merged


def _new_patch():
    return {'diffs': [], 'start1': None, 'start2': None, 'length1': 0, 'length2': 0}


def _js_sub(text: str, start: int, end: int) -> str:
    # JavaScript substring: negative -> 0, swapped bounds.
    start = max(0, min(start, len(text)))
    end = max(0, min(end, len(text)))
    if start > end:
        start, end = end, start
    return text[start:end]


def _patch_add_context(patch: dict, text: str):
    """diff_match_patch.patch_addContext_ in unit space."""
    if not text:
        return
    pattern = _js_sub(text, patch['start2'], patch['start2'] + patch['length1'])
    padding = 0
    while text.find(pattern) != text.rfind(pattern) and \
            len(pattern) < MATCH_MAX_BITS - PATCH_MARGIN - PATCH_MARGIN:
        padding += PATCH_MARGIN
        pattern = _js_sub(text, patch['start2'] - padding, patch['start2'] + patch['length1'] + padding)
    padding += PATCH_MARGIN
    prefix = _js_sub(text, patch['start2'] - padding, patch['start2'])
    if prefix:
        patch['diffs'].insert(0, (DIFF_EQUAL, prefix))
    suffix = _js_sub(text, patch['start2'] + patch['length1'],
                     patch['start2'] + patch['length1'] + padding)
    if suffix:
        patch['diffs'].append((DIFF_EQUAL, suffix))
    patch['start1'] -= len(prefix)
    patch['start2'] -= len(prefix)
    patch['length1'] += len(prefix) + len(suffix)
    patch['length2'] += len(prefix) + len(suffix)


def _patch_make(text1: str, diffs: list) -> list:
    """diff_match_patch.patch_make(text1, diffs) in unit space."""
    patches = []
    if not diffs:
        return patches
    patch = _new_patch()
    patch_diff_length = 0
    char_count1 = 0
    char_count2 = 0
    prepatch_text = text1
    postpatch_text = text1
    for x, (op, data) in enumerate(diffs):
        if not patch_diff_length and op != DIFF_EQUAL:
            patch['start1'] = char_count1
            patch['start2'] = char_count2
        if op == DIFF_INSERT:
            patch['diffs'].append((op, data))
            patch_diff_length += 1
            patch['length2'] += len(data)
            postpatch_text = postpatch_text[:char_count2] + data + postpatch_text[char_count2:]
        elif op == DIFF_DELETE:
            patch['length1'] += len(data)
            patch['diffs'].append((op, data))
            patch_diff_length += 1
            postpatch_text = postpatch_text[:char_count2] + postpatch_text[char_count2 + len(data):]
        else:
            if len(data) <= 2 * PATCH_MARGIN and patch_diff_length and len(diffs) != x + 1:
                patch['diffs'].append((op, data))
                patch_diff_length += 1
                patch['length1'] += len(data)
                patch['length2'] += len(data)
            elif len(data) >= 2 * PATCH_MARGIN:
                if patch_diff_length:
                    _patch_add_context(patch, prepatch_text)
                    patches.append(patch)
                    patch = _new_patch()
                    patch_diff_length = 0
                    prepatch_text = postpatch_text
                    char_count1 = char_count2
        if op != DIFF_INSERT:
            char_count1 += len(data)
        if op != DIFF_DELETE:
            char_count2 += len(data)
    if patch_diff_length:
        _patch_add_context(patch, prepatch_text)
        patches.append(patch)
    return patches


def _diff_text1(diffs) -> str:
    return ''.join(t for op, t in diffs if op != DIFF_INSERT)


def _diff_text2(diffs) -> str:
    return ''.join(t for op, t in diffs if op != DIFF_DELETE)


def _patch_apply(patches: list, text: str) -> str:
    """Apply unit-space patches in order; a patch whose context is not found is skipped
    (diff_match_patch.patch_apply also skips patches it cannot place)."""
    delta = 0
    for patch in patches:
        diffs = patch['diffs']
        text1 = _diff_text1(diffs)
        expected = (patch.get('start2') or 0) + delta
        loc = -1
        if text[expected:expected + len(text1)] == text1:
            loc = expected
        else:
            # Nearest exact occurrence of the patch context.
            best = None
            start = text.find(text1)
            while start != -1:
                if best is None or abs(start - expected) < abs(best - expected):
                    best = start
                start = text.find(text1, start + 1)
            if best is not None:
                loc = best
        if loc == -1:
            # The app (diff-match-patch) would try fuzzy matching here; see Q8.
            delta -= patch.get('length2', 0) - patch.get('length1', 0)
            continue
        delta = loc - expected
        text = text[:loc] + _diff_text2(diffs) + text[loc + len(text1):]
    return text


# ---------------------------------------------------------------------------
# Legacy patch text (patch_toText / patch_fromText)
# ---------------------------------------------------------------------------

_LEGACY_HEADER_RE = re.compile(r'^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@$')
_URI_RESERVED = set(';/?:@&=+$,#')


def _decode_uri(s: str) -> str:
    """JavaScript decodeURI: UTF-8 percent escapes decoded, except escapes of reserved characters."""
    out = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c != '%':
            out.append(c)
            i += 1
            continue
        start = i
        bytes_ = bytearray()
        while i + 2 < n + 0 and i < n and s[i] == '%':
            hx = s[i + 1:i + 3]
            if len(hx) != 2 or not re.match(r'^[0-9a-fA-F]{2}$', hx):
                raise ValueError('Illegal escape in patch_fromText: %s' % s)
            b = int(hx, 16)
            if not bytes_:
                if b < 0x80:
                    need = 1
                elif b >> 5 == 0x6:
                    need = 2
                elif b >> 4 == 0xE:
                    need = 3
                elif b >> 3 == 0x1E:
                    need = 4
                else:
                    raise ValueError('Illegal escape in patch_fromText: %s' % s)
            bytes_.append(b)
            i += 3
            if len(bytes_) == need:
                break
        if not bytes_ or len(bytes_) != need:
            raise ValueError('Illegal escape in patch_fromText: %s' % s)
        ch = bytes_.decode('utf-8')
        if len(bytes_) == 1 and ch in _URI_RESERVED:
            out.append(s[start:i])
        else:
            out.append(ch)
    return ''.join(out)


def _patch_from_text(textline: str) -> list:
    """diff_match_patch.patch_fromText, result in unit space."""
    patches = []
    if not textline:
        return patches
    lines = textline.split('\n')
    p = 0
    while p < len(lines):
        m = _LEGACY_HEADER_RE.match(lines[p])
        if not m:
            raise ValueError('Invalid patch string: %s' % lines[p])
        patch = _new_patch()
        patch['start1'] = int(m.group(1))
        if m.group(2) == '':
            patch['start1'] -= 1
            patch['length1'] = 1
        elif m.group(2) == '0':
            patch['length1'] = 0
        else:
            patch['start1'] -= 1
            patch['length1'] = int(m.group(2))
        patch['start2'] = int(m.group(3))
        if m.group(4) == '':
            patch['start2'] -= 1
            patch['length2'] = 1
        elif m.group(4) == '0':
            patch['length2'] = 0
        else:
            patch['start2'] -= 1
            patch['length2'] = int(m.group(4))
        p += 1
        while p < len(lines):
            line = lines[p]
            sign = line[:1]
            if sign == '@':
                break
            if sign == '':
                p += 1
                continue
            body = _to_units(_decode_uri(line[1:]))
            if sign == '-':
                patch['diffs'].append((DIFF_DELETE, body))
            elif sign == '+':
                patch['diffs'].append((DIFF_INSERT, body))
            elif sign == ' ':
                patch['diffs'].append((DIFF_EQUAL, body))
            else:
                raise ValueError('Invalid patch mode "%s" in: %s' % (sign, body))
            p += 1
        patches.append(patch)
    return patches


def _parse_json_patches(patch: str) -> list:
    out = []
    for item in (json.loads(patch) if patch else []):
        diffs = []
        for d in item.get('diffs', []):
            if isinstance(d, dict):  # Diff objects serialised as {"0": op, "1": text}
                op, text = d.get('0'), d.get('1')
            else:
                op, text = d[0], d[1]
            diffs.append((int(op), _to_units(text or '')))
        out.append({
            'diffs': diffs,
            'start1': item.get('start1'),
            'start2': item.get('start2'),
            'length1': item.get('length1', 0),
            'length2': item.get('length2', 0),
        })
    return out


# ---------------------------------------------------------------------------
# Public text / object patches
# ---------------------------------------------------------------------------

def is_legacy_patch(patch: str) -> bool:
    """True for a legacy text patch (starts with ``@@``).

    Basis: packages/lib/models/Revision.ts#isLegacyPatch.
    """
    return bool(patch) and patch.startswith('@@')


def is_new_patch(patch: str) -> bool:
    """True for a JSON patch (``[{…`` or ``[]``) or an empty patch.

    Basis: packages/lib/models/Revision.ts#isNewPatch.
    """
    if not patch:
        return True
    return patch.startswith('[{') or patch == '[]'


def create_text_patch(old_text: str, new_text: str) -> str:
    """Return the JSON text patch turning ``old_text`` into ``new_text`` ('[]' when equal).

    Basis: packages/lib/models/Revision.ts#createTextPatch
    (``JSON.stringify(dmp.patch_make(oldText, newText))``). Same JSON shape and
    same effect when applied; the diff itself comes from difflib (question Q7).
    """
    a = _to_units(old_text or '')
    b = _to_units(new_text or '')
    patches = _patch_make(a, _diff(a, b))
    serialisable = [{
        'diffs': [[op, _from_units(t)] for op, t in p['diffs']],
        'start1': p['start1'],
        'start2': p['start2'],
        'length1': p['length1'],
        'length2': p['length2'],
    } for p in patches]
    return _js_json(serialisable)


def apply_text_patch(text: str, patch: str) -> str:
    """Apply a text patch (JSON or legacy ``@@`` form; '' means no change) to ``text``.

    Basis: packages/lib/models/Revision.ts#applyTextPatch, #applyTextPatchLegacy,
    #parsePatch (``dmp.patch_apply``; the app keeps ``result[0]`` and ignores
    patches that do not apply).
    """
    units = _to_units(text or '')
    if is_legacy_patch(patch):
        patches = _patch_from_text(patch)
    else:
        patches = _parse_json_patches(patch)
    return _from_units(_patch_apply(patches, units))


def _js_strict_equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        return a is b
    return type(a) is type(b) and a == b


def create_object_patch(old: dict, new: dict) -> str:
    """Return ``{"new": {changed keys}, "deleted": [removed keys]}`` as JSON text.

    A key is "new" when its value differs (JavaScript ``!==``) from the old
    one; "deleted" when it is in ``old`` but not in ``new``.

    Basis: packages/lib/models/Revision.ts#createObjectPatch.
    """
    old = old or {}
    out_new = {}
    for k, v in new.items():
        # A key missing from ``old`` is undefined in JS, never === to a stored value.
        if k in old and _js_strict_equal(old[k], v):
            continue
        out_new[k] = v
    deleted = [k for k in old if k not in new]
    return _js_json({'new': out_new, 'deleted': deleted})


def apply_object_patch(obj: dict, patch: str) -> dict:
    """Apply an object patch: set the "new" keys, remove the "deleted" ones.

    New lines and carriage returns in the patch text are removed first.

    Basis: packages/lib/models/Revision.ts#applyObjectPatch, #sanitizeObjectPatch.
    """
    parsed = json.loads(re.sub(r'[\n\r]', '', patch))
    out = dict(obj)
    for k, v in parsed.get('new', {}).items():
        out[k] = v
    for k in parsed.get('deleted', []):
        out.pop(k, None)
    return out


def is_empty_revision(rev: dict) -> bool:
    """True when a revision changes nothing (no title, body or metadata change).

    Basis: packages/lib/models/Revision.ts#isEmptyRevision.
    """
    td = rev.get('title_diff') or ''
    bd = rev.get('body_diff') or ''
    if is_legacy_patch(td) and td:
        return False
    if is_legacy_patch(bd) and bd:
        return False
    if is_new_patch(td) and td and td != '[]':
        return False
    if is_new_patch(bd) and bd and bd != '[]':
        return False
    md = json.loads(rev['metadata_diff']) if rev.get('metadata_diff') else {}
    if md.get('new'):
        return False
    if md.get('deleted'):
        return False
    return True


# ---------------------------------------------------------------------------
# Revisions of notes
# ---------------------------------------------------------------------------

_EXCLUDED_METADATA = ['type_', 'title', 'body', 'created_time', 'updated_time',
                      'encryption_applied', 'encryption_cipher_text', 'is_conflict']


def _note_filter(note: dict) -> dict:
    """Note.filter: latitude/longitude as text with 8 decimals, altitude with 4."""
    out = dict(note)
    for key, places in (('longitude', 8), ('latitude', 8), ('altitude', 4)):
        if key in out:
            value = out[key]
            out[key] = format(float(value) if value else 0.0, '.%df' % places)
    return out


def note_metadata(note: dict) -> dict:
    """Return the metadata a revision stores for a note.

    All columns except type_, title, body, created_time, updated_time,
    encryption_applied, encryption_cipher_text and is_conflict; user_updated_time
    and user_created_time are left out when equal to updated_time / created_time.
    Location values are in the app's read form (text with 8/4 decimals).

    Basis: packages/lib/services/RevisionService.ts#noteMetadata_;
    packages/lib/models/Note.ts#filter.
    """
    note = _note_filter(note)
    md = {k: v for k, v in note.items() if k not in _EXCLUDED_METADATA}
    if note.get('user_updated_time') == note.get('updated_time'):
        md.pop('user_updated_time', None)
    if note.get('user_created_time') == note.get('created_time'):
        md.pop('user_created_time', None)
    return md


def _move_revision_to_top(revision: dict, revs: list) -> list:
    target = -1
    for i in range(len(revs) - 1, -1, -1):
        if revs[i]['id'] == revision['id']:
            target = i
            break
    if target < 0:
        raise ValueError('Could not find revision: %s' % revision['id'])
    if target != len(revs) - 1:
        revs = revs[:]
        top = revs.pop(target)
        revs.append(top)
    return revs


def merge_diffs(revision: dict, revisions: list) -> dict:
    """Rebuild the title, body and metadata of a note at ``revision``.

    ``revisions``: the revisions of the same note (any order). Those with
    ``item_updated_time`` ≤ the target's are taken in ascending order, the
    target moved last, and the chain of ``parent_id`` from the target back is
    applied from the oldest, starting from empty title/body/metadata.
    Raises RevisionEncryptedError when the target or a revision of the chain
    is encrypted.

    Basis: packages/lib/models/Revision.ts#mergeDiffs, #moveRevisionToTop.
    """
    if 'encryption_applied' not in revision or revision.get('encryption_applied'):
        raise RevisionEncryptedError('Target revision is encrypted')
    revs = [r for r in revisions
            if r.get('item_type') == revision.get('item_type')
            and r.get('item_id') == revision.get('item_id')
            and r.get('item_updated_time', 0) <= revision.get('item_updated_time', 0)]
    revs.sort(key=lambda r: r.get('item_updated_time', 0))
    if not any(r['id'] == revision['id'] for r in revs):
        revs.append(revision)
    revs = _move_revision_to_top(revision, revs)

    output = {'title': '', 'body': '', 'metadata': {}}
    indexes = [len(revs) - 1]
    parent_id = revision.get('parent_id')
    for i in range(len(revs) - 2, -1, -1):
        rev = revs[i]
        if rev['id'] != parent_id:
            continue
        parent_id = rev.get('parent_id')
        indexes.append(i)
    indexes.reverse()

    for idx in indexes:
        rev = revs[idx]
        if rev.get('encryption_applied'):
            raise RevisionEncryptedError('Revision "%s" is encrypted' % rev['id'])
        output['title'] = apply_text_patch(output['title'], rev.get('title_diff') or '')
        output['body'] = apply_text_patch(output['body'], rev.get('body_diff') or '')
        output['metadata'] = apply_object_patch(output['metadata'], rev.get('metadata_diff') or '{}')
    return output


def make_note_revision(note: dict, parent_rev, parent_revisions: list, now_ms: int, interval_ms: int):
    """Build the revision row the app would save for ``note``, or None.

    ``parent_rev``: the note's latest revision (largest item_updated_time) or
    None; ``parent_revisions``: the note's revisions (for merging).
    None when the latest revision was written (``updated_time``) less than
    ``interval_ms`` (setting ``revisionService.intervalBetweenRevisions``) ago,
    or when nothing changed. Otherwise a new row: new id, parent_id ('' or the
    parent's id), item_type 1, item_id, item_updated_time = note.updated_time,
    title/body/metadata diffs against the merged parent, created/updated now.

    Basis: packages/lib/services/RevisionService.ts#createNoteRevision_;
    packages/lib/models/Revision.ts#latestRevision, #isEmptyRevision.
    """
    output = {
        'parent_id': '',
        'item_type': 1,
        'item_id': note['id'],
        'item_updated_time': note.get('updated_time'),
    }
    md = note_metadata(note)
    title = note.get('title') or ''
    body = note.get('body') or ''
    if not parent_rev:
        output['title_diff'] = create_text_patch('', title)
        output['body_diff'] = create_text_patch('', body)
        output['metadata_diff'] = create_object_patch({}, md)
    else:
        if now_ms - (parent_rev.get('updated_time') or 0) < interval_ms:
            return None
        merged = merge_diffs(parent_rev, parent_revisions)
        output['parent_id'] = parent_rev['id']
        output['title_diff'] = create_text_patch(merged['title'], title)
        output['body_diff'] = create_text_patch(merged['body'], body)
        output['metadata_diff'] = create_object_patch(merged['metadata'], md)
    if is_empty_revision(output):
        return None
    output.update({
        'id': new_item_id(),
        'encryption_cipher_text': '',
        'encryption_applied': 0,
        'created_time': now_ms,
        'updated_time': now_ms,
    })
    return output


def revision_note(revisions: list, index: int) -> dict:
    """Rebuild the note of ``revisions[index]`` (revisions of one note, ascending).

    Title and body, then the metadata columns; ``updated_time`` =
    ``user_updated_time`` and ``created_time`` = ``user_created_time`` of the
    metadata (None when absent); ``markup_language`` 1 when missing.

    Basis: packages/lib/services/RevisionService.ts#revisionNote.
    """
    if index < 0 or index >= len(revisions):
        raise IndexError('Invalid revision index: %d' % index)
    merged = merge_diffs(revisions[index], revisions)
    out = {'title': merged['title'], 'body': merged['body']}
    out.update(merged['metadata'])
    out['updated_time'] = out.get('user_updated_time')
    out['created_time'] = out.get('user_created_time')
    out['type_'] = 1
    if 'markup_language' not in out:
        out['markup_language'] = 1
    return out


def note_to_restore(revisions: list, reverse_index: int, restore_folder_id: str) -> dict:
    """Return the note to insert when restoring a revision (0 = latest).

    The rebuilt note without id, updated_time, created_time and encryption
    columns, with ``parent_id`` = the "Restored Notes" notebook.

    Basis: packages/lib/services/RevisionService.ts#restoreNoteById, #importRevisionNote.
    """
    if not revisions:
        raise ValueError('No revision for note')
    revisions = sorted(revisions, key=lambda r: r.get('item_updated_time', 0))
    note = revision_note(revisions, len(revisions) - 1 - reverse_index)
    for k in ('id', 'updated_time', 'created_time', 'encryption_applied', 'encryption_cipher_text', 'type_'):
        note.pop(k, None)
    note['parent_id'] = restore_folder_id
    return note


def delete_old_revisions(revisions: list, ttl_ms: int, now_ms: int):
    """Compute the clean-up of revisions older than ``ttl_ms``.

    Returns ``(ids_to_delete, rewritten)``: for each note having revisions with
    ``item_updated_time`` < now - ttl, those revisions are deleted; when a newer
    revision of the note remains, the oldest remaining one is rewritten as a
    full revision (``{rev_id: {title_diff, body_diff, metadata_diff}}``, its
    ``parent_id`` left as is). A note is skipped when one of the revisions
    involved is encrypted.

    Basis: packages/lib/models/Revision.ts#deleteOldRevisions (the delete
    condition matches on item_id only, as in the app).
    """
    cutoff = now_ms - ttl_ms
    old = sorted((r for r in revisions if r.get('item_updated_time', 0) < cutoff),
                 key=lambda r: r.get('item_updated_time', 0), reverse=True)
    done = set()
    to_delete = []
    rewritten = {}
    for rev in old:
        key = (rev.get('item_type'), rev.get('item_id'))
        if key in done:
            continue
        same_item = [r for r in revisions
                     if r.get('item_type') == rev.get('item_type') and r.get('item_id') == rev.get('item_id')]
        kept_candidates = sorted((r for r in same_item if r.get('item_updated_time', 0) >= cutoff),
                                 key=lambda r: r.get('item_updated_time', 0))
        kept = kept_candidates[0] if kept_candidates else None
        deletable = [r for r in revisions
                     if r.get('item_id') == rev.get('item_id') and r.get('item_updated_time', 0) < cutoff]
        try:
            if not kept:
                if any(r.get('encryption_applied') for r in deletable):
                    raise RevisionEncryptedError('One of the revision to be deleted is encrypted')
                to_delete.extend(r['id'] for r in deletable)
            else:
                merged = merge_diffs(kept, same_item)
                to_delete.extend(r['id'] for r in deletable)
                rewritten[kept['id']] = {
                    'title_diff': create_text_patch('', merged['title']),
                    'body_diff': create_text_patch('', merged['body']),
                    'metadata_diff': create_object_patch({}, merged['metadata']),
                }
        except RevisionEncryptedError:
            pass
        done.add(key)
    return to_delete, rewritten
