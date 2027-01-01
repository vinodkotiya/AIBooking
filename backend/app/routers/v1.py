"""Booking tools for AI agents, versioned under /api/v1.

A thin, additive layer over the existing public and manage routes. Each operation has a stable
``operation_id`` (list_services, list_providers, get_availability, create_booking, get_booking,
cancel_booking, reschedule_booking) so any model can use the OpenAPI file as its tool list:
``GET /api/v1/openapi.json`` (OpenAPI 3.1, only these operations).

Tenant: send the ``X-API-Key`` header (the key is bound to one business) or the
``tenant_slug`` query parameter. Bookings are then addressed by their secret ``manage_token``.
"""
from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Security
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from app.config import get_settings
from app.db import Repositories, get_repos
from app.domain.models import BookingIn, Provider, Service
from app.domain.schema import sort_providers, visible_providers
from app.domain.v1_models import (
    AvailabilityOut,
    BookingOut,
    CreateBookingIn,
    ErrorOut,
    ProvidersOut,
    RescheduleBookingIn,
    ServicesOut,
)
from app.ratelimit import SlidingWindowRateLimiter, client_ip
from app.repo.api_keys import find_tenant_by_api_key, hash_api_key
from app.routers import manage as manage_routes
from app.routers import public as public_routes
from app.tenancy.repository import Cond, parse_or_skip

API_VERSION = "1.0.0"
PREFIX = "/api/v1"
TAG = "booking-tools"

router = APIRouter(prefix=PREFIX, tags=[TAG])

api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    scheme_name="ApiKeyAuth",
    description=(
        "Tenant API key (starts with `okb_`). The key is bound to one business, so no "
        "`tenant_slug` is needed. Create it in the admin dashboard. "
        "Alternative to the key: pass the public business handle as `tenant_slug`."
    ),
)

# Per caller (API key, else IP). Agent platforms share IPs, so the limits are generous.
_limiter = SlidingWindowRateLimiter(limit=120, window_seconds=60.0)
_write_limiter = SlidingWindowRateLimiter(limit=30, window_seconds=60.0)

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorOut, "description": "Unknown or revoked X-API-Key."},
    400: {"model": ErrorOut, "description": "Missing or conflicting business identification."},
    404: {"model": ErrorOut, "description": "Business, service or booking not found."},
    409: {"model": ErrorOut, "description": "Not allowed now (slot taken, too close to start, already cancelled)."},
    422: {"description": "Invalid input."},
    429: {"model": ErrorOut, "description": "Too many requests. Wait `Retry-After` seconds."},
}


def _too_many(wait: int) -> HTTPException:
    return HTTPException(429, "Too many requests", headers={"Retry-After": str(max(1, wait))})


def _check(limiter: SlidingWindowRateLimiter, key: str) -> None:
    wait = limiter.check(key)
    if wait is not None:
        raise _too_many(wait)


def _caller_key(request: Request, api_key: str | None) -> str:
    return "k:" + hash_api_key(api_key) if api_key else "ip:" + client_ip(request)


async def rate_limited(request: Request) -> None:
    _check(_limiter, _caller_key(request, request.headers.get("x-api-key")))


async def write_rate_limited(request: Request) -> None:
    _check(_write_limiter, _caller_key(request, request.headers.get("x-api-key")))


async def resolve_tenant(
    request: Request,
    api_key: str | None = Security(api_key_header),
    tenant_slug: str | None = Query(
        default=None,
        description="Business handle (the `t` in the booking link, e.g. `acme-spa`). "
        "Not needed when the `X-API-Key` header is sent.",
        examples=["acme-spa"],
    ),
    repos: Repositories = Depends(get_repos),
) -> dict:
    _check(_limiter, _caller_key(request, api_key))
    tenant: dict | None = None
    if api_key:
        tenant = await find_tenant_by_api_key(repos, api_key)
        if tenant is None:
            raise HTTPException(401, "Invalid API key")
        if tenant_slug and tenant_slug != tenant.get("tenant_slug"):
            raise HTTPException(400, "tenant_slug does not match the API key")
    elif tenant_slug:
        tenant = await public_routes.get_tenant_by_slug(repos, tenant_slug)
    else:
        raise HTTPException(
            400, "Identify the business: send the X-API-Key header or the tenant_slug query parameter."
        )
    return {**tenant, "timezone": public_routes._tenant_timezone(tenant)}


# ------------------------------------------------------------------ helpers


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _when(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
        return f"{d.date().isoformat()} at {d.strftime('%H:%M')}"
    except ValueError:
        return iso


def _booking_out(d: dict, message: str, token: str | None) -> BookingOut:
    return BookingOut(
        manage_token=token,
        booking_ref=d["booking_ref"],
        status=d["status"],
        service_name=d.get("service_name") or "",
        provider_name=d.get("provider_name"),
        start_datetime=d["start_datetime"],
        end_datetime=d["end_datetime"],
        timezone=d["timezone"],
        duration_minutes=int(d.get("duration_minutes") or 0),
        price=d.get("price"),
        currency=d.get("currency"),
        payment_url=d.get("payment_url"),
        session_type=d.get("session_type"),
        location=d.get("location"),
        meeting_link=d.get("meeting_link"),
        manage_url=d.get("manage_url"),
        can_cancel=d.get("can_cancel"),
        can_reschedule=d.get("can_reschedule"),
        reason=d.get("reason"),
        cutoff_hours=d.get("cutoff_hours"),
        message=message,
    )


def _summary(d: dict) -> str:
    who = f" with {d['provider_name']}" if d.get("provider_name") else ""
    return f"{d.get('service_name') or 'Appointment'}{who} on {_when(d['start_datetime'])} ({d['timezone']})"


# -------------------------------------------------------------------- tools


@router.get(
    "/services",
    operation_id="list_services",
    summary="List bookable services",
    response_model=ServicesOut,
    responses={k: _ERRORS[k] for k in (400, 401, 404, 429)},
)
async def list_services(
    tenant: dict = Depends(resolve_tenant),
    repos: Repositories = Depends(get_repos),
) -> ServicesOut:
    """Start here. Returns every service the business offers, with its provider and the
    allowed durations and prices.

    Business rules: a booking must use one of the listed `durations` for its service. Each
    service belongs to one provider. `price` is null when the business hides prices. Times
    elsewhere in this API are in the business `timezone`.
    """
    scoped = repos.scoped("services", tenant["_id"], "service")
    pscoped = repos.scoped("services", tenant["_id"], "provider")
    active = [Cond("active", "=", True)]
    providers = {
        str(d["_id"]): d for d in await pscoped.list(active) if parse_or_skip(Provider, d) is not None
    }
    out = []
    for doc in await scoped.list(active):
        if parse_or_skip(Service, doc) is None:
            continue
        prov = providers.get(str(doc.get("provider_id")))
        if prov is None:
            continue
        pub = public_routes._public_service(doc)
        out.append(
            {
                "service_id": pub["id"],
                "name": pub["name"],
                "description": pub.get("description"),
                "provider_id": str(prov["_id"]),
                "provider_name": prov.get("name") or "",
                "session_type": pub.get("session_type"),
                "booking_type": pub.get("booking_type"),
                "durations": [
                    {
                        "duration_minutes": dp["duration_minutes"],
                        "price": None if dp["price"] is None else f"{Decimal(dp['price']):.2f}",
                    }
                    for dp in pub["duration_prices"]
                ],
            }
        )
    out.sort(key=lambda s: (s["provider_name"].casefold(), s["name"].casefold()))
    return ServicesOut(
        timezone=tenant["timezone"],
        currency=tenant.get("currency") or "CAD",
        services=out,
        message=f"{_plural(len(out), 'service')} available." if out else "No services are available.",
    )


@router.get(
    "/providers",
    operation_id="list_providers",
    summary="List providers (staff)",
    response_model=ProvidersOut,
    responses={k: _ERRORS[k] for k in (400, 401, 404, 429)},
)
async def list_providers(
    tenant: dict = Depends(resolve_tenant),
    repos: Repositories = Depends(get_repos),
) -> ProvidersOut:
    """Lists the people or resources customers can book, with the services each one offers.
    Only providers with at least one active service are listed. Usually you only need
    `list_services`, which already names the provider of each service.
    """
    active = [Cond("active", "=", True)]
    providers = [
        d
        for d in await repos.scoped("services", tenant["_id"], "provider").list(active)
        if parse_or_skip(Provider, d) is not None
    ]
    services = [
        d
        for d in await repos.scoped("services", tenant["_id"], "service").list(active)
        if parse_or_skip(Service, d) is not None
    ]
    out = []
    for p in sort_providers(visible_providers(providers, services)):
        pub = public_routes._public_provider(p)
        out.append(
            {
                "provider_id": pub["id"],
                "name": pub["name"],
                "description": pub["description"] or None,
                "weekly_availability": pub["availability"],
                "service_ids": [str(s["_id"]) for s in services if s.get("provider_id") == p["_id"]],
            }
        )
    return ProvidersOut(
        timezone=tenant["timezone"],
        providers=out,
        message=f"{_plural(len(out), 'provider')} available." if out else "No providers are available.",
    )


@router.get(
    "/availability",
    operation_id="get_availability",
    summary="Check open appointment times",
    response_model=AvailabilityOut,
    responses={k: _ERRORS[k] for k in (400, 401, 404, 409, 429)},
)
async def get_availability(
    request: Request,
    on_date: date_type | None = Query(
        default=None,
        alias="date",
        description="Day to check (YYYY-MM-DD, business timezone). Omit it to get the next days "
        "that have any open time (`available_dates`).",
        examples=["2026-03-05"],
    ),
    service_id: str | None = Query(default=None, description="From list_services.", examples=["665f1c2e9b1e8a0012345678"]),
    duration_minutes: int | None = Query(
        default=None, description="One of the service's durations. Required with `service_id`.", examples=[30]
    ),
    manage_token: str | None = Query(
        default=None,
        description="To find new times for an existing booking (reschedule), pass its "
        "`manage_token` instead of `service_id` and `duration_minutes`.",
    ),
    days: int = Query(28, ge=1, le=60, description="How many days ahead to scan when `date` is omitted."),
    api_key: str | None = Security(api_key_header),
    tenant_slug: str | None = Query(default=None, description="Business handle; not needed with X-API-Key."),
    repos: Repositories = Depends(get_repos),
) -> AvailabilityOut:
    """Returns open start times. Workflow: call with `date` to get `slots`, or without `date` to
    see which days are open (`available_dates`) and then call again for one day.

    Business rules: slots already respect the provider's working hours, existing bookings,
    blocked time and the buffer the business keeps between appointments, and exclude times in the
    past. Slot times are ISO 8601 with a UTC offset in the business timezone.

    Identification: new bookings need `service_id` + `duration_minutes` (and the business via
    `X-API-Key` or `tenant_slug`). A reschedule needs only `manage_token`.
    """
    if manage_token:
        _check(_limiter, _caller_key(request, api_key))
        if on_date is not None:
            res = await manage_routes.get_slots(token=manage_token, date=on_date, repos=repos)
            slots, dates = res["slots"], []
        else:
            res = await manage_routes.get_dates(token=manage_token, from_=None, days=days, repos=repos)
            slots, dates = [], res["dates"]
        duration = int(res.get("duration") or 0)
        if not duration:
            ctx = await manage_routes._load_ctx(repos, manage_token)
            duration = int(ctx.booking.get("duration_minutes") or 0)
        sid = None
        tz = res["timezone"]
    else:
        if not service_id or duration_minutes is None:
            raise HTTPException(
                400, "Provide service_id and duration_minutes (or manage_token to reschedule)."
            )
        tenant = await resolve_tenant(request, api_key, tenant_slug, repos)
        slug = tenant["tenant_slug"]
        if on_date is not None:
            res = await public_routes.get_slots(
                slug=slug, service_id=service_id, date=on_date, duration=duration_minutes, repos=repos
            )
            slots, dates = res["slots"], []
        else:
            res = await public_routes.get_available_dates(
                slug=slug, service_id=service_id, duration=duration_minutes, from_=None, days=days, repos=repos
            )
            slots, dates = [], res["dates"]
        duration, sid, tz = duration_minutes, service_id, res["timezone"]

    if on_date is not None:
        msg = (
            f"{_plural(len(slots), 'open time')} on {on_date.isoformat()}."
            if slots
            else f"No open times on {on_date.isoformat()}. Try another day."
        )
    else:
        msg = (
            f"{_plural(len(dates), 'day')} with open times. Call again with `date` to see the times."
            if dates
            else "No open days found in this range."
        )
    return AvailabilityOut(
        timezone=tz,
        service_id=sid,
        duration_minutes=duration,
        date=on_date.isoformat() if on_date else None,
        slots=slots,
        available_dates=dates,
        message=msg,
    )


@router.post(
    "/bookings",
    operation_id="create_booking",
    summary="Book an appointment",
    status_code=201,
    response_model=BookingOut,
    responses={k: _ERRORS[k] for k in (400, 401, 404, 409, 422, 429)},
    dependencies=[Depends(write_rate_limited)],
)
async def create_booking(
    body: CreateBookingIn,
    tenant: dict = Depends(resolve_tenant),
    repos: Repositories = Depends(get_repos),
) -> BookingOut:
    """Books one slot. Before calling: get `service_id` and a duration from `list_services`, then
    a `start_datetime` from `get_availability`, and collect the customer's name, email and phone.

    Business rules: the time must still be open, otherwise the call returns 409 and you should
    call `get_availability` again. `status` is 'confirmed' for free services. For prepaid
    services it is 'pending' and the customer must pay at `payment_url`. A confirmation email with
    a manage link is sent to the customer. Keep `manage_token` to cancel or reschedule later.
    """
    service = await public_routes.get_active_service(repos, tenant["_id"], body.service_id)
    provider_id = service.get("provider_id")
    if body.provider_id and body.provider_id != str(provider_id):
        raise HTTPException(404, "Service not found")
    if not ObjectId.is_valid(str(provider_id)):
        raise HTTPException(404, "Service not found")
    payload = BookingIn(
        provider_id=provider_id,
        service_id=service["_id"],
        start_datetime=body.start_datetime,
        duration=body.duration_minutes,
        customer_name=body.customer_name,
        customer_email=body.customer_email,
        customer_phone=body.customer_phone,
    )
    res = await public_routes.create_booking(
        slug=tenant["tenant_slug"], payload=payload, repos=repos
    )
    d = {**res, "duration_minutes": res.get("duration_minutes") or body.duration_minutes}
    d["booking_ref"] = res["booking_ref"]
    msg = f"Booked: {_summary(d)}. Reference {d['booking_ref']}."
    if res["status"] == "pending":
        msg = (
            f"Reserved: {_summary(d)}. Reference {d['booking_ref']}. "
            "Payment is required to confirm it; ask the customer to pay at payment_url."
        )
    elif res.get("customer_email"):
        msg += f" A confirmation was emailed to {res['customer_email']}."
    return _booking_out(d, msg, res.get("manage_token"))


@router.get(
    "/bookings/{manage_token}",
    operation_id="get_booking",
    summary="Get a booking",
    response_model=BookingOut,
    responses={k: _ERRORS[k] for k in (404, 429)},
    dependencies=[Depends(rate_limited)],
)
async def get_booking(manage_token: str, repos: Repositories = Depends(get_repos)) -> BookingOut:
    """Returns the current status and details of a booking, and whether it can still be cancelled
    or rescheduled (`can_cancel`, `can_reschedule`, `reason`). The `manage_token` is the secret
    returned by `create_booking`; no API key or tenant is needed.
    """
    d = await manage_routes.get_manage(token=manage_token, repos=repos)
    return _booking_out(d, _status_message(d), manage_token)


def _status_message(d: dict) -> str:
    s = _summary(d)
    if d["status"] == "cancelled":
        return f"This booking is cancelled: {s}."
    base = f"{d['status'].capitalize()} booking: {s}."
    if d.get("can_cancel") or d.get("can_reschedule"):
        return base
    return f"{base} It can no longer be changed online ({d.get('reason') or 'not allowed'})."


@router.post(
    "/bookings/{manage_token}/cancel",
    operation_id="cancel_booking",
    summary="Cancel a booking",
    response_model=BookingOut,
    responses={k: _ERRORS[k] for k in (404, 409, 429)},
    dependencies=[Depends(write_rate_limited)],
)
async def cancel_booking(manage_token: str, repos: Repositories = Depends(get_repos)) -> BookingOut:
    """Cancels the booking and frees the time. Not allowed after the start or within the
    business's cancellation cutoff (`cutoff_hours`, default 24); the call then returns 409 with the
    reason. Confirm with the customer before cancelling: this cannot be undone.
    """
    d = await manage_routes.cancel(token=manage_token, repos=repos)
    return _booking_out(d, f"Cancelled: {_summary(d)}. Reference {d['booking_ref']}.", manage_token)


@router.post(
    "/bookings/{manage_token}/reschedule",
    operation_id="reschedule_booking",
    summary="Move a booking to a new time",
    response_model=BookingOut,
    responses={k: _ERRORS[k] for k in (404, 409, 422, 429)},
    dependencies=[Depends(write_rate_limited)],
)
async def reschedule_booking(
    manage_token: str,
    body: RescheduleBookingIn,
    repos: Repositories = Depends(get_repos),
) -> BookingOut:
    """Moves the booking to a new start time, keeping its service, provider and duration. First
    call `get_availability` with this `manage_token` to get valid times, then pass one unchanged as
    `start_datetime`. Subject to the same cutoff as cancelling. A 409 means the time was just taken
    or changes are no longer allowed.
    """
    d = await manage_routes.reschedule(
        token=manage_token,
        payload=manage_routes.RescheduleIn(start_datetime=body.start_datetime),
        repos=repos,
    )
    return _booking_out(d, f"Rescheduled: {_summary(d)}. Reference {d['booking_ref']}.", manage_token)


# ----------------------------------------------------------------- OpenAPI

_DESCRIPTION = """\
Book appointments with a local business. Designed for AI agents (ChatGPT Actions, OpenAI function
calling, Claude tool use, Gemini, Grok, Mistral, LangChain, LlamaIndex, Vercel AI SDK).

**Typical flow**
1. `list_services` to see what can be booked (service, provider, allowed durations, price).
2. `get_availability` with `service_id`, `duration_minutes` and a `date` to get open `slots`
   (omit `date` to see which days are open).
3. Ask the customer for name, email and phone, then `create_booking` with a slot copied unchanged.
4. Keep the returned `manage_token`. Use `get_booking`, `cancel_booking` or `reschedule_booking`
   (call `get_availability` with `manage_token` for new times).

**Identifying the business (tenant)**
- Preferred: send the `X-API-Key` header. The key is bound to one business.
- Alternative: add the `tenant_slug` query parameter (the business handle).
- Booking operations that use `manage_token` need neither; the token identifies the booking.

**Rules**
- All times are ISO 8601 with a UTC offset in the business timezone (returned as `timezone`).
- Slots already include the provider's buffer time between appointments, so they never conflict.
- A booking length must be one of the service's listed durations.
- Cancelling and rescheduling are blocked close to the start (`cutoff_hours`).
- Errors use HTTP status codes and a JSON body `{"detail": "..."}`. 409 means the situation changed
  (slot taken, too late to change); re-check availability.
- Rate limited: on 429 wait `Retry-After` seconds.
"""

_TAGS = [{"name": TAG, "description": "Booking tools for AI agents."}]
_schema_cache: dict[str, dict] = {}


def _base_url(request: Request) -> str:
    configured = get_settings().api_public_url.strip().rstrip("/")
    if configured:
        return configured
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host.split(',')[0].strip()}"


def build_openapi(base_url: str) -> dict:
    schema = get_openapi(
        title="OneKarma Booking API",
        version=API_VERSION,
        openapi_version="3.1.0",
        summary="Appointment booking tools for AI agents",
        description=_DESCRIPTION,
        routes=router.routes,
        tags=_TAGS,
        servers=[{"url": base_url}],
    )
    # The API key is optional (tenant_slug is the alternative): mark it so in every operation.
    for item in schema.get("paths", {}).values():
        for op in item.values():
            if isinstance(op, dict) and op.get("security"):
                op["security"] = [*op["security"], {}]
    return schema


@router.get("/openapi.json", include_in_schema=False)
async def openapi_v1(request: Request) -> JSONResponse:
    base = _base_url(request)
    if base not in _schema_cache:
        if len(_schema_cache) > 16:
            _schema_cache.clear()
        _schema_cache[base] = build_openapi(base)
    return JSONResponse(_schema_cache[base], headers={"Cache-Control": "public, max-age=300"})
