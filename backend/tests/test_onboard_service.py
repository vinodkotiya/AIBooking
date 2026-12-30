import asyncio

import pytest

from app.auth.identity import Identity
from app.tenancy.onboarding import EmailInUse, OnboardingFailed, onboard
from tests.conftest import make_repos


def _count(c):
    return sum(len(p) for p in c._data.values())


def _counts(repos):
    return (_count(repos.tenants), _count(repos.users), _count(repos.registry))


def run(coro):
    return asyncio.run(coro)


ID = Identity(oid="oid-1", email="Ann@Example.com", name="Ann's Salon")


def test_first_onboarding_creates_linked_records():
    repos = make_repos()
    r = run(onboard(repos, ID, "Europe/Paris"))
    assert r.created
    assert r.user["role"] == "admin" and r.user["tenant_id"] == r.tenant["_id"]
    assert r.tenant["tenant_slug"] == "ann-s-salon"
    assert r.tenant["timezone"] == "Europe/Paris"
    assert _counts(repos) == (1, 1, 3)


def test_invalid_timezone_falls_back_to_utc():
    r = run(onboard(make_repos(), ID, "Nope/Zone"))
    assert r.tenant["timezone"] == "UTC"


def test_second_call_is_idempotent():
    repos = make_repos()
    first = run(onboard(repos, ID, None))
    second = run(onboard(repos, ID, None))
    assert not second.created
    assert second.tenant["_id"] == first.tenant["_id"]
    assert second.user["_id"] == first.user["_id"]
    assert _counts(repos) == (1, 1, 3)


def test_concurrent_calls_create_one_tenant():
    repos = make_repos()

    async def go():
        return await asyncio.gather(*[onboard(repos, ID, None, poll_interval=0.001) for _ in range(4)])

    results = run(go())
    assert sum(r.created for r in results) == 1
    assert len({str(r.tenant["_id"]) for r in results}) == 1
    assert _counts(repos) == (1, 1, 3)


def test_slug_collision_gets_suffix():
    repos = make_repos()
    a = run(onboard(repos, Identity("o1", "a@x.com", "Salon"), None))
    b = run(onboard(repos, Identity("o2", "b@x.com", "Salon"), None))
    assert a.tenant["tenant_slug"] == "salon"
    assert b.tenant["tenant_slug"] == "salon-2"


def test_reserved_slug_gets_suffix():
    r = run(onboard(make_repos(), Identity("o1", "a@x.com", "Admin"), None))
    assert r.tenant["tenant_slug"] == "admin-2"


def test_email_owned_by_other_oid_is_rejected():
    repos = make_repos()
    run(onboard(repos, Identity("o1", "a@x.com", None), None))
    with pytest.raises(EmailInUse):
        run(onboard(repos, Identity("o2", "a@x.com", None), None))


def test_tenant_failure_leaves_nothing_and_retry_works():
    repos = make_repos()
    repos.tenants.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(OnboardingFailed):
        run(onboard(repos, ID, None))
    assert _counts(repos) == (0, 0, 0)
    assert run(onboard(repos, ID, None)).created
    assert _counts(repos) == (1, 1, 3)
