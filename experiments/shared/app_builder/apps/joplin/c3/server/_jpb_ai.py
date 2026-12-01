"""What the AI bodies (`ai_complete`, `index_note`, `semantic_search`) share: the settings and the key, the request the
app would send to the provider of `ai.provider`, and the one place that sends it (`send`).

The sandbox the port runs in has no outside network, so `send` never reaches a provider: it raises Unreachable, whose
text names the request it would have sent (the address, the model and the body, without the key). The bodies write that
text as the row's error, the way the entry says for a provider that fails. A deployment with a provider replaces `send`.
"""
from __future__ import annotations

import json
import math
from typing import Any

DEFAULT_ENDPOINTS = {"openai": "https://api.openai.com", "anthropic": "https://api.anthropic.com",
                     "ollama": "http://localhost:11434"}
HIGHEST_TEMPERATURE = {"openai": 2.0, "anthropic": 1.0, "ollama": 2.0}


class Unreachable(Exception):
    """The provider could not be asked."""


def setting(db: Any, key: str, default: str = "") -> str:
    rows = db.query(f'SELECT value FROM {db.base}.settings WHERE "key" = %s', [key])
    return default if not rows or rows[0]["value"] is None else str(rows[0]["value"])


def config(db: Any) -> dict[str, Any]:
    provider = setting(db, "ai.provider", "openai") or "openai"
    return {"enabled": setting(db, "ai.enabled", "0") == "1", "provider": provider,
            "endpoint": (setting(db, "ai.endpoint") or DEFAULT_ENDPOINTS.get(provider, "")).rstrip("/"),
            "chat_model": setting(db, "ai.chatModel"), "embedding_model": setting(db, "ai.embeddingModel")}


def api_key(db: Any) -> str | None:
    """The key kept in the profile (profile_value of the keychain item `ai.apiKey`). A key in the device's password
    store is not reachable from the server."""
    rows = db.query(f'SELECT stored_in, profile_value, value FROM {db.base}.keychain_items WHERE "key" = %s',
                    ["ai.apiKey"])
    value = rows[0]["profile_value"] if rows else None
    if rows and not value and rows[0].get("stored_in") is None:  # the device has not moved it yet: the row's own copy
        value = rows[0].get("value")
    return str(value) if value else None


def needs_key(cfg: dict[str, Any]) -> bool:
    return cfg["provider"] != "ollama"  # a local Ollama server takes no key


def chat_request(cfg: dict[str, Any], system: str | None, prompt: str, max_tokens: int | None,
                 temperature: float | None) -> dict[str, Any]:
    provider = cfg["provider"]
    body: dict[str, Any] = {}
    if cfg["chat_model"]:
        body["model"] = cfg["chat_model"]
    if provider == "anthropic":
        url = cfg["endpoint"] + "/v1/messages"
        if system:
            body["system"] = system
        body["messages"] = [{"role": "user", "content": prompt}]
    else:
        url = cfg["endpoint"] + ("/api/chat" if provider == "ollama" else "/v1/chat/completions")
        body["messages"] = ([{"role": "system", "content": system}] if system else []) + \
                           [{"role": "user", "content": prompt}]
    if max_tokens is not None:
        body["num_predict" if provider == "ollama" else "max_tokens"] = int(max_tokens)
    if temperature is not None:
        top = HIGHEST_TEMPERATURE.get(provider, 2.0)
        t = min(float(temperature), top)
        if provider == "ollama":
            body["options"] = {"temperature": t}
        else:
            body["temperature"] = t
    return {"url": url, "body": body}


def embedding_request(cfg: dict[str, Any], texts: list[str]) -> dict[str, Any]:
    provider = cfg["provider"]
    if provider == "anthropic":
        raise Unreachable("The provider anthropic has no embedding API")
    body: dict[str, Any] = {"input": texts}
    if cfg["embedding_model"]:
        body["model"] = cfg["embedding_model"]
    return {"url": cfg["endpoint"] + ("/api/embed" if provider == "ollama" else "/v1/embeddings"), "body": body}


def describe(request: dict[str, Any], limit: int = 700) -> str:
    text = json.dumps(request["body"], ensure_ascii=False)
    if len(text) > limit:
        text = text[:limit] + "..."
    return f"POST {request['url']} {text}"


def send(request: dict[str, Any], key: str | None) -> dict[str, Any]:
    """Ask the provider. No outside network here: always Unreachable."""
    raise Unreachable("The AI provider could not be reached (no outside network). Request: " + describe(request))


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def vector(value: Any) -> list[float]:
    """A stored embedding (a JSON array, or its text) as numbers."""
    if isinstance(value, (str, bytes)):
        value = json.loads(value)
    return [float(x) for x in (value or [])]
