"""Registry: global uniqueness claims and lookups for tenant slug, user oid and user email.

Each registry document's partition key value (stored in ``tenant_id``) is the lookup key
itself, so ``create_item`` is an atomic, global uniqueness check and lookups are point reads.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError

from app.repo.codec import from_item
from app.repo.container import Container

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
UNSET_OID_PREFIX = "unset-"


def is_valid_slug(slug: Any) -> bool:
    return isinstance(slug, str) and SLUG_RE.match(slug) is not None


def normalize_email(email: str) -> str:
    return email.strip().lower()


def slug_key(slug: str) -> str:
    return f"slug:{slug}"


def oid_key(oid: str) -> str:
    return f"oid:{oid}"


def email_key(email: str) -> str:
    return "email:" + hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()


def is_unset_oid(oid: Any) -> bool:
    """True for the per-user sentinel stored when a user has no real oid."""
    return isinstance(oid, str) and oid.startswith(UNSET_OID_PREFIX)


def registry_doc(key: str, type_: str, target_tenant_id: str, user_id: str | None = None) -> dict:
    doc = {"id": key, "tenant_id": key, "type": type_, "target_tenant_id": str(target_tenant_id)}
    if user_id is not None:
        doc["user_id"] = str(user_id)
    return doc


class Registry:
    def __init__(self, registry: Container, tenants: Container, users: Container) -> None:
        self.registry = registry
        self.tenants = tenants
        self.users = users

    async def _read_claim(self, key: str) -> dict | None:
        try:
            return await self.registry.read_item(key, key)
        except CosmosResourceNotFoundError:
            return None

    async def find_tenant_by_slug(self, slug: str) -> dict | None:
        if not is_valid_slug(slug):
            return None
        claim = await self._read_claim(slug_key(slug))
        if claim is None:
            return None
        tid = claim["target_tenant_id"]
        try:
            item = await self.tenants.read_item(tid, tid)
        except CosmosResourceNotFoundError:
            return None
        return from_item(item)

    async def find_user(self, kind: str, value: str) -> dict | None:
        if kind == "oid":
            if not value or is_unset_oid(value):
                return None
            key = oid_key(value)
        elif kind == "email":
            if not value or not normalize_email(value):
                return None
            key = email_key(value)
        else:
            raise ValueError(f"unknown user lookup kind: {kind!r}")
        claim = await self._read_claim(key)
        if claim is None or not claim.get("user_id"):
            return None
        try:
            item = await self.users.read_item(claim["user_id"], claim["target_tenant_id"])
        except CosmosResourceNotFoundError:
            return None
        return from_item(item)

    async def _ensure(self, doc: dict) -> None:
        try:
            await self.registry.create_item(doc)
        except CosmosResourceExistsError:
            pass

    async def reindex(self) -> None:
        """Recreate missing registry docs from tenants and users (cross-partition; repair only)."""
        async for t in self.tenants.query_items("SELECT * FROM c", None, None):
            slug = t.get("tenant_slug")
            if is_valid_slug(slug):
                await self._ensure(registry_doc(slug_key(slug), "slug", t["id"]))
        async for u in self.users.query_items("SELECT * FROM c", None, None):
            tid, uid = u["tenant_id"], u["id"]
            oid = u.get("oid")
            if oid and not is_unset_oid(oid):
                await self._ensure(registry_doc(oid_key(oid), "oid", tid, uid))
            email = u.get("email")
            if email and normalize_email(email):
                doc = registry_doc(email_key(email), "email", tid, uid)
                doc["email"] = normalize_email(email)
                await self._ensure(doc)
