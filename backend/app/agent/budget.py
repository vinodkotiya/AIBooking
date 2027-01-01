"""Per-business daily token budget for the chat agent (in memory, per process).

Counts the tokens Azure OpenAI reports for each call. A business that reaches its budget gets a
polite "use the booking form" answer until the next UTC day, so a bot cannot run up the bill.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class DailyTokenBudget:
    def __init__(self) -> None:
        self._day = _today()
        self._used: dict[str, int] = {}
        self._lock = threading.Lock()

    def _roll(self) -> None:
        today = _today()
        if today != self._day:
            self._day = today
            self._used.clear()

    def used(self, tenant_id: str) -> int:
        with self._lock:
            self._roll()
            return self._used.get(tenant_id, 0)

    def add(self, tenant_id: str, tokens: int) -> None:
        if tokens <= 0:
            return
        with self._lock:
            self._roll()
            self._used[tenant_id] = self._used.get(tenant_id, 0) + tokens

    def exceeded(self, tenant_id: str, limit: int) -> bool:
        return limit > 0 and self.used(tenant_id) >= limit

    def reset(self) -> None:
        with self._lock:
            self._used.clear()


daily_budget = DailyTokenBudget()
