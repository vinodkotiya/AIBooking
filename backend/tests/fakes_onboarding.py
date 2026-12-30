"""Helpers for onboarding property tests: fake repos, failure injection, snapshots.

Registry ``create_item`` call order during a fresh ``onboard``:
1st = oid claim, 2nd = email claim, 3rd = slug claim (the users and tenants
containers each see one ``create_item``).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.db import Repositories
from tests.conftest import make_repos

# step -> (container attribute, operation, nth call)
STEPS: dict[str, tuple[str, str, int]] = {
    "user_oid_claim": ("registry", "create_item", 1),
    "user_email_claim": ("registry", "create_item", 2),
    "user_write": ("users", "create_item", 1),
    "slug_claim": ("registry", "create_item", 3),
    "tenant_write": ("tenants", "create_item", 1),
}


def make_onboarding_repos() -> Repositories:
    return make_repos()


def inject_failure(repos: Repositories, step: str, exc: BaseException | None = None) -> None:
    """Make the given onboarding step fail once (default: RuntimeError)."""
    if step not in STEPS:
        raise ValueError(f"unknown step: {step!r}")
    container, op, nth = STEPS[step]
    getattr(repos, container).fail_on(op, nth, exc or RuntimeError(f"injected failure at {step}"))


def _docs(container) -> dict[str, dict]:
    return {doc_id: doc for part in container._data.values() for doc_id, doc in part.items()}


@dataclass(frozen=True)
class Snapshot:
    tenant_ids: frozenset = field(default_factory=frozenset)
    user_ids: frozenset = field(default_factory=frozenset)
    registry_ids: frozenset = field(default_factory=frozenset)

    @property
    def counts(self) -> tuple[int, int, int]:
        return len(self.tenant_ids), len(self.user_ids), len(self.registry_ids)

    @property
    def empty(self) -> bool:
        return self.counts == (0, 0, 0)


def snapshot(repos: Repositories) -> Snapshot:
    return Snapshot(
        tenant_ids=frozenset(_docs(repos.tenants)),
        user_ids=frozenset(_docs(repos.users)),
        registry_ids=frozenset(_docs(repos.registry)),
    )


def created_ids(before: Snapshot, after: Snapshot) -> Snapshot:
    """Ids present in ``after`` but not in ``before``."""
    return Snapshot(
        tenant_ids=after.tenant_ids - before.tenant_ids,
        user_ids=after.user_ids - before.user_ids,
        registry_ids=after.registry_ids - before.registry_ids,
    )


def registry_docs(repos: Repositories) -> list[dict]:
    return list(_docs(repos.registry).values())
