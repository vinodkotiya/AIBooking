"""Onboarding helpers: slug, tenant name and timezone derivation (pure functions)."""
from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from azure.cosmos.exceptions import CosmosResourceNotFoundError
from bson import ObjectId

from app.auth.dependencies import find_user_for_identity
from app.auth.identity import Identity
from app.db import Repositories
from app.domain.models import Provider, Tenant
from app.domain.validation import validate_timezone
from app.repo.codec import from_item
from app.repo.registry import email_key, is_unset_oid, is_valid_slug, normalize_email, oid_key, slug_key
from app.tenancy.provisioning import SlugTaken, UserExists, _release, create_tenant, create_user

logger = logging.getLogger(__name__)

RESERVED_SLUGS: frozenset[str] = frozenset({
    "admin", "api", "app", "auth", "book", "login", "logout", "signin", "signup",
    "static", "assets", "health", "me", "onboarding", "profile", "www", "root",
    "support", "help", "about", "terms", "privacy", "settings", "billing",
})
MAX_SLUG_BASE = 40
DEFAULT_SLUG_BASE = "business"
MAX_NAME_LENGTH = 100

_NON_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    s = _NON_SLUG.sub("-", folded.lower()).strip("-")
    s = s[:MAX_SLUG_BASE].strip("-")
    return s or DEFAULT_SLUG_BASE


def slug_candidates(base: str, limit: int = 100) -> Iterator[str]:
    """Yield base (unless reserved), then base-2, base-3, ... up to `limit` values."""
    if not is_valid_slug(base):
        base = DEFAULT_SLUG_BASE
    yielded = 0
    n = 1
    while yielded < limit:
        cand = base if n == 1 else f"{base}-{n}"
        n += 1
        if cand in RESERVED_SLUGS or not is_valid_slug(cand):
            continue
        yielded += 1
        yield cand


def derive_tenant_name(identity: Identity) -> str:
    name = (identity.name or "").strip()
    if name:
        return name[:MAX_NAME_LENGTH].strip() or DEFAULT_SLUG_BASE
    local = (identity.email or "").split("@", 1)[0].strip()
    return local[:MAX_NAME_LENGTH] or DEFAULT_SLUG_BASE


def resolve_timezone(submitted: str | None) -> str:
    if isinstance(submitted, str) and submitted:
        try:
            return validate_timezone(submitted)
        except ValueError:
            pass
    return "UTC"


# ------------------------------------------------------------------ service


@dataclass
class OnboardingResult:
    user: dict
    tenant: dict
    created: bool


class OnboardingFailed(Exception):
    pass


class EmailInUse(Exception):
    pass


async def _read_tenant(repos: Repositories, tenant_id) -> dict | None:
    tid = str(tenant_id)
    try:
        return from_item(await repos.tenants.read_item(tid, tid))
    except CosmosResourceNotFoundError:
        return None


async def _existing_result(repos: Repositories, identity: Identity, user: dict) -> OnboardingResult:
    stored_oid = user.get("oid")
    if stored_oid and not is_unset_oid(stored_oid) and stored_oid != identity.oid:
        raise EmailInUse()
    tenant = await _read_tenant(repos, user["tenant_id"])
    if tenant is None:
        raise OnboardingFailed()
    return OnboardingResult(user, tenant, created=False)


async def _oid_claim_exists(repos: Repositories, oid: str) -> bool:
    key = oid_key(oid)
    try:
        await repos.registry.read_item(key, key)
        return True
    except CosmosResourceNotFoundError:
        return False


async def _await_winner(
    repos: Repositories,
    identity: Identity,
    poll_interval: float,
    poll_timeout: float,
) -> OnboardingResult | None:
    """Wait for a concurrent onboarding of the same oid.

    Returns the finished result, or None when the winner rolled back (its oid claim is gone).
    Raises OnboardingFailed on timeout.
    """
    deadline = time.monotonic() + poll_timeout
    while True:
        user = await find_user_for_identity(repos, identity)
        if user is not None:
            tenant = await _read_tenant(repos, user["tenant_id"])
            if tenant is not None:
                return OnboardingResult(user, tenant, created=False)
        elif not await _oid_claim_exists(repos, identity.oid):
            return None
        if time.monotonic() >= deadline:
            raise OnboardingFailed()
        await asyncio.sleep(poll_interval)


async def _create_tenant_with_slug(repos: Repositories, tid: ObjectId, name: str, tz: str) -> dict:
    for slug in slug_candidates(slugify(name)):
        tenant = Tenant(_id=tid, name=name, tenant_slug=slug, timezone=tz, currency="CAD").model_dump(by_alias=True)
        try:
            await create_tenant(repos, tenant)
        except SlugTaken:
            continue
        return tenant
    raise OnboardingFailed()


async def _create_owner_provider(repos: Repositories, tid: ObjectId, name: str) -> ObjectId:
    """Insert the owner's active provider (no weekly hours, no buffer) in the tenant partition."""
    provider = Provider(tenant_id=tid, name=name, active=True, buffer_minutes=0, weekly_hours=[])
    return await repos.scoped("services", tid, kind="provider").insert(provider.model_dump(by_alias=True))


async def _compensate_tenant(repos: Repositories, tenant: dict, provider_id: ObjectId | None) -> None:
    """Undo tenant creation in order: provider, tenant doc, slug registry key."""
    tid = tenant["_id"]
    if provider_id is not None:
        try:
            await repos.services.delete_item(str(provider_id), str(tid))
        except Exception:
            pass
    try:
        await repos.tenants.delete_item(str(tid), str(tid))
    except Exception:
        pass
    await _release(repos.registry, [slug_key(tenant["tenant_slug"])])


async def _compensate_user(repos: Repositories, uid: ObjectId, tid: ObjectId, identity: Identity) -> None:
    try:
        await repos.users.delete_item(str(uid), str(tid))
    except Exception:
        pass
    await _release(repos.registry, [oid_key(identity.oid), email_key(normalize_email(identity.email))])


async def onboard(
    repos: Repositories,
    identity: Identity,
    timezone: str | None,
    *,
    poll_interval: float = 0.1,
    poll_timeout: float = 5.0,
) -> OnboardingResult:
    for _ in range(2):  # second pass only after a winner rolled back
        existing = await find_user_for_identity(repos, identity)
        if existing is not None:
            return await _existing_result(repos, identity, existing)

        tid, uid = ObjectId(), ObjectId()
        user_doc = {
            "_id": uid,
            "tenant_id": tid,
            "oid": identity.oid,
            "email": normalize_email(identity.email),
            "role": "admin",
        }
        try:
            await create_user(repos, user_doc)
        except UserExists as e:
            if str(e).startswith("oid:"):
                result = await _await_winner(repos, identity, poll_interval, poll_timeout)
                if result is not None:
                    return result
                continue
            raise EmailInUse()
        except Exception as e:
            logger.exception("onboarding: user creation failed")
            raise OnboardingFailed() from e

        tenant: dict | None = None
        provider_id: ObjectId | None = None
        try:
            name = derive_tenant_name(identity)
            tenant = await _create_tenant_with_slug(repos, tid, name, resolve_timezone(timezone))
            provider_id = await _create_owner_provider(repos, tid, name)
        except BaseException as e:
            if tenant is not None:
                await _compensate_tenant(repos, tenant, provider_id)
            await _compensate_user(repos, uid, tid, identity)
            if isinstance(e, OnboardingFailed):
                raise
            if isinstance(e, Exception):
                logger.exception("onboarding: tenant or owner provider creation failed")
                raise OnboardingFailed() from e
            raise
        return OnboardingResult(user_doc, tenant, created=True)
    raise OnboardingFailed()
