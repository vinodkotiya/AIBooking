"""Property 11: Slots ignore other providers.

**Validates: Requirements 9.4**
"""
import asyncio
from datetime import date, datetime, time, timedelta, timezone

from bson import ObjectId
from hypothesis import given, strategies as st

from app.domain.slot_loader import slots_for
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_booking, seed_provider, seed_tenant

DAY = date(2030, 1, 7)  # Monday
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
MIDNIGHT = datetime(2030, 1, 7, tzinfo=timezone.utc)

_minutes = st.integers(0, 23 * 60)


@st.composite
def _weekly(draw):
    out = []
    for _ in range(draw(st.integers(0, 3))):
        s = draw(st.integers(0, 22 * 60))
        e = draw(st.integers(s + 30, min(s + 600, 24 * 60 - 1)))
        out.append({
            "weekday": draw(st.sampled_from([0, 0, 1])),
            "start": time(s // 60, s % 60).isoformat(timespec="minutes"),
            "end": time(e // 60, e % 60).isoformat(timespec="minutes"),
        })
    return out


_span = st.tuples(_minutes, st.integers(15, 180))
_spans = st.lists(_span, max_size=4)
_status = st.sampled_from(["confirmed", "pending", "cancelled"])
_b_bookings = st.lists(st.tuples(_span, _status), max_size=4)
_b_blocks = st.lists(st.tuples(_span, st.sampled_from(["blocked", "available"])), max_size=4)


def _t(minutes: int) -> str:
    minutes = min(minutes, 24 * 60 - 1)
    return time(minutes // 60, minutes % 60).isoformat(timespec="minutes")


async def _seed_a(repos, tid, a_id, svc, a_bookings, a_blocks):
    for (s, d) in a_bookings:
        start = MIDNIGHT + timedelta(minutes=s)
        await seed_booking(repos, tid, svc, a_id, start, start + timedelta(minutes=d),
                           provider_id=a_id)
    for (s, d) in a_blocks:
        await seed_availability(repos, tid, provider_id=a_id, date=DAY.isoformat(),
                                start_time=_t(s), end_time=_t(s + d), type="blocked")


async def _run(a_weekly, a_buffer, duration, a_bookings, a_blocks, b_weekly, b_bookings, b_blocks):
    repos = make_repos()
    tid = await seed_tenant(repos, "t1")
    tenant = {"_id": tid, "timezone": "UTC"}
    svc = ObjectId()

    a_id = await seed_provider(repos, tid, name="A", weekly_hours=a_weekly,
                               buffer_minutes=a_buffer)
    provider_a = {"_id": a_id, "weekly_hours": a_weekly, "buffer_minutes": a_buffer}
    await _seed_a(repos, tid, a_id, svc, a_bookings, a_blocks)

    # Baseline: provider B exists but has no bookings/blocks and no hours.
    b_id = await seed_provider(repos, tid, name="B", weekly_hours=[])
    baseline = await slots_for(repos, tenant, provider_a, DAY, duration, NOW)

    # Vary B: weekly hours, bookings, blocked/available entries.
    for ((s, d), status) in b_bookings:
        start = MIDNIGHT + timedelta(minutes=s)
        await seed_booking(repos, tid, svc, b_id, start, start + timedelta(minutes=d),
                           provider_id=b_id, status=status)
    for ((s, d), typ) in b_blocks:
        await seed_availability(repos, tid, provider_id=b_id, date=DAY.isoformat(),
                                start_time=_t(s), end_time=_t(s + d), type=typ)
    provider_b = {"_id": b_id, "weekly_hours": b_weekly, "buffer_minutes": 0}
    await slots_for(repos, tenant, provider_b, DAY, duration, NOW)

    after = await slots_for(repos, tenant, provider_a, DAY, duration, NOW)
    assert after == baseline


@given(
    a_weekly=_weekly(),
    a_buffer=st.sampled_from([0, 5, 15]),
    duration=st.sampled_from([15, 30, 60]),
    a_bookings=_spans,
    a_blocks=_spans,
    b_weekly=_weekly(),
    b_bookings=_b_bookings,
    b_blocks=_b_blocks,
)
def test_slots_ignore_other_providers(a_weekly, a_buffer, duration, a_bookings, a_blocks,
                                      b_weekly, b_bookings, b_blocks):
    """Feature: provider-services-pricing, Property 11: Slots ignore other providers"""
    asyncio.run(_run(a_weekly, a_buffer, duration, a_bookings, a_blocks,
                     b_weekly, b_bookings, b_blocks))
