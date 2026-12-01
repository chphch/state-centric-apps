"""`index_note` · server: follows joplin.ai_index_notes.

A pending row reads its note (title, body, updated_time). When the note is gone, in the trash, a conflict note or
encrypted, the row and the note's passages are deleted: the worker's outcome form has no delete, so this body deletes
them itself, and the outcome it returns finds no row (the worker reports it as unrecorded; nothing is left pending).
Otherwise the title and body are split into passages (`split_passages`: a heading starts a new passage, paragraphs are
gathered up to 300 words, a longer paragraph is cut by words), the embeddings come from the provider
(`_jpb_ai.embedding_request`, one request for all passages), the note's passages are replaced and the row says
`indexed` with note_updated_time, model (the provider's answer, else `ai.embeddingModel`), indexed_time and error NULL.
`failed` with the error when `ai.enabled` is not 1 or the provider fails (no provider can be reached from this sandbox:
the error names the request that would have been sent); the note's old passages stay. When the note's updated_time
changed while it was being indexed, it is indexed again (at most 5 rounds, then the run fails and the worker retries).
"""
from __future__ import annotations

import json
import re
from typing import Any

import _jpb_ai as ai
from _common import failed as _failed, insert, now_ms

PENDING = "t.state = 'pending'"
MAX_WORDS = 300
ROUNDS = 5


def split_passages(title: str, body: str, max_words: int = MAX_WORDS) -> list[str]:
    """The passages of a note: its title and body cut at headings and paragraphs, `max_words` words at most each."""
    blocks: list[tuple[str, bool]] = []  # (text, starts a passage)
    para: list[str] = []
    fence = False

    def flush() -> None:
        if para:
            blocks.append(("\n".join(para), False))
            para.clear()

    if title and title.strip():
        blocks.append((title.strip(), False))
    for line in (body or "").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and re.match(r"^\s{0,3}#{1,6}\s", line):
            flush()
            para.append(line.strip())
            continue
        if not fence and not line.strip():
            flush()
            continue
        para.append(line.rstrip())
    flush()
    # a heading starts a passage: mark the blocks that begin with one
    marked = [(t, bool(re.match(r"^#{1,6}\s", t))) for t, _ in blocks]
    passages: list[str] = []
    current: list[str] = []
    count = 0
    for text, heading in marked:
        words = text.split()
        if len(words) > max_words:  # one block over the limit: cut by words
            if current:
                passages.append("\n\n".join(current))
                current, count = [], 0
            for i in range(0, len(words), max_words):
                passages.append(" ".join(words[i:i + max_words]))
            continue
        if current and (heading or count + len(words) > max_words):
            passages.append("\n\n".join(current))
            current, count = [], 0
        current.append(text)
        count += len(words)
    if current:
        passages.append("\n\n".join(current))
    return passages


def _read_note(db: Any, note_id: str) -> dict[str, Any] | None:
    rows = db.query(f"SELECT id, title, body, updated_time, deleted_time, is_conflict, encryption_applied "
                    f"FROM {db.base}.notes WHERE id = %s", [note_id])
    return rows[0] if rows else None


def _indexable(note: dict[str, Any] | None) -> bool:
    return bool(note) and not note["deleted_time"] and not note["is_conflict"] and note["encryption_applied"] != 1


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    note_id = row["note_id"]
    note = _read_note(db, note_id)
    if not _indexable(note):
        db.query(f"DELETE FROM {db.base}.ai_index_passages WHERE note_id = %s", [note_id])
        db.query(f"DELETE FROM {db.base}.ai_index_notes WHERE note_id = %s", [note_id])
        return {"columns": {"state": "failed", "error": "The note is not indexed any more"}}
    cfg = ai.config(db)
    if not cfg["enabled"]:
        return {"columns": {"state": "failed", "error": "ai.enabled is not 1"}}
    key = ai.api_key(db)
    if key is None and ai.needs_key(cfg):
        return {"columns": {"state": "failed", "error": "No API key (the keychain item ai.apiKey)"}}
    for _ in range(ROUNDS):
        passages = split_passages(note["title"], note["body"])
        try:
            if passages:
                answer = ai.send(ai.embedding_request(cfg, passages), key)
            else:  # an empty note has nothing to ask the provider about
                answer = {"embeddings": []}
            vectors = answer["embeddings"]
            if len(vectors) != len(passages):
                raise ai.Unreachable("The provider returned a different number of embeddings than passages")
        except ai.Unreachable as e:
            return {"columns": {"state": "failed", "error": str(e)[:2000]}}
        again = _read_note(db, note_id)
        if not _indexable(again):
            return run(row, db)
        if again["updated_time"] != note["updated_time"]:
            note = again
            continue
        model = answer.get("model") or cfg["embedding_model"] or ""
        now = now_ms(db)
        also: list[Any] = [(f"DELETE FROM {db.base}.ai_index_passages WHERE note_id = %s", [note_id])]
        for position, (text, vector) in enumerate(zip(passages, vectors)):
            sql, params = insert(db, "ai_index_passages", {
                "note_id": note_id, "position": position, "text": text,
                "embedding": json.dumps([float(x) for x in vector]), "model": model, "created_time": now})
            also.append((sql, params))
        return {"columns": {"state": "indexed", "note_updated_time": note["updated_time"], "model": model,
                            "indexed_time": now, "error": None}, "also": also}
    raise RuntimeError("the note kept changing while it was indexed")


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
