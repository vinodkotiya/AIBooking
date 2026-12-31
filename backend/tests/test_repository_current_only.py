"""Schema version 2 filter on scoped repositories and parse_or_skip."""
from __future__ import annotations

import asyncio
import logging

from bson import ObjectId

from app.domain.models import Service
from app.tenancy.repository import Cond, TenantScopedRepository, parse_or_skip
from tests.fakes.fake_container import make_fake_container
from tests.conftest import make_repos

TID = ObjectId()


def _run(coro):
    return asyncio.run(coro)


def test_scoped_defaults_current_only_for_three_containers():
    repos = make_repos()
    for name in ("services", "availability", "bookings"):
        assert repos.scoped(name, TID).current_only is True
    assert repos.scoped("tenants", TID).current_only is False
    assert repos.scoped("services", TID, current_only=False).current_only is False


def test_list_and_get_hide_legacy_documents():
    async def go():
        repos = make_repos()
        raw = repos.scoped("services", TID, "service", current_only=False)
        old = await raw.insert({"name": "old"})
        older = await raw.insert({"name": "older", "schema_version": 1})
        cur = repos.scoped("services", TID, "service")
        new = await cur.insert({"name": "new"})
        return repos, cur, raw, old, older, new

    repos, cur, raw, old, older, new = _run(go())
    assert [d["name"] for d in _run(cur.list())] == ["new"]
    assert _run(cur.get(new))["schema_version"] == 2
    assert _run(cur.get(old)) is None and _run(cur.get(older)) is None
    assert _run(cur.update(old, {"name": "x"})) is False
    assert _run(raw.get(old)) is not None
    assert len(_run(raw.list())) == 3


def test_insert_keeps_explicit_schema_version_and_filter_composes():
    async def go():
        c = make_fake_container("services")
        repo = TenantScopedRepository(c, TID, None, current_only=True)
        await repo.insert({"n": 1, "schema_version": 1})
        await repo.insert({"n": 2})
        return await repo.list([Cond("n", ">=", 1)])

    assert [d["n"] for d in _run(go())] == [2]


def test_parse_or_skip(caplog):
    good = Service(tenant_id=TID, name="S", provider_id=ObjectId(), session_type="in_person", location="Here", booking_type="free",
                   duration_prices=[{"duration_minutes": 30, "price": "0"}]).to_document()
    assert parse_or_skip(Service, good).name == "S"
    with caplog.at_level(logging.WARNING):
        assert parse_or_skip(Service, {"_id": ObjectId(), "name": "bad"}) is None
        assert parse_or_skip(Service, {}) is None
    assert caplog.records
