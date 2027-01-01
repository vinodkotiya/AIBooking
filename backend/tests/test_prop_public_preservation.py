"""Property 2: Preservation for public-500-hideprice.

Observed on UNFIXED code, asserted as-is: valid documents and non-failing requests
behave the same before and after the fix.

Feature: public-500-hideprice, Property 2: Preservation
**Validates: Requirements 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers.admin_services import router as admin_router
from app.routers.public import router as public_router
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2

SETTINGS = settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)

TENANT_KEYS = {
    "name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url",
}
PROVIDER_KEYS = {"id", "name", "image_url", "description", "availability", "booking_count"}
SERVICE_KEYS = {
    "id", "name", "description", "image_url", "session_type", "booking_type",
    "duration_prices",
}
FORBIDDEN = {
    "payment_url", "tenant_id", "schema_version", "meeting_link", "location",
    "buffer_minutes", "weekly_hours",
}
WEEK = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]
DURATIONS = [15, 30, 45, 60, 90, 120]
HTTPS = "https://pay.example.com/x"


def _client(repos, tenant_id=None) -> TestClient:
    default_limiter.reset()
    app = FastAPI()
    app.include_router(public_router)
    app.include_router(admin_router)
    app.dependency_overrides[get_repos] = lambda: repos
    if tenant_id is not None:
        app.dependency_overrides[get_current_admin] = lambda: AdminContext(
            tenant_id, ObjectId(), "admin"
        )
    return TestClient(app)


def _seed_tenant(repos, **fields) -> ObjectId:
    doc = {"name": "Acme", "tenant_slug": "acme", "timezone": "UTC", **fields}
    return asyncio.run(create_tenant(repos, doc))


def _seed_provider(repos, tid, **kw) -> ObjectId:
    kw.setdefault("name", "Pat")
    kw.setdefault("buffer_minutes", 0)
    kw.setdefault("weekly_hours", WEEK)
    return asyncio.run(seed_provider(repos, tid, **kw))


def _seed_service(repos, tid, pid, **kw) -> ObjectId:
    return asyncio.run(seed_service_v2(repos, tid, pid, **kw))


def _stored(repos, tid, kind):
    return asyncio.run(repos.scoped("services", tid, kind).list())


_name = st.text(
    alphabet=st.characters(whitelist_categories=("Lu", "Ll"), max_codepoint=0x24F),
    min_size=1,
    max_size=20,
)


# ------------------------------------------------------------ tenant (3.1, 3.2)

@SETTINGS
@given(
    name=_name,
    tz=st.sampled_from(["UTC", "America/New_York", "Europe/Berlin", "Asia/Kolkata"]),
    currency=st.one_of(st.none(), st.sampled_from(["CAD", "USD", "EUR"])),
    theme=st.one_of(st.none(), st.sampled_from(["neutral", "warm", "ocean"])),
    label=st.one_of(st.none(), st.sampled_from(["Psychic reader", "Doctor", "Stylist"])),
    logo=st.one_of(st.none(), st.just("https://img.example.com/logo.png")),
)
def test_valid_tenant_exact_keys_and_values(name, tz, currency, theme, label, logo):
    repos = make_repos()
    extra = {}
    for k, v in (("currency", currency), ("theme", theme),
                 ("provider_label", label), ("logo_url", logo)):
        if v is not None:
            extra[k] = v
    _seed_tenant(repos, name=name, timezone=tz, **extra)
    r = _client(repos).get("/api/public/tenants/acme")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "name": name,
        "tenant_slug": "acme",
        "timezone": tz,
        "currency": currency or "CAD",
        "theme": theme or "neutral",
        "provider_label": label or "Provider",
        "logo_url": logo,
    }
    assert set(r.json()) == TENANT_KEYS


def test_unknown_slug_and_ids_are_404():
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid)
    c = _client(repos)
    for url in ("/api/public/tenants/nope", "/api/public/tenants/nope/providers"):
        r = c.get(url)
        assert r.status_code == 404 and r.json() == {"detail": "Tenant not found"}
    r = c.get(f"/api/public/tenants/acme/providers/{ObjectId()}/services")
    assert r.status_code == 404 and r.json() == {"detail": "Provider not found"}
    r = c.get("/api/public/tenants/acme/providers/not-an-id/services")
    assert r.status_code == 404
    r = c.get(
        f"/api/public/tenants/acme/services/{ObjectId()}/slots",
        params={"date": "2035-01-01", "duration": 60},
    )
    assert r.status_code == 404 and r.json() == {"detail": "Service not found"}
    r = c.get(
        f"/api/public/tenants/acme/services/bad/available-dates", params={"duration": 60}
    )
    assert r.status_code == 404 and r.json() == {"detail": "Service not found"}
    assert pid  # provider exists but is unused


# --------------------------------------------- providers/services (3.3, 3.4, 3.7)

_dp = st.lists(
    st.tuples(
        st.sampled_from(DURATIONS),
        st.integers(0, 50_000),
        st.booleans(),
    ),
    min_size=1,
    max_size=4,
    unique_by=lambda t: t[0],
)


@SETTINGS
@given(rows=_dp, desc=st.text(max_size=20))
def test_valid_catalog_allowlists_and_prices(rows, desc):
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid, description=desc)
    dps = [
        {"duration_minutes": d, "price": Decimal(c) / 100, "hide_price": h}
        for d, c, h in rows
    ]
    _seed_service(
        repos, tid, pid, name="Svc", description="d", image_url=None,
        session_type="in_person", location="Room", meeting_link=None,
        booking_type="prepay", payment_url=HTTPS, duration_prices=dps,
    )
    c = _client(repos)

    provs = c.get("/api/public/tenants/acme/providers")
    assert provs.status_code == 200, provs.text
    body = provs.json()
    assert len(body) == 1 and set(body[0]) == PROVIDER_KEYS
    assert body[0]["id"] == str(pid) and body[0]["name"] == "Pat"
    assert body[0]["description"] == desc
    assert body[0]["availability"]  # grouped weekly hours kept

    svcs = c.get(f"/api/public/tenants/acme/providers/{pid}/services")
    assert svcs.status_code == 200, svcs.text
    out = svcs.json()
    assert len(out) == 1 and set(out[0]) == SERVICE_KEYS
    assert not (set(out[0]) & FORBIDDEN)
    assert out[0]["duration_prices"] == [
        {
            "duration_minutes": d,
            "hide_price": h,
            "price": None if h else str(Decimal(c_) / 100),
        }
        for d, c_, h in rows
    ]


def test_unparseable_service_doc_is_skipped():
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid)
    _seed_service(
        repos, tid, pid, name="Ok", session_type="in_person", location="Room",
        meeting_link=None, duration_prices=[{"duration_minutes": 30, "price": Decimal("5")}],
    )
    # prepay without https link cannot parse as a Service -> skipped
    asyncio.run(
        repos.scoped("services", tid, "service").insert(
            {
                "provider_id": pid, "name": "Bad", "description": "", "active": True,
                "booking_type": "prepay", "session_type": "online",
                "meeting_link": "https://m.example/x", "payment_url": None,
                "duration_prices": [{"duration_minutes": 30, "price": Decimal("5")}],
            }
        )
    )
    r = _client(repos).get(f"/api/public/tenants/acme/providers/{pid}/services")
    assert r.status_code == 200
    assert [s["name"] for s in r.json()] == ["Ok"]


# ------------------------------------------------ admin hide_price false (3.4)

def _service_body(pid, dps, **kw):
    b = {
        "provider_id": str(pid),
        "name": "Consult",
        "booking_type": "free",
        "session_type": "online",
        "meeting_link": "https://meet.example/x",
        "duration_prices": dps,
    }
    b.update(kw)
    return b


@SETTINGS
@given(
    rows=st.lists(
        st.tuples(st.sampled_from(DURATIONS), st.integers(0, 50_000), st.booleans()),
        min_size=1, max_size=4, unique_by=lambda t: t[0],
    ),
    omit=st.booleans(),
)
def test_hide_price_false_or_absent_stores_false_and_shows_price(rows, omit):
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid)
    dps = []
    for d, cents, _ in rows:
        row = {"duration_minutes": d, "price": f"{Decimal(cents) / 100:.2f}"}
        if not omit:
            row["hide_price"] = False
        dps.append(row)
    c = _client(repos, tid)
    r = c.post("/api/admin/services", json=_service_body(pid, dps))
    assert r.status_code == 201, r.text
    assert all(dp["hide_price"] is False for dp in r.json()["duration_prices"])
    stored = _stored(repos, tid, "service")
    assert len(stored) == 1
    assert [dp.get("hide_price") for dp in stored[0]["duration_prices"]] == [False] * len(rows)

    pub = c.get(f"/api/public/tenants/acme/providers/{pid}/services").json()
    assert [(p["hide_price"], p["price"]) for p in pub[0]["duration_prices"]] == [
        (False, str(Decimal(f"{Decimal(cents) / 100:.2f}"))) for _, cents, _ in rows
    ]


# ------------------------------------------------ invalid service bodies (3.6)

def test_invalid_service_bodies_keep_422_messages():
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid)
    c = _client(repos, tid)
    ok = [{"duration_minutes": 30, "price": "10"}]

    cases = [
        (_service_body(pid, [ok[0], ok[0]]), "duplicate duration in duration_prices"),
        (_service_body(pid, ok, booking_type="prepay"), "prepay requires a valid https payment_url"),
        (
            _service_body(pid, ok, booking_type="prepay", payment_url="http://x.example/p"),
            "prepay requires a valid https payment_url",
        ),
        (_service_body(pid, ok, payment_url="http://x.example/p"),
         "payment_url must be a valid https URL"),
        (_service_body(pid, ok, meeting_link=None), "online sessions require a meeting_link"),
        (
            _service_body(pid, ok, session_type="in_person", location=None),
            "in_person sessions require a location",
        ),
    ]
    for body, msg in cases:
        for method, url in (("post", "/api/admin/services"),):
            r = getattr(c, method)(url, json=body)
            assert r.status_code == 422, r.text
            assert msg in r.text
    assert _stored(repos, tid, "service") == []

    # empty duration list and negative price are also 422
    assert c.post("/api/admin/services", json=_service_body(pid, [])).status_code == 422
    neg = [{"duration_minutes": 30, "price": "-1"}]
    assert c.post("/api/admin/services", json=_service_body(pid, neg)).status_code == 422


# ------------------------------------------------------- bookings (2.5, 3.5)

START = datetime(2035, 1, 1, 10, tzinfo=timezone.utc)


def _book(booking_type, price, hide, payment_url):
    repos = make_repos()
    tid = _seed_tenant(repos)
    pid = _seed_provider(repos, tid)
    sid = _seed_service(
        repos, tid, pid, name="Svc", description="d",
        duration_prices=[
            {"duration_minutes": 60, "price": price, "hide_price": hide}
        ],
        booking_type=booking_type, session_type="in_person", meeting_link=None,
        location="Room 1", payment_url=payment_url,
    )
    r = _client(repos).post(
        "/api/public/tenants/acme/bookings",
        json={
            "provider_id": str(pid),
            "service_id": str(sid),
            "start_datetime": START.isoformat(),
            "duration": 60,
            "customer_name": "Jane",
            "customer_email": "j@example.com",
            "customer_phone": "+1555000111",
        },
    )
    stored = asyncio.run(repos.scoped("bookings", tid).list())
    return r, stored


@SETTINGS
@given(cents=st.integers(0, 50_000), hide=st.booleans(), link=st.sampled_from([None, HTTPS]))
def test_free_booking_confirmed_without_payment_url(cents, hide, link):
    price = Decimal(cents) / 100
    r, stored = _book("free", price, hide, link)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "confirmed" and body["payment_url"] is None
    assert body["hide_price"] is hide
    assert body["price"] == (None if hide else str(price))
    assert Decimal(str(stored[0]["price"])) == price
    assert stored[0]["status"] == "confirmed"


@SETTINGS
@given(cents=st.integers(1, 50_000), hide=st.booleans())
def test_prepay_positive_price_pending_with_payment_url(cents, hide):
    price = Decimal(cents) / 100
    r, stored = _book("prepay", price, hide, HTTPS)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending" and body["payment_url"] == HTTPS
    assert body["hide_price"] is hide
    assert body["price"] == (None if hide else str(price))
    assert Decimal(str(stored[0]["price"])) == price  # stored keeps the real price
    assert stored[0]["status"] == "pending" and stored[0]["payment_url"] == HTTPS


def test_prepay_price_zero_is_confirmed_without_payment_url():
    r, _ = _book("prepay", Decimal("0"), False, HTTPS)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "confirmed" and r.json()["payment_url"] is None
