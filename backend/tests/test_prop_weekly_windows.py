"""Property 6: Weekly window validation.

Feature: provider-services-pricing, Property 6: Weekly window validation
**Validates: Requirements 4.3, 4.4**
"""
from datetime import time

import pytest
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.domain import validation as rules
from app.domain.models import ProviderIn

# Coarse minute grid so that touching / overlapping windows are generated often.
_minute = st.integers(min_value=0, max_value=47).map(lambda i: i * 30)  # 0..1410
_window = st.tuples(st.integers(0, 2), _minute, _minute)


def _t(m: int) -> time:
    return time(m // 60, m % 60)


def _expected_valid(windows) -> bool:
    if any(e <= s for _, s, e in windows):
        return False
    by_day: dict[int, list[tuple[int, int]]] = {}
    for d, s, e in windows:
        by_day.setdefault(d, []).append((s, e))
    for spans in by_day.values():
        for i, (s1, e1) in enumerate(spans):
            for s2, e2 in spans[i + 1:]:
                if s1 < e2 and s2 < e1:  # strict overlap; touching is allowed
                    return False
    return True


# Feature: provider-services-pricing, Property 6: Weekly window validation
@settings(max_examples=300, deadline=None)
@given(st.lists(_window, max_size=6))
def test_weekly_window_validation(windows):
    payload = {
        "name": "P",
        "weekly_hours": [
            {"weekday": d, "start": _t(s).isoformat(), "end": _t(e).isoformat()}
            for d, s, e in windows
        ],
    }
    typed = [(d, _t(s), _t(e)) for d, s, e in windows]
    expected = _expected_valid(windows)

    if expected:
        ProviderIn.model_validate(payload)
        rules.validate_weekly_hours(typed)
    else:
        with pytest.raises(ValidationError):
            ProviderIn.model_validate(payload)
        with pytest.raises(ValueError):
            rules.validate_weekly_hours(typed)


def test_touching_windows_allowed():
    ProviderIn.model_validate(
        {
            "name": "P",
            "weekly_hours": [
                {"weekday": 1, "start": "09:00", "end": "12:00"},
                {"weekday": 1, "start": "12:00", "end": "15:00"},
            ],
        }
    )
