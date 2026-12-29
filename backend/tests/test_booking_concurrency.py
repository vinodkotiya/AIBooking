"""Property test: concurrent overlapping requests create at most one booking.

Feature: multi-tenant-booking-mvp, Property 10: Concurrent overlapping requests create at most one booking
**Validates: Requirements 6.5, 2.1, 2.2, 8.1, 8.2**

The scenario runs through POST /api/public/tenants/{slug}/bookings with asyncio.gather
against Fake_Containers (whose operations yield to the event loop, so concurrent
requests interleave) and the claim-document scheme.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import httpx
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from fastapi import FastAPI

from app.routers.public import router
from app.ratelimit import rate_limit
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service, seed_tenant

SLUG = "acme"
DATE = "2035-06-12"
TAG = "Feature: multi-tenant-booking-mvp, Property 10: Concurrent overlapping requests create at most one booking"

# Start offsets in minutes after 09:00, on the 15-minute slot grid. All fall inside
# a single two-hour span so that many generated requests overlap.
scenario_st = st.fixed_dictionaries(
    {
        "buffer": st.sampled_from([0, 5, 15, 30]),
        "use_provider": st.booleans(),
        "requests": st.lists(
            st.tuples(
                st.integers(min_value=0, max_value=8).map(lambda i: i * 15),
                st.sampled_from([15, 30, 45, 60]),
            ),
            min_size=2,
            max_size=6,
        ),
    }
)


async def _run_scenario(p: dict) -> None:
    repos = make_repos()
    weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]
    tenant_id = await seed_tenant(repos, SLUG, name="Acme")
    provider_id = None
    if p["use_provider"]:
        provider_id = await seed_provider(repos, tenant_id, name="Pat", weekly_hours=weekly)
    service_id = await seed_service(
        repos,
        tenant_id,
        name="Svc",
        description="d",
        durations=[15, 30, 45, 60],
        buffer_minutes=p["buffer"],
        session_type="in_person",
        meeting_link=None,
        location="Room 1",
        provider_id=provider_id,
        # With a provider, hours come from the provider (service defines none).
        weekly_hours=[] if provider_id else weekly,
    )

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[rate_limit] = lambda: None

    base = datetime.fromisoformat(f"{DATE}T09:00:00+00:00")

    def body(offset: int, duration: int, i: int) -> dict:
        return {
            "service_id": str(service_id),
            "start_datetime": (base + timedelta(minutes=offset)).isoformat(),
            "duration": duration,
            "customer_name": f"Customer {i}",
            "customer_email": f"c{i}@example.com",
            "customer_phone": "555-0100",
        }

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        responses = await asyncio.gather(
            *(
                client.post(f"/api/public/tenants/{SLUG}/bookings", json=body(o, d, i))
                for i, (o, d) in enumerate(p["requests"])
            )
        )

    codes = [r.status_code for r in responses]
    assert all(c in (201, 409) for c in codes), codes

    from app.tenancy.repository import Cond

    stored = await repos.scoped("bookings", tenant_id).list(
        [Cond("status", "IN", ["confirmed", "pending"])]
    )
    resource = provider_id or service_id
    assert all(b["resource_id"] == resource for b in stored)

    # Property: no two stored live bookings on the resource overlap (buffer included),
    # so each overlapping group holds at most one booking.
    for i, a in enumerate(stored):
        for b in stored[i + 1:]:
            overlap = (
                a["start_datetime"] < b["buffer_end_datetime"]
                and b["start_datetime"] < a["buffer_end_datetime"]
            )
            assert not overlap, (a, b)

    # Every 201 response corresponds to a stored booking.
    created = {r.json()["id"] for r in responses if r.status_code == 201}
    assert created <= {str(b["_id"]) for b in stored}
    # Requests that all overlap each other can yield at most one success.
    if all(
        o1 < o2 + d2 + p["buffer"] and o2 < o1 + d1 + p["buffer"]
        for i, (o1, d1) in enumerate(p["requests"])
        for (o2, d2) in p["requests"][i + 1:]
    ):
        assert len(created) <= 1, codes


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(p=scenario_st)
def test_property_10_concurrent_overlapping_bookings(p):
    """Feature: multi-tenant-booking-mvp, Property 10: Concurrent overlapping requests create at most one booking"""
    asyncio.run(_run_scenario(p))
