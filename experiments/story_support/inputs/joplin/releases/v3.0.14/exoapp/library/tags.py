"""Tag logic of Joplin v3.0.14 that the state schema cannot express.

Values are in their stored form: rows of joplin.tags and joplin.note_tags.
"""


def normalize_tag_title(title: str) -> str:
    """Stored form of a tag title written by the user: trimmed and lower-cased.

    Basis: packages/lib/models/Tag.ts#save (``userSideValidation``) and
    #setNoteTagsByTitles (``trim().toLowerCase()``).
    """
    return (title or '').strip().lower()


def _ascii_nocase(s: str) -> str:
    """SQLite ``COLLATE NOCASE`` folds only ASCII letters."""
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in s)


def tag_by_title(tags: list, title: str):
    """The tag the app finds for a title: exact match under SQLite NOCASE
    (ASCII letters case-insensitive), first row, or None.

    Basis: packages/lib/models/Tag.ts#loadByTitle
    (``loadByField('title', title, {caseInsensitive: true})``).
    """
    key = _ascii_nocase(title)
    for t in tags:
        if _ascii_nocase(t.get('title', '')) == key:
            return t
    return None


def title_is_taken(tags: list, title: str, tag_id: str = None) -> bool:
    """True when another tag already has this (normalized) title; the app then
    refuses the save with "The tag "%s" already exists. Please choose a
    different name.".

    Basis: packages/lib/models/Tag.ts#save.
    """
    existing = tag_by_title(tags, normalize_tag_title(title))
    return existing is not None and existing.get('id') != tag_id


def set_note_tags_by_titles_plan(tags: list, note_tag_titles: list, wanted_titles: list) -> dict:
    """What ``Tag.setNoteTagsByTitles`` does for one note.

    ``tags``: all joplin.tags rows; ``note_tag_titles``: titles of the tags the
    note has now (with their ids, as ``[{'id','title'}]``); ``wanted_titles``:
    the titles the user typed. Returns ``{'create': [titles to create],
    'add': [titles to attach, existing or created], 'remove': [tag ids to
    detach]}``. Empty titles are skipped; a current tag is kept when its
    lower-cased title is among the wanted ones.

    Basis: packages/lib/models/Tag.ts#setNoteTagsByTitles (desktop setTags
    command, REST ``tags`` field of POST/PUT /notes).
    """
    create, add = [], []
    known = list(tags)
    for raw in wanted_titles:
        t = normalize_tag_title(raw)
        if not t:
            continue
        if tag_by_title(known, t) is None:
            create.append(t)
            known.append({'id': None, 'title': t})
        add.append(t)
    remove = [nt['id'] for nt in note_tag_titles if nt['title'].lower() not in add]
    return {'create': create, 'add': add, 'remove': remove}
