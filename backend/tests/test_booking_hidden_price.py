"""create_booking: hidden price and pay_later_url.

**Validates: Requirements 3.6, 3.7, 3.13, 4.6, 4.7, 4.8, 4.9**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2, seed_tenant
from tests.test_booking_creation import _all_bookings, make_client


def _book(booking_type, hide, payment_url):
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC", name="T")
        pid = await seed_provider(
            repos, tid, name="Pat", buffer_minutes=0,
            weekly_hours=[
                {"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)
            ],
        )
        sid = await seed_service_v2(
            repos, tid, pid, name="Svc", description="d",
            duration_prices=[
                {"duration_minutes": 60, "price": Decimal("25"), "hide_price": hide}
            ],
            booking_type=booking_type, session_type="in_person",
            meeting_link=None, location="Room 1", payment_url=payment_url,
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())
    client = make_client(repos)
    r = client.post(
        _url(client),
        json={
            "provider_id": str(pid),
            "service_id": str(sid),
            "start_datetime": datetime(2035, 1, 1, 10, tzinfo=timezone.utc).isoformat(),
            "duration": 60,
            "customer_name": "Jane",
            "customer_email": "j@example.com",
            "customer_phone": "+1555000111",
        },
    )
    return r, _all_bookings(repos, tid)


def _url(client):
    from app.routers.public import router

    prefix = router.prefix or ""
    return f"{prefix}/acme/bookings"


@pytest.mark.parametrize("hide", [True, False])
def test_price_hidden_in_response_but_real_in_snapshot(hide):
    r, stored = _book("free", hide, None)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["hide_price"] is hide
    assert body["price"] is (None if hide else body["price"])
    if not hide:
        assert Decimal(body["price"]) == Decimal("25")
    assert Decimal(str(stored[0]["price"])) == Decimal("25")


def test_pay_later_url_for_free_service_with_link():
    r, _ = _book("free", False, "https://pay.example.com/x")
    assert r.status_code == 201, r.text
    assert r.json()["pay_later_url"] == "https://pay.example.com/x"


def test_pay_later_url_null_without_link():
    r, _ = _book("free", False, None)
    assert r.json()["pay_later_url"] is None


def test_pay_later_url_null_for_prepay():
    r, _ = _book("prepay", False, "https://pay.example.com/x")
    body = r.json()
    assert body["pay_later_url"] is None
    assert body["payment_url"] == "https://pay.example.com/x"
