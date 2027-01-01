"""Public catalog v2: tenant, providers, provider services, slots.

Feature: provider-services-pricing, Property 16 (public visibility)
**Validates: Requirements 6.4, 6.5, 7.1, 7.2, 7.3, 7.4, 7.5, 9.7**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers.public import router
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_provider, seed_service, seed_tenant

FORBIDDEN = {
    "buffer_minutes", "weekly_hours", "payment_url", "tenant_id", "schema_version",
    "meeting_link", "location", "kind", "active", "provider_id",
}


def make_client(repos):
    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


async def _svc(repos, tid, pid, **kw):
    fields = dict(
        provider_id=pid, name="S", description="d", image_url=None,
        session_type="in_person", location="Room", meeting_link=None,
        booking_type="prepay", payment_url="https://pay.example/x",
        duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
    )
    fields.update(kw)
    for k in ("durations", "price"):
        fields.setdefault(k, None)
    doc = {k: v for k, v in fields.items() if v is not None or k in ("image_url", "meeting_link")}
    return await seed_service(repos, tid, **doc)


async def _basic(repos):
    tid = await seed_tenant(repos, "acme", tz="UTC")
    pid = await seed_provider(
        repos, tid, name="Dr A", description="x", buffer_minutes=15, active=True,
        weekly_hours=[{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)],
    )
    sid = await _svc(repos, tid, pid)
    return tid, pid, sid


def test_tenant_has_currency_default_cad():
    repos = make_repos()
    asyncio.run(_basic(repos))
    body = make_client(repos).get("/api/public/tenants/acme").json()
    assert body["currency"] == "CAD"
    assert body["theme"] == "neutral"
    assert set(body) == {"name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url"}


def test_provider_and_service_responses_are_allowlisted():
    repos = make_repos()
    _, pid, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    provs = c.get("/api/public/tenants/acme/providers").json()
    assert [p["id"] for p in provs] == [str(pid)]
    assert set(provs[0]) == {"id", "name", "image_url", "description", "availability", "booking_count"}
    svcs = c.get(f"/api/public/tenants/acme/providers/{pid}/services").json()
    assert [s["id"] for s in svcs] == [str(sid)]
    assert set(svcs[0]) == {
        "id", "name", "description", "image_url", "session_type", "booking_type",
        "duration_prices",
    }
    assert svcs[0]["duration_prices"][0]["duration_minutes"] == 30
    assert not FORBIDDEN & set(svcs[0])


def test_old_service_routes_removed():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    assert c.get("/api/public/tenants/acme/services").status_code == 404
    assert c.get(f"/api/public/tenants/acme/services/{sid}").status_code == 404


def test_slots_ok_and_422_and_404():
    repos = make_repos()
    tid, pid, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    base = f"/api/public/tenants/acme/services/{sid}/slots"
    ok = c.get(base, params={"date": "2099-01-05", "duration": 30})
    assert ok.status_code == 200 and ok.json()["slots"]
    assert c.get(base, params={"date": "2099-01-05", "duration": 45}).status_code == 422
    assert c.get(
        "/api/public/tenants/acme/services/bad/slots",
        params={"date": "2099-01-05", "duration": 30},
    ).status_code == 404
    assert c.get(
        "/api/public/tenants/nope/services/x/slots",
        params={"date": "2099-01-05", "duration": 30},
    ).status_code == 404


def test_slots_404_when_provider_inactive_and_slots_exclude_blocked():
    repos = make_repos()
    tid, pid, sid = asyncio.run(_basic(repos))
    asyncio.run(seed_availability(
        repos, tid, provider_id=pid, date="2099-01-05",
        start_time="00:00", end_time="23:59", type="blocked",
    ))
    c = make_client(repos)
    base = f"/api/public/tenants/acme/services/{sid}/slots"
    assert c.get(base, params={"date": "2099-01-05", "duration": 30}).json()["slots"] == []

    repos2 = make_repos()
    _, pid2, sid2 = asyncio.run(_basic(repos2))
    asyncio.run(repos2.scoped("services", (asyncio.run(repos2.registry_lookup.find_tenant_by_slug("acme")))["_id"], "provider").update(pid2, {"active": False}))
    c2 = make_client(repos2)
    r = c2.get(f"/api/public/tenants/acme/services/{sid2}/slots",
               params={"date": "2099-01-05", "duration": 30})
    assert r.status_code == 404


flags = st.lists(
    st.tuples(st.booleans(), st.lists(st.booleans(), max_size=3)), max_size=5
)


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(spec=flags)
def test_property_16_public_visibility(spec):
    """Feature: provider-services-pricing, Property 16: Public visibility"""
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme")
        out = []
        for n, (pa, svc_flags) in enumerate(spec):
            pid = await seed_provider(repos, tid, name=f"p{n}", active=pa)
            ids = [
                (await _svc(repos, tid, pid, name=f"s{n}-{i}", active=a), a)
                for i, a in enumerate(svc_flags)
            ]
            out.append((pid, pa, ids))
        return out

    seeded = asyncio.run(seed())
    c = make_client(repos)
    got = {p["id"] for p in c.get("/api/public/tenants/acme/providers").json()}
    want = {str(pid) for pid, pa, ids in seeded if pa and any(a for _, a in ids)}
    assert got == want
    for pid, pa, ids in seeded:
        r = c.get(f"/api/public/tenants/acme/providers/{pid}/services")
        if not pa:
            assert r.status_code == 404
        else:
            assert {s["id"] for s in r.json()} == {str(i) for i, a in ids if a}
