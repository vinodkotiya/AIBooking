# Implementation Plan: multi-tenant-booking-mvp

## Overview

Backend is Python 3.11+ (FastAPI, Pydantic v2, Motor, PyJWT, pytest, hypothesis). Frontend is TypeScript (React, Vite, Tailwind, MSAL, vitest, fast-check). Work follows this delivery order: setup + Cosmos + Entra auth; tenant middleware + models; services CRUD; availability + slot calculation; public booking flow; bookings list + cancel; mobile UI polish.

Conventions used by the plan:
- `app/main.py` auto-discovers and includes every router module in `app/routers/` (set up in 1.1), so router tasks never edit `main.py`.
- Admin routes are registered in `frontend/src/routes/adminRoutes.tsx` and public routes in `frontend/src/routes/publicRoutes.tsx` (both set up in 1.2), each edited only by a dedicated wiring step.
- Property tests use the tag `Feature: multi-tenant-booking-mvp, Property N: <title>` with at least 100 examples/runs.

## Tasks

- [x] 1. Project setup, Cosmos DB, and Entra authentication
  - [x] 1.1 Scaffold the backend
    - Create `backend/` with `app/main.py` (app factory, CORS limited to the configured origin, router auto-discovery from `app/routers/`), `app/config.py` (pydantic-settings, env only), `app/db.py` (Motor client with `tz_aware=True`, collections `tenants`, `users`, `services`, `bookings`, `availability`, index creation including unique `tenants.tenant_slug`, sparse unique `users.oid` and `users.email`, and the booking/service/availability indexes from the design)
    - Add `requirements.txt`, `pytest` and `hypothesis` config, and `tests/conftest.py` with mongomock-motor fixtures
    - _Requirements: 1.4, 15.1, 16.2, 16.3_

  - [x] 1.2 Scaffold the frontend
    - Create `frontend/` with Vite, React, TypeScript, Tailwind, React Router, vitest, fast-check, React Testing Library
    - Add `src/routes/adminRoutes.tsx` and `src/routes/publicRoutes.tsx` (empty route arrays) mounted by `App.tsx`
    - Add `src/api/client.ts` typed fetch wrapper that maps 401/404/409/422/429 to typed errors, base URL from env
    - _Requirements: 16.1, 16.5_

  - [x] 1.3 Implement the JWT validator
    - `app/auth/jwt_validator.py`: fetch and cache Entra JWKS (refresh on unknown `kid`), RS256 only, check signature, `exp`, `nbf`, `iss`, `aud`; raise `JwtError` on failure
    - Add Entra tenant/client ID settings to `config.py`
    - _Requirements: 8.2, 8.3_

  - [x] 1.4 Implement frontend Entra sign-in
    - `src/auth/msalConfig.ts` (single app registration, env-driven IDs), `MsalProvider` setup, `useAuthToken` using `acquireTokenSilent`, admin route guard that triggers login
    - Make `api/client.ts` attach the bearer token for `/api/admin/*` and start re-login on 401
    - _Requirements: 8.1, 8.3_

- [x] 2. Tenant middleware and data models
  - [x] 2.1 Implement Pydantic models and validators
    - `app/domain/models.py`: `Tenant`, `UserRecord`, `WeeklyWindowModel`, `Service`, `Provider`, `Booking`, `AvailabilityEntry` with ObjectId handling, `extra="ignore"` on admin request models, no `tenant_id` field on request models
    - `app/domain/validation.py`: service cross-field rules (price 0 implies free, prepay requires https `payment_url`, online requires `meeting_link`, in_person requires `location`, durations in {15,30,45,60} and non-empty, non-negative price and buffer), weekly window rule (end > start, weekday 0 to 6), tenant slug pattern
    - _Requirements: 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 12.2, 12.3, 15.2, 15.3, 15.4_

  - [x] 2.2 Implement time utilities
    - `app/domain/timeutil.py`: IANA timezone validation via `zoneinfo`, local-to-UTC and UTC-to-local conversion, DST gap skipping and `fold=0` for ambiguous times, ISO output with offset
    - _Requirements: 4.7, 14.1, 14.2, 14.3_

  - [x] 2.3 Implement the admin auth and tenant dependency
    - `app/auth/dependencies.py`: `HTTPBearer(auto_error=False)`, 401 when missing or invalid, lookup by `oid` then lower-cased `email` on every request (no caching), 403 when no `users` record, never read `tid`, return frozen `AdminContext`
    - _Requirements: 8.2, 8.3, 8.4, 8.5, 8.6, 8.7_

  - [x] 2.4 Implement `TenantScopedRepository`
    - `app/tenancy/repository.py`: `find`, `get`, `insert`, `update`, `delete`; `tenant_id` injected into every filter and inserted document, overriding caller input; `tenant_id` stripped from patches; optional `kind` filter for the `services` collection (services vs providers)
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_

  - [x] 2.5 Implement the tenant admin router
    - `app/routers/admin_tenant.py`: `GET /api/admin/tenant`, `PUT /api/admin/tenant` updating timezone only after IANA validation; reject invalid values with 422 and leave the stored value unchanged
    - _Requirements: 14.1, 14.2, 9.2_

  - [x]* 2.6 Write property test for document serialization
    - **Property 25: Document serialization round trip**
    - **Validates: Requirements 15.2, 15.3**
    - File: `tests/test_models_roundtrip.py`

  - [x]* 2.7 Write property test for UTC and local time round trip
    - **Property 24: UTC and local time round trip**
    - **Validates: Requirements 14.3, 14.4**
    - File: `tests/test_timeutil.py`

  - [x]* 2.8 Write property test for timezone validation
    - **Property 23: Timezone validation**
    - **Validates: Requirements 14.1, 14.2**
    - File: `tests/test_admin_tenant.py`

  - [x]* 2.9 Write property test for invalid tokens
    - **Property 13: Invalid tokens are rejected**
    - Mint tokens with a local RSA key and stubbed JWKS; vary signature, expiry, issuer, audience, and missing header
    - **Validates: Requirements 8.2, 8.3**
    - File: `tests/test_auth_tokens.py`

  - [x]* 2.10 Write property test for tenant derivation
    - **Property 14: Tenant derives from the user record only**
    - **Validates: Requirements 8.4, 8.5, 8.6**
    - File: `tests/test_auth_tenant.py`

- [x] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Services and providers CRUD
  - [x] 4.1 Implement the admin services router
    - `app/routers/admin_services.py`: `GET/POST /api/admin/services`, `GET/PUT /api/admin/services/{id}`, `POST /api/admin/services/{id}/deactivate`; all access through `TenantScopedRepository` with `kind="service"`; verify `provider_id` belongs to the same tenant (422); deactivation sets `active=false` and keeps bookings; other-tenant ids give 404
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 10.10, 9.4_

  - [x] 4.2 Implement the admin providers router
    - `app/routers/admin_providers.py`: `GET/POST /api/admin/providers`, `PUT/DELETE /api/admin/providers/{id}` with `kind="provider"`; empty name gives 422; delete returns 409 when any service references the provider
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

  - [x]* 4.3 Write property test for service validation
    - **Property 16: Service validation**
    - **Validates: Requirements 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9**
    - File: `tests/test_service_validation.py`

  - [x]* 4.4 Write property test for deactivation
    - **Property 17: Deactivation retains bookings**
    - **Validates: Requirements 10.10**
    - File: `tests/test_service_deactivation.py`

  - [x]* 4.5 Write property test for provider deletion and validation
    - **Property 18: Provider deletion and validation**
    - **Validates: Requirements 11.3, 11.4**
    - File: `tests/test_providers.py`

  - [x]* 4.6 Write property test for admin tenant isolation
    - **Property 15: Admin operations are tenant-isolated**
    - Cover list, read, create, update, delete across services, providers, tenant routes with a body or query `tenant_id` from the other tenant
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 10.1, 11.1, 11.2**
    - File: `tests/test_tenant_isolation.py`

  - [x] 4.7 Build the admin Services page
    - `src/api/adminServices.ts` and `src/pages/admin/Services.tsx`: list, create/edit form with multi-select Duration_Options (15/30/45/60), booking type, session type with conditional meeting link or location, payment URL, provider select, deactivate action, inline 422 field errors
    - _Requirements: 10.2, 10.11_

  - [x] 4.8 Build the admin Providers page
    - `src/api/adminProviders.ts` and `src/pages/admin/Providers.tsx`: list, create, edit, delete with 409 message when the provider is in use
    - _Requirements: 11.1, 11.2, 11.3_

  - [x] 4.9 Wire the admin shell and routes
    - Add `src/pages/admin/AdminLayout.tsx` (navigation, sign-out, tenant timezone display) and register Services and Providers in `adminRoutes.tsx` behind the auth guard
    - _Requirements: 8.1, 10.11_

- [x] 5. Availability and slot calculation
  - [x] 5.1 Implement the slot engine
    - `app/domain/slots.py`: pure `compute_slots` per the design (weekly windows plus `available` entries, local-to-UTC per window, 15-minute step, fits-in-window, blocked overlap, confirmed/pending booking overlap using `buffer_end_utc`, cancelled ignored, drop past starts, sorted de-duplicated UTC output)
    - _Requirements: 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_

  - [x]* 5.2 Write property test for slot validity
    - **Property 4: Generated slots are valid**
    - **Validates: Requirements 3.2, 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6**
    - File: `tests/test_slots_validity.py`

  - [x]* 5.3 Write property test for cancelled bookings
    - **Property 6: Cancelled bookings do not occupy time**
    - **Validates: Requirements 4.6, 13.4**
    - File: `tests/test_slots_cancelled.py`

  - [x]* 5.4 Write property test for timezone and DST correctness
    - **Property 7: Slot timezone and DST correctness**
    - **Validates: Requirements 3.3, 3.4, 4.7, 14.4**
    - File: `tests/test_slots_dst.py`

  - [x] 5.5 Implement the slot data loader
    - `app/domain/slot_loader.py`: `slots_for(db, tenant, service, local_date, duration, now_utc)` choosing service weekly hours, else provider weekly hours, else none; resource key is `provider_id` or `service_id`; loads blocked/available entries and live bookings for that resource and calls `compute_slots`
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6_

  - [x]* 5.6 Write property test for slot source fallback
    - **Property 5: Slot source falls back from service to provider**
    - **Validates: Requirements 4.1**
    - File: `tests/test_slot_source.py`

  - [x] 5.7 Implement the admin availability router
    - `app/routers/admin_availability.py`: `PUT /api/admin/services/{id}/weekly-hours`, `PUT /api/admin/providers/{id}/weekly-hours` (422 when end <= start or weekday outside 0..6), `GET/POST /api/admin/availability` (exactly one of `service_id`/`provider_id`, owner must belong to tenant), `DELETE /api/admin/availability/{id}`
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5_

  - [x]* 5.8 Write property test for weekly hours validation
    - **Property 19: Weekly hours validation**
    - **Validates: Requirements 12.2, 12.3**
    - File: `tests/test_weekly_hours.py`

  - [x]* 5.9 Write property test for blocked period round trip
    - **Property 20: Blocked period round trip**
    - **Validates: Requirements 12.4, 12.5**
    - File: `tests/test_blocked_periods.py`

  - [x] 5.10 Build the admin Availability page
    - `src/api/adminAvailability.ts` and `src/pages/admin/Availability.tsx`: weekly hours editor per service or provider, blocked/available entries list with add and delete; register in `adminRoutes.tsx`
    - _Requirements: 12.1, 12.4, 12.5, 12.6_

- [x] 6. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Public booking flow
  - [x] 7.1 Implement the rate limiter
    - `app/ratelimit.py`: in-process sliding-window limiter keyed by client IP (first `X-Forwarded-For` hop, else socket address), default 10 per minute, 429 with `Retry-After`, exposed as a FastAPI dependency behind a swappable class
    - _Requirements: 16.4_

  - [x] 7.2 Build frontend library helpers
    - `src/lib/tenantSlug.ts` (`/book/{slug}` and `?t={slug}`), `src/lib/format.ts` (`formatPrice`, `formatSlotTime` with `Intl.DateTimeFormat` and `timeZone`), `src/lib/validation.ts` (`validateBookingForm`)
    - _Requirements: 1.1, 1.2, 2.3, 3.4, 5.2, 14.4_

  - [x]* 7.3 Write property test for tenant slug resolution
    - **Property 1: Tenant slug resolution equivalence**
    - **Validates: Requirements 1.1, 1.2**
    - File: `src/lib/tenantSlug.test.ts`

  - [x]* 7.4 Write property test for booking form validation
    - **Property 8: Booking form validation**
    - Frontend validator side, plus a backend test that the Pydantic booking model returns 422 for the same inputs
    - **Validates: Requirements 5.2, 5.3**
    - File: `src/lib/validation.test.ts`, `tests/test_booking_validation.py`

  - [x]* 7.5 Write property test for rate limiting
    - **Property 26: Rate limiting by client IP**
    - **Validates: Requirements 16.4**
    - File: `tests/test_ratelimit.py`

  - [x] 7.6 Implement public read endpoints
    - `app/routers/public.py`: `GET /api/public/tenants/{slug}` (name, timezone; 404), `/services` (active only), `/services/{id}` (404 if inactive or other tenant), `/services/{id}/slots?date=&duration=` (duration must be in the service durations; ISO times in tenant timezone plus timezone name; rate limited); never expose `tenant_id` of other tenants or listing-level meeting link/location
    - _Requirements: 1.3, 2.1, 3.1, 3.2, 3.3, 3.4, 3.6, 9.6_

  - [x] 7.7 Implement booking creation
    - Extend `app/routers/public.py` with `POST /api/public/tenants/{slug}/bookings` per the design: 422 validation, re-validate slot via `slots_for` (409), insert with UTC `start_datetime`, `end_datetime`, `buffer_end_datetime`, `created_at`, status `confirmed` for free or `pending` with `payment_url` for prepay, insert-then-verify with lower-`_id` rival check (delete own and 409 on conflict), rate limited; response includes meeting link only for confirmed online bookings and location for in-person
    - _Requirements: 5.3, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 7.1, 7.2, 7.4, 15.2, 15.5_

  - [x]* 7.8 Write property test for public listing scope
    - **Property 2: Public service listing is tenant-scoped and active-only**
    - **Validates: Requirements 2.1, 9.6**
    - File: `tests/test_public_listing.py`

  - [x]* 7.9 Write property test for booking creation invariants
    - **Property 9: Booking creation invariants**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.6, 15.5**
    - File: `tests/test_booking_creation.py`

  - [x]* 7.10 Write property test for concurrent bookings
    - **Property 10: Concurrent overlapping requests create at most one booking**
    - Use `asyncio.gather` of overlapping requests against a real MongoDB container
    - **Validates: Requirements 6.5**
    - File: `tests/test_booking_concurrency.py`

  - [x]* 7.11 Write property test for booking status by type
    - **Property 11: Booking status follows booking type**
    - **Validates: Requirements 7.1, 7.2**
    - File: `tests/test_booking_status.py`

  - [x] 7.12 Build the public service list and detail screens
    - `src/api/publicApi.ts`, `src/components/ImageWithFallback.tsx` (`onError` placeholder), `src/components/ServiceCard.tsx`, `src/pages/public/ServiceList.tsx` (single column below 640px), `src/pages/public/ServiceDetail.tsx` (details, duration picker, date picker, slot grid with timezone label, no-times message); "tenant not found" state on 404
    - _Requirements: 1.3, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.4, 3.5_

  - [x] 7.13 Build the booking form and confirmation screens
    - `src/pages/public/BookingForm.tsx` (name, email, phone, inline errors, 44px targets), `src/pages/public/Confirmation.tsx` and a pure `renderConfirmation` view model in `src/lib/confirmation.ts` (service name, local date/time, duration, status, meeting link only if online and confirmed, location if in person)
    - _Requirements: 5.1, 5.2, 5.4, 7.5, 7.6, 7.7_

  - [x]* 7.14 Write property test for service card rendering
    - **Property 3: Service card rendering**
    - **Validates: Requirements 2.2, 2.3**
    - File: `src/components/ServiceCard.test.tsx`

  - [x]* 7.15 Write property test for confirmation content
    - **Property 12: Confirmation content**
    - **Validates: Requirements 7.5, 7.6, 7.7**
    - File: `src/lib/confirmation.test.ts`

  - [x] 7.16 Wire the public flow
    - Register `/book/:slug` and root `?t=` flow in `publicRoutes.tsx`; connect list to detail to form to confirmation; on 409 return to the slot picker and refetch slots; on 201 with `pending` call `window.location.assign(payment_url)`; show 429 message
    - _Requirements: 1.1, 1.2, 5.4, 6.4, 7.3_

  - [x]* 7.17 Write example tests for the public flow
    - React Testing Library: tenant not found, image fallback, no-slots message, prepay redirect, 409 handling
    - _Requirements: 1.3, 2.4, 3.5, 6.4, 7.3_

- [x] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Bookings list and cancel
  - [x] 9.1 Implement the admin bookings router
    - `app/routers/admin_bookings.py`: `GET /api/admin/bookings?status=` (tenant-scoped, optional status filter, includes service name), `POST /api/admin/bookings/{id}/cancel` (sets `cancelled`, 409 if already cancelled, 404 for other tenants)
    - _Requirements: 13.1, 13.3, 13.4, 13.5, 13.6, 9.4_

  - [x]* 9.2 Write property test for booking cancellation
    - **Property 21: Booking cancellation**
    - **Validates: Requirements 13.3, 13.5**
    - File: `tests/test_booking_cancel.py`

  - [x]* 9.3 Write property test for booking status filter
    - **Property 22: Booking status filter and row rendering** (backend filter part)
    - **Validates: Requirements 13.6**
    - File: `tests/test_booking_filter.py`

  - [x] 9.4 Build the admin Bookings page
    - `src/api/adminBookings.ts`, `src/lib/bookingRow.ts` (pure row view model), `src/pages/admin/Bookings.tsx`: table with service name, customer name, email, phone, start time in tenant timezone, status; status filter; cancel action with confirmation; register in `adminRoutes.tsx`
    - _Requirements: 13.1, 13.2, 13.3, 13.6, 14.4_

  - [x]* 9.5 Write property test for booking row rendering
    - **Property 22: Booking status filter and row rendering** (row rendering part)
    - **Validates: Requirements 13.2**
    - File: `src/lib/bookingRow.test.ts`

- [x] 10. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Mobile UI polish and deployment configuration
  - [x] 11.1 Polish the mobile UI
    - Across public and admin pages: `min-h-[44px] min-w-[44px]` on all interactive controls, `w-full max-w-screen-sm` containers, `overflow-x-hidden` safe layouts, responsive admin tables (card layout or contained scroll) so nothing exceeds 360px, loading and error states, readable slot grid on small screens
    - _Requirements: 2.5, 5.4, 16.5_

  - [x] 11.2 Add deployment configuration
    - `frontend/staticwebapp.config.json` (SPA fallback, `/api` routing to the App Service backend), `.env.example` files for frontend and backend, backend startup command file for App Service, confirm CORS uses only the configured frontend origin
    - _Requirements: 16.1, 16.2, 16.3_

  - [x]* 11.3 Write Playwright viewport checks
    - At 360px width verify no horizontal scroll, single-column service list below 640px, and 44px minimum touch targets on the public flow and admin pages
    - _Requirements: 2.5, 5.4, 16.5_

  - [x]* 11.4 Write smoke tests
    - Unique `tenant_slug` index exists, five collections created, no file upload route registered, CORS header returned only for the configured origin
    - _Requirements: 1.4, 15.1, 15.4, 16.3_

- [x] 12. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties; unit and example tests cover specific cases
- Property 22 is split across a backend filter test (9.3) and a frontend row rendering test (9.5)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3", "1.4", "2.1", "2.2"] },
    { "id": 2, "tasks": ["2.3", "2.4", "2.6", "2.7"] },
    { "id": 3, "tasks": ["2.5", "2.9", "2.10", "4.1", "4.2"] },
    { "id": 4, "tasks": ["2.8", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8", "5.1"] },
    { "id": 5, "tasks": ["4.9", "5.2", "5.3", "5.4", "5.5"] },
    { "id": 6, "tasks": ["5.6", "5.7"] },
    { "id": 7, "tasks": ["5.8", "5.9", "5.10", "7.1", "7.2"] },
    { "id": 8, "tasks": ["7.3", "7.4", "7.5", "7.6"] },
    { "id": 9, "tasks": ["7.7", "7.8", "7.12"] },
    { "id": 10, "tasks": ["7.9", "7.10", "7.11", "7.13", "7.14"] },
    { "id": 11, "tasks": ["7.15", "7.16"] },
    { "id": 12, "tasks": ["7.17", "9.1"] },
    { "id": 13, "tasks": ["9.2", "9.3", "9.4"] },
    { "id": 14, "tasks": ["9.5", "11.1", "11.2"] },
    { "id": 15, "tasks": ["11.3", "11.4"] }
  ]
}
```
