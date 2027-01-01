"""Public "find my booking" endpoint: emails the manage links for upcoming bookings.

The response is identical whether or not bookings exist (Requirement 14.1). The
lookup and the send run in a background task. Logs never contain the email.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.db import Repositories, get_repos
from app.domain.schema import SCHEMA_VERSION
from app.domain.timeutil import utc_now
from app.domain.validation import is_valid_email
from app.email import notify
from app.ratelimit import (
    SlidingWindowRateLimiter,
    client_ip,
    get_manage_links_email_limiter,
    get_manage_links_ip_limiter,
    manage_links_email_key,
)
from app.repo.codec import encode_datetime, from_item
from app.routers.public import get_tenant_by_slug

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/public/tenants", tags=["public"])

MAX_BOOKINGS = 10

_QUERY = (
    "SELECT * FROM c WHERE LOWER(c.customer_email) = @email "
    "AND c.status IN (@s1, @s2) AND c.end_datetime > @now "
    "AND c.schema_version = @sv ORDER BY c.start_datetime ASC"
)


class ManageLinksIn(BaseModel):
    email: str


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many requests",
        headers={"Retry-After": str(max(1, retry_after))},
    )


async def send_manage_links_task(repos: Repositories, tenant: dict[str, Any], email: str) -> None:
    """Find the upcoming bookings for the email and send one links email. Never raises."""
    try:
        tid = tenant.get("_id", tenant.get("id"))
        rows = [
            from_item(i)
            async for i in repos.bookings.query_items(
                query=_QUERY,
                parameters=[
                    {"name": "@email", "value": email.lower()},
                    {"name": "@s1", "value": "pending"},
                    {"name": "@s2", "value": "confirmed"},
                    {"name": "@now", "value": encode_datetime(utc_now())},
                    {"name": "@sv", "value": SCHEMA_VERSION},
                ],
                partition_key=str(tid),
            )
        ]
        rows = rows[:MAX_BOOKINGS]
        if not rows:
            return
        await notify.send_manage_links_email(repos, tenant, email, rows)
    except Exception as exc:
        logger.error("Manage links lookup failed: %s", type(exc).__name__)


@router.post("/{slug}/manage-links", status_code=202)
async def request_manage_links(
    slug: str,
    body: ManageLinksIn,
    request: Request,
    repos: Repositories = Depends(get_repos),
    ip_limiter: SlidingWindowRateLimiter = Depends(get_manage_links_ip_limiter),
    email_limiter: SlidingWindowRateLimiter = Depends(get_manage_links_email_limiter),
) -> dict[str, str]:
    email = body.email.strip()
    if not is_valid_email(email):
        raise HTTPException(status_code=422, detail="Invalid email address")
    tenant = await get_tenant_by_slug(repos, slug)

    # Count every request, whether or not bookings exist.
    ip_wait = ip_limiter.check(client_ip(request))
    if ip_wait is not None:
        raise _too_many(ip_wait)
    email_wait = email_limiter.check(manage_links_email_key(slug, email))
    if email_wait is not None:
        raise _too_many(email_wait)

    try:
        task = asyncio.get_running_loop().create_task(
            send_manage_links_task(repos, tenant, email)
        )
        notify._PENDING.add(task)
        task.add_done_callback(notify._PENDING.discard)
    except Exception as exc:
        logger.error("Could not schedule manage links email: %s", type(exc).__name__)

    return {
        "message": f"If you have upcoming bookings, we've emailed the links to {email}."
    }
