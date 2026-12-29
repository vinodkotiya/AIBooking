"""Claim-first tenant and user creation with compensation (see design: registry)."""
from __future__ import annotations

from typing import Any

from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError
from bson import ObjectId

from app.repo.codec import to_item
from app.repo.registry import (
    UNSET_OID_PREFIX,
    email_key,
    is_valid_slug,
    normalize_email,
    oid_key,
    registry_doc,
    slug_key,
)


class SlugTaken(Exception):
    pass


class UserExists(Exception):
    pass


async def _release(registry, keys: list[str]) -> None:
    for key in keys:
        try:
            await registry.delete_item(key, key)
        except CosmosResourceNotFoundError:
            pass
        except Exception:  # best effort; an orphan claim must not mask the original error
            pass


async def create_tenant(repos: Any, tenant: dict) -> ObjectId:
    """Claim the slug, then create the tenant. ``repos`` exposes ``registry`` and ``tenants``."""
    tid = tenant.get("_id") or ObjectId()
    slug = tenant["tenant_slug"]
    if not is_valid_slug(slug):
        raise ValueError(f"invalid tenant slug: {slug!r}")
    key = slug_key(slug)
    try:
        await repos.registry.create_item(registry_doc(key, "slug", str(tid)))
    except CosmosResourceExistsError:
        raise SlugTaken(slug)
    try:
        await repos.tenants.create_item(to_item({**tenant, "_id": tid, "tenant_id": tid}))
    except BaseException:
        await _release(repos.registry, [key])
        raise
    return tid


async def create_user(repos: Any, user: dict) -> ObjectId:
    """Claim oid (if real) then email, then create the user in its tenant partition.

    Container unique keys on users (/oid, /email) treat a missing field as null, so two users
    without an oid would collide. Every stored user therefore carries an ``oid``: the real one,
    or the per-user sentinel ``unset-<user_id>``. No registry claim is made for the sentinel.
    """
    uid = user.get("_id") or ObjectId()
    tid = user["tenant_id"]
    email = normalize_email(user.get("email") or "")
    if not email:
        raise ValueError("user email is required")
    oid = user.get("oid") or None
    keys: list[tuple[str, str]] = []  # (key, type)
    if oid:
        keys.append((oid_key(oid), "oid"))
    keys.append((email_key(email), "email"))

    held: list[str] = []
    try:
        for key, type_ in keys:
            doc = registry_doc(key, type_, str(tid), str(uid))
            if type_ == "email":
                doc["email"] = email
            try:
                await repos.registry.create_item(doc)
            except CosmosResourceExistsError:
                raise UserExists(key)
            held.append(key)
        stored = {**user, "_id": uid, "email": email, "oid": oid or f"{UNSET_OID_PREFIX}{uid}"}
        await repos.users.create_item(to_item(stored))
    except BaseException:
        await _release(repos.registry, held)
        raise
    return uid
