# Implementation Plan: Booking Date Availability

## Overview

Backend first (Python/FastAPI, hypothesis), then frontend (React/TypeScript, vitest, fast-check), then deploy via GitHub Actions and user verification. Property tests use the tag `Feature: booking-date-availability, Property N: <title>` and run at least 100 examples. Backend commands run from `backend`.

## Tasks

- [x] 1. Backend available-dates endpoint
  - [x] 1.1 Add `available_dates` to `app/domain/slot_loader.py`
    - Loop `slots_for` over `start + i` for `i < days`; return ascending dates with non-empty slots
    - _Requirements: 1.1, 1.2_

  - [x] 1.2 Add the route in `app/routers/public.py`
    - `GET /{slug}/services/{service_id}/available-dates` with `duration`, `from` (alias, default today in tenant tz), `days` (default 28, `ge=1, le=60`), `rate_limit` dependency
    - Same 404/422 handling as slots; return only `timezone` and `dates`
    - _Requirements: 1.1, 1.3-1.10, 4.2, 4.3_

  - [x]* 1.3 Write property test for available dates equal dates with slots
    - **Property 1: Available dates equal the dates with slots**
    - **Validates: Requirements 1.1, 1.2**

  - [x]* 1.4 Write property test for range containment
    - **Property 2: Dates stay within the range**
    - **Validates: Requirements 1.1, 1.3, 1.4**

  - [x]* 1.5 Write property test for days bound validation
    - **Property 3: Days bound validation**
    - **Validates: Requirements 1.5**

  - [x]* 1.6 Write property test for allowed response keys
    - **Property 4: Response exposes only allowed keys**
    - **Validates: Requirements 1.9**

  - [x]* 1.7 Write example tests for errors, defaults, rate limit and isolation
    - 404 unknown slug/service/inactive provider, 422 bad duration, 429 rate limit, other tenant's service returns 404
    - _Requirements: 1.3, 1.4, 1.6, 1.7, 1.8, 1.10_

- [x] 2. Backend checkpoint
  - From `backend` run `.\.venv\Scripts\python -m pytest -q`; ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend helpers and API
  - [x] 3.1 Add `getAvailableDates` and `AvailableDatesResponse` to `src/api/publicApi.ts`
    - _Requirements: 1.1, 2.1_

  - [x] 3.2 Create `src/pages/public/lib/dates.ts`
    - `rangeDates`, `isEnabled`, `weekdaySummary`, `initials`, `todayInZone(timezone)`
    - _Requirements: 2.1, 2.2, 2.7, 3.3_

  - [x]* 3.3 Write property test for enabled iff available
    - **Property 5: Enabled iff available**
    - **Validates: Requirements 2.1, 2.2, 2.3**

  - [x]* 3.4 Write property test for first available date
    - **Property 6: First available date is selected**
    - **Validates: Requirements 2.5**

  - [x]* 3.5 Write property test for weekday summary
    - **Property 7: Weekday summary matches dates**
    - **Validates: Requirements 2.7**

  - [x]* 3.6 Write property test for initials
    - **Property 8: Initials fallback**
    - **Validates: Requirements 3.3**

- [x] 4. Frontend components and wiring
  - [x] 4.1 Create `steps/DateStrip.tsx`
    - Button per date, `aria-disabled="true"` and no-op click when unavailable, `aria-pressed` on selected, 44px targets
    - _Requirements: 2.1-2.4_

  - [x] 4.2 Rewrite `steps/SlotPicker.tsx` to use `DateStrip`
    - Fetch available dates, auto-select first, "Available on:" line, empty message, error + retry, Later/Earlier dates, slots for selected date, timezone label; accept `timezone` prop
    - _Requirements: 2.5-2.11_

  - [x] 4.3 Create `steps/ProviderHeader.tsx` and wire into `PublicBookingFlow.tsx`
    - Photo or initials fallback (also on image error) plus name on service, duration and slot steps, including single-provider tenants; pass `timezone` to `SlotPicker`; keep routes and Confirmation unchanged
    - _Requirements: 3.1-3.5, 4.1_

  - [x]* 4.4 Write component tests for DateStrip, SlotPicker and ProviderHeader
    - Disabled dates not clickable, auto-select, empty message, retry, Later dates, header image/fallback/single provider; update `PublicFlow.test.tsx` mocks for the new endpoint
    - _Requirements: 2.2-2.10, 3.1-3.4_

- [x] 5. Frontend checkpoint
  - From `frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`; ensure all pass, ask the user if questions arise.

- [ ] 6. Deploy
  - [~] 6.1 Commit and push to main
    - Stage the changed files by name, commit, and ask the user for approval before `git push origin main`; the push triggers the GitHub Actions deploy workflow; confirm the workflow run succeeds
    - _Requirements: 4.1-4.3_

- [ ] 7. User verification
  - [~] 7.1 Ask the user to verify on the live booking screen
    - Only provider working days (e.g. Mon, Tue) are enabled, "Available on:" line is correct, first date auto-selected, provider photo and name appear on service, duration and slot steps, booking completes

## Notes

- Tasks marked `*` are optional.
- Property tests validate universal properties; example tests cover specific cases.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "3.2"] },
    { "id": 1, "tasks": ["1.2", "3.3", "3.4", "3.5", "3.6", "4.1", "4.3"] },
    { "id": 2, "tasks": ["1.3", "1.4", "1.5", "1.6", "1.7", "4.2"] },
    { "id": 3, "tasks": ["4.4"] },
    { "id": 4, "tasks": ["6.1"] },
    { "id": 5, "tasks": ["7.1"] }
  ]
}
```
