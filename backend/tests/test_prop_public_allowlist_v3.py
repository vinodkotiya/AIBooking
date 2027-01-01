"""Property 3: Public responses expose only allowlisted keys.

Feature: booking-cards-availability, Property 3: Public responses expose only allowlisted keys
**Validates: Requirements 1.1, 1.6, 6.6, 8.3**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.domain.availability import group_availability
from app.ratelimit import default_limiter
from app.routers.public import router
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

BASE = "/api/public/tenants/acme"
PROVIDER_KEYS = {"id", "name", "image_url", "description", "availability", "booking_count"}
TENANT_KEYS = {"name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url"}


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def make_client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# Valid windows only: start < end, in 15-minute steps.
window = st.builds(
    lambda d, s, e: {"weekday": d, "start": _hhmm(s * 15), "end": _hhmm(e * 15)},
    st.integers(0, 6),
    st.integers(0, 94),
    st.integers(1, 95),
).filter(lambda w: w["start"] < w["end"])
weekly = st.lists(window, max_size=10)
secret_extras = st.dictionaries(
    st.sampled_from(["payment_url", "api_key", "secret", "internal_notes", "email"]),
    st.text(max_size=10),
    max_size=3,
)
provider_label = st.one_of(
    st.none(), st.just(""), st.sampled_from(["Consultant", "Advisor", "Coach"])
)
tenant_extras = st.fixed_dictionaries(
    {},
    optional={
        "currency": st.sampled_from(["CAD", "USD", "EUR"]),
        "theme": st.sampled_from(["neutral", "ocean", "forest"]),
        "provider_label": st.sampled_from(["Consultant", "Advisor", "Coach"]),
        "owner_email": st.just("owner@example.com"),
        "stripe_secret": st.just("sk_test"),
        "schema_version": st.just(3),
    },
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    weekly_hours=weekly,
    buffer=st.integers(0, 60),
    extras=secret_extras,
    tenant_fields=tenant_extras,
)
def test_property_3_public_allowlisted_keys(weekly_hours, buffer, extras, tenant_fields):
    """Feature: booking-cards-availability, Property 3: Public responses expose only allowlisted keys"""
    repos = make_repos()

    async def seed():
        tid = await create_tenant(
            repos,
            {"name": "Acme", "tenant_slug": "acme", "timezone": "UTC", **tenant_fields},
        )
        pid = await seed_provider(
            repos, tid, name="Pat", description="desc", buffer_minutes=buffer,
            weekly_hours=weekly_hours, contact_email="p@example.com",
            contact_phone="555-0100", **extras,
        )
        await seed_service(
            repos, tid, provider_id=pid, name="S", description="d", image_url=None,
            session_type="in_person", location="Room", meeting_link=None,
            booking_type="free", active=True,
            duration_prices=[{"duration_minutes": 30, "price": Decimal("0")}],
        )
        return pid

    pid = asyncio.run(seed())
    c = make_client(repos)

    r = c.get(f"{BASE}/providers")
    assert r.status_code == 200
    listed = r.json()
    assert len(listed) == 1
    p = listed[0]
    assert set(p) == PROVIDER_KEYS
    assert "contact_email" not in p and "contact_phone" not in p
    assert p["id"] == str(pid)
    assert p["availability"] == group_availability(weekly_hours)

    r = c.get(BASE)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == TENANT_KEYS
    assert body["provider_label"] == tenant_fields.get("provider_label", "Provider")
