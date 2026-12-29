"""Admin authentication and tenant resolution dependency."""
from __future__ import annotations

from dataclasses import dataclass

from bson import ObjectId
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt_validator import JwtError, JwtValidator, get_validator
from app.db import Repositories, get_repos

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AdminContext:
    tenant_id: ObjectId
    user_id: ObjectId
    role: str


async def get_current_admin(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    repos: Repositories = Depends(get_repos),
    validator: JwtValidator = Depends(get_validator),
) -> AdminContext:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    try:
        claims = await validator.validate(creds.credentials)
    except JwtError:
        raise HTTPException(status_code=401, detail="Invalid or missing token")

    # The users lookup runs on every request (no caching). The Entra `tid`
    # claim is intentionally never read: tenant comes from the user record.
    user = None
    oid = claims.get("oid")
    if isinstance(oid, str) and oid:
        user = await repos.registry_lookup.find_user("oid", oid)
    if user is None:
        email = claims.get("email") or claims.get("preferred_username")
        if isinstance(email, str) and email:
            user = await repos.registry_lookup.find_user("email", email)
    if user is None:
        raise HTTPException(status_code=403, detail="No user record")

    return AdminContext(
        tenant_id=user["tenant_id"],
        user_id=user["_id"],
        role=user.get("role", "admin"),
    )
