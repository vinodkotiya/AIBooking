"""Admin: create, rotate, inspect and revoke the tenant API key for the AI booking API."""
from __future__ import annotations

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceNotFoundError,
)
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.timeutil import utc_now
from app.repo.api_keys import (
    display_prefix,
    hash_api_key,
    new_api_key,
    register_key,
    unregister_hash,
)
from app.repo.codec import encode_datetime

router = APIRouter(prefix="/api/admin/api-key", tags=["admin-api-key"])

_MAX_ATTEMPTS = 3


def _status(doc: dict) -> dict:
    return {
        "has_key": bool(doc.get("api_key_hash")),
        "key_prefix": doc.get("api_key_prefix") or None,
        "created_at": doc.get("api_key_created_at") or None,
    }


async def _read(repos: Repositories, admin: AdminContext) -> dict:
    tid = str(admin.tenant_id)
    try:
        return await repos.tenants.read_item(tid, tid)
    except CosmosResourceNotFoundError:
        raise HTTPException(404, "Tenant not found")


async def _write(repos: Repositories, admin: AdminContext, mutate) -> dict:
    tid = str(admin.tenant_id)
    for _ in range(_MAX_ATTEMPTS):
        doc = await _read(repos, admin)
        etag = doc.get("_etag")
        body = {k: v for k, v in doc.items() if k != "_etag"}
        old_hash = body.get("api_key_hash")
        mutate(body)
        try:
            saved = await repos.tenants.replace_item(
                tid, body, etag=etag, match_condition=MatchConditions.IfNotModified
            )
        except CosmosAccessConditionFailedError:
            continue
        return {"saved": saved, "old_hash": old_hash}
    raise HTTPException(409, "Tenant was modified concurrently; retry")


@router.get("")
async def get_api_key_status(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    return _status(await _read(repos, admin))


@router.post("", status_code=201)
async def create_api_key(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    """Create a key, or replace the current one. The full key is returned only here."""
    key = new_api_key()
    await register_key(repos, admin.tenant_id, key)
    created = encode_datetime(utc_now())

    def mutate(body: dict) -> None:
        body["api_key_hash"] = hash_api_key(key)
        body["api_key_prefix"] = display_prefix(key)
        body["api_key_created_at"] = created

    try:
        result = await _write(repos, admin, mutate)
    except BaseException:
        await unregister_hash(repos, hash_api_key(key))
        raise
    await unregister_hash(repos, result["old_hash"])
    return {**_status(result["saved"]), "api_key": key}


@router.delete("", status_code=204)
async def revoke_api_key(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> None:
    def mutate(body: dict) -> None:
        for k in ("api_key_hash", "api_key_prefix", "api_key_created_at"):
            body.pop(k, None)

    result = await _write(repos, admin, mutate)
    await unregister_hash(repos, result["old_hash"])
