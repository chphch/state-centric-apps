"""`semantic_search` · server: follows joplin.semantic_searches.

A pending row gets query_text's embedding from the provider (`_jpb_ai.embedding_request`), reads the passages of
ai_index_passages made with the model (the provider's answer, else `ai.embeddingModel`) whose note is in notes with
deleted_time NULL, narrowed by folder_id (parent_id), tag_id (a link in note_tags) and exclude_note_id, scores each by
the cosine similarity of its embedding with the query's, and adds the max_results highest (10 when NULL; ties by the
older passage first) to semantic_search_results with state `done` and completed_time. `failed` (completed_time, error,
no results) when `ai.enabled` is not 1, there is no key (a local `ollama` needs none) or the provider fails; no provider
can be reached from this sandbox, so the error names the request that would have been sent. The failure is written, not
raised, so the provider is asked once.
"""
from __future__ import annotations

from typing import Any

import _jpb_ai as ai
from _common import failed as _failed, insert, now_ms

PENDING = "t.state = 'pending'"
DEFAULT_RESULTS = 10


def _fail(db: Any, reason: str) -> dict[str, Any]:
    return {"state": "failed", "error": reason[:2000], "completed_time": now_ms(db)}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    cfg = ai.config(db)
    if not cfg["enabled"]:
        return _fail(db, "ai.enabled is not 1")
    key = ai.api_key(db)
    if key is None and ai.needs_key(cfg):
        return _fail(db, "No API key (the keychain item ai.apiKey)")
    try:
        answer = ai.send(ai.embedding_request(cfg, [row["query_text"]]), key)
        query = [float(x) for x in answer["embeddings"][0]]
    except ai.Unreachable as e:
        return _fail(db, str(e))
    model = answer.get("model") or cfg["embedding_model"] or ""
    where = ["p.model = %s", "n.deleted_time IS NULL"]
    params: list[Any] = [model]
    if row.get("folder_id") is not None:
        where.append("n.parent_id = %s")
        params.append(row["folder_id"])
    if row.get("tag_id") is not None:
        where.append(f"EXISTS (SELECT 1 FROM {db.base}.note_tags nt WHERE nt.note_id = n.id AND nt.tag_id = %s)")
        params.append(row["tag_id"])
    if row.get("exclude_note_id") is not None:
        where.append("n.id <> %s")
        params.append(row["exclude_note_id"])
    passages = db.query(f"SELECT p.id, p.note_id, p.position, p.text, p.embedding FROM {db.base}.ai_index_passages p "
                        f"JOIN {db.base}.notes n ON n.id = p.note_id WHERE {' AND '.join(where)} ORDER BY p.id", params)
    scored = [(ai.cosine(query, ai.vector(p["embedding"])), p) for p in passages]
    scored.sort(key=lambda sp: (-sp[0], sp[1]["id"]))
    limit = row.get("max_results") or DEFAULT_RESULTS
    also = [insert(db, "semantic_search_results", {
        "search_id": row["id"], "passage_id": p["id"], "note_id": p["note_id"], "position": p["position"],
        "text": p["text"], "score": score}) for score, p in scored[:limit]]
    return {"columns": {"state": "done", "completed_time": now_ms(db), "error": None}, "also": also}


def failed(reason: str, row: dict[str, Any], db: Any = None) -> dict[str, Any]:
    out = _failed(reason, row)
    if db is not None:
        out["completed_time"] = now_ms(db)
    return out
