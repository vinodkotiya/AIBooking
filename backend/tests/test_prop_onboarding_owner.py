"""Property test for the owner provider created at onboarding.

Feature: provider-services-pricing, Property 19: Owner provider at onboarding
**Validates: Requirements 3.1, 3.2, 3.3**
"""
from __future__ import annotations

import asyncio

import pytest
from hypothesis import given, settings, strategies as st

from app.auth.identity import Identity
from app.tenancy.onboarding import OnboardingFailed, derive_tenant_name, onboard
from tests.fakes_onboarding import _docs, make_onboarding_repos, snapshot

_names = st.one_of(
    st.none(),
    st.just(""),
    st.just("   "),
    st.text(max_size=150),
    st.sampled_from(["Ann Lee", "Zoë Ünï", "日本語 名前", "  padded  "]),
)
_locals = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._-", min_size=1, max_size=20)
_emails = st.builds(lambda local, d: f"{local}@{d}.com", _locals, st.sampled_from(["example", "test", "mail"]))
_identities = st.builds(Identity, oid=st.uuids().map(str), email=_emails, name=_names)


def _providers(repos):
    return [d for d in _docs(repos.services).values() if d.get("kind") == "provider"]


@settings(max_examples=100, deadline=None)
@given(ident=_identities)
def test_success_creates_one_tenant_user_and_active_owner_provider(ident):
    """Feature: provider-services-pricing, Property 19: Owner provider at onboarding"""
    repos = make_onboarding_repos()
    result = asyncio.run(onboard(repos, ident, None))

    snap = snapshot(repos)
    assert len(snap.tenant_ids) == 1
    assert len(snap.user_ids) == 1
    providers = _providers(repos)
    assert len(providers) == 1
    p = providers[0]
    assert p["active"] is True
    assert p["name"] == derive_tenant_name(ident)
    assert str(p["tenant_id"]) == str(result.tenant["_id"])


@settings(max_examples=100, deadline=None)
@given(ident=_identities)
def test_provider_create_failure_leaves_nothing(ident):
    """Feature: provider-services-pricing, Property 19: Owner provider at onboarding"""
    repos = make_onboarding_repos()
    repos.services.fail_on("create_item", 1, RuntimeError("injected failure at provider"))

    with pytest.raises(OnboardingFailed):
        asyncio.run(onboard(repos, ident, None))

    assert snapshot(repos).empty
    assert _providers(repos) == []
    assert _docs(repos.services) == {}
