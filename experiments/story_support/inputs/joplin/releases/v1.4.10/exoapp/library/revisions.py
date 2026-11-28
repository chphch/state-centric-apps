"""Note history (revisions) logic of Joplin v1.4.10.

Text diffs are stored in the diff-match-patch patch text format
(`@@ -a,b +c,d @@` hunks, lines starting with ' ', '-' or '+', text escaped
like JavaScript encodeURI with %20 kept as a space). Standard library only.
"""

import difflib
import json
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote, unquote

PATCH_MARGIN = 4
MATCH_MAX_BITS = 32
DIFF_DELETE, DIFF_INSERT, DIFF_EQUAL = -1, 1, 0
NOTE_TYPE = 1

_URI_SAFE = ";,/?:@&=+$-_.!~*'()#"


# --------------------------------------------------------------------------
# diff-match-patch compatible text patches
# --------------------------------------------------------------------------

class _Patch:
    def __init__(self):
        self.diffs: List[Tuple[int, str]] = []
        self.start1 = 0
        self.start2 = 0
        self.length1 = 0
        self.length2 = 0


def _diffs(old: str, new: str) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append((DIFF_EQUAL, old[i1:i2]))
        else:
            if i2 > i1:
                out.append((DIFF_DELETE, old[i1:i2]))
            if j2 > j1:
                out.append((DIFF_INSERT, new[j1:j2]))
    return out


def _sub(text: str, start: int, end: int) -> str:
    start = max(0, start)
    end = max(0, end)
    if start > end:
        start, end = end, start
    return text[start:end]


def _add_context(patch: _Patch, text: str) -> None:
    if not text:
        return
    pattern = _sub(text, patch.start2, patch.start2 + patch.length1)
    padding = 0
    while text.find(pattern) != text.rfind(pattern) and \
            len(pattern) < MATCH_MAX_BITS - PATCH_MARGIN - PATCH_MARGIN:
        padding += PATCH_MARGIN
        pattern = _sub(text, patch.start2 - padding, patch.start2 + patch.length1 + padding)
    padding += PATCH_MARGIN
    prefix = _sub(text, patch.start2 - padding, patch.start2)
    if prefix:
        patch.diffs.insert(0, (DIFF_EQUAL, prefix))
    suffix = _sub(text, patch.start2 + patch.length1, patch.start2 + patch.length1 + padding)
    if suffix:
        patch.diffs.append((DIFF_EQUAL, suffix))
    patch.start1 -= len(prefix)
    patch.start2 -= len(prefix)
    patch.length1 += len(prefix) + len(suffix)
    patch.length2 += len(prefix) + len(suffix)


def _patch_make(old: str, diffs: List[Tuple[int, str]]) -> List[_Patch]:
    patches: List[_Patch] = []
    if not diffs:
        return patches
    patch = _Patch()
    n = 0
    c1 = c2 = 0
    pre = post = old
    for x, (op, text) in enumerate(diffs):
        if not n and op != DIFF_EQUAL:
            patch.start1, patch.start2 = c1, c2
        if op == DIFF_INSERT:
            patch.diffs.append((op, text)); n += 1
            patch.length2 += len(text)
            post = post[:c2] + text + post[c2:]
        elif op == DIFF_DELETE:
            patch.length1 += len(text)
            patch.diffs.append((op, text)); n += 1
            post = post[:c2] + post[c2 + len(text):]
        else:
            if len(text) <= 2 * PATCH_MARGIN and n and len(diffs) != x + 1:
                patch.diffs.append((op, text)); n += 1
                patch.length1 += len(text)
                patch.length2 += len(text)
            elif len(text) >= 2 * PATCH_MARGIN and n:
                _add_context(patch, pre)
                patches.append(patch)
                patch = _Patch()
                n = 0
                pre = post
                c1 = c2
        if op != DIFF_INSERT:
            c1 += len(text)
        if op != DIFF_DELETE:
            c2 += len(text)
    if n:
        _add_context(patch, pre)
        patches.append(patch)
    return patches


def _coords(start: int, length: int) -> str:
    if length == 0:
        return f"{start},0"
    if length == 1:
        return f"{start + 1}"
    return f"{start + 1},{length}"


def _encode(text: str) -> str:
    return quote(text, safe=_URI_SAFE).replace("%20", " ")


def create_text_patch(old_text: str, new_text: str) -> str:
    """Return the patch text that turns old_text into new_text ('' when equal).

    Basis: packages/lib/models/Revision.js#createTextPatch =
    dmp.patch_toText(dmp.patch_make(old, new)). Hunks are built like
    diff-match-patch (4-character margins, context grown until unique, hunks
    split at equalities of 8+ characters) but the character diff comes from
    difflib, so a patch may differ from the one the app would write while
    producing the same text. Positions count code points (JavaScript counts
    UTF-16 units; they differ only for characters outside the BMP).
    """
    if old_text == new_text:
        return ""
    out = []
    for p in _patch_make(old_text, _diffs(old_text, new_text)):
        lines = [f"@@ -{_coords(p.start1, p.length1)} +{_coords(p.start2, p.length2)} @@\n"]
        for op, text in p.diffs:
            sign = "+" if op == DIFF_INSERT else "-" if op == DIFF_DELETE else " "
            lines.append(sign + _encode(text) + "\n")
        out.append("".join(lines))
    return "".join(out)


def _parse_patch(patch_text: str) -> List[_Patch]:
    import re
    patches: List[_Patch] = []
    if not patch_text:
        return patches
    lines = patch_text.split("\n")
    i = 0
    header = re.compile(r"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@$")
    while i < len(lines):
        m = header.match(lines[i])
        if not m:
            if lines[i] == "":
                i += 1
                continue
            raise ValueError("Invalid patch string: " + lines[i])
        p = _Patch()
        p.start1 = int(m.group(1))
        if m.group(2) == "":
            p.start1 -= 1; p.length1 = 1
        elif m.group(2) == "0":
            p.length1 = 0
        else:
            p.start1 -= 1; p.length1 = int(m.group(2))
        p.start2 = int(m.group(3))
        if m.group(4) == "":
            p.start2 -= 1; p.length2 = 1
        elif m.group(4) == "0":
            p.length2 = 0
        else:
            p.start2 -= 1; p.length2 = int(m.group(4))
        i += 1
        while i < len(lines):
            line = lines[i]
            if not line:
                i += 1
                continue
            sign = line[0]
            if sign == "@":
                break
            text = unquote(line[1:])
            if sign == "-":
                p.diffs.append((DIFF_DELETE, text))
            elif sign == "+":
                p.diffs.append((DIFF_INSERT, text))
            elif sign == " ":
                p.diffs.append((DIFF_EQUAL, text))
            else:
                raise ValueError(f'Invalid patch mode "{sign}" in: {line}')
            i += 1
        patches.append(p)
    return patches


def apply_text_patch(text: str, patch_text: str) -> str:
    """Apply a stored patch and return the resulting text.

    Basis: packages/lib/models/Revision.js#applyTextPatch - patch_fromText then
    patch_apply, keeping result[0] (hunks that do not apply are silently
    skipped). Each hunk is placed where its old text occurs, preferring the
    occurrence nearest to its expected position; diff-match-patch would also try
    an approximate (bitap) match for hunks whose context changed, which this
    does not do.
    """
    delta = 0
    for p in _parse_patch(patch_text):
        old = "".join(t for op, t in p.diffs if op != DIFF_INSERT)
        new = "".join(t for op, t in p.diffs if op != DIFF_DELETE)
        expected = p.start2 + delta
        loc = -1
        if text[expected:expected + len(old)] == old:
            loc = expected
        else:
            best, pos = None, text.find(old)
            while pos != -1:
                if best is None or abs(pos - expected) < abs(best - expected):
                    best = pos
                pos = text.find(old, pos + 1)
            loc = -1 if best is None else best
        if loc == -1:
            delta -= p.length2 - p.length1
            continue
        delta = loc - expected
        text = text[:loc] + new + text[loc + len(old):]
    return text


def patch_stats(patch_text: str) -> Dict[str, int]:
    """Basis: packages/lib/models/Revision.js#patchStats (characters added/removed)."""
    added = removed = 0
    for line in (patch_text or "").split("\n"):
        if line.startswith("-"):
            removed += len(unquote(line)) - 1
        elif line.startswith("+"):
            added += len(unquote(line)) - 1
    return {"added": added, "removed": removed}


# --------------------------------------------------------------------------
# Metadata patches
# --------------------------------------------------------------------------

def create_object_patch(old: Optional[dict], new: dict) -> str:
    """Basis: packages/lib/models/Revision.js#createObjectPatch -> JSON {"new": {...}, "deleted": [...]}."""
    old = old or {}
    out = {"new": {k: v for k, v in new.items() if old.get(k, _MISSING) != v}, "deleted": [k for k in old if k not in new]}
    return json.dumps(out, separators=(",", ":"), ensure_ascii=False)


_MISSING = object()


def apply_object_patch(obj: dict, patch: str) -> dict:
    """Basis: packages/lib/models/Revision.js#applyObjectPatch."""
    p = json.loads(patch)
    out = dict(obj)
    out.update(p.get("new", {}))
    for k in p.get("deleted", []):
        out.pop(k, None)
    return out


def note_metadata(note: dict) -> dict:
    """Return the metadata a revision keeps of a note.

    Basis: packages/lib/services/RevisionService.js#noteMetadata_ - every column
    except type_, title, body, created_time, updated_time, encryption_applied,
    encryption_cipher_text, is_conflict; user_updated_time / user_created_time
    are dropped when equal to updated_time / created_time.
    """
    excluded = {"type_", "title", "body", "created_time", "updated_time",
                "encryption_applied", "encryption_cipher_text", "is_conflict"}
    md = {k: v for k, v in note.items() if k not in excluded}
    if note.get("user_updated_time") == note.get("updated_time"):
        md.pop("user_updated_time", None)
    if note.get("user_created_time") == note.get("created_time"):
        md.pop("user_created_time", None)
    return md


def is_empty_revision(rev: dict) -> bool:
    """Basis: RevisionService.js#isEmptyRevision_ (no title/body diff, no metadata change)."""
    if rev.get("title_diff") or rev.get("body_diff"):
        return False
    md = json.loads(rev.get("metadata_diff") or "{}")
    return not md.get("new") and not md.get("deleted")


# --------------------------------------------------------------------------
# Revision chains
# --------------------------------------------------------------------------

class RevisionEncrypted(Exception):
    """Raised like JoplinError code 'revision_encrypted'."""


def _move_to_top(target: dict, revs: List[dict]) -> List[dict]:
    idx = -1
    for i in range(len(revs) - 1, -1, -1):
        if revs[i]["id"] == target["id"]:
            idx = i
            break
    if idx < 0:
        raise ValueError(f"Could not find revision: {target['id']}")
    if idx != len(revs) - 1:
        revs = revs[:idx] + revs[idx + 1:] + [revs[idx]]
    return revs


def merge_diffs(revision: dict, revisions: Sequence[dict]) -> dict:
    """Return {title, body, metadata} of a revision by replaying its parent chain.

    Basis: packages/lib/models/Revision.js#mergeDiffs. `revisions` are the
    revisions of the same item with item_updated_time <= the target's, sorted by
    item_updated_time ascending (the app's query). Raises RevisionEncrypted when
    the target or a chain member has encryption_applied 1.
    """
    if revision.get("encryption_applied"):
        raise RevisionEncrypted("Target revision is encrypted")
    revs = _move_to_top(revision, list(revisions))
    indexes = [len(revs) - 1]
    parent = revision.get("parent_id")
    for i in range(len(revs) - 2, -1, -1):
        if revs[i]["id"] != parent:
            continue
        parent = revs[i].get("parent_id")
        indexes.append(i)
    indexes.reverse()
    out = {"title": "", "body": "", "metadata": {}}
    for i in indexes:
        r = revs[i]
        if r.get("encryption_applied"):
            raise RevisionEncrypted(f'Revision "{r["id"]}" is encrypted')
        out["title"] = apply_text_patch(out["title"], r.get("title_diff") or "")
        out["body"] = apply_text_patch(out["body"], r.get("body_diff") or "")
        out["metadata"] = apply_object_patch(out["metadata"], r.get("metadata_diff") or '{"new":{},"deleted":[]}')
    return out


def _chain_for(target: dict, all_revisions: Sequence[dict]) -> List[dict]:
    same = [r for r in all_revisions if r["item_type"] == target["item_type"] and r["item_id"] == target["item_id"]
            and r["item_updated_time"] <= target["item_updated_time"]]
    return sorted(same, key=lambda r: r["item_updated_time"])


def latest_revision(item_id: str, revisions: Sequence[dict]) -> Optional[dict]:
    """Basis: packages/lib/models/Revision.js#latestRevision (largest item_updated_time of the note)."""
    same = [r for r in revisions if r["item_type"] == NOTE_TYPE and r["item_id"] == item_id]
    return max(same, key=lambda r: r["item_updated_time"]) if same else None


def create_note_revision(note: dict, revisions: Sequence[dict], now_ms: int,
                         interval_ms: int, parent_rev_id: Optional[str] = None) -> Optional[dict]:
    """Return the new joplin.revisions row for a note, or None when none is made.

    Basis: packages/lib/services/RevisionService.js#createNoteRevision_. Without
    a previous revision the diffs are taken from '' / {}. With one (the latest by
    item_updated_time), nothing is made when that revision's updated_time is less
    than `revisionService.intervalBetweenRevisions` ms ago; otherwise the diffs
    are taken from the merged parent and parent_id is its id. An empty revision
    is not made. The returned row has no id/created_time/updated_time: the app
    fills them like any new item (ids.new_id, now).
    """
    parent = None
    if parent_rev_id:
        parent = next((r for r in revisions if r["id"] == parent_rev_id), None)
    else:
        parent = latest_revision(note["id"], revisions)
    md = note_metadata(note)
    title = note.get("title") or ""
    body = note.get("body") or ""
    row = {"parent_id": "", "item_type": NOTE_TYPE, "item_id": note["id"], "item_updated_time": note.get("updated_time"),
           "encryption_cipher_text": "", "encryption_applied": 0}
    if parent is None:
        row["title_diff"] = create_text_patch("", title)
        row["body_diff"] = create_text_patch("", body)
        row["metadata_diff"] = create_object_patch({}, md)
    else:
        if now_ms - parent["updated_time"] < interval_ms:
            return None
        merged = merge_diffs(parent, _chain_for(parent, revisions))
        row["parent_id"] = parent["id"]
        row["title_diff"] = create_text_patch(merged["title"], title)
        row["body_diff"] = create_text_patch(merged["body"], body)
        row["metadata_diff"] = create_object_patch(merged["metadata"], md)
    if is_empty_revision(row):
        return None
    return row


def revision_note(revisions: Sequence[dict], index: int) -> dict:
    """Return the note a revision shows.

    Basis: packages/lib/services/RevisionService.js#revisionNote - merged title,
    body and metadata; updated_time = user_updated_time, created_time =
    user_created_time (None when absent from the metadata), type_ 1.
    """
    if index < 0 or index >= len(revisions):
        raise IndexError(f"Invalid revision index: {index}")
    merged = merge_diffs(revisions[index], revisions)
    out = {"title": merged["title"], "body": merged["body"]}
    out.update(merged["metadata"])
    out["updated_time"] = out.get("user_updated_time")
    out["created_time"] = out.get("user_created_time")
    out["type_"] = NOTE_TYPE
    return out


def delete_old_revisions(revisions: Sequence[dict], now_ms: int, ttl_ms: int) -> Dict[str, object]:
    """Plan the deletion of revisions older than the history time-to-live.

    Basis: packages/lib/models/Revision.js#deleteOldRevisions with ttl =
    `revisionService.ttlDays` days. For each item that has revisions with
    item_updated_time < now - ttl (newest first): when a newer revision is kept,
    the oldest kept one is rewritten as a full revision (diffs from ''/{}) of
    its merged content, and the old ones of that item_id are deleted; when none
    is kept, the old ones are deleted unless one is encrypted. An item whose
    chain is encrypted is skipped. Returns {"delete": [ids], "rewrite": {id: diffs}}.
    """
    cutoff = now_ms - ttl_ms
    old = sorted([r for r in revisions if r["item_updated_time"] < cutoff], key=lambda r: -r["item_updated_time"])
    done = set()
    to_delete: List[str] = []
    rewrite: Dict[str, dict] = {}
    for rev in old:
        key = (rev["item_type"], rev["item_id"])
        if key in done:
            continue
        kept = sorted([r for r in revisions if r["item_updated_time"] >= cutoff and r["item_type"] == rev["item_type"]
                       and r["item_id"] == rev["item_id"]], key=lambda r: r["item_updated_time"])
        doomed = [r for r in revisions if r["item_updated_time"] < cutoff and r["item_id"] == rev["item_id"]]
        try:
            if not kept:
                if any(r.get("encryption_applied") for r in doomed):
                    raise RevisionEncrypted("One of the revision to be deleted is encrypted")
            else:
                merged = merge_diffs(kept[0], _chain_for(kept[0], revisions))
                rewrite[kept[0]["id"]] = {
                    "title_diff": create_text_patch("", merged["title"]),
                    "body_diff": create_text_patch("", merged["body"]),
                    "metadata_diff": create_object_patch({}, merged["metadata"]),
                }
            to_delete.extend(r["id"] for r in doomed if r["id"] not in to_delete)
        except RevisionEncrypted:
            pass
        done.add(key)
    return {"delete": to_delete, "rewrite": rewrite}
