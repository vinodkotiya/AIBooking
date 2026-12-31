"""Property tests for group_availability.

Feature: booking-cards-availability
"""
from datetime import time

from hypothesis import given, settings, strategies as st

from app.domain.availability import group_availability

SLOTS = st.integers(min_value=0, max_value=95)  # 15-minute grid


def _t(slot: int) -> time:
    return time(slot // 4, (slot % 4) * 15)


def _s(slot: int) -> str:
    return _t(slot).strftime("%H:%M")


@st.composite
def windows(draw):
    a = draw(SLOTS)
    b = draw(st.integers(min_value=a + 1, max_value=96))
    as_str = draw(st.booleans())
    fmt = (lambda x: _s(x) if x < 96 else "23:59") if as_str else (
        lambda x: _t(x) if x < 96 else time(23, 59)
    )
    return {"weekday": draw(st.integers(0, 6)), "start": fmt(a), "end": fmt(b)}


weekly = st.lists(windows(), max_size=30)


def _norm(v):
    return v if isinstance(v, str) else v.strftime("%H:%M")


# Feature: booking-cards-availability, Property 1: Availability grouping is exact and unique
# **Validates: Requirements 1.2, 1.3, 1.4**
@settings(max_examples=100, deadline=None)
@given(weekly)
def test_property_1_grouping_exact_and_unique(entries):
    result = group_availability(entries)
    expected: dict[tuple[str, str], set[int]] = {}
    for e in entries:
        expected.setdefault((_norm(e["start"]), _norm(e["end"])), set()).add(e["weekday"])
    keys = [(g["start"], g["end"]) for g in result]
    assert len(keys) == len(set(keys))
    assert {k: set(g["days"]) for k, g in zip(keys, result)} == expected
    for g in result:
        assert g["days"] == sorted(set(g["days"]))


# Feature: booking-cards-availability, Property 2: Availability groups are ordered
# **Validates: Requirements 1.5**
@settings(max_examples=100, deadline=None)
@given(weekly)
def test_property_2_groups_ordered(entries):
    result = group_availability(entries)
    keys = [(g["days"][0], g["start"]) for g in result]
    assert keys == sorted(keys)
