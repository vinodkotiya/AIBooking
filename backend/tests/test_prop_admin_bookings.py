"""Property test: admin bookings listing.

Feature: provider-services-pricing, Property 18: Admin bookings listing

**Validates: Requirements 13.2, 13.3**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

TENANT = ObjectId()
START = datetime(2030, 1, 7, 0, 0, tzinfo=timezone.utc)

# provider index (0..2 existing, 3 = missing), service flavour (active/inactive/missing)
booking_spec = st.fixed_dictionaries({
    "provider": st.integers(0, 3),
    "service": st.sampled_from(["active", "inactive", "missing"]),
    "duration": st.sampled_from([15, 30, 45, 60]),
    "price": st.integers(0, 100000).map(lambda c: Decimal(c) / 100),
    "currency": st.sampled_from(["CAD", "USD"]),
})
scenario = st.fixed_dictionaries({
    "provider_active": st.lists(st.booleans(), min_size=3, max_size=3),
    "bookings": st.lists(booking_spec, min_size=1, max_size=8),
})


@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(scenario)
def test_admin_bookings_listing(sc):
    """Feature: provider-services-pricing, Property 18: Admin bookings listing"""
    repos = make_repos()

    async def seed():
        await seed_tenant(repos, "t", "UTC", tenant_id=TENANT, name="T")
        pids = [
            await seed_provider(repos, TENANT, name=f"Prov{i}", active=a)
            for i, a in enumerate(sc["provider_active"])
        ]
        pids.append(ObjectId())  # missing provider
        names = {pids[i]: f"Prov{i}" for i in range(3)}
        expected = {}
        for n, b in enumerate(sc["bookings"]):
            pid = pids[b["provider"]]
            if b["service"] == "missing":
                sid, sname, btype = ObjectId(), None, None
            else:
                sname = f"Svc{n}"
                btype = "prepay" if n % 2 else "pay_later"
                owner = pid if b["provider"] < 3 else pids[0]
                sid = await seed_service(
                    repos, TENANT, name=sname, provider_id=owner,
                    active=b["service"] == "active", booking_type=btype)
            start = START + timedelta(hours=n)
            bid = await seed_booking(
                repos, TENANT, sid, pid, start, start + timedelta(minutes=b["duration"]),
                provider_id=pid, duration_minutes=b["duration"], price=b["price"],
                currency=b["currency"])
            expected[str(bid)] = (pid, names.get(pid), sname, b)
        return pids, expected

    pids, expected = asyncio.run(seed())

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    rows = client.get("/api/admin/bookings").json()["bookings"]
    assert {r["id"] for r in rows} == set(expected)
    for r in rows:
        pid, pname, sname, b = expected[r["id"]]
        assert r["provider_id"] == str(pid)
        assert r["provider_name"] == pname
        assert r["service_name"] == sname
        assert r["duration_minutes"] == b["duration"]
        assert Decimal(r["price"]) == b["price"]
        assert r["currency"] == b["currency"]

    for pid in pids:
        got = client.get(f"/api/admin/bookings?provider_id={pid}").json()["bookings"]
        want = {k for k, v in expected.items() if v[0] == pid}
        assert {r["id"] for r in got} == want
        assert len(got) == len(want)
