"""Tenant API keys for the AI booking API (/api/v1).

Only the SHA-256 hash of a key is stored. The registry document ``apikey:{hash}`` maps the
hash to the tenant, so resolving a key is two point reads. The tenant document keeps the
hash, a short display prefix and the creation time so a key can be shown and revoked.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from typing import Any

from azure.cosmos.exceptions import CosmosResourceNotFoundError

from app.repo.codec import from_item
from app.repo.registry import registry_doc

KEY_PREFIX = "okb_"
KEY_RE = re.compile(r"^okb_[A-Za-z0-9_-]{43}$")


def new_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def registry_key(key_hash: str) -> str:
    return f"apikey:{key_hash}"


def display_prefix(key: str) -> str:
    """First characters of a key, safe to show (e.g. ``okb_AbCd1234``)."""
    return key[: len(KEY_PREFIX) + 8]


async def register_key(repos: Any, tenant_id: Any, key: str) -> None:
    kh = hash_api_key(key)
    await repos.registry.create_item(registry_doc(registry_key(kh), "apikey", str(tenant_id)))


async def unregister_hash(repos: Any, key_hash: str | None) -> None:
    if not key_hash:
        return
    k = registry_key(key_hash)
    try:
        await repos.registry.delete_item(k, k)
    except CosmosResourceNotFoundError:
        pass


async def find_tenant_by_api_key(repos: Any, key: Any) -> dict | None:
    """Return the tenant (domain dict) for an API key, or None when malformed or unknown."""
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        return None
    k = registry_key(hash_api_key(key))
    try:
        reg = await repos.registry.read_item(k, k)
    except CosmosResourceNotFoundError:
        return None
    tid = reg.get("target_tenant_id")
    if not tid:
        return None
    try:
        item = await repos.tenants.read_item(tid, tid)
    except CosmosResourceNotFoundError:
        return None
    return from_item(item)
