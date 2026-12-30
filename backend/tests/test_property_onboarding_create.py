"""Property test for first onboarding.

Feature: self-service-signin, Property 6: First onboarding creates exactly one linked tenant and user
**Validates: Requirements 6.3, 6.8, 6.9, 7.3, 8.5**
"""
from __future__ import annotations

import asyncio

from hypothesis import given, settings, strategies as st

from app.auth.identity import Identity
from app.domain.models import Tenant
from app.repo.registry import is_valid_slug, slug_key
from app.tenancy.onboarding import onboard
from tests.fakes_onboarding import (
    created_ids,
    make_onboarding_repos,
    registry_docs,
    snapshot,
)

_local = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._-", min_size=1, max_size=20)
_domain = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=10)
_email = st.builds(lambda l, d: f"{l}@{d}.com", _local, _domain)
_oid = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=36
).filter(lambda s: not s.startswith("unset-"))
_name = st.one_of(st.none(), st.text(max_size=130))
_tz = st.one_of(
    st.none(),
    st.just(""),
    st.sampled_from(["UTC", "Europe/Paris", "America/New_York", "Asia/Tokyo", "Nope/Zone"]),
    st.text(max_size=20),
)
_identity = st.builds(Identity, oid=_oid, email=_email, name=_name)


@settings(max_examples=100, deadline=None)
@given(
    identity=_identity,
    tz=_tz,
    others=st.lists(_identity, max_size=4),
)
def test_first_onboarding_creates_one_linked_tenant_and_user(identity, tz, others):
    # Feature: self-service-signin, Property 6: First onboarding creates exactly one linked tenant and user
    async def go():
        repos = make_onboarding_repos()
        seen_oids = {identity.oid}
        seen_emails = {identity.email.lower()}
        for o in others:
            if o.oid in seen_oids or o.email.lower() in seen_emails:
                continue
            seen_oids.add(o.oid)
            seen_emails.add(o.email.lower())
            await onboard(repos, o, None)
        before = snapshot(repos)
        result = await onboard(repos, identity, tz)
        after = snapshot(repos)
        return repos, before, after, result

    repos, before, after, result = asyncio.run(go())
    new = created_ids(before, after)

    assert result.created is True
    assert len(new.tenant_ids) == 1
    assert len(new.user_ids) == 1
    assert len(new.registry_ids) == 3  # oid, email, slug claims

    tenant, user = result.tenant, result.user
    tid = str(tenant["_id"])
    assert new.tenant_ids == {tid}
    assert new.user_ids == {str(user["_id"])}

    # user fields
    assert user["role"] == "admin"
    assert user["oid"] == identity.oid
    assert str(user["tenant_id"]) == tid

    # tenant built through Tenant model defaults
    model = Tenant.model_validate(tenant)
    assert str(model.id) == tid and str(model.tenant_id) == tid
    assert tenant == model.model_dump(by_alias=True)

    # slug valid, unique, and claimed for this tenant
    slug = tenant["tenant_slug"]
    assert is_valid_slug(slug)
    claims = [d for d in registry_docs(repos) if d["id"] == slug_key(slug)]
    assert len(claims) == 1
    assert claims[0]["target_tenant_id"] == tid
    all_slug_claims = [d for d in registry_docs(repos) if d["id"].startswith("slug:")]
    assert len(all_slug_claims) == len({d["id"] for d in all_slug_claims}) == len(before.tenant_ids) + 1
