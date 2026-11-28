"""Note history (revisions) logic of Joplin v3.0.14.

Stored forms: ``title_diff`` / ``body_diff`` are JSON arrays of
diff-match-patch patch objects ``{"diffs": [[op, text], ...], "start1",
"start2", "length1", "length2"}`` with op -1 delete, 0 equal, 1 insert (or a
legacy GNU-style text starting with ``@@``); ``metadata_diff`` is JSON
``{"new": {...}, "deleted": [...]}``.
"""

import difflib
import json

PATCH_MARGIN = 4  # diff_match_patch.Patch_Margin

_EXCLUDED_METADATA = ['type_', 'title', 'body', 'created_time', 'updated_time',
                      'encryption_applied', 'encryption_cipher_text', 'is_conflict']


def _dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(',', ':'))


def create_text_patch(old_text: str, new_text: str) -> str:
    """Patch turning ``old_text`` into ``new_text``, in the stored JSON form.

    Basis: packages/lib/models/Revision.ts#createTextPatch
    (``JSON.stringify(dmp.patch_make(old, new))``, diff-match-patch 1.0.5).
    Hunks are built from Python's difflib with diff-match-patch's 4-character
    context margin; they apply to the same text but may be cut differently from
    the app's (questions file, 8). No change gives ``[]``.
    """
    old_text = old_text or ''
    new_text = new_text or ''
    if old_text == new_text:
        return '[]'
    ops = difflib.SequenceMatcher(None, old_text, new_text, autojunk=False).get_opcodes()
    diffs = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == 'equal':
            diffs.append((0, old_text[i1:i2]))
        else:
            if i2 > i1:
                diffs.append((-1, old_text[i1:i2]))
            if j2 > j1:
                diffs.append((1, new_text[j1:j2]))

    patches = []
    cur = None
    pos1 = pos2 = 0
    for k, (op, text) in enumerate(diffs):
        if op == 0:
            if cur is not None:
                is_last_change = all(d[0] == 0 for d in diffs[k + 1:])
                if len(text) <= 2 * PATCH_MARGIN and not is_last_change:
                    cur['diffs'].append([0, text])
                    cur['length1'] += len(text)
                    cur['length2'] += len(text)
                else:
                    ctx = text[:PATCH_MARGIN]
                    if ctx:
                        cur['diffs'].append([0, ctx])
                        cur['length1'] += len(ctx)
                        cur['length2'] += len(ctx)
                    patches.append(cur)
                    cur = None
            pos1 += len(text)
            pos2 += len(text)
            continue
        if cur is None:
            prev_equal = diffs[k - 1][1] if k > 0 and diffs[k - 1][0] == 0 else ''
            ctx = prev_equal[-PATCH_MARGIN:] if prev_equal else ''
            cur = {'diffs': [], 'start1': pos1 - len(ctx), 'start2': pos2 - len(ctx),
                   'length1': len(ctx), 'length2': len(ctx)}
            if ctx:
                cur['diffs'].append([0, ctx])
        cur['diffs'].append([op, text])
        if op == -1:
            cur['length1'] += len(text)
            pos1 += len(text)
        else:
            cur['length2'] += len(text)
            pos2 += len(text)
    if cur is not None:
        patches.append(cur)
    return _dumps(patches)


def _is_legacy_patch(patch: str) -> bool:
    return bool(patch) and patch.startswith('@@')


def apply_text_patch(text: str, patch: str) -> str:
    """Apply a stored text patch to ``text``.

    Each hunk's old text (equal + deleted parts) is looked for at its expected
    place, else anywhere; a hunk that cannot be placed is skipped, as
    ``dmp.patch_apply`` leaves unmatched hunks out. '' and '[]' change nothing.

    Basis: packages/lib/models/Revision.ts#applyTextPatch. Legacy ``@@`` text
    patches (#applyTextPatchLegacy) are not supported here and raise.
    """
    if _is_legacy_patch(patch):
        raise NotImplementedError('Legacy diff-match-patch text patches are not supported')
    hunks = json.loads(patch) if patch else []
    for h in hunks:
        before = ''.join(t for op, t in h['diffs'] if op != 1)
        after = ''.join(t for op, t in h['diffs'] if op != -1)
        # start2 is the hunk's place in the new text, which is where it sits once
        # the earlier hunks have been applied.
        expected = h.get('start2', h.get('start1', 0))
        if text[expected:expected + len(before)] == before:
            loc = expected
        else:
            loc = text.find(before)
            if loc < 0:
                continue
        text = text[:loc] + after + text[loc + len(before):]
    return text


def create_object_patch(old_object: dict, new_object: dict) -> str:
    """Object patch: keys whose value differs or is new go in ``new``; keys
    missing from ``new_object`` go in ``deleted``.

    Basis: packages/lib/models/Revision.ts#createObjectPatch.
    """
    old_object = old_object or {}
    out = {'new': {}, 'deleted': []}
    for k, v in new_object.items():
        if k in old_object and old_object[k] == v:
            continue
        out['new'][k] = v
    for k in old_object:
        if k not in new_object:
            out['deleted'].append(k)
    return _dumps(out)


def apply_object_patch(obj: dict, patch: str) -> dict:
    """Apply an object patch (new lines in the stored text are dropped first).

    Basis: packages/lib/models/Revision.ts#applyObjectPatch, #sanitizeObjectPatch.
    """
    p = json.loads(patch.replace('\n', '').replace('\r', ''))
    out = dict(obj)
    out.update(p.get('new', {}))
    for k in p.get('deleted', []):
        out.pop(k, None)
    return out


def note_metadata(note: dict) -> dict:
    """Note fields kept in ``metadata_diff``: all columns except type_, title,
    body, created_time, updated_time, encryption_applied,
    encryption_cipher_text, is_conflict; user_updated_time / user_created_time
    are dropped when equal to updated_time / created_time.

    Basis: packages/lib/services/RevisionService.ts#noteMetadata_.
    """
    md = {k: v for k, v in note.items() if k not in _EXCLUDED_METADATA}
    if note.get('user_updated_time') == note.get('updated_time'):
        md.pop('user_updated_time', None)
    if note.get('user_created_time') == note.get('created_time'):
        md.pop('user_created_time', None)
    return md


def is_empty_revision(rev: dict) -> bool:
    """True when a revision changes neither title, body nor metadata.

    Basis: packages/lib/models/Revision.ts#isEmptyRevision.
    """
    for k in ('title_diff', 'body_diff'):
        d = rev.get(k) or ''
        if d and d != '[]':
            return False
    md = json.loads(rev['metadata_diff']) if rev.get('metadata_diff') else {}
    if md.get('new'):
        return False
    if md.get('deleted'):
        return False
    return True


def merge_diffs(target: dict, revisions: list) -> dict:
    """Title, body and metadata of the note as of ``target``: applies the
    patches of the parent chain (``parent_id`` links) from the oldest.

    ``revisions``: rows of the same item sorted by item_updated_time ascending.
    Raises when a revision in the chain is encrypted.

    Basis: packages/lib/models/Revision.ts#mergeDiffs, #moveRevisionToTop.
    """
    if target.get('encryption_applied'):
        raise ValueError('Target revision is encrypted')
    revs = [r for r in revisions if r['id'] != target['id']] + [target]
    chain = [len(revs) - 1]
    parent = target.get('parent_id')
    for i in range(len(revs) - 2, -1, -1):
        if revs[i]['id'] != parent:
            continue
        parent = revs[i].get('parent_id')
        chain.append(i)
    chain.reverse()
    out = {'title': '', 'body': '', 'metadata': {}}
    for i in chain:
        r = revs[i]
        if r.get('encryption_applied'):
            raise ValueError(f"Revision \"{r['id']}\" is encrypted")
        out['title'] = apply_text_patch(out['title'], r.get('title_diff') or '')
        out['body'] = apply_text_patch(out['body'], r.get('body_diff') or '')
        out['metadata'] = apply_object_patch(out['metadata'], r.get('metadata_diff') or '{}')
    return out


def new_revision(note: dict, parent_rev, revisions: list, now_ms: int,
                 interval_ms: int, new_id: str):
    """Revision row the revision service writes for a note, or None.

    No parent: patches from empty title/body/metadata. With a parent: None
    when the parent was written less than ``interval_ms``
    (``revisionService.intervalBetweenRevisions``) ago, else patches from the
    merged parent. None when the result changes nothing. The row has
    ``item_type`` 1, ``item_id`` = note id, ``item_updated_time`` = the note's
    updated_time, and created/updated time = now.

    Basis: packages/lib/services/RevisionService.ts#createNoteRevision_.
    """
    md = note_metadata(note)
    title = note.get('title') or ''
    body = note.get('body') or ''
    rev = {'id': new_id, 'parent_id': '', 'item_type': 1, 'item_id': note['id'],
           'item_updated_time': note.get('updated_time'), 'encryption_cipher_text': '',
           'encryption_applied': 0, 'created_time': now_ms, 'updated_time': now_ms}
    if not parent_rev:
        rev['title_diff'] = create_text_patch('', title)
        rev['body_diff'] = create_text_patch('', body)
        rev['metadata_diff'] = create_object_patch({}, md)
    else:
        if now_ms - parent_rev['updated_time'] < interval_ms:
            return None
        merged = merge_diffs(parent_rev, revisions)
        rev['parent_id'] = parent_rev['id']
        rev['title_diff'] = create_text_patch(merged['title'], title)
        rev['body_diff'] = create_text_patch(merged['body'], body)
        rev['metadata_diff'] = create_object_patch(merged['metadata'], md)
    if is_empty_revision(rev):
        return None
    return rev


def revision_note(revisions: list, index: int) -> dict:
    """Note content of revision ``index`` (revisions sorted ascending), as the
    history screen shows and restores it: title, body, metadata, with
    updated/created time taken from user_updated/user_created time and
    markup_language 1 when absent.

    Basis: packages/lib/services/RevisionService.ts#revisionNote.
    """
    if index < 0 or index >= len(revisions):
        raise IndexError(f'Invalid revision index: {index}')
    merged = merge_diffs(revisions[index], revisions)
    out = {'title': merged['title'], 'body': merged['body']}
    out.update(merged['metadata'])
    out['updated_time'] = out.get('user_updated_time')
    out['created_time'] = out.get('user_created_time')
    out.setdefault('markup_language', 1)
    return out
