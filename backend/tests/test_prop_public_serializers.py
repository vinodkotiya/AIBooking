"""Endpoint-level properties for public serializers.

Feature: logo-hideprice-paylink
**Validates: Requirements 1.5, 1.6, 3.4, 3.5, 3.7, 4.10**
"""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

from hypothesis import given, settings, strategies as st

from app.ratelimit import default_limiter
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service
from tests.test_public_catalog_v2 import make_client

_WEEK = [{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)]
_DURS = [15, 30, 45, 60, 90, 120]
_TENANT_KEYS = {
    "name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url",
}


async def _seed(repos, dps, logo_url=None):
    tenant = {"name": "acme", "tenant_slug": "acme", "timezone": "UTC"}
    if logo_url is not None:
        tenant["logo_url"] = logo_url
    tid = await create_tenant(repos, tenant)
    pid = await seed_provider(
        repos, tid, name="Dr A", description="x", buffer_minutes=0, active=True,
        weekly_hours=_WEEK,
    )
    await seed_service(
        repos, tid, provider_id=pid, name="S", description="d", image_url=None,
        session_type="in_person", location="Room", meeting_link=None,
        booking_type="prepay", payment_url="https://pay.example/x", duration_prices=dps,
    )
    return pid


# Feature: logo-hideprice-paylink, Property 3: Public tenant allowlist
@settings(max_examples=100, deadline=None)
@given(
    st.one_of(
        st.none(),
        st.from_regex(r"https://cdn\.example/[a-z0-9]{1,20}\.png", fullmatch=True),
    )
)
def test_property_3_public_tenant_allowlist(logo):
    repos = make_repos()
    asyncio.run(_seed(repos, [{"duration_minutes": 30, "price": Decimal("10.00")}], logo))
    default_limiter.reset()
    resp = make_client(repos).get("/api/public/tenants/acme")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == _TENANT_KEYS
    assert body["logo_url"] == logo


# Feature: logo-hideprice-paylink, Property 4: Hidden prices never leave the server
@settings(max_examples=100, deadline=None)
@given(
    st.lists(
        st.tuples(st.integers(1, 10_000), st.booleans()), min_size=1, max_size=6
    )
)
def test_property_4_hidden_prices_never_leave_server(entries):
    dps = [
        {
            "duration_minutes": _DURS[i],
            "price": Decimal(cents) / 100 + Decimal("1000000"),
            "hide_price": hide,
        }
        for i, (cents, hide) in enumerate(entries)
    ]
    repos = make_repos()
    pid = asyncio.run(_seed(repos, dps))
    default_limiter.reset()
    resp = make_client(repos).get(f"/api/public/tenants/acme/providers/{pid}/services")
    assert resp.status_code == 200
    svc = resp.json()[0]
    assert "payment_url" not in svc
    out = svc["duration_prices"]
    assert len(out) == len(dps)
    for dp, o in zip(dps, out):
        assert o["duration_minutes"] == dp["duration_minutes"]
        if dp["hide_price"]:
            assert o["price"] is None and o["hide_price"] is True
        else:
            assert o["hide_price"] is False
            assert Decimal(o["price"]) == dp["price"]
    visible = {Decimal(o["price"]) for o in out if o["price"] is not None}
    for dp in dps:
        if dp["hide_price"] and dp["price"] not in visible:
            assert f'"{dp["price"]}"' not in resp.text
    assert "payment_url" not in json.dumps(resp.json())


# Feature: logo-hideprice-paylink, Property 5: Legacy services default to visible
@settings(max_examples=100, deadline=None)
@given(st.lists(st.integers(1, 10_000), min_size=1, max_size=6))
def test_property_5_legacy_entries_default_visible(cents_list):
    dps = [
        {"duration_minutes": _DURS[i], "price": Decimal(c) / 100}
        for i, c in enumerate(cents_list)
    ]
    repos = make_repos()
    pid = asyncio.run(_seed(repos, dps))
    default_limiter.reset()
    resp = make_client(repos).get(f"/api/public/tenants/acme/providers/{pid}/services")
    assert resp.status_code == 200
    out = resp.json()[0]["duration_prices"]
    assert len(out) == len(dps)
    for dp, o in zip(dps, out):
        assert o["hide_price"] is False
        assert Decimal(o["price"]) == dp["price"]
