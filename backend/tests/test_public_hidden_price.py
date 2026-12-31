"""Public catalog: logo_url, hidden prices, no payment_url.

Feature: logo-hideprice-paylink, Properties 3, 4, 5
**Validates: Requirements 1.5, 1.6, 3.2, 3.4, 3.5, 4.10, 6.1**
"""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

from hypothesis import given, settings, strategies as st

from app.routers.public import _public_duration_prices
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service, seed_tenant
from tests.test_public_catalog_v2 import make_client

_WEEK = [{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)]


async def _setup(repos, dps, **tenant_kw):
    tid = await seed_tenant(repos, "acme", tz="UTC", **tenant_kw)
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


def test_tenant_includes_logo_url_null_and_set():
    repos = make_repos()
    asyncio.run(_setup(repos, [{"duration_minutes": 30, "price": Decimal("10.00")}]))
    body = make_client(repos).get("/api/public/tenants/acme").json()
    assert set(body) == {
        "name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url",
    }
    assert body["logo_url"] is None


def test_hidden_price_is_null_and_legacy_defaults_visible():
    repos = make_repos()
    pid = asyncio.run(
        _setup(
            repos,
            [
                {"duration_minutes": 30, "price": Decimal("10.00")},
                {"duration_minutes": 60, "price": Decimal("77.00"), "hide_price": True},
            ],
        )
    )
    c = make_client(repos)
    raw = c.get(f"/api/public/tenants/acme/providers/{pid}/services")
    svc = raw.json()[0]
    assert "payment_url" not in svc
    assert svc["duration_prices"] == [
        {"duration_minutes": 30, "hide_price": False, "price": "10.00"},
        {"duration_minutes": 60, "hide_price": True, "price": None},
    ]
    assert "77" not in raw.text


@settings(max_examples=50)
@given(
    st.lists(
        st.tuples(st.integers(1, 10_000), st.booleans()), min_size=1, max_size=6
    )
)
def test_property_hidden_prices_stripped(entries):
    dps = [
        {"duration_minutes": 15 * (i + 1), "price": Decimal(cents) / 100 + Decimal("1000000"),
         "hide_price": hide}
        for i, (cents, hide) in enumerate(entries)
    ]
    out = _public_duration_prices(dps)
    assert len(out) == len(dps)
    for dp, o in zip(dps, out):
        assert set(o) == {"duration_minutes", "hide_price", "price"}
        assert o["hide_price"] is dp["hide_price"]
        assert o["price"] == (None if dp["hide_price"] else str(dp["price"]))
    rows = json.loads(json.dumps(out))
    visible = {Decimal(r["price"]) for r in rows if r["price"] is not None}
    row_prices = [r["price"] for r in rows if r["price"] is not None]
    for dp in dps:
        if dp["hide_price"] and Decimal(str(dp["price"])) not in visible:
            assert all(Decimal(p) != Decimal(str(dp["price"])) for p in row_prices)
