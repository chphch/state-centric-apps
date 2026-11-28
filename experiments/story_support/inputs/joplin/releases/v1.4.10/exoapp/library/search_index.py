"""Search index rows (notes_normalized) of Joplin v1.4.10. Standard library only."""

import unicodedata

RELEVANT_FIELDS = ["id", "title", "body", "user_created_time", "user_updated_time", "is_todo",
                   "todo_completed", "parent_id", "latitude", "longitude", "altitude", "source_url"]

# Characters the `diacritics` package maps that NFD decomposition does not.
_EXTRA = {"ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D",
          "ł": "l", "Ł": "L", "ħ": "h", "ı": "i", "þ": "th", "ð": "d"}


def normalize_text(text: str) -> str:
    """Return text as the search index stores it.

    Basis: packages/lib/services/searchengine/SearchEngine.js#normalizeText_ -
    String.normalize() (NFC), lowercase, then removeDiacritics from the
    `diacritics` package. Diacritics are removed here by NFD decomposition and
    dropping combining marks, plus a few letters the package maps explicitly;
    the package's full table may map some rare letters differently.
    """
    s = unicodedata.normalize("NFC", text or "").lower()
    s = "".join(_EXTRA.get(c, c) for c in s)
    decomposed = unicodedata.normalize("NFD", s)
    return unicodedata.normalize("NFC", "".join(c for c in decomposed if not unicodedata.combining(c)))


def index_row(note: dict) -> dict:
    """Return the notes_normalized row of a note.

    Basis: SearchEngine.js#normalizeNote_ and the INSERT of #syncTables_ /
    #rebuildIndex_: the relevant fields copied, title and body normalised.
    Only notes with is_conflict 0 and encryption_applied 0 get a row.
    """
    row = {k: note.get(k) for k in RELEVANT_FIELDS}
    row["title"] = normalize_text(note.get("title") or "")
    row["body"] = normalize_text(note.get("body") or "")
    return row


def is_indexed(note: dict) -> bool:
    """Basis: SearchEngine.js#syncTables_ selects notes WHERE is_conflict = 0 AND encryption_applied = 0."""
    return not note.get("is_conflict") and not note.get("encryption_applied")
