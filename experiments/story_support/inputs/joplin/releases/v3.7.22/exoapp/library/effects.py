"""Effects of Joplin v3.7.22 outside its own state.

Each function takes the service that performs the effect (an OS
notification centre, a geolocation source, a keychain, an AI provider, an
OCR engine, an image tool) as an argument, and does what the app does around
the call. The standard library cannot itself show notifications, read GPS,
or run models, so the caller supplies that part.
"""

import time

from alarms import make_notification
from note_text import utf16_substring

# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------


def schedule_notification(notifier, alarm_id: int, note_id: str, todo_due: int, title: str, body: str) -> dict:
    """Ask the OS to show a reminder at `todo_due` (epoch ms) for a to-do.

    `notifier.schedule(notification)` receives {id, noteId, date, title ≤128,
    body ≤512}. On desktop the reminder lives only while the app runs, so the
    app schedules it again at start for every alarm still due.

    Basis: lib/services/AlarmService.ts#updateNoteNotification, #updateAllNotifications;
    lib/models/Alarm.ts#makeNotification; lib/services/AlarmServiceDriverNode.ts.
    """
    notification = make_notification(alarm_id, note_id, todo_due, title, body)
    notifier.schedule(notification)
    return notification


def clear_notification(notifier, alarm_id: int) -> None:
    """Cancel the OS reminder of an alarm that is being deleted.

    Basis: lib/services/AlarmService.ts#updateNoteNotification, #garbageCollect.
    """
    notifier.clear(alarm_id)


# ---------------------------------------------------------------------------
# Geolocation
# ---------------------------------------------------------------------------

_geo_cache = {"timestamp": 0, "geo": None}


def current_position(locator, now_ms: int = None):
    """Device position for a note's latitude/longitude/altitude, or None when unavailable.

    `locator()` returns {"latitude", "longitude", "altitude"} or raises. A
    result is reused for 10 minutes. The app asks only when `trackLocation`
    is on, for a provisional (newly created) note.

    Basis: lib/models/Note.ts#updateGeolocation; lib/components/shared/note-screen-shared.ts#saveNoteButton_press;
    app-desktop/gui/WindowCommandsAndDialogs/commands/newNote.ts.
    """
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    if _geo_cache["geo"] and _geo_cache["timestamp"] + 10 * 60 * 1000 > now_ms:
        return dict(_geo_cache["geo"])
    try:
        geo = locator()
    except Exception:
        return None
    if not geo:
        return None
    _geo_cache["timestamp"] = now_ms
    _geo_cache["geo"] = dict(geo)
    return dict(geo)


def stored_coordinates(geo: dict) -> dict:
    """Coordinates as notes hold them after loading: text with 8 decimals (altitude 4).

    Basis: lib/models/Note.ts#filter.
    """
    return {
        "latitude": "%.8f" % float(geo.get("latitude") or 0),
        "longitude": "%.8f" % float(geo.get("longitude") or 0),
        "altitude": "%.4f" % float(geo.get("altitude") or 0),
    }


# ---------------------------------------------------------------------------
# Keychain
# ---------------------------------------------------------------------------


def keychain_set(keychain, key: str, value_as_string: str) -> bool:
    """Store a secure setting in the OS keychain as `setting.<key>`; False when the keychain refused.

    When it returns False the app keeps the value in the `settings` table instead.

    Basis: lib/models/Setting.ts#getFileValuesAndDbUpdateQueries; lib/services/keychain/KeychainService.ts.
    """
    try:
        return bool(keychain.set_password(f"setting.{key}", value_as_string))
    except Exception:
        return False


def keychain_get(keychain, key: str):
    """Secure setting from the OS keychain, or None. Basis: lib/models/Setting.ts#load, #loadOne"""
    return keychain.password(f"setting.{key}")


def keychain_delete(keychain, key: str) -> None:
    """Basis: lib/models/Setting.ts#deleteKeychainPasswords"""
    keychain.delete_password(f"setting.{key}")


# ---------------------------------------------------------------------------
# AI providers
# ---------------------------------------------------------------------------


def embed_chunks(provider, chunks: list) -> list:
    """Vectors for note chunks from the active embedding provider (one per chunk, same dimension).

    Raises when the provider returns a different number of vectors or mixed
    dimensions, as the app does before storing anything.

    Basis: lib/services/ai/EmbeddingIndexer.ts#indexNote; lib/models/NoteEmbedding.ts#saveChunks.
    """
    vectors = provider.embed(chunks)
    if len(vectors) != len(chunks):
        raise ValueError(f"Provider returned {len(vectors)} vectors for {len(chunks)} chunks")
    if vectors:
        dim = len(vectors[0])
        for v in vectors:
            if len(v) != dim:
                raise ValueError(f"All vectors for a note must have the same dimension. Got {len(v)}, expected {dim}")
    return vectors


def chat_reply(provider, turns: list, tools: list) -> dict:
    """Assistant reply from the configured chat provider (Joplin Cloud, OpenAI-compatible or Anthropic).

    `turns` are the conversation's raw chat turns; `tools` are the tool
    definitions enabled by the `ai.tool.<id>.enabled` settings. Returns the
    provider's message (text and tool calls) and token usage, which the app
    adds to `ai.usage.inputTokens` / `ai.usage.outputTokens`.

    Basis: lib/services/ai/AiService.ts; lib/services/ai/noteChat.ts; lib/services/ai/tools/utils/settings.ts#isToolEnabled.
    """
    return provider.chat(turns, tools)


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------


def ocr_recognize(engine, language: str, file_bytes: bytes, mime: str, max_text_size: int = None) -> dict:
    """OCR result for an attachment: {ocr_status 2, ocr_text, ocr_details} or {ocr_status 3, ocr_error}.

    `engine.recognize(language, file_bytes, mime)` returns {"text", "details"}
    or raises; language comes from the app locale. The app runs it only when
    `ocr.enabled`, for supported image/PDF mimes, downloaded and unencrypted
    attachments.

    Basis: lib/services/ocr/OcrService.ts#recognize, #processResources.
    """
    try:
        result = engine.recognize(language, file_bytes, mime)
    except Exception as error:
        return {"ocr_status": 3, "ocr_text": "", "ocr_details": "", "ocr_error": str(error) or "Unknown error"}
    text = result.get("text", "")
    if max_text_size is not None:
        text = utf16_substring(text, 0, max_text_size)
    return {"ocr_status": 2, "ocr_text": text, "ocr_details": result.get("details", ""), "ocr_error": ""}


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

IMAGE_MAX_DIMENSION = 1920
"""Basis: lib/models/Resource.ts#IMAGE_MAX_DIMENSION"""


def resize_image_if_needed(image_tool, content: bytes, mime: str, mode: str, ask_user=None):
    """Bytes stored for a new jpeg/png attachment, or None when the user cancels.

    Only image/jpeg, image/jpg and image/png larger than 1920 px on a side
    are concerned. mode 'alwaysAsk' asks (yes → resize, no → keep,
    cancel → None), 'alwaysResize' resizes, 'neverResize' keeps. The REST
    API passes 'never' and always keeps. Resizing keeps the aspect ratio with
    the longer side at 1920 px. `image_tool.size(content)` → (w, h);
    `image_tool.resize(content, w, h, mime)` → bytes.

    Basis: lib/shim-init-node.ts#handleResizeImage_, #createResourceFromPath (setting `imageResizing`).
    """
    if mime not in ("image/jpeg", "image/jpg", "image/png") or mode == "never":
        return content
    w, h = image_tool.size(content)
    if w <= IMAGE_MAX_DIMENSION and h <= IMAGE_MAX_DIMENSION:
        return content
    if mode == "alwaysAsk":
        answer = ask_user(w, h, IMAGE_MAX_DIMENSION) if ask_user else "no"
        if answer == "cancel":
            return None
        if answer != "yes":
            return content
    elif mode != "alwaysResize":
        return content
    if w > h:
        nw, nh = IMAGE_MAX_DIMENSION, h * IMAGE_MAX_DIMENSION / w
    else:
        nw, nh = w * IMAGE_MAX_DIMENSION / h, IMAGE_MAX_DIMENSION
    return image_tool.resize(content, nw, nh, mime)


def detect_file_type(sniffer, content: bytes):
    """(mime, extension) guessed from file content when the file name gives no known mime, else None.

    Basis: lib/shim-init-node.ts#createResourceFromPath (fileTypeFromFile).
    """
    return sniffer(content)
