"""Chunks of note text for the AI embeddings index (`note_embeddings_meta`) of Joplin v3.7.22.

All lengths and slices are in UTF-16 code units, as in JavaScript.
"""

import re

from revisions import from_units, to_units
from note_text import js_trim

_TARGET_TOKENS_PER_CHUNK = 500
_OVERLAP_RATIO = 0.10
_DEFAULT_CHARS_PER_TOKEN = 3.5
_CJK_CHARS_PER_TOKEN = 1.2
_CJK_DOMINANCE_THRESHOLD = 0.3


def _js_round(x: float) -> int:
    import math
    return math.floor(x + 0.5)


def _options(chars_per_token: float):
    size = _js_round(_TARGET_TOKENS_PER_CHUNK * chars_per_token)
    return size, _js_round(size * _OVERLAP_RATIO)


DEFAULT_CHUNK_OPTIONS = _options(_DEFAULT_CHARS_PER_TOKEN)   # (1750, 175)
CJK_CHUNK_OPTIONS = _options(_CJK_CHARS_PER_TOKEN)           # (600, 60)

_RE_JAPANESE = re.compile("[　-〿]|[぀-ゟ]|[゠-ヿ]|[＀-ﾟ]|[一-龯]|[㐀-䶿]")
_RE_CHINESE = re.compile("[一-鿿]|[㐀-䶿]|[\U00020000-\U0002a6df]|[\U0002a700-\U0002b73f]|[\U0002b740-\U0002b81f]|[\U0002b820-\U0002ceaf]|[豈-﫿]|[㌀-㏿]|[︰-﹏]|[\U0002f800-\U0002fa1f]")
_RE_KOREAN = re.compile("[가-힯]|[ᄀ-ᇿ]|[㄰-㆏]|[ꥠ-꥿]|[ힰ-퟿]")
_RE_THAI = re.compile("[฀-๿]")
_RE_CJK = re.compile("[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")


def script_type(s: str) -> str:
    """'zh', 'ja', 'ko', 'th' or 'en' — the first script found, tested in that order.

    Basis: lib/string-utils.ts#scriptType.
    """
    if _RE_CHINESE.search(s):
        return "zh"
    if _RE_JAPANESE.search(s):
        return "ja"
    if _RE_KOREAN.search(s):
        return "ko"
    if _RE_THAI.search(s):
        return "th"
    return "en"


def _is_cjk_dominant(text: str) -> bool:
    if script_type(text) not in ("zh", "ja", "ko"):
        return False
    count = sum(1 for ch in text if _RE_CJK.match(ch))
    return count / len(to_units(text)) >= _CJK_DOMINANCE_THRESHOLD


def chunk_text(text: str) -> list:
    """Chunks of a note body as stored in `note_embeddings_meta.chunk_text`.

    Removes `(:/<id>)` and other `:/<id>` item links, trims; empty → [].
    Chunk size 1750 with 175 overlap (600 / 60 when CJK characters are at
    least 30 % of the text); a text no longer than one chunk is one chunk.

    Basis: lib/services/ai/chunker.ts#chunkText, #optionsForText.
    """
    normalised = re.sub(r"\(:/[a-z0-9]{32}\)", "", text or "")
    normalised = re.sub(r":/[a-z0-9]{32}([^a-z0-9]|\Z)", r"\1", normalised)
    normalised = js_trim(normalised)
    if not normalised:
        return []
    size, overlap = CJK_CHUNK_OPTIONS if _is_cjk_dominant(normalised) else DEFAULT_CHUNK_OPTIONS
    units = to_units(normalised)
    if len(units) <= size:
        return [normalised]
    step = size - overlap
    chunks = []
    start = 0
    while start < len(units):
        end = min(start + size, len(units))
        chunks.append(from_units(units[start:end]))
        if end == len(units):
            break
        start += step
    return chunks


def note_chunks(title: str, body: str) -> list:
    """Chunks the indexer embeds for a note; [] means the note's embeddings are deleted.

    Body chunks; the trimmed title is put twice in front of chunk 0 (or is the
    only chunk when the body has none). Empty title and body → [].
    Locked, conflict and trashed notes are not indexed (caller checks).

    Basis: lib/services/ai/EmbeddingIndexer.ts#indexNote.
    """
    b = js_trim(body or "")
    t = js_trim(title or "")
    if not b and not t:
        return []
    chunks = chunk_text(b)
    if t:
        if not chunks:
            chunks.append(t)
        else:
            chunks[0] = f"{t}\n\n{t}\n\n{chunks[0]}"
    return chunks
