"""Example tests for the available-dates route.

Feature: booking-date-availability
**Validates: Requirements 1.1, 1.3, 1.5, 1.6, 1.7, 1.9**
"""
from __future__ import annotations

import asyncio

from tests.conftest import make_repos
from tests.test_public_catalog_v2 import _basic, make_client

BASE = "/api/public/tenants/acme/services"


def test_available_dates_ok_range_and_keys():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    r = c.get(
        f"{BASE}/{sid}/available-dates",
        params={"duration": 30, "from": "2099-01-05", "days": 3},
    )
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"timezone", "dates"}
    assert body["dates"] == ["2099-01-05", "2099-01-06", "2099-01-07"]


def test_available_dates_default_from_and_days():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    r = make_client(repos).get(f"{BASE}/{sid}/available-dates", params={"duration": 30})
    assert r.status_code == 200
    assert len(r.json()["dates"]) <= 28


def test_available_dates_errors():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    url = f"{BASE}/{sid}/available-dates"
    assert c.get(url, params={"duration": 45}).status_code == 422
    assert c.get(url, params={"duration": 30, "days": 0}).status_code == 422
    assert c.get(url, params={"duration": 30, "days": 61}).status_code == 422
    assert c.get(f"{BASE}/bad/available-dates", params={"duration": 30}).status_code == 404
    assert c.get(
        "/api/public/tenants/nope/services/x/available-dates", params={"duration": 30}
    ).status_code == 404
