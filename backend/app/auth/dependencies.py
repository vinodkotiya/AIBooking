"""Admin authentication and tenant resolution dependency."""
from __future__ import annotations

from dataclasses import dataclass

from bson import ObjectId
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt_validator import JwtError, JwtValidator, get_validator
from app.auth.identity import Identity, IdentityError, identity_from_claims
from app.db import Repositories, get_repos

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AdminContext:
    tenant_id: ObjectId
    user_id: ObjectId
    role: str


async def get_current_identity(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    validator: JwtValidator = Depends(get_validator),
) -> Identity:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    try:
        claims = await validator.validate(creds.credentials)
        return identity_from_claims(claims)
    except (JwtError, IdentityError):
        raise HTTPException(status_code=401, detail="Invalid or missing token")


async def find_user_for_identity(repos: Repositories, identity: Identity) -> dict | None:
    """Look up the user by oid first, then by email. No caching."""
    user = await repos.registry_lookup.find_user("oid", identity.oid)
    if user is None:
        user = await repos.registry_lookup.find_user("email", identity.email)
    return user


async def get_current_admin(
    identity: Identity = Depends(get_current_identity),
    repos: Repositories = Depends(get_repos),
) -> AdminContext:
    # The Entra `tid` claim is intentionally never read: tenant comes from the user record.
    user = await find_user_for_identity(repos, identity)
    if user is None:
        raise HTTPException(status_code=403, detail="No user record")
    return AdminContext(
        tenant_id=user["tenant_id"],
        user_id=user["_id"],
        role=user.get("role", "admin"),
    )