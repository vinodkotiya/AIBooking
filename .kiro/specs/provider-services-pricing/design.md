# Design Document: Provider Services Pricing

## Overview

Providers become the unit that owns availability, buffer and services. Each service belongs to one provider and offers a list of `{duration_minutes, price}` options. The tenant has one currency. A booking snapshots provider, service, duration, price and currency.

The design keeps the existing structure and changes it in place:

- Providers and services stay in the `services` container, separated by `kind` ("provider" / "service"). No new container.
- Claims (`slot_claims`, 15-minute cells) are unchanged. `resource_id` is now always the provider id.
- `compute_slots` (pure engine, DST wall-time rule) is unchanged. Only `slot_loader.py` changes: it loads from the provider instead of the service.
- Tenant isolation is unchanged: every access goes through `TenantScopedRepository` with `partition_key=str(tenant_id)`.
- The "Profile" is the tenant document (name, timezone). `currency` is added there.

Out of scope: payments, multi-currency, migration of old data (old data is skipped or reset).

## Architecture

```mermaid
flowchart LR
  C[Customer SPA] -->|public routes, rate limited| P[routers/public.py]
  A[Admin SPA] -->|auth + tenant scope| R[routers/admin_*.py]
  P --> SL[domain/slot_loader.py] --> SE[domain/slots.py compute_slots]
  P --> BS[repo/booking_service.py] --> CL[repo/claims.py]
  P & R --> TS[tenancy/repository.py TenantScopedRepository]
  TS --> DB[(Cosmos: tenants, services, bookings, availability, slot_claims)]
  RS[scripts/reset_legacy.py] --> DB
```

### Storage shapes (schema version 2)

Every new-shape document carries `schema_version: 2`. This is the only legacy discriminator.

| Container | kind | Fields |
|---|---|---|
| tenants | n/a | existing + `currency` (ISO 4217, default "CAD" when absent on read) |
| services | provider | `name, image_url, description, buffer_minutes, weekly_hours[], active, schema_version` |
| services | service | `provider_id, name, description, image_url, session_type, meeting_link, location, booking_type, payment_url, duration_prices[{duration_minutes, price}], active, schema_version` |
| availability | n/a | `provider_id, date, start_time, end_time, type, schema_version` |
| bookings | n/a | existing + `provider_id, service_id, duration_minutes, price, currency, schema_version` |
| slot_claims | n/a | unchanged; `resource_id` = provider id |

`price` is a `Decimal` stored as a string. `codec.DECIMAL_FIELDS` already contains `price` and decodes nested dicts, so no codec change is needed. `provider_id` and `resource_id` are already in `OBJECT_ID_FIELDS`.

The `service.price`, `service.durations`, `service.buffer_minutes` and `service.weekly_hours` fields are removed. `booking.resource_id` is replaced by `provider_id`.

## Components and Interfaces

### Backend

**`domain/models.py`**
- `Duration = Literal[15, 30, 45, 60, 90, 120]`.
- `DurationPriceIn {duration_minutes: Duration, price: Decimal >= 0}`.
- `ProviderIn {name: NonEmptyStr, image_url, description="", buffer_minutes: int >= 0, weekly_hours: list[WeeklyWindowModel]}`. A validator rejects overlapping windows on the same weekday (`rules.validate_weekly_hours`).
- `ServiceIn {provider_id, name, description, image_url, session_type, meeting_link, location, booking_type, payment_url, duration_prices: list[DurationPriceIn] (min 1)}`. A validator rejects duplicate durations and applies the existing conditional rules (prepay requires https `payment_url`, online requires `meeting_link`, in_person requires `location`). The old rule "price 0 must be free" is removed because prepay may have a 0-price duration.
- `AvailabilityEntryIn` requires `provider_id` only.
- `BookingIn {provider_id, service_id, start_datetime, duration, customer_*}`. Any client `price` or `currency` key is dropped by `extra="ignore"`.
- `TenantUpdateIn` gains optional `currency`, validated by `domain/currency.py`.

**`domain/currency.py`** (new): `ISO_4217: frozenset[str]` (static list) and `validate_currency(v) -> str` (uppercase 3 letters, member of set; else `ValueError`, which FastAPI maps to 422).

**`domain/schema.py`** (new, pure):
```python
SCHEMA_VERSION = 2
def is_current(doc: dict) -> bool:
    return doc.get("schema_version") == SCHEMA_VERSION
def booking_outcome(booking_type: str, price: Decimal, payment_url: str | None) -> tuple[str, str | None]:
    """free -> (confirmed, None); prepay and price > 0 -> (pending, url); prepay and price == 0 -> (confirmed, None)."""
def visible_providers(providers, services) -> list:  # active provider with >= 1 active service
```

**`tenancy/repository.py`**: `list()` and `get()` on the `services`, `availability` and `bookings` containers add `Cond("schema_version", "=", 2)` through a new `current_only=True` default on scoped repos for those names. A second guard in the routers wraps model parsing: a document that fails validation is logged and skipped. Both layers mean an old-shape document never raises. Queries keep the existing form `query_items(query=query, parameters=params, partition_key=self._pk)`.

**`tenancy/onboarding.py`**: after `_create_tenant_with_slug` succeeds, call `_create_owner_provider(repos, tid, name)`:
```python
provider = Provider(tenant_id=tid, name=owner_name, active=True, buffer_minutes=0, weekly_hours=[], schema_version=2)
await repos.scoped("services", tid, kind="provider").insert(provider_doc)
```
`owner_name` is `identity.name`, falling back to the email local part (same logic as `derive_tenant_name`, without the 100-char tenant rule beyond truncation). On any exception, compensation runs in order: delete the provider if it was written, delete the tenant document, release the slug registry key, then the existing `_compensate_user`. The exception is mapped to `OnboardingFailed`. Tenant creation sets `currency: "CAD"`.

**`domain/slot_loader.py`**: signature becomes `slots_for(repos, tenant, provider, local_date, duration, now_utc)`.
- Weekly hours and `buffer_minutes` come from the provider.
- Availability entries: `Cond("provider_id", "=", provider["_id"])` and `Cond("date", "=", ...)`.
- Bookings: `Cond("provider_id", "=", provider["_id"])`, status IN confirmed, pending.
- No provider weekly hours means no slots.
- `compute_slots` is called unchanged, so the DST wall-time rule holds.

**`routers/public.py`** (all under `/api/public/tenants/{slug}`; slots and bookings keep `rate_limit`):

| Route | Result |
|---|---|
| `GET /{slug}` | name, tenant_slug, timezone, currency |
| `GET /{slug}/providers` | visible providers: `id, name, image_url, description` |
| `GET /{slug}/providers/{pid}/services` | active services of an active provider: `id, name, description, image_url, session_type, booking_type, duration_prices` |
| `GET /{slug}/services/{sid}/slots?date&duration` | 404 if service or its provider is inactive; 422 if duration not in the service options |
| `POST /{slug}/bookings` | see below |

Public responses are built from an allowlist of keys. Buffer, weekly hours, `payment_url` (except in the booking response), `tenant_id` and `schema_version` are never included. `meeting_link` and `location` stay out of catalog responses as today.

Booking creation:
1. Resolve tenant by slug, load service and provider (both must be current and active, `service.provider_id == payload.provider_id`, else 404).
2. Find the `duration_prices` entry for `payload.duration`; none gives 422. The price comes from that entry only.
3. Compute slots for the provider; if the start is not in them, 409.
4. `end = start + duration`, `buffer_end = end + provider.buffer_minutes`.
5. `(status, payment_url) = booking_outcome(...)`.
6. `booking_service.create_booking(tenant_id, provider_id, doc, start, buffer_end, now)`. Claims are keyed by provider id, so two providers at the same time both succeed and the same provider conflicts with `SlotTaken` and a 409.
7. The stored doc includes `provider_id, service_id, duration_minutes, price, currency (tenant currency now), schema_version`. The response adds `provider_name`, `price`, `currency`, `duration_minutes`.

**`routers/admin_providers.py`**: `GET`, `POST`, `GET /{id}`, `PUT /{id}` (including `weekly_hours`, `buffer_minutes`), `POST /{id}/deactivate`, `POST /{id}/activate`. `DELETE` is removed. The list includes `service_count`. Cross-tenant ids give 404 through the scoped repo.

**`routers/admin_services.py`**: `GET ?provider_id=`, `POST`, `GET /{id}`, `PUT /{id}`, `POST /{id}/deactivate`, `POST /{id}/activate`. On create and update, `provider_id` must resolve in the caller's tenant, else 404. Deactivation does not look at bookings.

**`routers/admin_availability.py`**: only `GET /availability?provider_id=`, `POST /availability`, `DELETE /availability/{id}` (the delete removes exactly one entry id). The service weekly-hours route is removed. Weekly hours are saved with the provider (`PUT /providers/{id}`).

**`routers/admin_tenant.py`**: `_serialize` and `update_tenant` include `currency`. `routers/me.py` `serialize_tenant` includes `currency` (default "CAD"). `admin_tenant` serializes the same default "CAD" when the field is absent.

**`routers/admin_bookings.py`**: optional `provider_id` filter (`Cond("provider_id", "=", ...)`). Provider and service names are resolved by fetching ids in bulk, including inactive ones. If a referenced document is missing, the name is null. Each row returns `provider_id, provider_name, service_id, service_name, duration_minutes, price, currency` from the snapshot, plus `booking_type` read from the referenced service in the same bulk lookup (null when the service is missing). No stored data changes: the stored value stays `"free"` or `"prepay"`. Rows that are not current are skipped.

### Reset_Script (`backend/scripts/reset_legacy.py`)

Usage: `python -m scripts.reset_legacy [--confirm]`. Env is the same as `init_cosmos.py` (`make_client`). Tenants without a `currency` field are left as is; the read default is CAD.

```
for each tenant (tenants container):
    pk = tenant id
    for each of services, availability, bookings:
        legacy = query_items(query="SELECT c.id FROM c WHERE NOT (c.schema_version = 2) ...",
                             parameters=[], partition_key=pk)   # also catches missing field
        report count per collection
        if --confirm: delete each by id with partition key pk
    if --confirm: delete slot_claims whose booking_id is in the deleted legacy bookings
    providers = current provider docs of tenant (after deletion, or minus legacy in a dry run)
    if no providers:
        dry run: report "would create owner provider"
        confirm: insert Owner provider (name = owner user's email local part, else tenant name)
print summary table
```

Rules:
- Dry run is the default and performs no writes.
- Only legacy documents (`schema_version` missing or not 2) are deleted. Current documents are never touched.
- It is idempotent: a second `--confirm` run reports zero deletions and no new providers.
- Per-document delete errors are logged and counted, and the script continues. Exit code is 1 if any error occurred.
- The deletion and counting logic is in plain async functions taking a `Repositories`, so tests run it against the fake container.

### Frontend

**Admin** (`pages/admin`):
- `AdminLayout.tsx`: `ADMIN_NAV_LINKS` becomes Providers, Bookings, Profile. `adminRoutes` redirects the index to `providers` and adds `providers/:providerId`. The `services` and `availability` routes are removed.
- `Providers.tsx`: list with image, name, active badge, service count, and a link to the detail page. A "New provider" form. Rows and buttons use `min-h-[44px]`.
- `ProviderDetail.tsx` (new): sections for details and buffer, weekly hours editor, blocked periods, and services. The weekly-hours and blocked-period editors are moved from `Availability.tsx`. The service form and list are moved from `Services.tsx`. The booking-type select keeps the stored values `free` and `prepay` but renders option labels through `bookingTypeLabel` ("Free Appointment Booking (Pay Later)" and "Prepay"). The form includes a duration-price rows editor (duration select of the six options, price input, remove button, add row). Activate and deactivate buttons are on the provider and on each service. On a failed save the error is shown and the form state is kept.
- `ProfilePage.tsx`: Currency control (text select of ISO codes). Saves through `PUT /admin/tenant`.
- `Bookings.tsx` and `lib/bookingRow.ts`: show provider, service, duration, price in the snapshot currency, and the booking type through `bookingTypeLabel`; provider filter select.
- Delete `Services.tsx` and `Availability.tsx` after their parts are moved.

**Public** (`pages/public`):
- `lib/flow.ts` (new, pure):
```ts
type Step = "provider" | "service" | "duration" | "slot" | "details" | "confirmation" | "empty";
function initialStep(providers: {id: string}[]): Step   // 0 -> "empty", 1 -> "service", else "provider"
function nextStep(s: Step): Step                         // fixed order
```
- `PublicBookingFlow.tsx` holds `{provider, service, durationPrice, slot}` state and renders the step. Steps: `ProviderList`, `ServiceList`, `DurationPicker` (rows "45 min · $30.00"), date and slot picker (from `ServiceDetail.tsx`), `BookingForm`, `Confirmation`.
- `lib/format.ts`: `formatPrice(price, currency)` uses `Intl.NumberFormat(undefined, {style: "currency", currency})`. A zero price shows "Free" (unchanged). The same file exports the single label helper:
```ts
export const PAY_LATER_NOTE = "Pay later";
export function bookingTypeLabel(type: "free" | "prepay"): string {
  return type === "free" ? "Free Appointment Booking (Pay Later)" : "Prepay";
}
```
  `bookingTypeLabel` is the only place these strings are defined. `ProviderDetail` (select options), `ServiceList` (label on each service), `DurationPicker`, `Confirmation` and `Bookings` all import it.
- Free-type display: `DurationPicker` rows and `Confirmation` for a service with `booking_type === "free"` show the real formatted price (for example "45 min · $30.00") followed by `PAY_LATER_NOTE`. A price of 0 still renders "Free" through `formatPrice`. Prepay services show no pay-later note.
- Backend behaviour is unchanged: `booking_type == "free"` gives status confirmed and no `payment_url`, regardless of price (`booking_outcome`).
- `paymentRedirect.ts`: redirect only when the response has a `payment_url`; a confirmed booking with `payment_url: null` goes straight to `Confirmation`.
- `Confirmation` shows provider, service, duration, price, currency and start time in the tenant timezone.
- `api/publicApi.ts` and the admin API modules get the new types. `api/client.ts` is unchanged.
- Routes `/book/:slug` and `/?t=` are unchanged.

## Data Models

```python
class Provider(_Document):
    id; tenant_id; kind="provider"; name; image_url=None; description=""
    buffer_minutes: int = 0; weekly_hours: list[WeeklyWindowModel] = []
    active: bool = True; schema_version: int = 2

class DurationPrice(BaseModel):
    duration_minutes: Duration; price: Decimal

class Service(ServiceIn, _Document):
    id; tenant_id; kind="service"; active=True; schema_version=2
```

TypeScript equivalents: `Provider`, `Service`, `DurationPrice {duration_minutes: 15|30|45|60|90|120; price: string}`. Prices travel as strings in JSON to avoid float drift.

## Error Handling

| Condition | Response |
|---|---|
| Invalid currency, empty provider name, negative buffer or price, bad or duplicate duration, empty `duration_prices`, bad or overlapping windows, missing conditional field | 422 |
| Unknown tenant slug, cross-tenant id, inactive provider or service on public routes, `provider_id` of another tenant | 404 |
| Duration not offered by the service | 422 |
| Slot not available, claim conflict | 409 |
| Unauthenticated admin route | 401 (existing) |
| Old-shape document encountered | skipped and logged, no error |
| Owner provider creation fails during onboarding | compensation, then the existing onboarding error |

The frontend shows the server `detail` message next to the form and keeps the input.

## Legacy Document Handling

1. Every read of `services`, `availability` and `bookings` through the scoped repositories adds `schema_version = 2` to the query.
2. Router serializers parse documents inside a helper `parse_or_skip(model, doc)` that catches `ValidationError` and `KeyError`, logs the document id, and returns `None`. Lists drop `None`.
3. Single-document `get` of an old-shape document returns "not found" (404).
4. The Reset_Script removes old documents when the operator chooses.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Backend properties use `hypothesis` with the in-memory fake container (`tests/fakes/fake_container.py`). Frontend properties use `fast-check` with `vitest`. Each runs at least 100 examples and carries the tag `Feature: provider-services-pricing, Property N: <title>`.

### Property 1: Currency validation

For any string `s`, `validate_currency(s)` accepts it if and only if it is a three-letter uppercase code in ISO 4217. When a tenant update with an invalid code is rejected, the stored currency is unchanged.

**Validates: Requirements 1.1, 1.4**

### Property 2: Currency change leaves snapshots unchanged

For any set of bookings and any currency change, every stored booking has the same `currency` after the change as before, and a new booking snapshots the new currency.

**Validates: Requirements 1.5, 10.1**

### Property 3: Price formatting uses the tenant currency

For any non-negative price and any ISO 4217 code, `formatPrice(price, code)` does not throw, returns "Free" for 0, and otherwise contains the digits of the amount rounded to 2 decimal places, with the currency's symbol or code.

**Validates: Requirements 1.6, 8.3**

### Property 4: Provider input validation

For any name and any `buffer_minutes`, `ProviderIn` is accepted if and only if the trimmed name is non-empty and `buffer_minutes >= 0`.

**Validates: Requirements 2.1, 2.3**

### Property 5: Tenant isolation

For any two tenants A and B with generated providers, services, availability entries and bookings, every admin list for A returns only documents with A's `tenant_id`, every get, update, deactivate or delete of a B document id with A's context returns 404 and leaves it unchanged, and a service create for A with a B provider id returns 404.

**Validates: Requirements 2.5, 2.6, 5.3, 5.11, 13.4, 14.4**

### Property 6: Weekly window validation

For any list of weekly windows, `ProviderIn` accepts it if and only if every window has `end > start` and no two windows on the same weekday overlap.

**Validates: Requirements 4.3, 4.4**

### Property 7: Blocked period deletion is exact

For any provider with a set of availability entries and any one entry id among them, deleting it removes exactly that entry and leaves every other entry of every provider unchanged.

**Validates: Requirements 4.5**

### Property 8: Service duration-price validation

For any list of `{duration_minutes, price}` pairs, `ServiceIn` accepts it if and only if the list is non-empty, every duration is in {15, 30, 45, 60, 90, 120}, no duration repeats, and every price is a non-negative number.

**Validates: Requirements 5.4, 5.5, 5.6, 5.7**

### Property 9: Conditional service fields

For any combination of booking type, session type, payment URL, meeting link and location, `ServiceIn` is accepted if and only if a prepay service has an https payment URL, an online service has a non-blank meeting link, and an in-person service has a non-blank location.

**Validates: Requirements 5.8, 5.9, 5.10**

### Property 10: Slot correctness

For any timezone (including zones with DST changes), date, weekly hours, blocked periods, bookings of the provider, buffer and duration, every slot returned by `slots_for` satisfies: its start and end local wall-clock times are inside a weekly window of that provider, it does not overlap a blocked period, its interval extended by the buffer does not overlap a non-cancelled booking of that provider, and it ends within the window.

**Validates: Requirements 4.6, 9.1, 9.2, 9.3, 9.5, 9.6**

### Property 11: Slots ignore other providers

For any tenant with two providers, adding, removing or changing bookings, blocked periods and weekly hours of provider B does not change the slots computed for provider A.

**Validates: Requirements 9.4**

### Property 12: Offered duration check

For any service and any requested duration, slot requests and booking requests succeed only when the duration is one of the service's `duration_minutes`, and otherwise return 422.

**Validates: Requirements 9.7, 10.3**

### Property 13: Booking snapshot comes from the service

For any service, chosen duration option and client payload containing arbitrary extra `price` and `currency` values, the stored booking has `provider_id`, `service_id`, `duration_minutes`, `price` equal to the service's price for that duration, and the tenant currency. After any later edit to the service's prices or durations, the stored booking is unchanged.

**Validates: Requirements 10.1, 10.2, 10.7**

### Property 14: Booking outcome by type and price

For any booking type and price, `booking_outcome` returns `("confirmed", None)` for free; `("pending", payment_url)` for prepay with price above 0; and `("confirmed", None)` for prepay with price 0.

**Validates: Requirements 11.1, 11.2, 11.3, 11.6**

### Property 15: Provider exclusivity

For any two booking requests for overlapping intervals (including buffer) on the same provider, issued sequentially or concurrently, at most one is accepted and the other gets 409 with no booking created. For any two requests at the same time on different providers, both are accepted.

**Validates: Requirements 10.4, 10.5, 10.6**

### Property 16: Public visibility

For any assignment of active flags to providers and services, the public provider list contains exactly the active providers with at least one active service; the public service list of a provider contains exactly its active services and is empty or 404 when the provider is inactive; a booking for an inactive provider or service returns 404; and public responses contain only allowlisted keys (no buffer, weekly hours, payment URL, or tenant id).

**Validates: Requirements 6.4, 6.5, 6.8, 7.1, 7.2, 7.3**

### Property 17: Deactivation preserves bookings and reactivation round trips

For any provider or service with any existing bookings, deactivating it succeeds, leaves every booking document byte-for-byte unchanged, and keeps the provider and service readable through admin routes. Deactivating then reactivating a provider restores the previous public visibility of the provider and of each service whose own flag is true.

**Validates: Requirements 6.1, 6.2, 6.3, 6.6, 6.7**

### Property 18: Admin bookings listing

For any set of bookings across providers (including inactive providers and services), the list returns each booking with the provider name, service name and snapshot values, and filtering by a `provider_id` returns exactly the bookings with that `provider_id`.

**Validates: Requirements 13.2, 13.3**

### Property 19: Owner provider at onboarding

For any identity, a successful onboarding creates exactly one tenant, one user and one active provider whose name is the owner's display name. For any single injected failure at provider creation, no tenant, provider, user or registry document of that onboarding remains.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 20: Legacy documents are skipped

For any mixture of old-shape and new-shape documents in `services`, `availability` and `bookings`, every list endpoint returns 2xx with exactly the new-shape documents, and no exception escapes.

**Validates: Requirements 15.1, 15.2**

### Property 21: Reset_Script behavior

For any database state with any mixture of old-shape and new-shape documents across tenants: a run without `--confirm` deletes and creates nothing and reports the legacy count per collection; a run with `--confirm` leaves no old-shape document, reports the same counts as deleted, leaves every new-shape document unchanged, and afterwards every tenant has at least one provider; a second confirmed run changes nothing.

**Validates: Requirements 15.3, 15.4, 15.5, 15.6, 15.7**

### Property 22: Initial flow step

For any list of eligible providers (active, with at least one active service), `initialStep` returns "empty" for zero, "service" for exactly one, and "provider" for more than one; `nextStep` follows the fixed order provider, service, duration, slot, details, confirmation.

**Validates: Requirements 8.1, 8.2, 8.8**

### Property 23: Duration rows and confirmation content

For any service, the duration picker renders one row per duration price containing its minutes and formatted price; for any completed booking response, the confirmation view model contains provider, service, duration, price, currency and the start time in the tenant timezone.

**Validates: Requirements 8.3, 8.6**

### Property 24: Payment redirect decision

For any booking response, the frontend redirects if and only if `payment_url` is non-null; otherwise it shows the confirmation step.

**Validates: Requirements 11.4, 11.5**

### Property 25: Free-type labels and pay-later display

For any service with `booking_type` "free" and any duration price greater than 0, the rendered duration rows and the confirmation contain the `formatPrice` output for that price and the text "Pay later". For any booking type, `bookingTypeLabel("free")` equals exactly "Free Appointment Booking (Pay Later)" and `bookingTypeLabel("prepay")` equals "Prepay"; the service list, the admin service form options and the admin Bookings row render these same strings. For any free-type duration price equal to 0, the row shows "Free".

**Validates: Requirements 8.9, 8.10, 8.11, 8.12, 11.6, 12.10, 13.5**

## Testing Strategy

- **Property tests** (hypothesis, fast-check) for Properties 1 to 25. Existing fakes (`FakeContainer`, `fakes_onboarding`) provide the database. Fault injection for Property 19 wraps the fake container's `create_item`. Property 10 reuses the DST zones already used by the slot tests (for example `America/New_York`, `Europe/London`, `Australia/Lord_Howe`). Property 15 uses `asyncio.gather` over the booking service.
- **Example tests**: onboarding default currency "CAD", provider and service CRUD happy paths, 401 on admin routes, 404 on unknown slug, rate limiting on slots and bookings, `/book/{slug}` and `/?t=` routing, removed admin tabs in `AdminLayout.test.tsx`, 44px classes (`min-h-[44px]`) on interactive controls, empty-state message, admin save error keeps input.
- **Guard test**: `test_cosmos_query_signature.py` continues to enforce `query_items(query, parameters=..., partition_key=...)` keyword usage. It also covers `scripts/reset_legacy.py`.
- **Not property-tested**: layout and touch targets (example or snapshot tests), rate-limit wiring, Entra authentication.
