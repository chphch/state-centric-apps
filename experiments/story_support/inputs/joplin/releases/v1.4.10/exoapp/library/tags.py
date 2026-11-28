"""Tag logic of Joplin v1.4.10. Standard library only."""

from typing import Dict, Iterable, List, Sequence


def normalize_tag_title(title: str) -> str:
    """Return a tag title as validated writes store it: trimmed and lowercased.

    Basis: packages/lib/models/Tag.js#save with userSideValidation
    (o.title.trim().toLowerCase()) and Tag.setNoteTagsByTitles.
    """
    return title.strip().lower()


def same_tag_title(a: str, b: str) -> bool:
    """Tell whether two tag titles collide for the uniqueness check.

    Basis: packages/lib/models/Tag.js#loadByTitle uses `WHERE title = ? COLLATE
    NOCASE`; SQLite NOCASE folds only ASCII A-Z.
    """
    def fold(s: str) -> str:
        return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in s)
    return fold(a) == fold(b)


def tags_with_note_count(tags: Sequence[dict], note_tags: Sequence[dict], note_ids: Iterable[str]) -> List[dict]:
    """Return the tags shown in the side bar with their note_count.

    Basis: view tags_with_note_count (packages/lib/joplin-database.js, v25/v32):
    a tag is listed only when at least one of its note_tags rows points to an
    existing note; note_count counts those rows. Used by Tag.allWithNotes.
    """
    existing = set(note_ids)
    counts: Dict[str, int] = {}
    for nt in note_tags:
        if nt.get("note_id") in existing:
            counts[nt["tag_id"]] = counts.get(nt["tag_id"], 0) + 1
    return [dict(t, note_count=counts[t["id"]]) for t in tags if counts.get(t["id"])]


def set_note_tags_by_titles(note_id: str, titles: Sequence[str], tags: Sequence[dict],
                            note_tags: Sequence[dict]) -> Dict[str, list]:
    """Plan the writes of "set the tags of a note to these titles".

    Basis: packages/lib/models/Tag.js#setNoteTagsByTitles: each title is trimmed
    and lowercased, empty ones skipped; a missing tag is created; the note is
    tagged when not already; then every previous tag of the note whose
    lowercased title is not in the list is removed from the note.
    Returns {"create_tags": [title], "add": [tag title], "remove": [tag id]}.
    """
    current ={nt["tag_id"] for nt in note_tags if nt.get("note_id") == note_id}
    previous = [t for t in tags if t["id"] in current]
    create, add, added = [], [], []
    for raw in titles:
        title = raw.strip().lower()
        if not title:
            continue
        tag = None
        for t in tags:
            if same_tag_title(t.get("title") or "", title):
                tag = t
                break
        if tag is None and title not in create:
            create.append(title)
        if tag is None or tag["id"] not in current:
            add.append(title)
        added.append(title)
    remove = [t["id"] for t in previous if (t.get("title") or "").lower() not in added]
    return {"create_tags": create, "add": add, "remove": remove}
