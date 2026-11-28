"""The test app's own code, which test-1.md's basis cites (the basis check reads it; nothing runs it)."""
import time


def add_note(db, title, folder=None, due=0):
    """A new note: open, not locked, not in the trash, stamped now."""
    validate(title)
    return db.insert("notes", title=title, slug=slugify(title), due=due, done=0, done_at=0,
                     created=int(time.time() * 1000), folder=folder, locked=0, trashed=0)


def mark_done(db, note_id):
    """Marking a note done stamps when; it does not touch the note's timer."""
    db.update("notes", note_id, done=1, done_at=int(time.time() * 1000))


def validate(title):
    if title is None or not title.strip():
        raise ValueError("a note needs a title")


def slugify(title):
    return "-".join(title.lower().split())
