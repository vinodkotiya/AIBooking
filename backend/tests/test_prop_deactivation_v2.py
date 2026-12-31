"""Property 17: deactivation preserves bookings and reactivation round trips.

Feature: provider-services-pricing, Property 17: Deactivation preserves bookings and reactivation round trips
**Validates: Requirements 6.1, 6.2, 6.3, 6.6, 6.7**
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
from app.ratelimit import default_limiter
from app.routers.admin_providers import router as providers_router
from app.routers.admin_services import router as services_router
from app.routers.public import router as public_router
from app.tenancy.repository import Cond
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

BASE = datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc)

booking_st = st.fixed_dictionaries(
    {
        "status": st.sampled_from(["confirmed", "pending", "cancelled"]),
        "offset_min": st.integers(min_value=0, max_value=60 * 24 * 30),
    }
)
# Each provider: (active, [(service_active, [bookings])])
spec_st = st.lists(
    st.tuples(
        st.booleans(),
        st.lists(st.tuples(st.booleans(), st.lists(booking_st, max_size=2)), max_size=3),
    ),
    min_size=1,
    max_size=4,
)


def _public_state(c, pids):
    provs = c.get("/api/public/tenants/acme/providers").json()
    out = {"providers": provs}
    for pid in pids:
        r = c.get(f"/api/public/tenants/acme/providers/{pid}/services")
        out[str(pid)] = (r.status_code, r.json())
    return out


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(spec=spec_st, data=st.data())
def test_property_17_deactivation_preserves_bookings_and_reactivation_round_trips(spec, data):
    """Feature: provider-services-pricing, Property 17: Deactivation preserves bookings and reactivation round trips"""
    default_limiter.reset()
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme")
        out = []
        for n, (pa, svcs) in enumerate(spec):
            pid = await seed_provider(repos, tid, name=f"p{n}", active=pa, schema_version=2)
            sids = []
            for i, (sa, bks) in enumerate(svcs):
                sid = await seed_service(
                    repos, tid, name=f"s{n}-{i}", provider_id=pid, active=sa, schema_version=2,
                    durations=None, price=None,
                    duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
                )
                for b in bks:
                    start = BASE + timedelta(minutes=b["offset_min"])
                    await seed_booking(
                        repos, tid, sid, pid, start, start + timedelta(minutes=30),
                        status=b["status"], provider_id=pid, schema_version=2,
                    )
                sids.append(sid)
            out.append((pid, sids))
        return tid, out

    tid, seeded = asyncio.run(seed())

    app = FastAPI()
    app.include_router(providers_router)
    app.include_router(services_router)
    app.include_router(public_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    c = TestClient(app)

    async def snap():
        return sorted(await repos.scoped("bookings", tid).list([]), key=lambda d: d["_id"])

    before = asyncio.run(snap())
    pids = [p for p, _ in seeded]

    # Service deactivation: succeeds, bookings unchanged, admin GET still works.
    all_sids = [s for _, ss in seeded for s in ss]
    if all_sids:
        sid = data.draw(st.sampled_from(all_sids))
        r = c.post(f"/api/admin/services/{sid}/deactivate")
        assert r.status_code == 200 and r.json()["active"] is False
        assert asyncio.run(snap()) == before
        assert c.get(f"/api/admin/services/{sid}").status_code == 200
        assert c.post(f"/api/admin/services/{sid}/activate").json()["active"] is True

    # Provider deactivation: succeeds, bookings unchanged, admin GET still works.
    target = data.draw(st.sampled_from(pids))
    assert c.post(f"/api/admin/providers/{target}/activate").json()["active"] is True
    state0 = _public_state(c, pids)
    r = c.post(f"/api/admin/providers/{target}/deactivate")
    assert r.status_code == 200 and r.json()["active"] is False
    assert asyncio.run(snap()) == before
    assert c.get(f"/api/admin/providers/{target}").status_code == 200
    assert str(target) not in {p["id"] for p in c.get("/api/public/tenants/acme/providers").json()}

    # Reactivation restores the original public lists exactly.
    r = c.post(f"/api/admin/providers/{target}/activate")
    assert r.status_code == 200 and r.json()["active"] is True
    assert _public_state(c, pids) == state0
    assert asyncio.run(snap()) == before

