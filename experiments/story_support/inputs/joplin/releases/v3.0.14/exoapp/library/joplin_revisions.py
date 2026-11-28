"""Note history (revisions) of Joplin v3.0.14.

Revisions store diffs as text (columns title_diff, body_diff, metadata_diff of
joplin.revisions). Text diffs are diff-match-patch patches serialised as JSON
(`[{"diffs":[[op,text],...],"start1":n,"start2":n,"length1":n,"length2":n}]`,
op -1 delete, 0 keep, 1 insert) or, for old revisions, diff-match-patch's GNU
text form starting with "@@". Metadata diffs are JSON `{"new":{...},"deleted":[...]}`.
"""

import difflib
import json
import re
from urllib.parse import unquote

NOTE_TYPE = 1

_METADATA_EXCLUDED = ["type_", "title", "body", "created_time", "updated_time",
                      "encryption_applied", "encryption_cipher_text", "is_conflict"]

_PATCH_MARGIN = 4


def _js_json(value) -> str:
    """JSON text as JavaScript's JSON.stringify writes it (no spaces, non-ASCII kept)."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def create_text_patch(old_text: str, new_text: str) -> str:
    """Return the JSON text patch that turns `old_text` into `new_text`.

    The app stores `JSON.stringify(dmp.patch_make(old, new))`. This function
    builds one patch with the same JSON shape: the character diff (difflib
    instead of diff-match-patch's Myers diff) with up to 4 characters of
    unchanged context on each side; equal texts give "[]". Applying it with
    `apply_text_patch` (or with diff-match-patch) gives `new_text`. The diff
    text can differ from the one diff-match-patch would write, and positions
    count code points where the app counts UTF-16 code units (they differ only
    for characters outside the Basic Multilingual Plane).

    Basis: packages/lib/models/Revision.ts#createTextPatch.
    """
    old_text = old_text or ""
    new_text = new_text or ""
    if old_text == new_text:
        return "[]"
    sm = difflib.SequenceMatcher(None, old_text, new_text, autojunk=False)
    diffs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            diffs.append([0, old_text[i1:i2]])
        elif tag == "delete":
            diffs.append([-1, old_text[i1:i2]])
        elif tag == "insert":
            diffs.append([1, new_text[j1:j2]])
        else:
            diffs.append([-1, old_text[i1:i2]])
            diffs.append([1, new_text[j1:j2]])
    start = 0
    if diffs and diffs[0][0] == 0:
        keep = diffs[0][1][-_PATCH_MARGIN:] if len(diffs[0][1]) > _PATCH_MARGIN else diffs[0][1]
        start = len(diffs[0][1]) - len(keep)
        diffs[0] = [0, keep]
        if not keep:
            diffs.pop(0)
    if diffs and diffs[-1][0] == 0:
        keep = diffs[-1][1][:_PATCH_MARGIN]
        diffs[-1] = [0, keep]
        if not keep:
            diffs.pop()
    length1 = sum(len(t) for op, t in diffs if op != 1)
    length2 = sum(len(t) for op, t in diffs if op != -1)
    patch = {"diffs": diffs, "start1": start, "start2": start, "length1": length1, "length2": length2}
    return _js_json([patch])


_HEADER_RE = re.compile(r"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@$")


def _parse_legacy_patch(text: str):
    """Parse diff-match-patch's patch_toText form (lines `@@ -a,b +c,d @@`,
    then ` `, `-`, `+` lines with %-encoded text).

    Basis: diff-match-patch patch_fromText, called by
    packages/lib/models/Revision.ts#applyTextPatchLegacy.
    """
    patches = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        if not lines[i]:
            i += 1
            continue
        m = _HEADER_RE.match(lines[i])
        if not m:
            raise ValueError(f"Invalid patch string: {lines[i]}")
        p = {"diffs": [], "start1": int(m.group(1)), "start2": int(m.group(3))}
        if m.group(2) == "":
            p["start1"] -= 1
            p["length1"] = 1
        elif m.group(2) == "0":
            p["length1"] = 0
        else:
            p["start1"] -= 1
            p["length1"] = int(m.group(2))
        if m.group(4) == "":
            p["start2"] -= 1
            p["length2"] = 1
        elif m.group(4) == "0":
            p["length2"] = 0
        else:
            p["start2"] -= 1
            p["length2"] = int(m.group(4))
        i += 1
        while i < len(lines):
            line = lines[i]
            if not line:
                i += 1
                continue
            sign = line[0]
            if sign == "@":
                break
            body = unquote(line[1:])
            if sign == "-":
                p["diffs"].append([-1, body])
            elif sign == "+":
                p["diffs"].append([1, body])
            elif sign == " ":
                p["diffs"].append([0, body])
            else:
                raise ValueError(f"Invalid patch mode '{sign}' in: {body}")
            i += 1
        patches.append(p)
    return patches


def _apply_patches(text: str, patches) -> str:
    """Apply parsed patches with exact matching at the expected place, else at
    the first exact occurrence; a patch whose text is not found is skipped
    (diff-match-patch would also try a fuzzy match there).

    Basis: diff-match-patch patch_apply as called by
    packages/lib/models/Revision.ts#applyTextPatch.
    """
    delta = 0
    for p in patches:
        text1 = "".join(t for op, t in p["diffs"] if op != 1)
        text2 = "".join(t for op, t in p["diffs"] if op != -1)
        expected = p["start2"] + delta
        if text[expected:expected + len(text1)] == text1:
            loc = expected
        else:
            loc = text.find(text1) if text1 else expected
        if loc < 0:
            delta -= p.get("length2", len(text2)) - p.get("length1", len(text1))
            continue
        delta = loc - expected
        text = text[:loc] + text2 + text[loc + len(text1):]
    return text


def apply_text_patch(text: str, patch: str) -> str:
    """Apply a stored text patch (JSON form, legacy "@@" form, "" or "[]") to `text`.

    Basis: packages/lib/models/Revision.ts#applyTextPatch, #isLegacyPatch,
    #parsePatch.
    """
    if patch and patch.startswith("@@"):
        return _apply_patches(text, _parse_legacy_patch(patch))
    parsed = json.loads(patch) if patch else []
    return _apply_patches(text, parsed)


def create_object_patch(old_object, new_object) -> str:
    """Return the metadata patch from `old_object` to `new_object`: keys whose
    value changed or appeared go in "new", keys that disappeared in "deleted".

    Basis: packages/lib/models/Revision.ts#createObjectPatch.
    """
    old_object = old_object or {}
    out = {"new": {}, "deleted": []}
    for k, v in new_object.items():
        if k in old_object and old_object[k] == v:
            continue
        out["new"][k] = v
    for k in old_object:
        if k not in new_object:
            out["deleted"].append(k)
    return _js_json(out)


def apply_object_patch(obj, patch: str):
    """Apply a metadata patch; new lines in the stored text are removed first.

    Basis: packages/lib/models/Revision.ts#applyObjectPatch, #sanitizeObjectPatch.
    """
    parsed = json.loads(re.sub(r"[\n\r]", "", patch))
    out = dict(obj)
    for k, v in parsed.get("new", {}).items():
        out[k] = v
    for k in parsed.get("deleted", []):
        out.pop(k, None)
    return out


def note_metadata(note) -> dict:
    """Return the metadata of a note kept in revisions: every stored column
    except type_, title, body, created_time, updated_time, encryption_applied,
    encryption_cipher_text, is_conflict; user_updated_time and
    user_created_time are dropped when equal to updated_time / created_time.

    Basis: packages/lib/services/RevisionService.ts#noteMetadata_.
    """
    md = {k: v for k, v in note.items() if k not in _METADATA_EXCLUDED}
    if note.get("user_updated_time") == note.get("updated_time"):
        md.pop("user_updated_time", None)
    if note.get("user_created_time") == note.get("created_time"):
        md.pop("user_created_time", None)
    return md


def is_empty_revision(title_diff: str, body_diff: str, metadata_diff: str) -> bool:
    """True when a revision changes nothing (empty or "[]" text patches and a
    metadata patch with no new and no deleted keys).

    Basis: packages/lib/models/Revision.ts#isEmptyRevision.
    """
    for d in (title_diff, body_diff):
        if d and d != "[]":
            return False
    md = json.loads(metadata_diff) if metadata_diff else {}
    if md.get("new"):
        return False
    if md.get("deleted"):
        return False
    return True


def merge_revisions(target, revisions):
    """Rebuild the note content of revision `target`.

    `revisions`: the revisions of the same item with item_updated_time <=
    target's, sorted by item_updated_time ascending (dicts with id, parent_id,
    title_diff, body_diff, metadata_diff, encryption_applied). The chain from
    the target back through parent_id is applied oldest first, starting from
    empty title, body and metadata. Returns {"title", "body", "metadata"}.
    Raises ValueError when a revision of the chain is encrypted.

    Basis: packages/lib/models/Revision.ts#mergeDiffs, #moveRevisionToTop.
    """
    if target.get("encryption_applied"):
        raise ValueError("Target revision is encrypted")
    revs = list(revisions)
    idx = max(i for i, r in enumerate(revs) if r["id"] == target["id"])
    if idx != len(revs) - 1:
        revs.append(revs.pop(idx))
    chain = [len(revs) - 1]
    parent_id = target.get("parent_id")
    for i in range(len(revs) - 2, -1, -1):
        if revs[i]["id"] != parent_id:
            continue
        parent_id = revs[i].get("parent_id")
        chain.append(i)
    chain.reverse()
    out = {"title": "", "body": "", "metadata": {}}
    for i in chain:
        rev = revs[i]
        if rev.get("encryption_applied"):
            raise ValueError(f'Revision "{rev["id"]}" is encrypted')
        out["title"] = apply_text_patch(out["title"], rev.get("title_diff") or "")
        out["body"] = apply_text_patch(out["body"], rev.get("body_diff") or "")
        out["metadata"] = apply_object_patch(out["metadata"], rev.get("metadata_diff") or "{}")
    return out


def new_note_revision(note, parent_revision, parent_merged, now: int, interval_ms: int):
    """Return the revision row to add for `note`, or None.

    With no parent revision: diffs from empty title/body/metadata. With a
    parent revision: None when the parent's updated_time is less than
    `interval_ms` (setting revisionService.intervalBetweenRevisions) before
    `now`; otherwise diffs from the merged parent content (`parent_merged`,
    from merge_revisions) and parent_id = the parent's id. None too when the
    diffs are empty. The returned row has parent_id, item_type 1, item_id,
    item_updated_time = note.updated_time, title_diff, body_diff,
    metadata_diff; the app adds id, created_time, updated_time, encryption
    columns when saving it.

    Basis: packages/lib/services/RevisionService.ts#createNoteRevision_.
    """
    md = note_metadata(note)
    title = note.get("title") or ""
    body = note.get("body") or ""
    row = {"parent_id": "", "item_type": NOTE_TYPE, "item_id": note["id"],
           "item_updated_time": note["updated_time"]}
    if parent_revision is None:
        row["title_diff"] = create_text_patch("", title)
        row["body_diff"] = create_text_patch("", body)
        row["metadata_diff"] = create_object_patch({}, md)
    else:
        if now - parent_revision["updated_time"] < interval_ms:
            return None
        row["parent_id"] = parent_revision["id"]
        row["title_diff"] = create_text_patch(parent_merged["title"], title)
        row["body_diff"] = create_text_patch(parent_merged["body"], body)
        row["metadata_diff"] = create_object_patch(parent_merged["metadata"], md)
    if is_empty_revision(row["title_diff"], row["body_diff"], row["metadata_diff"]):
        return None
    return row


def revision_to_note(merged) -> dict:
    """Return the note a revision shows: title, body and metadata; updated_time
    and created_time taken from user_updated_time / user_created_time;
    markup_language 1 when absent.

    Basis: packages/lib/services/RevisionService.ts#revisionNote.
    """
    note = {"title": merged["title"], "body": merged["body"], **merged["metadata"]}
    note["updated_time"] = note.get("user_updated_time")
    note["created_time"] = note.get("user_created_time")
    note.setdefault("markup_language", 1)
    return note


def full_revision_diffs(merged):
    """Diffs that make a revision self-contained (from empty) — used when older
    revisions are deleted and the oldest kept one is rewritten.

    Basis: packages/lib/models/Revision.ts#deleteOldRevisions.
    """
    return {
        "title_diff": create_text_patch("", merged["title"]),
        "body_diff": create_text_patch("", merged["body"]),
        "metadata_diff": create_object_patch({}, merged["metadata"]),
    }
