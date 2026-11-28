"""AI chat history (`chat_conversations`, `chat_messages`) of Joplin v3.7.22."""

import json

from note_text import title_from_body

ROLES = ("user", "assistant", "error", "separator")
"""Basis: lib/models/ChatConversation.ts#ChatHistoryMessage.role"""


def conversation_after_message(conversation, role: str, text: str, created_time: int) -> dict:
    """Conversation row after a message is added, or None when nothing changes.

    `conversation`: existing row {title, created_time, updated_time} or None.
    A new conversation gets title = title_from_body(text) for a user message
    ('' otherwise) and created/updated time = the message time. An existing
    one gets that title only if its title is empty, and its updated_time
    moves to max(updated_time, message time) for user and assistant messages.

    Basis: lib/models/ChatConversation.ts#saveForMessage.
    """
    title = title_from_body(text) if role == "user" else ""
    if conversation is None:
        return {"title": title, "created_time": created_time, "updated_time": created_time}
    bumps = role in ("user", "assistant")
    new_title = conversation["title"] or title
    new_updated = max(conversation["updated_time"], created_time) if bumps else conversation["updated_time"]
    if new_title == conversation["title"] and new_updated == conversation["updated_time"]:
        return None
    return {"title": new_title, "updated_time": new_updated}


def next_position(positions: list) -> int:
    """Position of a new message: one more than the conversation's highest, 0 for the first.

    Basis: lib/models/ChatMessage.ts#nextPosition.
    """
    return 0 if not positions else max(positions) + 1


def raw_with_tool_result(raw: str, tool_call: dict):
    """New `raw` of the assistant message that made a tool call, with the tool result appended, or None.

    `raw` is the JSON list of chat turns; the target is the message whose
    turns include an assistant turn with a tool call of the same callId.

    Basis: lib/models/ChatConversation.ts#addToolResult.
    """
    turns = json.loads(raw)
    is_target = any(
        t.get("role") == "assistant" and any(c.get("callId") == tool_call.get("toolCallId") for c in (t.get("toolCalls") or []))
        for t in turns
    )
    if not is_target:
        return None
    turns.append(tool_call)
    return json.dumps(turns, ensure_ascii=False, separators=(",", ":"))
