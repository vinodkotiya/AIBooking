"""First-sign-in onboarding: POST /api/onboarding (Req 6.9, 7.1, 9.2, 10.2)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel

from app.auth.identity import Identity
from app.db import Repositories, get_repos
from app.ratelimit import onboarding_rate_limit
from app.routers.me import provisioned_body
from app.tenancy.onboarding import EmailInUse, OnboardingFailed, onboard

logger = logging.getLogger(__name__)

router = APIRouter(tags=["onboarding"])


class OnboardingIn(BaseModel):
    # Any string is accepted; an invalid zone falls back to UTC in the service.
    timezone: str | None = None


@router.post("/api/onboarding")
async def create_onboarding(
    response: Response,
    body: OnboardingIn = Body(default_factory=OnboardingIn),
    identity: Identity = Depends(onboarding_rate_limit),
    repos: Repositories = Depends(get_repos),
) -> dict:
    try:
        result = await onboard(repos, identity, body.timezone)
    except EmailInUse:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    except OnboardingFailed:
        logger.exception("onboarding failed")
        raise HTTPException(status_code=500, detail="Onboarding failed")
    response.status_code = 201 if result.created else 200
    return provisioned_body(result.user, result.tenant, identity)
