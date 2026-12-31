# Implementation Plan: booking-cards-availability

## Overview

Backend first: availability grouping, `provider_label` validation and storage, public response changes. Then the frontend: helpers, a collapsible primitive, provider and service cards, the single-service shortcut, the Profile field, and label usage in the admin Providers page. Backend is Python (FastAPI, Hypothesis); frontend is TypeScript (React 18, Vitest, fast-check). Run backend commands from `d:\KIRO\booking\backend` and frontend commands from `d:\KIRO\booking\frontend`.

## Tasks

- [x] 1. Backend models and availability grouping
  - [x] 1.1 Add availability grouping and provider label validation
    - Create `app/domain/availability.py` with `group_availability(weekly_hours)` (one group per distinct start/end, days ascending and unique, sorted by first day then start, invalid entries skipped)
    - In `app/domain/models.py` add `validate_provider_label`, `Tenant.provider_label` (default "Provider"), and `TenantUpdateIn.provider_label`; include it in the "at least one field" check
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 6.1, 6.2, 6.4_

  - [x]* 1.2 Write property tests for availability grouping
    - **Property 1: Availability grouping is exact and unique**
    - **Property 2: Availability groups are ordered**
    - **Validates: Requirements 1.2, 1.3, 1.4, 1.5**

  - [x]* 1.3 Write property test for provider label validation
    - **Property 4: Provider label validation**
    - **Validates: Requirements 6.2, 6.4**

- [x] 2. Backend routers
  - [x] 2.1 Expose availability and provider label
    - `public.py`: add `availability` to `_public_provider` and `provider_label` to the tenant response; never include `weekly_hours` or `buffer_minutes`
    - `admin_tenant.py`: serialize `provider_label` and copy it into the body on update
    - `me.py`: add `provider_label` to `serialize_tenant`
    - Update existing backend tests that assert exact public tenant or provider keys
    - _Requirements: 1.1, 1.6, 6.1, 6.3, 6.5, 6.6, 8.1, 8.3, 8.4_

  - [x]* 2.2 Write property test for public allowlists
    - **Property 3: Public responses expose only allowlisted keys**
    - **Validates: Requirements 1.1, 1.6, 6.6, 8.3**

  - [x]* 2.3 Write tests for rejected labels and label-only updates
    - **Property 5: Rejected label leaves the tenant unchanged**
    - Unit tests: label-only PUT succeeds; `/api/me` and admin GET return the default "Provider" for old tenants
    - **Validates: Requirements 6.3, 6.4, 6.5**

- [x] 3. Checkpoint - backend
  - From `backend`, run `.\.venv\Scripts\python -m pytest -q`. Ensure all tests pass, ask the user if questions arise.

- [x] 4. Frontend helpers and primitives
  - [x] 4.1 Add the collapsible primitive and description disclosure
    - Install `@radix-ui/react-collapsible` (React 18 compatible); if installation fails, build a simple accessible disclosure with a button, `aria-expanded`, and `aria-controls`
    - Create `src/components/ui/collapsible.tsx` (shadcn style) and `src/components/DescriptionDisclosure.tsx` (collapsed by default, "More"/"Less" toggle at least 44 px, `whitespace-pre-line`, renders nothing for empty text, toggle calls `stopPropagation`)
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.7, 3.9, 4.4, 4.5_

  - [x] 4.2 Add pure helpers and API types
    - `src/lib/providerLabel.ts`: `DEFAULT_PROVIDER_LABEL`, `lower`, `withArticle`, `pluralize`
    - `src/pages/public/lib/availability.ts`: `formatTime`, `formatDays`, `formatAvailability`
    - `src/pages/public/lib/pricing.ts`: `priceSummary`
    - `src/pages/public/lib/flow.ts`: add `resolveFlow` keeping `initialStep` and `nextStep`
    - `api/publicApi.ts`: `PublicTenant.provider_label`, `PublicProvider.availability`, `AvailabilityGroup`; admin tenant API type gains `provider_label`
    - Add a `useProviderLabel` hook that loads the admin tenant once and falls back to "Provider"
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 4.2, 4.3, 5.1, 5.3, 5.4, 5.5, 5.6, 7.1, 7.5, 7.6_

  - [x]* 4.3 Write property tests for the availability formatter
    - **Property 6: Day formatting is lossless and canonical**
    - **Property 7: Time formatting round trip**
    - **Property 8: One availability line per group**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7**

  - [x]* 4.4 Write property tests for pricing, flow, and label helpers
    - **Property 9: Price summary matches the duration options**
    - **Property 10: Flow resolution from counts**
    - **Property 11: Article and plural helpers**
    - **Validates: Requirements 4.2, 4.3, 5.1, 5.3, 5.4, 5.5, 5.6, 7.1, 7.5**

- [x] 5. Provider and service cards
  - [x] 5.1 Redesign the provider cards
    - Rewrite `steps/ProviderList.tsx`: Avatar with initials fallback, name, availability lines, `DescriptionDisclosure`, separate "Select" button and select target for photo and name; grid 1 column, 2 from `sm`; one-line timezone caption above the grid
    - _Requirements: 2.7, 2.8, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9_

  - [x] 5.2 Redesign the service cards
    - Rewrite `steps/ServiceList.tsx` with the same card design; export `ServiceCard` (image, name, booking-type badge, price chip or "From $X", `DescriptionDisclosure`) for reuse on the duration step
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x]* 5.3 Write card tests
    - **Property 12: Disclosure toggle never selects**
    - Example tests: initials fallback, collapsed by default, `whitespace-pre-line`, no disclosure for empty description, Select button calls `onSelect`
    - Update `steps.test.tsx` and `steps.property.test.tsx` for the new markup
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.5, 3.6, 3.7, 4.4, 4.5**

- [x] 6. Booking flow changes
  - [x] 6.1 Add the single-service shortcut and provider label to the flow
    - `PublicBookingFlow.tsx`: use `resolveFlow` for step indicator and Back; auto-advance to `duration` when the provider has exactly one service and show `ServiceCard` above the duration options; headings use `withArticle(provider_label)`; widen the container on card steps; keep the service load error behavior
    - Use the lowercase label in other customer-facing text
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 7.1, 7.2, 7.6, 8.2_

  - [x]* 6.2 Update flow tests
    - `PublicFlow.test.tsx`: single-service provider skips to duration, Back returns to the provider step, no Back for single provider with single service, custom label heading, service load error
    - Update tests whose fixtures now need `availability` and `provider_label`
    - _Requirements: 5.1, 5.2, 5.4, 5.5, 5.7, 7.1_

- [x] 7. Admin changes
  - [x] 7.1 Add the Provider label field to the Profile page
    - `ProfilePage.tsx`: "Provider label" input (maxLength 30) with examples Consultant, Massage therapist, Psychic reader, a heading preview ("Choose a …"), included in the PUT body, field error display
    - _Requirements: 6.2, 6.3, 6.7_

  - [x] 7.2 Use the label in the admin Providers page and navigation
    - `Providers.tsx`: plural label title, "Add {label}" button, "New {label}" card title, empty text
    - `AdminLayout.tsx`: navigation link uses the plural label via `useProviderLabel`
    - _Requirements: 7.3, 7.4, 7.6_

  - [x]* 7.3 Write admin tests
    - Profile test: payload includes `provider_label`, preview text; Providers test: custom label title and button; default label keeps "Providers"
    - **Validates: Requirements 6.7, 7.3, 7.4, 7.6**

- [x] 8. Checkpoint - frontend
  - From `frontend`, run `npx tsc --noEmit`, `npx vitest --run`, and `npm run build`. Ensure all pass, ask the user if questions arise.

- [ ] 9. Local visual check
  - [~] 9.1 Prepare for the user's visual check
    - Ask the user to restart the API (`.\.venv\Scripts\python -m uvicorn ...` as usual) and the dev server, then review the booking page on a phone-width viewport: several provider cards visible, collapsible descriptions, single-service shortcut, and a changed provider label in Profile
    - Fix any issues the user reports before continuing
    - _Requirements: 3.8, 3.9, 5.1, 7.1_

- [ ] 10. Deploy
  - [~] 10.1 Commit the changes
    - Commit with a message that lists the existing tests updated; this deploy ships together with the earlier booking-date-availability and shadcn-ui-redesign work
    - _Requirements: 8.1, 8.2_

  - [~] 10.2 Push after approval
    - Ask the user for explicit approval, then push to trigger `.github/workflows/deploy.yml`; do not push without approval
    - _Requirements: 8.1_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Plural labels add "s" unless the label ends in "s"; irregular plurals are not handled.
- Public responses keep a strict key allowlist; `weekly_hours` and `buffer_minutes` stay private.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "4.1", "4.2"] },
    { "id": 1, "tasks": ["1.2", "1.3", "2.1", "4.3", "4.4"] },
    { "id": 2, "tasks": ["2.2", "2.3", "5.1", "5.2"] },
    { "id": 3, "tasks": ["5.3", "6.1", "7.1", "7.2"] },
    { "id": 4, "tasks": ["6.2", "7.3"] },
    { "id": 5, "tasks": ["9.1"] },
    { "id": 6, "tasks": ["10.1"] },
    { "id": 7, "tasks": ["10.2"] }
  ]
}
```
