"""Property 15: Provider exclusivity.

Feature: provider-services-pricing, Property 15: Provider exclusivity
**Validates: Requirements 10.4, 10.5, 10.6**

(a) booking_service layer, concurrent create_booking via asyncio.gather.
(b) sequential POST /bookings through routers/public.py.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.ratelimit import default_limiter
from app.repo.booking_service import BookingService, SlotTaken
from app.routers.public import router
from tests.conftest import make_repos
from tests.fakes.fake_container import make_fake_container
from tests.seed import seed_provider, seed_service_v2, seed_tenant

TAG = "Feature: provider-services-pricing, Property 15: Provider exclusivity"
BASE = datetime(2035, 6, 12, 9, 0, tzinfo=timezone.utc)
NOW = datetime(2035, 1, 1, tzinfo=timezone.utc)
API = "/api/public/tenants/acme/bookings"

offset_st = st.integers(0, 8).map(lambda i: i * 15)
duration_st = st.sampled_from([15, 30, 45, 60])
buffer_st = st.sampled_from([0, 5, 15, 30])


def _overlap(o1, d1, o2, d2, buf):
    return o1 < o2 + d2 + buf and o2 < o1 + d1 + buf


# ---------------------------------------------------------------- (a) service layer
def _doc(tid, rid, start, end, buf_end):
    return {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "provider_id": rid, "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": end, "buffer_end_datetime": buf_end,
        "status": "confirmed", "created_at": NOW,
    }


async def _service_layer(o1, d1, o2, d2, buf, same_provider):
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    svc = BookingService(bookings, claims)
    tid = ObjectId()
    p1 = ObjectId()
    p2 = p1 if same_provider else ObjectId()
    reqs = []
    for pid, o, d in ((p1, o1, d1), (p2, o2, d2)):
        s = BASE + timedelta(minutes=o)
        e = s + timedelta(minutes=d)
        b = e + timedelta(minutes=buf)
        reqs.append((pid, s, b, _doc(tid, pid, s, e, b)))
    res = await asyncio.gather(
        *[svc.create_booking(tid, pid, d, s, b, NOW) for pid, s, b, d in reqs],
        return_exceptions=True,
    )
    stored = bookings._data.get(str(tid), {})
    if same_provider and _overlap(o1, d1, o2, d2, buf):
        failed = [r for r in res if isinstance(r, Exception)]
        assert len(failed) == 1 and isinstance(failed[0], SlotTaken), res
        assert len(stored) == 1
    else:
        assert not any(isinstance(r, Exception) for r in res), res
        assert len(stored) == 2


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(o1=offset_st, d1=duration_st, o2=offset_st, d2=duration_st, buf=buffer_st)
def test_property_15a_same_provider_service_layer(o1, d1, o2, d2, buf):
    """Feature: provider-services-pricing, Property 15: Provider exclusivity"""
    asyncio.run(_service_layer(o1, d1, o2, d2, buf, True))


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(o=offset_st, d1=duration_st, d2=duration_st, buf=buffer_st)
def test_property_15a_different_providers_service_layer(o, d1, d2, buf):
    """Feature: provider-services-pricing, Property 15: Provider exclusivity"""
    asyncio.run(_service_layer(o, d1, o, d2, buf, False))


# ---------------------------------------------------------------- (b) HTTP layer
class _ResetClient(TestClient):
    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _body(pid, sid, offset, duration, i):
    return {
        "provider_id": str(pid),
        "service_id": str(sid),
        "start_datetime": (BASE + timedelta(minutes=offset)).isoformat(),
        "duration": duration,
        "customer_name": f"Cust {i}",
        "customer_email": f"c{i}@example.com",
        "customer_phone": "5551234",
    }


async def _seed_http(repos, buf, n_providers, services_per_provider):
    tid = await seed_tenant(repos, "acme", tz="UTC")
    weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]
    out = []
    for n in range(n_providers):
        pid = await seed_provider(
            repos, tid, name=f"p{n}", weekly_hours=weekly, buffer_minutes=buf
        )
        sids = [
            await seed_service_v2(
                repos, tid, pid, name=f"s{n}-{i}", description="d",
                session_type="in_person", meeting_link=None, location="Room",
            )
            for i in range(services_per_provider)
        ]
        out.append((pid, sids))
    return tid, out


def _client(repos):
    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app)


async def _count(repos, tid):
    from app.tenancy.repository import Cond

    return len(
        await repos.scoped("bookings", tid).list([Cond("status", "IN", ["confirmed", "pending"])])
    )


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(o1=offset_st, d1=duration_st, o2=offset_st, d2=duration_st, buf=buffer_st)
def test_property_15b_same_provider_two_services_http(o1, d1, o2, d2, buf):
    """Feature: provider-services-pricing, Property 15: Provider exclusivity"""
    repos = make_repos()
    tid, provs = asyncio.run(_seed_http(repos, buf, 1, 2))
    pid, (s1, s2) = provs[0]
    c = _client(repos)
    r1 = c.post(API, json=_body(pid, s1, o1, d1, 1))
    assert r1.status_code == 201, r1.text
    r2 = c.post(API, json=_body(pid, s2, o2, d2, 2))
    if _overlap(o1, d1, o2, d2, buf):
        assert r2.status_code == 409, r2.text
        assert asyncio.run(_count(repos, tid)) == 1
    else:
        assert r2.status_code == 201, r2.text
        assert asyncio.run(_count(repos, tid)) == 2


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(o=offset_st, d1=duration_st, d2=duration_st, buf=buffer_st)
def test_property_15b_different_providers_http(o, d1, d2, buf):
    """Feature: provider-services-pricing, Property 15: Provider exclusivity"""
    repos = make_repos()
    tid, provs = asyncio.run(_seed_http(repos, buf, 2, 1))
    c = _client(repos)
    for i, ((pid, (sid,)), d) in enumerate(zip(provs, (d1, d2))):
        r = c.post(API, json=_body(pid, sid, o, d, i))
        assert r.status_code == 201, r.text
    assert asyncio.run(_count(repos, tid)) == 2
