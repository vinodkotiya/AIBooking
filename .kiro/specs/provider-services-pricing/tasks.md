# Implementation Plan: Provider Services Pricing

## Overview

Backend (Python/FastAPI, hypothesis) first, then frontend (React/TypeScript, vitest, fast-check), then manual production steps. Property tests use the tag `Feature: provider-services-pricing, Property N: <title>` and run at least 100 examples. Backend tests use `backend\.venv\Scripts\python -m pytest -q`.

## Tasks

- [x] 1. Backend models, currency and schema
  - [x] 1.1 Add `domain/currency.py`, `domain/schema.py`, and update `domain/models.py`
    - `ISO_4217`, `validate_currency`; `SCHEMA_VERSION`, `is_current`, `booking_outcome`, `visible_providers`
    - `Duration`, `DurationPriceIn`, `ProviderIn`, `ServiceIn` (duplicate durations, conditional rules, no "price 0 must be free"), `AvailabilityEntryIn` (provider_id), `BookingIn` (provider_id, service_id, duration), `TenantUpdateIn.currency`
    - Add `Provider`, `Service` document models with `schema_version=2`
    - _Requirements: 1.1, 1.4, 2.1, 2.3, 4.2, 4.3, 4.4, 5.1, 5.4-5.10, 10.2, 11.1-11.3_

  - [x]* 1.2 Write property test for currency validation
    - **Property 1: Currency validation**
    - **Validates: Requirements 1.1, 1.4**

  - [x]* 1.3 Write property test for provider input validation
    - **Property 4: Provider input validation**
    - **Validates: Requirements 2.1, 2.3**

  - [x]* 1.4 Write property test for weekly window validation
    - **Property 6: Weekly window validation**
    - **Validates: Requirements 4.3, 4.4**

  - [x]* 1.5 Write property test for service duration-price validation
    - **Property 8: Service duration-price validation**
    - **Validates: Requirements 5.4, 5.5, 5.6, 5.7**

  - [x]* 1.6 Write property test for conditional service fields
    - **Property 9: Conditional service fields**
    - **Validates: Requirements 5.8, 5.9, 5.10**

  - [x]* 1.7 Write property test for booking outcome
    - **Property 14: Booking outcome by type and price**
    - **Validates: Requirements 11.1, 11.2, 11.3**

- [x] 2. Repository legacy filter
  - [x] 2.1 Filter on `schema_version = 2` in `tenancy/repository.py`
    - `current_only=True` default for `services`, `availability`, `bookings` scoped repos; old-shape `get` returns not found
    - Add `parse_or_skip(model, doc)` helper (logs and returns None on `ValidationError`/`KeyError`)
    - Keep `query_items(query=..., parameters=..., partition_key=...)` keyword form
    - _Requirements: 14.4, 15.1, 15.2_

  - [x]* 2.2 Write property test for legacy documents being skipped
    - **Property 20: Legacy documents are skipped**
    - **Validates: Requirements 15.1, 15.2**

- [x] 3. Onboarding owner provider
  - [x] 3.1 Create owner provider in `tenancy/onboarding.py`
    - `_create_owner_provider` after tenant creation; tenant `currency: "CAD"`
    - Compensation order: provider, tenant doc, slug registry key, user; map to `OnboardingFailed`
    - _Requirements: 1.2, 3.1, 3.2, 3.3, 3.4_

  - [x]* 3.2 Write property test for owner provider at onboarding
    - **Property 19: Owner provider at onboarding**
    - **Validates: Requirements 3.1, 3.2, 3.3**

- [x] 4. Slot loader
  - [x] 4.1 Load from the provider in `domain/slot_loader.py`
    - `slots_for(repos, tenant, provider, local_date, duration, now_utc)`; weekly hours and buffer from provider; availability and bookings filtered by `provider_id`; no weekly hours gives no slots
    - _Requirements: 4.6, 9.1-9.6_

  - [x]* 4.2 Write property test for slot correctness
    - **Property 10: Slot correctness**
    - **Validates: Requirements 4.6, 9.1, 9.2, 9.3, 9.5, 9.6**

  - [x]* 4.3 Write property test for slots ignoring other providers
    - **Property 11: Slots ignore other providers**
    - **Validates: Requirements 9.4**

- [x] 5. Admin routers
  - [x] 5.1 Rewrite `routers/admin_providers.py`
    - GET list (with `service_count`), POST, GET/PUT by id (weekly_hours, buffer), activate, deactivate; remove DELETE
    - _Requirements: 2.2, 2.4-2.6, 4.1, 6.1, 6.3, 6.6, 6.7, 14.1_

  - [x] 5.2 Rewrite `routers/admin_services.py`
    - GET `?provider_id=`, POST, GET/PUT, activate, deactivate; provider must belong to caller's tenant (404)
    - _Requirements: 5.1-5.3, 5.11, 6.2, 6.3, 6.6_

  - [x] 5.3 Update `routers/admin_availability.py`
    - Keep only GET `?provider_id=`, POST, DELETE by entry id; remove service weekly-hours route
    - _Requirements: 4.2, 4.5_

  - [x] 5.4 Add currency to `routers/admin_tenant.py` and `routers/me.py`
    - Include `currency` (default "CAD") in serialization and update
    - _Requirements: 1.2, 1.3, 1.4_

  - [x] 5.5 Update `routers/admin_bookings.py`
    - `provider_id` filter; bulk-resolve provider and service names (including inactive; null when missing); return snapshot fields; skip non-current rows
    - _Requirements: 13.2, 13.3, 13.4_

  - [x]* 5.6 Write property test for tenant isolation
    - **Property 5: Tenant isolation**
    - **Validates: Requirements 2.5, 2.6, 5.3, 5.11, 13.4, 14.4**

  - [x]* 5.7 Write property test for exact blocked period deletion
    - **Property 7: Blocked period deletion is exact**
    - **Validates: Requirements 4.5**

  - [x]* 5.8 Write property test for deactivation and reactivation
    - **Property 17: Deactivation preserves bookings and reactivation round trips**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.6, 6.7**

  - [x]* 5.9 Write property test for admin bookings listing
    - **Property 18: Admin bookings listing**
    - **Validates: Requirements 13.2, 13.3**

- [x] 6. Public routers and booking
  - [x] 6.1 Update public catalog and slots in `routers/public.py`
    - Tenant (with currency), `/providers`, `/providers/{pid}/services`, `/services/{sid}/slots` (404 inactive, 422 bad duration); allowlisted response keys; keep rate limits
    - _Requirements: 6.4, 6.5, 7.1-7.5, 9.7_

  - [x] 6.2 Update booking creation in `routers/public.py` and `repo/booking_service.py`
    - Validate provider/service active and matching; price from `duration_prices`; claims keyed by provider id with buffer; `booking_outcome`; store snapshot and `schema_version`; response adds provider name, price, currency, duration
    - _Requirements: 6.8, 10.1-10.9, 11.1-11.3_

  - [x]* 6.3 Write property test for public visibility
    - **Property 16: Public visibility**
    - **Validates: Requirements 6.4, 6.5, 6.8, 7.1, 7.2, 7.3**

  - [x]* 6.4 Write property test for offered duration check
    - **Property 12: Offered duration check**
    - **Validates: Requirements 9.7, 10.3**

  - [x]* 6.5 Write property test for booking snapshot
    - **Property 13: Booking snapshot comes from the service**
    - **Validates: Requirements 10.1, 10.2, 10.7**

  - [x]* 6.6 Write property test for provider exclusivity
    - **Property 15: Provider exclusivity**
    - **Validates: Requirements 10.4, 10.5, 10.6**

  - [x]* 6.7 Write property test for currency change leaving snapshots unchanged
    - **Property 2: Currency change leaves snapshots unchanged**
    - **Validates: Requirements 1.5, 10.1**

- [x] 7. Reset_Script
  - [x] 7.1 Add `backend/scripts/reset_legacy.py`
    - `python -m scripts.reset_legacy [--confirm]`; dry run by default; per-tenant legacy counts for services, availability, bookings; delete legacy and their slot claims on confirm; create Owner provider when a tenant has none; per-document errors logged, exit code 1 on any error; leave tenants without a `currency` field as is (read default is CAD); logic in async functions taking `Repositories`
    - Extend `test_cosmos_query_signature.py` to cover the script
    - _Requirements: 15.3-15.7_

  - [x]* 7.2 Write property test for Reset_Script
    - **Property 21: Reset_Script behavior**
    - **Validates: Requirements 15.3, 15.4, 15.5, 15.6, 15.7**

- [x] 8. Checkpoint - Backend
  - Run `backend\.venv\Scripts\python -m pytest -q` from `backend`. Ensure all tests pass, ask the user if questions arise.

- [x] 9. Frontend admin
  - [x] 9.1 Update admin API modules, types and `lib/format.ts`
    - `Provider`, `Service`, `DurationPrice` (price as string), tenant `currency`, booking row fields; `formatPrice(price, currency)` ("Free" for 0, unchanged)
    - Add `bookingTypeLabel(type)` to `lib/format.ts` returning "Free Appointment Booking (Pay Later)" for `free` and "Prepay" for `prepay`, plus the `PAY_LATER_NOTE` constant ("Pay later"); the stored value stays `free`
    - _Requirements: 1.6, 12.5, 12.10, 8.9, 13.5_

  - [x]* 9.2 Write property test for price formatting
    - **Property 3: Price formatting uses the tenant currency**
    - **Validates: Requirements 1.6, 8.3**

  - [x] 9.3 Update `AdminLayout.tsx` and routes
    - Nav: Providers, Bookings, Profile; index redirects to `providers`; add `providers/:providerId`; remove services and availability routes; update `AdminLayout.test.tsx`
    - _Requirements: 12.2, 12.6_

  - [x] 9.4 Rewrite `Providers.tsx`
    - List with image, name, active badge, service count, link to detail; new provider form; `min-h-[44px]` controls
    - _Requirements: 12.1, 12.2, 12.8_

  - [x] 9.5 Add `ProviderDetail.tsx`
    - Details and buffer, weekly hours editor, blocked periods (moved from `Availability.tsx`), services list and form with duration-price rows (moved from `Services.tsx`), activate/deactivate on provider and service; show error and keep input on failed save
    - Booking-type select options use `bookingTypeLabel` ("Free Appointment Booking (Pay Later)" for value `free`, "Prepay" for `prepay`)
    - _Requirements: 12.3-12.5, 12.8, 12.9, 12.10, 6.1, 6.2_

  - [x] 9.6 Add currency control to `ProfilePage.tsx`
    - Currency select saved via `PUT /admin/tenant`
    - _Requirements: 12.7, 1.3_

  - [x] 9.7 Update `Bookings.tsx` and `lib/bookingRow.ts`
    - Show provider, service, duration, price and currency; provider filter select
    - Show the booking type through `bookingTypeLabel`
    - _Requirements: 13.1, 13.3, 13.5_

  - [x] 9.8 Delete `Services.tsx` and `Availability.tsx` and fix references
    - _Requirements: 12.6_

- [x] 10. Frontend public flow
  - [x] 10.1 Add `pages/public/lib/flow.ts`
    - `Step`, `initialStep`, `nextStep`
    - _Requirements: 8.1, 8.2, 8.8_

  - [x]* 10.2 Write property test for flow steps
    - **Property 22: Initial flow step**
    - **Validates: Requirements 8.1, 8.2, 8.8**

  - [x] 10.3 Update `api/publicApi.ts` types and calls
    - Providers, provider services, slots by service and duration, booking payload with provider_id, service_id, duration; response with `payment_url` nullable
    - _Requirements: 7.1, 7.2, 8.4, 8.5_

  - [x] 10.4 Add step components and `paymentRedirect.ts` decision
    - `ProviderList`, `ServiceList` (shows `bookingTypeLabel`), `DurationPicker` (rows "45 min · $30.00"), `Confirmation` (provider, service, duration, price, currency, start in tenant timezone); redirect only when `payment_url` is non-null; `min-h-[44px]` controls
    - For `free`-type services, `DurationPicker` rows and `Confirmation` show the real formatted price plus "Pay later"; a price of 0 still shows "Free"
    - _Requirements: 8.3, 8.6, 8.7, 8.9-8.12, 11.4, 11.5_

  - [x] 10.5 Wire `PublicBookingFlow.tsx`
    - State `{provider, service, durationPrice, slot}`; reuse date/slot picker from `ServiceDetail.tsx`; empty-state message; keep `/book/:slug` and `/?t=` routes
    - _Requirements: 8.1-8.8_

  - [x]* 10.6 Write property test for duration rows and confirmation content
    - **Property 23: Duration rows and confirmation content**
    - **Validates: Requirements 8.3, 8.6**

  - [x]* 10.7 Write property test for payment redirect decision
    - **Property 24: Payment redirect decision**
    - **Validates: Requirements 11.4, 11.5**

  - [x]* 10.8 Write property test for free-type labels and pay-later display
    - **Property 25: Free-type labels and pay-later display**
    - **Validates: Requirements 8.9, 8.10, 8.11, 8.12, 11.6, 12.10, 13.5**

- [x] 11. Checkpoint - Frontend
  - From `frontend`, run `npx tsc --noEmit`, `npx vitest --run`, `npm run build`. Ensure all pass, ask the user if questions arise.

- [ ] 12. Production rollout (manual, needs user approval)
  - [x] 12.1 Run Reset_Script dry run against production Cosmos
    - Run `python -m scripts.reset_legacy` (no `--confirm`) and show the report to the user
    - Run with `--confirm` only after the user approves
    - _Requirements: 15.3-15.6_

  - [x] 12.2 Deploy after user approval
    - GitHub Actions may be down: deploy from this machine. Backend: zip and `az webapp deploy`. Frontend: Static Web Apps deploy
    - Do not deploy without explicit approval

  - [~] 12.3 User verifies the live booking flow on booking.onekarma.ai
    - Provider, service, duration, slot, details, confirmation; check free and prepay outcomes and admin Bookings view

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Property tests validate the design's Correctness Properties 1-25
- Tasks 12.1-12.3 involve production actions and must not run without the user's approval

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "2.1", "9.1", "10.1"] },
    { "id": 2, "tasks": ["2.2", "3.1", "4.1", "7.1", "9.2", "9.3", "10.2", "10.3"] },
    { "id": 3, "tasks": ["3.2", "4.2", "4.3", "5.1", "5.2", "5.3", "5.4", "5.5", "7.2", "9.4", "9.5", "9.6", "9.7", "10.4"] },
    { "id": 4, "tasks": ["5.6", "5.7", "5.8", "5.9", "6.1", "9.8", "10.5", "10.6", "10.7", "10.8"] },
    { "id": 5, "tasks": ["6.2", "6.3"] },
    { "id": 6, "tasks": ["6.4", "6.5", "6.6", "6.7"] },
    { "id": 7, "tasks": ["12.1"] },
    { "id": 8, "tasks": ["12.2"] },
    { "id": 9, "tasks": ["12.3"] }
  ]
}
```
