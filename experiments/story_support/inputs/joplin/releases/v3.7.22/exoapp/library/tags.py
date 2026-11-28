"""Tag titles of Joplin v3.7.22 (`tags.title`)."""

import unicodedata

from note_text import js_trim


def normalize_tag_title(title):
    """Title as `Tag.save` stores it: trimmed and in Unicode NFC.

    A title that is empty after trimming is stored unchanged (the app only
    replaces it when the trimmed title is non-empty).

    Basis: lib/models/Tag.ts#save.
    """
    if not title:
        return title
    trimmed = js_trim(title)
    if not trimmed:
        return title
    return unicodedata.normalize("NFC", trimmed)


def sqlite_nocase_equal(a: str, b: str) -> bool:
    """SQLite `= … COLLATE NOCASE`: equal after folding ASCII A–Z to a–z only (Ö ≠ ö).

    Basis: SQLite NOCASE collation, used by lib/models/Tag.ts#loadByTitle.
    """
    def fold(s):
        return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in s)
    return fold(a) == fold(b)


def find_tag_by_title(title: str, tags: list):
    """The tag `Tag.loadByTitle` finds for a title, or None.

    `tags`: rows with id, title, created_time. Matches the trimmed title with
    NOCASE, oldest created_time first; when none matches and the NFC form
    differs, tries the NFC form.

    Basis: lib/models/Tag.ts#loadByTitle.
    """
    trimmed = js_trim(title)
    normalized = unicodedata.normalize("NFC", trimmed)
    for candidate in (trimmed, normalized) if normalized != trimmed else (trimmed,):
        matches = [t for t in tags if sqlite_nocase_equal(t["title"], candidate)]
        if matches:
            return sorted(matches, key=lambda t: t["created_time"])[0]
    return None


def tag_title_conflict(title: str, tag_id, tags: list) -> bool:
    """True when a validated tag write must be refused because another tag has this title.

    Applies only when the written title is non-empty after trimming.

    Basis: lib/models/Tag.ts#save (userSideValidation: 'The tag "%s" already exists').
    """
    if title is None:
        return False
    trimmed = js_trim(title)
    if not trimmed:
        return False
    existing = find_tag_by_title(trimmed, tags)
    return bool(existing) and existing["id"] != tag_id


def dedupe_tag_titles(titles: list) -> list:
    """Titles `setNoteTagsByTitles` keeps: trimmed, non-empty, first of each lowercase-NFC form.

    Basis: lib/models/Tag.ts#setNoteTagsByTitles.
    """
    seen = {}
    for t in titles:
        trimmed = js_trim(t or "")
        if not trimmed:
            continue
        key = unicodedata.normalize("NFC", trimmed).lower()
        if key not in seen:
            seen[key] = trimmed
    return list(seen.values())


def tags_to_remove_after_set(previous_tags: list, added: list) -> list:
    """Ids of a note's previous tags that `setNoteTagsByTitles` unlinks.

    `added`: list of (lowercase NFC title, tag id) actually linked by the call.
    A previous tag with an empty title is kept; otherwise it is removed unless
    both its lowercase NFC title and its id are among the added ones.

    Basis: lib/models/Tag.ts#setNoteTagsByTitles.
    """
    added_titles = [a[0] for a in added]
    added_ids = [a[1] for a in added]
    out = []
    for tag in previous_tags:
        title = unicodedata.normalize("NFC", js_trim(tag.get("title") or ""))
        if not title:
            continue
        if title.lower() not in added_titles or tag["id"] not in added_ids:
            out.append(tag["id"])
    return out
