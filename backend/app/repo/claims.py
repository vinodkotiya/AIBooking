"""Slot claim cell arithmetic (15-minute UTC cells)."""
from __future__ import annotations

import math
from datetime import datetime, timezone

CELL_MIN = 15


def _epoch_minutes(dt: datetime) -> float:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp() / 60.0


def claim_cells(start_utc: datetime, buffer_end_utc: datetime) -> range:
    """Every 15-minute cell touched by [start, buffer_end); always at least one cell."""
    s = math.floor(_epoch_minutes(start_utc) / CELL_MIN)
    e = math.ceil(_epoch_minutes(buffer_end_utc) / CELL_MIN)
    return range(s, max(e, s + 1))


def claim_id(resource_id, cell: int) -> str:
    return f"{resource_id}:{cell}"
