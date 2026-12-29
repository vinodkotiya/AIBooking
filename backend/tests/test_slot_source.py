"""Property 5: slot source falls back from service to provider.

Feature: multi-tenant-booking-mvp, Property 5: Slot source falls back from service to provider

**Validates: Requirements 4.1**
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.domain.slot_loader import slots_for
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

TENANT_ID = ObjectId()
LOCAL_DATE = date(2030, 1, 7)  # a Monday
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
TENANT = {"_id": TENANT_ID, "timezone": "UTC"}


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


@st.composite
def window_lists(draw, min_size=0):
    """Non-overlapping Monday windows on a 15-minute grid, as stored dicts."""
    n = draw(st.integers(min_value=min_size, max_value=3))
    # 2n distinct, sorted grid points guarantee start < end and no overlap.
    points = draw(
        st.lists(
            st.integers(min_value=0, max_value=95),
            min_size=2 * n,
            max_size=2 * n,
            unique=True,
        ).map(sorted)
    )
    return [
        {"weekday": 0, "start": _hhmm(points[2 * i] * 15), "end": _hhmm(points[2 * i + 1] * 15)}
        for i in range(n)
    ]


def _covered(slot: datetime, duration: int, windows: list[dict]) -> bool:
    start = slot.hour * 60 + slot.minute
    end = start + duration
    for w in windows:
        ws = int(w["start"][:2]) * 60 + int(w["start"][3:5])
        we = int(w["end"][:2]) * 60 + int(w["end"][3:5])
        if ws <= start and end <= we:
            return True
    return False


async def _slots(service_hours, provider_hours, with_provider, duration):
    repos = make_repos()
    provider_id = None
    if with_provider:
        provider_id = await seed_provider(repos, TENANT_ID, weekly_hours=provider_hours)
    service_id = await seed_service(
        repos, TENANT_ID, provider_id=provider_id, weekly_hours=service_hours
    )
    service = await repos.scoped("services", TENANT_ID, "service").get(service_id)
    return await slots_for(repos, TENANT, service, LOCAL_DATE, duration, NOW)

durations = st.sampled_from([15, 30, 45, 60])


@settings(max_examples=100, deadline=None)
@given(
    service_hours=window_lists(min_size=1),
    provider_hours=window_lists(),
    other_provider_hours=window_lists(),
    duration=durations,
)
def test_service_hours_take_precedence(
    service_hours, provider_hours, other_provider_hours, duration
):
    """Feature: multi-tenant-booking-mvp, Property 5: Slot source falls back from service to provider"""
    with_p = asyncio.run(_slots(service_hours, provider_hours, True, duration))
    other_p = asyncio.run(_slots(service_hours, other_provider_hours, True, duration))
    no_p = asyncio.run(_slots(service_hours, [], False, duration))
    assert with_p == other_p == no_p
    assert all(_covered(s, duration, service_hours) for s in with_p)


@settings(max_examples=100, deadline=None)
@given(provider_hours=window_lists(), duration=durations)
def test_provider_hours_used_when_service_has_none(provider_hours, duration):
    """Feature: multi-tenant-booking-mvp, Property 5: Slot source falls back from service to provider"""
    got = asyncio.run(_slots([], provider_hours, True, duration))
    expected = asyncio.run(_slots(provider_hours, [], False, duration))
    assert got == expected
    assert all(_covered(s, duration, provider_hours) for s in got)
    if not provider_hours:
        assert got == []


def test_no_service_hours_and_no_provider_yields_no_slots():
    assert asyncio.run(_slots([], [], False, 30)) == []


def test_fallback_example():
    hours = [{"weekday": 0, "start": "09:00:00", "end": "10:00:00"}]
    got = asyncio.run(_slots([], hours, True, 30))
    base = datetime(2030, 1, 7, 9, tzinfo=timezone.utc)
    assert got == [base + timedelta(minutes=m) for m in (0, 15, 30)]
