"""Example tests for available-dates errors, defaults, rate limit and isolation.

Feature: booking-date-availability
**Validates: Requirements 1.3, 1.4, 1.6, 1.7, 1.8, 1.10**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.ratelimit import DEFAULT_LIMIT, default_limiter
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_tenant
from tests.test_public_catalog_v2 import _basic, _svc, make_client

WEEK = [{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)]


def _url(slug: str, sid) -> str:
    return f"/api/public/tenants/{slug}/services/{sid}/available-dates"


def test_unknown_slug_and_service_return_404():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    assert c.get(_url("nope", sid), params={"duration": 30}).status_code == 404
    assert c.get(_url("acme", "bad"), params={"duration": 30}).status_code == 404
    assert c.get(_url("acme", "0" * 24), params={"duration": 30}).status_code == 404


def test_inactive_service_returns_404():
    repos = make_repos()

    async def setup():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(repos, tid, name="Dr A", weekly_hours=WEEK)
        return await _svc(repos, tid, pid, active=False)

    sid = asyncio.run(setup())
    r = make_client(repos).get(_url("acme", sid), params={"duration": 30})
    assert r.status_code == 404


def test_inactive_provider_returns_404():
    repos = make_repos()

    async def setup():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(repos, tid, name="Dr A", weekly_hours=WEEK, active=False)
        return await _svc(repos, tid, pid)

    sid = asyncio.run(setup())
    r = make_client(repos).get(_url("acme", sid), params={"duration": 30})
    assert r.status_code == 404


def test_duration_not_offered_returns_422():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)
    assert c.get(_url("acme", sid), params={"duration": 45}).status_code == 422
    assert c.get(_url("acme", sid)).status_code == 422  # duration missing


def test_rate_limit_returns_429_after_limit():
    repos = make_repos()
    _, _, sid = asyncio.run(_basic(repos))
    c = make_client(repos)  # resets the real limiter
    default_limiter.reset()
    codes = [
        c.get(_url("acme", sid), params={"duration": 30, "days": 1}).status_code
        for _ in range(DEFAULT_LIMIT + 1)
    ]
    assert codes[:DEFAULT_LIMIT] == [200] * DEFAULT_LIMIT
    assert codes[-1] == 429
    default_limiter.reset()


def test_other_tenants_service_id_returns_404():
    repos = make_repos()

    async def setup():
        await _basic(repos)  # tenant "acme"
        tid = await seed_tenant(repos, "other", tz="UTC")
        pid = await seed_provider(repos, tid, name="Dr B", weekly_hours=WEEK)
        return await _svc(repos, tid, pid)

    other_sid = asyncio.run(setup())
    c = make_client(repos)
    assert c.get(_url("other", other_sid), params={"duration": 30}).status_code == 200
    assert c.get(_url("acme", other_sid), params={"duration": 30}).status_code == 404


def test_default_from_is_today_in_tenant_timezone(monkeypatch):
    # 2030-06-01 20:00 UTC is already 2030-06-02 10:00 in Pacific/Kiritimati (UTC+14).
    fixed = datetime(2030, 6, 1, 20, 0, tzinfo=timezone.utc)
    monkeypatch.setattr("app.routers.public.utc_now", lambda: fixed)
    repos = make_repos()

    async def setup():
        tid = await seed_tenant(repos, "acme", tz="Pacific/Kiritimati")
        pid = await seed_provider(repos, tid, name="Dr A", weekly_hours=WEEK)
        return await _svc(repos, tid, pid)

    sid = asyncio.run(setup())
    r = make_client(repos).get(_url("acme", sid), params={"duration": 30, "days": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["timezone"] == "Pacific/Kiritimati"
    assert body["dates"][0] == "2030-06-02"
    assert all("2030-06-02" <= d <= "2030-06-04" for d in body["dates"])
