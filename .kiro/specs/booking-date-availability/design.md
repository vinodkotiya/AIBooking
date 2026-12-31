# Design Document: Booking Date Availability

## Overview

Backend adds one public endpoint that loops over a date range and calls the existing `slots_for` per date. Frontend replaces the date input in `SlotPicker` with a `DateStrip`, and adds a `ProviderHeader` used by the service, duration and slot steps. Language: Python (backend), TypeScript/React (frontend).

## Architecture

```
SlotPicker ──GET available-dates──> public.py ──> available_dates() ──> slots_for() (per date)
    │                                                                       │
    └──GET slots (selected date)──> public.py ─────────────────────────────┘
PublicBookingFlow ──> ProviderHeader (service / duration / slot steps)
```

Cost: up to 60 `slots_for` calls per request, each with two tenant-scoped list queries. The endpoint is rate limited; if needed later, hoist the bookings query out of the loop. Not required now.

## Components and Interfaces

### Backend

New pure-ish helper in `app/domain/slot_loader.py`:

```python
async def available_dates(repos, tenant, provider, start: date, days: int,
                          duration: int, now_utc: datetime) -> list[date]:
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        if await slots_for(repos, tenant, provider, d, duration, now_utc):
            out.append(d)
    return out
```

Route in `app/routers/public.py`, placed next to the slots route:

```python
@router.get("/{slug}/services/{service_id}/available-dates",
            dependencies=[Depends(rate_limit)])
async def get_available_dates(slug, service_id,
        duration: int = Query(...),
        from_: date | None = Query(None, alias="from"),
        days: int = Query(28, ge=1, le=60),
        repos=Depends(get_repos)):
    tenant = await get_tenant_by_slug(repos, slug)
    service = await get_active_service(repos, tenant["_id"], service_id)
    provider = await get_active_provider(repos, tenant["_id"], service.get("provider_id"))
    # 422 when duration not offered (same as slots)
    tz = get_zone(tenant["timezone"])
    start = from_ or utc_to_local(utc_now(), tz).date()
    dates = await available_dates(repos, tenant, provider, start, days, duration, utc_now())
    return {"timezone": tenant["timezone"], "dates": [d.isoformat() for d in dates]}
```

Response contains only `timezone` and `dates`. Out-of-range `days` yields FastAPI's 422. No change to `compute_slots`, slots route or bookings route.

### Frontend

`api/publicApi.ts`:

```ts
export function getAvailableDates(slug, serviceId, duration, from?, days?, signal?): Promise<AvailableDatesResponse>
```

`pages/public/lib/dates.ts` (pure helpers):

```ts
rangeDates(from: string, count: number): string[]            // consecutive YYYY-MM-DD
isEnabled(date: string, available: string[]): boolean         // available.includes(date)
weekdaySummary(available: string[]): string[]                 // distinct Mon..Sun labels, Monday first
initials(name: string): string                                // up to 2 letters, "?" if empty
```

Dates are handled as calendar strings (UTC-based weekday math) to avoid browser-timezone drift. The start date comes from the response's tenant date: the first request omits `from`, and the strip starts at today in the tenant timezone computed with `Intl.DateTimeFormat` and `timezone` from the tenant (passed from the flow as a prop).

Components:
- `steps/DateStrip.tsx`: horizontally wrapping grid of buttons (weekday abbreviation, day number, month on first of month). Disabled dates use `disabled`-style classes, `aria-disabled="true"`, and ignore clicks. Selected date has `aria-pressed="true"`. Each button `min-h-[44px] min-w-[44px]`.
- `steps/SlotPicker.tsx`: loads available dates for the current 28-day window, auto-selects the first, shows "Available on: Mon, Tue", empty message "No available dates in the next 4 weeks", error with retry, a "Later dates" button that advances the window by 28 days (the previous window is replaced, with a "Earlier dates" button when offset is greater than 0). Slots load for the selected date as today. A fetch for a new window selects that window's first available date.
- `steps/ProviderHeader.tsx`: `<img>` with `alt` of provider name when `image_url` exists, else (or on `onError`) a circle with initials; name beside it.
- `PublicBookingFlow.tsx`: renders `ProviderHeader` on service, duration and slot steps using `provider` state (set for single-provider tenants on load). Passes `timezone` to `SlotPicker`.

## Data Models

Available-dates response (JSON, only these keys):

```json
{ "timezone": "America/Toronto", "dates": ["2025-01-06", "2025-01-08"] }
```

Frontend types:

```ts
export interface AvailableDatesResponse { timezone: string; dates: string[] }
```

Dates are calendar strings in `YYYY-MM-DD` form, ascending, without duplicates.

## Error Handling

- Available-dates failure: error message plus retry; rate limit shows the existing "Too many requests" message.
- Stale selection after conflict: the picker is remounted (existing `attempt` key) and refetches dates.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system.*

### Property 1: Available dates equal the dates with slots

For any provider configuration (weekly hours, availability entries, bookings, buffer), duration, start date, days in 1..60 and current time, the dates returned by `available_dates` equal exactly the set of dates in the Range for which `slots_for` is non-empty, in ascending order without duplicates.

**Validates: Requirements 1.1, 1.2**

### Property 2: Dates stay within the range

For any start date and days in 1..60, every returned date d satisfies `start <= d < start + days`.

**Validates: Requirements 1.1, 1.3, 1.4**

### Property 3: Days bound validation

For any integer `days`, the endpoint returns 422 when `days < 1` or `days > 60`, and 200 otherwise.

**Validates: Requirements 1.5**

### Property 4: Response exposes only allowed keys

For any valid request, the response JSON keys are exactly `timezone` and `dates`.

**Validates: Requirements 1.9**

### Property 5: Enabled iff available

For any start date, count and available set, `isEnabled(d, available)` is true exactly when d is in the set, and `rangeDates` returns `count` consecutive dates starting at `from`.

**Validates: Requirements 2.1, 2.2, 2.3**

### Property 6: First available date is selected

For any non-empty available list within the window, the auto-selected date is the minimum of the list.

**Validates: Requirements 2.5**

### Property 7: Weekday summary matches dates

For any list of dates, `weekdaySummary` returns exactly the distinct weekdays of those dates, ordered Monday to Sunday.

**Validates: Requirements 2.7**

### Property 8: Initials fallback

For any non-empty provider name, `initials(name)` returns 1 to 2 uppercase letters taken from the starts of its words.

**Validates: Requirements 3.3**

## Testing Strategy

- Backend: hypothesis (min 100 examples) with the existing fake repos for Properties 1-4; example tests for 404/422/rate limit/tenant isolation (Requirements 1.6-1.8, 1.10).
- Frontend: fast-check (min 100 runs) for Properties 5-8 in `lib/dates.ts`; vitest + Testing Library examples for DateStrip (aria-disabled, no click action, 44px classes), SlotPicker (auto-select, empty message, error retry, Later dates) and ProviderHeader (image, fallback, single-provider flow).
- Tag format: `Feature: booking-date-availability, Property N: <title>`.
