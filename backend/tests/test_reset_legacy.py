"""Example tests for scripts.reset_legacy against the fake container (Requirements 15.3-15.7)."""
from __future__ import annotations

import asyncio

from bson import ObjectId

from app.repo.claims import claim_id
from scripts.reset_legacy import exit_code, format_report, reset_all
from tests.conftest import make_repos


def _run(coro):
    return asyncio.run(coro)


async def _seed(repos, with_provider=False, email="owner@x.io"):
    tid = ObjectId()
    await repos.tenants.create_item(
        {"id": str(tid), "tenant_id": str(tid), "name": "Acme", "tenant_slug": f"s{tid}"}
    )
    await repos.users.create_item(
        {"id": str(ObjectId()), "tenant_id": str(tid), "oid": f"o{tid}", "email": email}
    )
    pk = str(tid)
    ids = {}
    for name in ("services", "availability", "bookings"):
        old, new = str(ObjectId()), str(ObjectId())
        await getattr(repos, name).create_item({"id": old, "tenant_id": pk, "n": 1})
        await getattr(repos, name).create_item(
            {"id": new, "tenant_id": pk, "n": 2, "schema_version": 2}
        )
        ids[name] = (old, new)
    old_b = ids["bookings"][0]
    await repos.slot_claims.create_item(
        {"id": claim_id(ObjectId(), 1), "tenant_id": pk, "booking_id": old_b}
    )
    await repos.slot_claims.create_item(
        {"id": claim_id(ObjectId(), 2), "tenant_id": pk, "booking_id": ids["bookings"][1]}
    )
    if with_provider:
        await repos.services.create_item(
            {"id": str(ObjectId()), "tenant_id": pk, "kind": "provider", "name": "P", "schema_version": 2}
        )
    return tid, ids


def _all(container):
    return {i for p in container._data.values() for i in p}


def test_dry_run_reports_and_changes_nothing():
    repos = make_repos()
    tid, ids = _run(_seed(repos))
    before = {n: _all(getattr(repos, n)) for n in ("services", "availability", "bookings", "slot_claims")}
    reports = _run(reset_all(repos, confirm=False))
    assert len(reports) == 1
    r = reports[0]
    assert r.legacy == {"services": 1, "availability": 1, "bookings": 1}
    assert r.claims_found == 1 and r.would_create_provider
    assert exit_code(reports) == 0
    assert before == {n: _all(getattr(repos, n)) for n in before}
    assert "DRY RUN" in format_report(reports, False)


def test_confirm_deletes_legacy_keeps_current_and_creates_owner_provider():
    repos = make_repos()
    tid, ids = _run(_seed(repos))
    reports = _run(reset_all(repos, confirm=True))
    r = reports[0]
    assert r.deleted == {"services": 1, "availability": 1, "bookings": 1}
    assert r.claims_deleted == 1 and r.provider_created
    assert exit_code(reports) == 0
    for name in ("availability", "bookings"):
        assert _all(getattr(repos, name)) == {ids[name][1]}
    assert ids["services"][0] not in _all(repos.services)
    assert ids["services"][1] in _all(repos.services)
    assert len(_all(repos.slot_claims)) == 1
    providers = _run(repos.scoped("services", tid, "provider").list())
    assert [p["name"] for p in providers] == ["owner"]


def test_existing_provider_is_kept_and_second_run_is_noop():
    repos = make_repos()
    _run(_seed(repos, with_provider=True))
    first = _run(reset_all(repos, confirm=True))[0]
    assert not first.provider_created
    snapshot = {n: _all(getattr(repos, n)) for n in ("services", "availability", "bookings", "slot_claims")}
    second = _run(reset_all(repos, confirm=True))[0]
    assert second.deleted == {"services": 0, "availability": 0, "bookings": 0}
    assert not second.provider_created and second.claims_deleted == 0
    assert snapshot == {n: _all(getattr(repos, n)) for n in snapshot}


def test_tenant_without_currency_is_left_unchanged():
    repos = make_repos()
    tid, _ = _run(_seed(repos))
    before = dict(repos.tenants._data[str(tid)][str(tid)])
    _run(reset_all(repos, confirm=True))
    assert repos.tenants._data[str(tid)][str(tid)] == before


def test_delete_error_is_counted_and_script_continues():
    repos = make_repos()
    _, ids = _run(_seed(repos))
    repos.services.fail_on("delete_item", 1, RuntimeError("boom"))
    reports = _run(reset_all(repos, confirm=True))
    r = reports[0]
    assert r.errors == 1 and exit_code(reports) == 1
    assert r.deleted["services"] == 0 and r.deleted["bookings"] == 1
    assert ids["services"][0] in _all(repos.services)
