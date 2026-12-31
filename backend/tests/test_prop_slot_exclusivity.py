"""Property 15: Slot exclusivity and release (route level).

Feature: booking-email-order-counter, Property 15: Slot exclusivity and release
**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**
"""
from __future__ import annotations

import asyncio

import pytest
from hypothesis import given, strategies as st

from app.email.sender import set_email_sender
from app.tenancy.repository import Cond
from tests.fakes.fake_email import FakeEmailSender
from tests.test_prop_booking_routes_email_counter import PROFILE, Env

request_st = st.tuples(
    st.integers(0, 8).map(lambda i: i * 15), st.sampled_from([15, 30, 45, 60])
)


async def _live(env: Env):
    return await env.repos.scoped("bookings", env.tenant_id).list(
        [Cond("status", "IN", ["confirmed", "pending"])]
    )


def _no_overlap(live) -> None:
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            assert not (
                a["start_datetime"] < b["buffer_end_datetime"]
                and b["start_datetime"] < a["buffer_end_datetime"]
            ), (a, b)


async def _scenario(buffer, requests, concurrent, booking_type) -> None:
    env = await Env().setup(buffer=buffer, booking_type=booking_type)
    set_email_sender(FakeEmailSender())
    try:
        if concurrent:
            responses = await asyncio.gather(
                *(env.book(o, d, i) for i, (o, d) in enumerate(requests))
            )
        else:
            responses = [await env.book(o, d, i) for i, (o, d) in enumerate(requests)]
        codes = [r.status_code for r in responses]
        assert all(c in (201, 409) for c in codes), codes
        assert codes.count(201) >= 1 or not concurrent
        live = await _live(env)
        assert len(live) == codes.count(201)
        _no_overlap(live)  # at most one booking per overlapping group (buffer included)

        # sequential: the first request always wins
        if not concurrent:
            assert codes[0] == 201
        winner = next(r for r in responses if r.status_code == 201).json()
        o, d = requests[codes.index(201)]

        # pending (or confirmed) keeps the slot: same time is refused
        again = await env.book(o, d, 50)
        assert again.status_code == 409
        if booking_type == "prepay":
            assert winner["status"] == "pending"

        # cancel frees it: slot is bookable exactly once more
        # (cancel the whole live set so the slot is free of other overlaps)
        for b in live:
            c = await env.client.post(f"/api/admin/bookings/{b['_id']}/cancel")
            assert c.status_code == 200
        after = await asyncio.gather(env.book(o, d, 60), env.book(o, d, 61))
        assert sorted(r.status_code for r in after) == [201, 409]
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    buffer=st.sampled_from([0, 5, 15, 30]),
    requests=st.lists(request_st, min_size=2, max_size=5),
    concurrent=st.booleans(),
    booking_type=st.sampled_from(["free", "prepay"]),
)
def test_property_15_slot_exclusivity_and_release(buffer, requests, concurrent, booking_type):
    """Feature: booking-email-order-counter, Property 15: Slot exclusivity and release"""
    asyncio.run(_scenario(buffer, requests, concurrent, booking_type))


# Admin routes used by the scenario need the admin router; Env includes it.


class _Boom(Exception):
    pass


async def _failed_creation(offset, duration, which) -> None:
    env = await Env().setup()
    set_email_sender(FakeEmailSender())
    try:
        bs = env.repos.booking_service
        if which == "booking_write":
            bs.bookings.fail_on("create_item", 1, _Boom("b"))
        else:
            bs.slot_claims.fail_on("create_item", 2, _Boom("c"))
        r = await env.book(offset, duration)
        assert r.status_code == 500
        assert await _live(env) == []
        assert await env.counter() is None
        assert not bs.slot_claims._data.get(str(env.tenant_id))
        ok = await env.book(offset, duration, 1)
        assert ok.status_code == 201
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    offset=st.integers(0, 8).map(lambda i: i * 15),
    duration=st.sampled_from([30, 45, 60]),
    which=st.sampled_from(["booking_write", "claim_write"]),
)
def test_property_15_failed_creation_releases_claims(offset, duration, which):
    """Feature: booking-email-order-counter, Property 15: Slot exclusivity and release"""
    asyncio.run(_failed_creation(offset, duration, which))
