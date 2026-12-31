"""Onboarding creates an owner provider and compensates in order on failure (Req 1.2, 3.1-3.4)."""
import asyncio

import pytest

from app.auth.identity import Identity
from app.tenancy.onboarding import OnboardingFailed, onboard
from tests.fakes_onboarding import _docs, make_onboarding_repos, snapshot


def _identity(name="Ada Lovelace", email="ada@example.com", oid="oid-1") -> Identity:
    return Identity(oid=oid, email=email, name=name)


def run(coro):
    return asyncio.run(coro)


def test_creates_one_active_owner_provider_and_cad_tenant():
    repos = make_onboarding_repos()
    result = run(onboard(repos, _identity(), "America/Toronto"))
    assert result.created
    assert result.tenant["currency"] == "CAD"
    providers = [d for d in _docs(repos.services).values() if d.get("kind") == "provider"]
    assert len(providers) == 1
    p = providers[0]
    assert p["name"] == "Ada Lovelace"
    assert p["active"] is True
    assert p["buffer_minutes"] == 0
    assert p["weekly_hours"] == []
    assert p["schema_version"] == 2
    assert p["tenant_id"] == str(result.tenant["_id"])


def test_provider_name_falls_back_to_email_local_part():
    repos = make_onboarding_repos()
    run(onboard(repos, _identity(name=""), None))
    names = [d["name"] for d in _docs(repos.services).values()]
    assert names == ["ada"]


def test_second_onboard_does_not_add_provider():
    repos = make_onboarding_repos()
    run(onboard(repos, _identity(), None))
    result = run(onboard(repos, _identity(), None))
    assert not result.created
    assert len(_docs(repos.services)) == 1


def test_provider_failure_removes_everything():
    repos = make_onboarding_repos()
    repos.services.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(OnboardingFailed):
        run(onboard(repos, _identity(), None))
    assert snapshot(repos).empty
    assert _docs(repos.services) == {}


def test_compensation_order_provider_tenant_slug_user():
    repos = make_onboarding_repos()
    events: list[str] = []
    for label, container in (
        ("provider", repos.services),
        ("tenant", repos.tenants),
        ("registry", repos.registry),
        ("user", repos.users),
    ):
        orig = container.delete_item

        async def wrapped(item, partition_key, *a, _o=orig, _l=label, **k):
            if _l == "registry":
                events.append("slug" if str(item).startswith("slug:") else "claim")
            else:
                events.append(_l)
            return await _o(item, partition_key, *a, **k)

        container.delete_item = wrapped
    repos.services.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(OnboardingFailed):
        run(onboard(repos, _identity(), None))
    # The failed provider write never existed, so it is not deleted; tenant, slug, user follow.
    assert events.index("tenant") < events.index("slug") < events.index("user")
