# Design Document: multi-tenant-booking-mvp

## Overview

Phase 1 MVP of booking.onekarma.ai: a mobile-first, multi-tenant booking system on a single domain.

- **Backend**: Python 3.11+, FastAPI, Pydantic v2, Motor (async MongoDB driver) against Azure Cosmos DB (MongoDB API), `zoneinfo` for timezones, `PyJWT` for Entra ID token validation.
- **Frontend**: TypeScript, React, Vite, Tailwind CSS, React Router, MSAL (`@azure/msal-browser`, `@azure/msal-react`).
- **Hosting**: Azure Static Web Apps (frontend), Azure App Service (backend), both under booking.onekarma.ai (SWA serves `/`, API under `/api` via SWA linked backend or a reverse-route to App Service).

Key design decisions:

| Decision | Choice | Reason |
|---|---|---|
| Tenant identity (admin) | `users` collection lookup by `oid`, then `email`. `tid` ignored. | Requirement 8.4 to 8.6. One Entra app registration serves all tenants. |
| Tenant identity (public) | Slug resolved to `tenant_id` | Requirement 9.6. |
| Time storage | UTC `datetime` in DB. Weekly hours and blocks stored as local wall-clock in tenant timezone. | Requirements 4.7, 12.2, 14. |
| Slot engine | Pure function with no I/O. Router loads data, engine computes. | Testable with property-based tests. |
| No double booking | Insert-then-verify with deterministic tie-break (see Booking Creation). Cosmos Mongo API has no dependable multi-document transactions. | Requirement 6.5. |
| Tenant isolation | `TenantScopedRepository` is the only data access path on authenticated routes; it injects `tenant_id` into every filter and document. | Requirement 9. |

## Architecture

```mermaid
flowchart LR
  C[Customer browser] -->|/book/slug| SWA[Static Web Apps: React SPA]
  A[Admin browser] -->|MSAL login| SWA
  SWA -->|/api/public/*| API[FastAPI on App Service]
  SWA -->|/api/admin/* + Bearer JWT| API
  API --> MW[Auth + Tenant dependency]
  MW --> REPO[TenantScopedRepository]
  API --> ENG[Slot Engine - pure]
  REPO --> DB[(Cosmos DB Mongo API)]
  A -.-> ENTRA[Microsoft Entra ID]
  API -.->|JWKS| ENTRA
```

### Backend layout

```
backend/
  app/
    main.py                # app factory, CORS, rate limiter, routers
    config.py              # Settings from env (pydantic-settings)
    db.py                  # Motor client, index creation
    auth/
      jwt_validator.py     # validate signature, exp, iss, aud via JWKS
      dependencies.py      # get_current_admin -> AdminContext(tenant_id, user_id, role)
    tenancy/
      repository.py        # TenantScopedRepository
    domain/
      models.py            # Pydantic models
      slots.py             # compute_slots (pure)
      timeutil.py          # local<->UTC conversions
      validation.py        # service/availability validators
    routers/
      public.py            # tenant, services, slots, bookings
      admin_services.py
      admin_providers.py
      admin_availability.py
      admin_bookings.py
      admin_tenant.py
    ratelimit.py           # per-IP limiter
  tests/
frontend/
  src/
    api/                   # typed fetch client
    auth/                  # MSAL config, useAuthToken
    lib/                   # tenantSlug.ts, format.ts, time.ts
    pages/public/          # ServiceList, ServiceDetail, BookingForm, Confirmation
    pages/admin/           # Services, Providers, Availability, Bookings
    components/
```

## Components and Interfaces

### Public API (no authentication, tenant from slug)

| Method and path | Purpose | Req |
|---|---|---|
| `GET /api/public/tenants/{slug}` | Tenant name, timezone. 404 if unknown. | 1 |
| `GET /api/public/tenants/{slug}/services` | Active services of that tenant | 2 |
| `GET /api/public/tenants/{slug}/services/{service_id}` | Service detail | 3.1 |
| `GET /api/public/tenants/{slug}/services/{service_id}/slots?date=YYYY-MM-DD&duration=30` | Slots for the local date in tenant tz | 3, 4 |
| `POST /api/public/tenants/{slug}/bookings` | Create booking. 422 invalid, 409 slot taken, 429 rate limited. | 5, 6, 7 |

Public responses never include `tenant_id` of other tenants and never expose customer data of other bookings. Meeting link and location are returned only in the booking-creation response (and only the meeting link for confirmed bookings), not in the service listing.

### Admin API (Bearer JWT required)

| Method and path | Purpose | Req |
|---|---|---|
| `GET/POST /api/admin/services`, `GET/PUT /api/admin/services/{id}`, `POST /api/admin/services/{id}/deactivate` | Service management | 10 |
| `GET/POST /api/admin/providers`, `PUT/DELETE /api/admin/providers/{id}` | Provider management | 11 |
| `PUT /api/admin/services/{id}/weekly-hours`, `PUT /api/admin/providers/{id}/weekly-hours` | Weekly hours | 12.1 to 12.3 |
| `GET/POST /api/admin/availability`, `DELETE /api/admin/availability/{id}` | Blocked and available entries | 12.4, 12.5 |
| `GET /api/admin/bookings?status=` , `POST /api/admin/bookings/{id}/cancel` | Booking management | 13 |
| `GET/PUT /api/admin/tenant` | Read and update tenant timezone | 14 |

### Authentication and tenant dependency

```python
# app/auth/dependencies.py
@dataclass(frozen=True)
class AdminContext:
    tenant_id: ObjectId
    user_id: ObjectId
    role: str

async def get_current_admin(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncIOMotorDatabase = Depends(get_db),
    validator: JwtValidator = Depends(get_validator),
) -> AdminContext:
    try:
        claims = await validator.validate(creds.credentials)   # signature, exp, iss, aud
    except JwtError:
        raise HTTPException(401, "Invalid or missing token")
    user = None
    if oid := claims.get("oid"):
        user = await db.users.find_one({"oid": oid})
    if user is None and (email := claims.get("email") or claims.get("preferred_username")):
        user = await db.users.find_one({"email": email.lower()})
    if user is None:
        raise HTTPException(403, "No user record")
    # tid claim is intentionally never read.
    return AdminContext(user["tenant_id"], user["_id"], user.get("role", "admin"))
```

- Missing `Authorization` header yields 401 (use `HTTPBearer(auto_error=False)` and raise 401 explicitly).
- The lookup runs on every request (no caching) per Requirement 8.7.
- JWT validation uses the Entra JWKS endpoint (keys cached, refreshed on unknown `kid`), RS256 only, and checks `iss`, `aud`, `exp`, `nbf`.

### TenantScopedRepository

```python
class TenantScopedRepository:
    def __init__(self, collection, tenant_id: ObjectId): ...

    def _scope(self, flt: dict) -> dict:
        return {**flt, "tenant_id": self.tenant_id}        # tenant_id always overrides caller input

    async def find(self, flt, **kw): return self.col.find(self._scope(flt), **kw)
    async def get(self, id) -> dict | None: ...             # None -> router raises 404
    async def insert(self, doc) -> ObjectId:
        return (await self.col.insert_one({**doc, "tenant_id": self.tenant_id})).inserted_id
    async def update(self, id, patch) -> bool:
        patch.pop("tenant_id", None); ...
    async def delete(self, id) -> bool: ...
```

Request models for admin routes do not declare a `tenant_id` field and use `model_config = ConfigDict(extra="ignore")`, so a body value is dropped. Query parameters named `tenant_id` are not declared and are ignored. A document belonging to another tenant is simply not matched by the scoped filter, which produces 404 (Requirement 9.4).

### Slot Engine (pure)

```python
@dataclass(frozen=True)
class WeeklyWindow:  weekday: int; start: time; end: time        # local wall clock, weekday 0=Mon
@dataclass(frozen=True)
class AvailabilityEntry: date: date; start: time; end: time; type: Literal["blocked","available"]
@dataclass(frozen=True)
class BookingSpan: start_utc: datetime; end_utc: datetime; buffer_end_utc: datetime; status: str

def compute_slots(
    *, tz: ZoneInfo, local_date: date, duration_min: int, buffer_min: int,
    weekly: list[WeeklyWindow], entries: list[AvailabilityEntry],
    bookings: list[BookingSpan], now_utc: datetime, step_min: int = 15,
) -> list[datetime]:   # returns UTC start datetimes
```

Algorithm:

1. Windows for `local_date` = weekly windows with matching weekday, plus `available` entries dated `local_date` (Req 4.3).
2. Convert each window's local start and end to UTC using `zoneinfo` (`datetime.combine(local_date, t, tzinfo=tz).astimezone(UTC)`). Because conversion happens per local time, DST days use the correct offsets (Req 4.7). Local times that do not exist (spring-forward gap) are skipped. Times that occur twice (fall-back overlap) use `fold=0`.
3. Candidate starts step through each window at `step_min` intervals (default 15) while `start + duration <= window_end` (Req 4.5).
4. A candidate occupies `[start, start + duration + buffer)`. Reject it if that interval overlaps any blocked entry converted to UTC (Req 4.2), or any booking with status `confirmed` or `pending` whose occupied interval is `[start_utc, buffer_end_utc)` (Req 4.4, 4.6). Cancelled bookings are ignored.
5. Reject candidates with `start < now_utc` (Req 3.6).
6. Return the sorted, de-duplicated list.

The router converts returned UTC starts to tenant timezone ISO strings with offset for the response (Req 3.3) and includes the IANA timezone name so the UI can label it (Req 3.4).

Weekly hours source (Req 4.1): service weekly hours if the service defines any windows, otherwise provider weekly hours if `provider_id` is set, otherwise no slots. The resource key for conflicts and blocked entries is `provider_id` if set, else `service_id`.

### Booking Creation (no double booking)

Cosmos DB for MongoDB offers no dependable cross-document transaction for this use, and a unique index cannot express interval overlap. The design uses insert-then-verify with a total order:

```python
async def create_booking(slug, payload):
    tenant = await get_tenant_by_slug(slug)                       # 404
    service = await get_active_service(tenant.id, payload.service_id)   # 404
    validate payload (422)                                        # name, email, phone, duration in service
    start_utc = payload.start_datetime (aware, converted to UTC)
    slots = await slots_for(service, local_date_of(start_utc, tenant.tz), payload.duration)
    if start_utc not in slots: raise HTTPException(409)           # Req 6.1, 6.4

    doc = {
        "tenant_id": tenant.id, "service_id": service.id,
        "resource_id": service.provider_id or service.id,
        "customer_name": ..., "customer_email": ..., "customer_phone": ...,
        "start_datetime": start_utc,
        "end_datetime": start_utc + timedelta(minutes=duration),         # Req 6.6
        "buffer_end_datetime": end + timedelta(minutes=service.buffer_minutes),
        "status": "confirmed" if service.booking_type == "free" else "pending",
        "payment_url": service.payment_url if prepay else None,
        "created_at": utcnow(),
    }
    new_id = (await bookings.insert_one(doc)).inserted_id
    # Verify: any other live booking on the same resource that overlaps and sorts before us?
    rival = await bookings.find_one({
        "tenant_id": tenant.id, "resource_id": doc["resource_id"],
        "status": {"$in": ["confirmed", "pending"]},
        "_id": {"$lt": new_id},
        "start_datetime": {"$lt": doc["buffer_end_datetime"]},
        "buffer_end_datetime": {"$gt": doc["start_datetime"]},
    })
    if rival:
        await bookings.delete_one({"_id": new_id})
        raise HTTPException(409)
    return doc
```

Concurrency argument: of any set of mutually overlapping inserts, the one with the smallest `_id` never finds a lower-`_id` rival and so survives. Every other one finds a rival (the smaller one, which is inserted before its verify step can complete in the observed order) and is removed. At most one booking survives. In the rare case that a loser's rival is itself removed, both may be rejected, which is safe (no double booking, customer retries). `_id` ordering is a total order, so ties cannot occur.

Index: `bookings(tenant_id, resource_id, start_datetime)` to make the verify query efficient.

### Rate limiting

An in-process sliding-window limiter keyed by client IP (from `X-Forwarded-For` first hop set by the Azure front end, falling back to the socket address) applied as a dependency to `POST /api/public/.../bookings` and the slots endpoint. Default 10 booking requests per minute per IP; excess returns 429. The limiter class is isolated so it can be swapped for a shared store if the App Service scales out.

### Frontend components

- `lib/tenantSlug.ts`: `resolveTenantSlug(location: {pathname, search}): string | null` handles `/book/{slug}` and `?t={slug}`.
- `lib/format.ts`: `formatPrice(price)` returns `"Free"` for 0; `formatSlotTime(utcIso, tz)` uses `Intl.DateTimeFormat` with `timeZone`.
- `lib/validation.ts`: `validateBookingForm({name,email,phone})` returns a map of field errors; mirrors backend rules.
- Public flow screens: `ServiceList` (single column below 640px via Tailwind `grid-cols-1 sm:grid-cols-2`), `ServiceDetail` (duration picker, date picker, slot grid), `BookingForm`, `Confirmation`. All buttons use `min-h-[44px] min-w-[44px]`. Images use `<img onError>` to swap to a placeholder.
- Prepay: after a 201 with `status: "pending"`, `window.location.assign(payment_url)`.
- 409 on submit: show a message and return to the slot picker with slots refetched.
- Admin: MSAL `PublicClientApplication` with a single app registration; `acquireTokenSilent` supplies the bearer token to the API client. Pages for services (duration multi-select), providers, availability (weekly hours editor, blocked periods list), and bookings (table with status filter and cancel).
- Layout containers use `w-full max-w-screen-sm`/`overflow-x-hidden` safe patterns so nothing exceeds 360px width.

## Data Models

All documents carry `tenant_id` (ObjectId). Collections: `tenants`, `users`, `services`, `bookings`, `availability`. To stay within the five collections in Requirement 15.1, providers are stored in the `services` collection with `kind: "provider"`, and services use `kind: "service"`. Repositories filter on `kind`.

```python
class Tenant(BaseModel):
    id: ObjectId            # also its own tenant_id
    tenant_id: ObjectId     # == id
    name: str
    tenant_slug: str        # unique, ^[a-z0-9]+(?:-[a-z0-9]+)*$
    timezone: str           # valid IANA, validated with zoneinfo.ZoneInfo

class UserRecord(BaseModel):
    id: ObjectId; tenant_id: ObjectId
    oid: str | None; email: str      # lower-cased
    role: Literal["admin"] = "admin"

class WeeklyWindowModel(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start: time; end: time           # local wall clock; end > start

class Service(BaseModel):
    id: ObjectId; tenant_id: ObjectId; kind: Literal["service"] = "service"
    name: str; description: str; image_url: str | None
    durations: list[Literal[15, 30, 45, 60]]    # min length 1
    buffer_minutes: int = Field(ge=0)
    price: Decimal = Field(ge=0)
    booking_type: Literal["free", "prepay"]
    session_type: Literal["in_person", "online"]
    meeting_link: str | None; location: str | None
    payment_url: str | None
    provider_id: ObjectId | None
    weekly_hours: list[WeeklyWindowModel] = []
    active: bool = True

class Provider(BaseModel):
    id: ObjectId; tenant_id: ObjectId; kind: Literal["provider"] = "provider"
    name: str = Field(min_length=1); image_url: str | None
    weekly_hours: list[WeeklyWindowModel] = []

class Booking(BaseModel):
    id: ObjectId; tenant_id: ObjectId; service_id: ObjectId
    resource_id: ObjectId            # provider_id or service_id (internal)
    customer_name: str; customer_email: EmailStr; customer_phone: str
    start_datetime: datetime         # UTC
    end_datetime: datetime           # UTC
    buffer_end_datetime: datetime    # UTC, internal
    status: Literal["confirmed", "cancelled", "pending"]
    payment_url: str | None
    created_at: datetime             # UTC

class AvailabilityEntry(BaseModel):
    id: ObjectId; tenant_id: ObjectId
    service_id: ObjectId | None; provider_id: ObjectId | None   # exactly one set
    date: date; start_time: time; end_time: time               # local, tenant tz
    type: Literal["blocked", "available"]
```

Service cross-field validation (Pydantic `model_validator`):

- `price == 0` implies `booking_type == "free"` (10.5).
- `booking_type == "prepay"` requires `payment_url` with scheme `https` (10.6).
- `session_type == "online"` requires `meeting_link`; `in_person` requires `location` (10.7, 10.8).
- `provider_id`, when set, must resolve within the same `tenant_id` (checked in the router, 10.9).

Indexes: `tenants.tenant_slug` unique; `users.oid` and `users.email` (sparse unique); `services(tenant_id, kind, active)`; `bookings(tenant_id, resource_id, start_datetime)`; `bookings(tenant_id, status, start_datetime)`; `availability(tenant_id, service_id|provider_id, date)`.

Datetimes are stored by PyMongo as naive UTC; the API layer attaches `tzinfo=UTC` on read (`tz_aware=True` on the client) and serializes with offset.

## Error Handling

| Condition | Response |
|---|---|
| Missing, expired, bad-signature, wrong-issuer or wrong-audience JWT | 401 |
| Valid JWT without matching `users` record | 403 |
| Unknown slug, or document of another tenant, or inactive service on public route | 404 |
| Pydantic validation failure (booking form, service, weekly hours, provider name, bad timezone) | 422 |
| Requested time not a current slot, or lost the concurrency race | 409 |
| Delete provider referenced by a service; cancel an already cancelled booking | 409 |
| Public rate limit exceeded | 429 with `Retry-After` |
| Unhandled error | 500 with a generic body, details logged (no secrets or customer PII in logs) |

Frontend: a typed API client maps status codes to UI states: 404 on tenant shows "tenant not found"; 409 on booking returns the customer to slot selection; 401 triggers MSAL re-login; field errors from 422 are shown inline. Configuration (Cosmos connection string, Entra tenant/client IDs, allowed CORS origin) comes from environment variables only. CORS `allow_origins` contains only the configured frontend origin.

## Testing Strategy

**Backend**: `pytest` with `hypothesis` (minimum 100 examples per property). Slot engine, validators, time utilities and the rate limiter are pure and tested without I/O. Repository, tenant isolation, and booking concurrency are tested against `mongomock-motor` for logic and a real MongoDB container for the concurrency property (`asyncio.gather` of overlapping requests). JWT tests mint tokens with a locally generated RSA key and a stubbed JWKS.

**Frontend**: `vitest` with `fast-check` (minimum 100 runs) for `resolveTenantSlug`, `formatPrice`, `validateBookingForm`, slot time formatting and confirmation rendering functions; React Testing Library for example tests (tenant not found, image fallback, no slots message, prepay redirect, 409 handling). Layout requirements (single column under 640px, 44px targets, no horizontal scroll at 360px) are verified by Playwright viewport checks, not property tests.

**Smoke/integration**: unique slug index exists, collections created, no upload route registered, CORS header for configured origin only, one end-to-end Entra login in a deployed environment.

Each property test carries the tag `Feature: multi-tenant-booking-mvp, Property N: <title>`.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Tenant slug resolution equivalence

For any valid tenant slug, resolving the path `/book/{slug}` and resolving the root path with query `?t={slug}` both yield that same slug.

**Validates: Requirements 1.1, 1.2**

### Property 2: Public service listing is tenant-scoped and active-only

For any set of services across multiple tenants with arbitrary active flags, the public listing for a tenant slug returns exactly the services whose `tenant_id` equals that tenant's id and whose `active` flag is true.

**Validates: Requirements 2.1, 9.6**

### Property 3: Service card rendering

For any service, the rendered card contains the name, description, every duration option, and the price, and the price text is "Free" if and only if the price is 0.

**Validates: Requirements 2.2, 2.3**

### Property 4: Generated slots are valid

For any weekly hours, available entries, blocked entries, bookings, duration, buffer, timezone, date and current time, every slot returned by `compute_slots` satisfies all of: its local start falls inside a weekly window or available entry for that date; `start + duration` does not exceed the end of that window; its start is not earlier than the current time; and its occupied interval `[start, start + duration + buffer)` overlaps no blocked entry and no booking with status confirmed or pending.

**Validates: Requirements 3.2, 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6**

### Property 5: Slot source falls back from service to provider

For any service and provider, if the service defines weekly hours the slots derive only from the service hours, otherwise they derive from the provider's weekly hours.

**Validates: Requirements 4.1**

### Property 6: Cancelled bookings do not occupy time

For any slot configuration and any booking, changing that booking's status to cancelled produces a slot set that is a superset of the previous slot set, and the slot set equals the one computed with that booking removed.

**Validates: Requirements 4.6, 13.4**

### Property 7: Slot timezone and DST correctness

For any IANA timezone, including dates around daylight-saving transitions, and any returned slot, converting the UTC start back to the tenant timezone yields a local wall-clock time inside the configured window, and the displayed offset matches the timezone's offset at that instant.

**Validates: Requirements 3.3, 3.4, 4.7, 14.4**

### Property 8: Booking form validation

For any name, email and phone strings, the frontend validator and the backend model accept the input if and only if the name is non-empty, the email is a valid email address, and the phone is non-empty; otherwise the validator reports a field error for each failing field and the backend returns 422.

**Validates: Requirements 5.2, 5.3**

### Property 9: Booking creation invariants

For any valid booking request for a current slot, the created booking has the tenant's `tenant_id`, `start_datetime` and `end_datetime` in UTC with `end_datetime = start_datetime + duration`, and a UTC `created_at`; and for any request whose start time is not a current slot the response is 409 and no booking is stored.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.6, 15.5**

### Property 10: Concurrent overlapping requests create at most one booking

For any set of concurrent booking requests whose intervals (including buffer) overlap on the same provider or service, the number of stored non-cancelled bookings for that resource that overlap is at most one.

**Validates: Requirements 6.5**

### Property 11: Booking status follows booking type

For any service and valid booking, a service with booking type free yields status confirmed with no payment URL, and a service with booking type prepay yields status pending with `payment_url` equal to the service's payment URL.

**Validates: Requirements 7.1, 7.2**

### Property 12: Confirmation content

For any created booking and its service, the rendered confirmation contains the service name, the local date and time in the tenant timezone, the duration and the status; it contains the meeting link if and only if the session type is online and the status is confirmed, and the location if and only if the session type is in person.

**Validates: Requirements 7.5, 7.6, 7.7**

### Property 13: Invalid tokens are rejected

For any JWT whose signature, expiry, issuer or audience is invalid, or any request lacking a token, authenticated routes respond with 401.

**Validates: Requirements 8.2, 8.3**

### Property 14: Tenant derives from the user record only

For any valid JWT and any set of user records, the resolved tenant equals the `tenant_id` of the record matching `oid`, or, if none matches, the record matching `email`; when neither matches the response is 403; and for any value of the `tid` claim the resolved tenant is unchanged.

**Validates: Requirements 8.4, 8.5, 8.6**

### Property 15: Admin operations are tenant-isolated

For any two tenants and any admin operation (list, read, create, update, delete, cancel) performed by an admin of tenant A: results contain only tenant A documents; created documents have tenant A's `tenant_id` regardless of any `tenant_id` in the body or query; and operations on a document of tenant B respond with 404 and leave it unchanged.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 10.1, 11.1, 11.2, 12.4, 13.1**

### Property 16: Service validation

For any service payload, the backend accepts it if and only if all of these hold: durations non-empty and each in {15, 30, 45, 60}; price and buffer non-negative; price 0 implies booking type free; prepay implies a valid https payment URL; online implies a meeting link; in person implies a location; a supplied provider belongs to the same tenant. Otherwise it responds with 422.

**Validates: Requirements 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9**

### Property 17: Deactivation retains bookings

For any service with bookings, deactivating it sets `active` to false, removes it from the public listing, and leaves the count and content of its bookings unchanged.

**Validates: Requirements 10.10**

### Property 18: Provider deletion and validation

For any provider referenced by at least one service, deletion responds with 409 and the provider remains; for any provider payload with an empty name, creation responds with 422.

**Validates: Requirements 11.3, 11.4**

### Property 19: Weekly hours validation

For any weekly hours window, the backend accepts it if and only if its end time is strictly later than its start time and the weekday is between 0 and 6; otherwise it responds with 422.

**Validates: Requirements 12.2, 12.3**

### Property 20: Blocked period round trip

For any slot configuration and any blocked period, creating the period removes every overlapping slot, and deleting it restores the slot set to the original.

**Validates: Requirements 12.4, 12.5**

### Property 21: Booking cancellation

For any confirmed or pending booking, cancelling sets its status to cancelled; cancelling a booking that is already cancelled responds with 409 and changes nothing.

**Validates: Requirements 13.3, 13.5**

### Property 22: Booking status filter and row rendering

For any set of bookings and any status filter, the returned bookings are exactly those with that status; and for any booking the rendered table row contains the service name, customer name, email, phone, start time in the tenant timezone, and status.

**Validates: Requirements 13.2, 13.6**

### Property 23: Timezone validation

For any string, saving it as a tenant timezone succeeds if and only if it is a valid IANA identifier, and a rejected save leaves the stored timezone unchanged.

**Validates: Requirements 14.1, 14.2**

### Property 24: UTC and local time round trip

For any valid local date and time in an IANA timezone that exists in that zone, converting to UTC for storage and back to the tenant timezone for display yields the original local date and time.

**Validates: Requirements 14.3, 14.4**

### Property 25: Document serialization round trip

For any valid tenant, user, service, booking and availability entry, serializing to the stored document and parsing it back yields an equivalent object containing all required fields.

**Validates: Requirements 15.2, 15.3**

### Property 26: Rate limiting by client IP

For any client IP and any sequence of public booking requests within one window, requests beyond the configured limit are rejected with 429 while requests from other IPs are unaffected.

**Validates: Requirements 16.4**
