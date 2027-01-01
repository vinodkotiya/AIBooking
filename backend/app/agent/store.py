"""In-memory conversation state, bound to a tenant.

Per process and lost on restart; a client may also send `history` to continue elsewhere.
Swap for Cosmos DB if conversations must survive restarts or scale-out.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

TTL_SECONDS = 3600.0
MAX_CONVERSATIONS = 2000
MAX_MESSAGES = 24


@dataclass
class Conversation:
    tenant_id: str
    messages: list[dict] = field(default_factory=list)
    tokens: int = 0  # model tokens used so far
    turns: int = 0  # customer messages so far
    touched: float = field(default_factory=time.monotonic)


def trim(messages: list[dict]) -> list[dict]:
    """Keep the last MAX_MESSAGES, starting at a user turn so tool calls keep their results."""
    if len(messages) <= MAX_MESSAGES:
        return messages
    tail = messages[-MAX_MESSAGES:]
    for i, m in enumerate(tail):
        if m.get("role") == "user":
            return tail[i:]
    return []


class ConversationStore:
    def __init__(self, ttl: float = TTL_SECONDS, capacity: int = MAX_CONVERSATIONS) -> None:
        self._ttl = ttl
        self._cap = capacity
        self._items: dict[str, Conversation] = {}
        self._lock = threading.Lock()

    def new_id(self) -> str:
        return secrets.token_urlsafe(16)

    def get(self, conv_id: str | None, tenant_id: str) -> list[dict] | None:
        """Messages of a live conversation of this tenant, else None."""
        conv = self.get_conversation(conv_id, tenant_id)
        return None if conv is None else list(conv.messages)

    def get_conversation(self, conv_id: str | None, tenant_id: str) -> Conversation | None:
        if not conv_id:
            return None
        now = time.monotonic()
        with self._lock:
            conv = self._items.get(conv_id)
            if conv is None:
                return None
            if now - conv.touched > self._ttl:
                del self._items[conv_id]
                return None
            if conv.tenant_id != tenant_id:
                return None
            return Conversation(conv.tenant_id, list(conv.messages), conv.tokens, conv.turns, conv.touched)

    def put(
        self, conv_id: str, tenant_id: str, messages: list[dict], tokens: int = 0, turns: int = 0
    ) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._items) >= self._cap and conv_id not in self._items:
                for k in [k for k, v in self._items.items() if now - v.touched > self._ttl]:
                    del self._items[k]
                while len(self._items) >= self._cap:
                    del self._items[min(self._items, key=lambda k: self._items[k].touched)]
            self._items[conv_id] = Conversation(tenant_id, trim(messages), tokens, turns, now)


store = ConversationStore()
