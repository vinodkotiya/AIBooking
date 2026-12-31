"""Repositories: handles to the seven Cosmos containers and the FastAPI dependency."""
from __future__ import annotations

import os
from typing import Awaitable, Callable

from bson import ObjectId

from app.repo.booking_service import BookingService
from app.repo.container import Container
from app.repo.registry import Registry
from app.tenancy.repository import TenantScopedRepository

CONTAINER_NAMES = (
    "tenants",
    "users",
    "services",
    "bookings",
    "availability",
    "slot_claims",
    "registry",
)

# Containers whose scoped repos hide pre-schema_version-2 documents by default.
CURRENT_ONLY_CONTAINERS = ("services", "availability", "bookings")


class Repositories:
    def __init__(
        self,
        tenants: Container,
        users: Container,
        services: Container,
        bookings: Container,
        availability: Container,
        slot_claims: Container,
        registry: Container,
    ) -> None:
        self.tenants = tenants
        self.users = users
        self.services = services
        self.bookings = bookings
        self.availability = availability
        self.slot_claims = slot_claims
        self.registry = registry

    def scoped(
        self,
        name: str,
        tenant_id: ObjectId,
        kind: str | None = None,
        current_only: bool | None = None,
    ) -> TenantScopedRepository:
        if name not in CONTAINER_NAMES:
            raise ValueError(f"unknown container: {name!r}")
        if current_only is None:
            current_only = name in CURRENT_ONLY_CONTAINERS
        return TenantScopedRepository(getattr(self, name), tenant_id, kind, current_only)

    @property
    def registry_lookup(self) -> Registry:
        return Registry(self.registry, self.tenants, self.users)

    @property
    def booking_service(self) -> BookingService:
        return BookingService(self.bookings, self.slot_claims)


def build_repositories(settings) -> tuple[Repositories, Callable[[], Awaitable[None]]]:
    """Create one async CosmosClient and a container client per container name.

    Returns the Repositories and an async ``close`` callable for client and credential.
    Nothing connects until the first operation.
    """
    from azure.cosmos.aio import CosmosClient

    if not settings.cosmos_endpoint:
        raise RuntimeError("COSMOS_ENDPOINT is not set")
    kwargs: dict = {}
    if os.environ.get("COSMOS_EMULATOR") == "1":
        kwargs["connection_verify"] = False
    credential = None
    if settings.cosmos_key:
        client = CosmosClient(settings.cosmos_endpoint, credential=settings.cosmos_key, **kwargs)
    else:
        from azure.identity.aio import DefaultAzureCredential

        credential = DefaultAzureCredential()
        client = CosmosClient(settings.cosmos_endpoint, credential=credential, **kwargs)
    database = client.get_database_client(settings.cosmos_database)
    repos = Repositories(
        **{name: database.get_container_client(name) for name in CONTAINER_NAMES}
    )

    async def close() -> None:
        await client.close()
        if credential is not None:
            await credential.close()

    return repos, close


_repositories: Repositories | None = None


def set_repositories(repos: Repositories | None) -> None:
    global _repositories
    _repositories = repos


def get_repositories() -> Repositories:
    if _repositories is None:
        raise RuntimeError("Repositories are not initialised")
    return _repositories


def get_repos() -> Repositories:
    """FastAPI dependency."""
    return get_repositories()
