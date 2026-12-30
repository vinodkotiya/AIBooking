import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError

from app.auth.identity import Identity
from app.tenancy.onboarding import EmailInUse, OnboardingFailed, onboard
from tests.fakes_onboarding import (
    STEPS,
    created_ids,
    inject_failure,
    make_onboarding_repos,
    snapshot,
)

IDENTITY = Identity(oid="oid-1", email="Owner@Example.com", name="Acme Salon")


async def test_success_creates_expected_docs():
    repos = make_onboarding_repos()
    before = snapshot(repos)
    result = await onboard(repos, IDENTITY, "UTC")
    assert result.created
    new = created_ids(before, snapshot(repos))
    assert new.counts == (1, 1, 3)  # tenant, user, oid + email + slug claims


@pytest.mark.parametrize("step", list(STEPS))
async def test_injected_failure_leaves_nothing(step):
    repos = make_onboarding_repos()
    inject_failure(repos, step)
    with pytest.raises(OnboardingFailed):
        await onboard(repos, IDENTITY, "UTC")
    assert snapshot(repos).empty


async def test_email_claim_conflict_is_email_in_use():
    repos = make_onboarding_repos()
    inject_failure(repos, "user_email_claim", CosmosResourceExistsError(status_code=409, message="x"))
    with pytest.raises(EmailInUse):
        await onboard(repos, IDENTITY, "UTC")
    assert snapshot(repos).empty


async def test_retry_after_failure_succeeds():
    repos = make_onboarding_repos()
    inject_failure(repos, "tenant_write")
    with pytest.raises(OnboardingFailed):
        await onboard(repos, IDENTITY, "UTC")
    assert (await onboard(repos, IDENTITY, "UTC")).created
