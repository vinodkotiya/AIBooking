# Implementation Plan: admin-ui-tweaks

## Overview

Backend first: the public provider allowlist gets `booking_count`, and customer emails drop the Price row for hidden prices. A backend checkpoint follows. Then the frontend: the shared header component, the confirmation and manage price rows, the provider card count, the provider page helper text, the lookup visibility rule, and the admin shell restyle. A frontend checkpoint, a local check by the user and a deploy step close the plan. Languages: Python and TypeScript.

## Tasks

- [x] 1. Backend: hidden price in emails, public booking count
  - [ ] 1.1 Add `booking_count` to the public provider response
    - `backend/app/routers/public.py`: add a `_count` helper (int, not bool, at least 0, else 0) and add `"booking_count": _count(doc.get("booking_count"))` to `_public_provider`; keep `display_order` out
    - _Requirements: 4.1, 4.2_

  - [ ] 1.2 Omit the Price row in customer emails for hidden prices
    - `backend/app/email/templates.py`: `_price_text` returns `None` when `audience == "customer"` and `data.hide_price`; admin and provider keep the real price; check the file for any other `data.price` use in customer-visible text and apply the same rule
    - _Requirements: 3.5, 3.6_

  - [ ]* 1.3 Update and add tests for the public provider response
    - `backend/tests/test_prop_provider_order_counter.py`: the public list assertion becomes "`booking_count` present as an int and `display_order` absent"
    - **Property 5: Public provider allowlist includes the count** (Hypothesis over stored values: missing, negative, non-int, valid)
    - **Validates: Requirements 4.1, 4.2**

  - [ ]* 1.4 Update and add tests for email price by audience
    - `backend/tests/test_prop_email_templates_v2.py` and `backend/tests/test_prop_email_templates.py`: customer assertions for "Price on request" become "no Price row, no 'Price on request', no amount"; admin and provider still contain the amount
    - **Property 3: Email price by audience**
    - **Validates: Requirements 3.5, 3.6**

  - [ ]* 1.5 Write property test for hidden price in public responses
    - Create `backend/tests/test_prop_hidden_price_public.py`: create a booking through the public route and read the manage details route with random `hide_price` and price
    - **Property 4: Hidden price never leaves the public API**
    - **Validates: Requirements 3.7**

- [x] 2. Backend checkpoint
  - From `d:\KIRO\booking\backend` run `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend: admin shell, price rows, booking count, lookup visibility
  - [ ] 3.1 Shared header title and tenant logo type
    - Create `src/components/HeaderTitle.tsx` with the `HeaderTitle` component moved out of `src/pages/public/PublicBookingFlow.tsx`; re-export it from `PublicBookingFlow.tsx` so `ManagePage.tsx` keeps working
    - `src/auth/AdminBootstrap.tsx`: add `logo_url?: string | null` to `MeTenant`
    - _Requirements: 1.3, 1.4_

  - [ ] 3.2 Restyle the admin shell
    - `src/pages/admin/AdminLayout.tsx`: muted page background (`bg-muted/40`), sticky `AppHeader` with `HeaderTitle` (logo and business name from `me.tenant` or the `/admin/tenant` fallback) and an "Admin Dashboard" label (no duplicated text when no name), the signed-in email (`me?.email`, hidden below `md`, shown inside the mobile "Admin menu"), the existing "Sign out" button and color-mode toggle; centered content container (`max-w-md sm:max-w-3xl md:max-w-5xl`, `p-4`); tabs below the header from `sm` up and the "Admin menu" dropdown below `sm`; all controls `min-h-11 min-w-11`; keep the `tenant-timezone` line (below the tabs) and the `logoutRedirect` call
    - `src/App.tsx`: return `element` directly for `kind === "admin"` (the shell owns its width)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.1, 2.2, 2.3, 2.4, 2.5_

  - [ ] 3.3 Hide the price on the confirmation screen
    - `src/lib/confirmation.ts`: add `priceRows(booking, bookingType)` returning `[]` when `booking.hide_price` or `booking.price === null`, otherwise the Price row (with the pay-later note) and the Currency row
    - `src/pages/public/steps/Confirmation.tsx`: build the rows from `priceRows`; read the price only from the booking response
    - _Requirements: 3.1, 3.2, 3.3_

  - [ ] 3.4 Hide the price on the manage page
    - `src/pages/public/manage/ManagePage.tsx`: render the Price row only when `d.price !== null && !d.hide_price`
    - _Requirements: 3.4_

  - [ ] 3.5 Show the booking count on provider cards
    - `src/api/publicApi.ts`: `PublicProvider.booking_count?: number`
    - Create `src/pages/public/lib/bookingCount.ts` with `bookingCountLabel`
    - `src/pages/public/steps/ProviderList.tsx`: render the label with a lucide `Users` icon under the availability lines when not null
    - _Requirements: 4.3, 4.4_

  - [ ] 3.6 Add popularity helper text on the provider page
    - `src/pages/admin/ProviderDetail.tsx`: add "Shown on the booking page to show popularity." under the `pd-count` input
    - _Requirements: 4.5_

  - [ ] 3.7 Limit the lookup box to the first steps
    - `src/pages/public/lib/flow.ts`: add `showLookup(step, steps)`
    - `src/pages/public/PublicBookingFlow.tsx`: pass `lookupSlug={showLookup(step, steps) ? slug : undefined}` on the provider, service and duration shells; remove it from the slot shell
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

  - [ ]* 3.8 Write tests for the admin shell
    - `src/pages/admin/AdminLayout.test.tsx`: header shows "Admin Dashboard", business name, logo and user email; logo error hides the image; "Sign out" still calls `logoutRedirect`; nav links, "Admin menu" button and Sign out carry `min-h-11`; the three links and the pluralized label tests keep passing
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 2.3, 2.4_

  - [ ]* 3.9 Write tests for the hidden price rows
    - **Property 1: Confirmation price rows** (fast-check over `price` and `hide_price`; new file `src/pages/public/steps/confirmation.price.prop.test.tsx`)
    - **Property 2: Manage page price row** (fast-check over `ManageDetails` price and `hide_price`; in `src/pages/public/manage/ManagePage.price.prop.test.tsx`)
    - Update `confirmation.logo.test.tsx`: the null-price case expects no Price row and no "Price on request"
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4**

  - [ ]* 3.10 Write tests for the booking count
    - **Property 6: Booking count label** (fast-check on `bookingCountLabel`)
    - Example tests: a provider card shows "120 bookings" and "1 booking", hides the count for 0 and missing; `ProviderDetail.orderCount.test.tsx` checks the helper text
    - **Validates: Requirements 4.3, 4.4, 4.5**

  - [ ]* 3.11 Write tests for lookup visibility
    - **Property 7: Lookup box visibility** (fast-check over provider count, service count and step; in `src/pages/public/lib/flow.lookup.prop.test.ts`)
    - Example tests in `PublicFlow.manage.test.tsx`: the box shows on provider and service steps and is gone on duration (when a service step precedes it), slot, details and confirmation
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

  - [ ] 3.12 Replace the account setup error with sign out and retry
    - `src/auth/AdminBootstrap.tsx`: change the error message to "Your session could not be loaded. Please sign in again."; render it with a primary "Sign out" button and a secondary "Retry" button (both `min-h-11`); "Sign out" calls `logoutRedirect({ postLogoutRedirectUri: window.location.origin + "/" })` from `useMsal()`; "Retry" repeats the load; keep the onboarding and 401 handling unchanged
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [ ]* 3.13 Write tests for the session error
    - `src/auth/AdminBootstrap.test.tsx`: example tests for the message text, "Sign out" calls `logoutRedirect` with `window.location.origin + "/"`, and "Retry" calls the load again; both buttons carry `min-h-11`
    - _Requirements: 6.1, 6.2, 6.3, 6.4_

- [x] 4. Frontend checkpoint
  - From `d:\KIRO\booking\frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`. Ensure all tests pass, ask the user if questions arise.

- [ ] 5. Local check (user)
  - Restart the API window and the dev server.
  - Open `/admin`: the header shows the logo and business name, "Admin Dashboard", your email, "Sign out" and the dark-mode toggle on a desktop width; tabs sit below the header. Narrow the window below 640px: the tabs turn into the "Admin menu" button and nothing scrolls sideways at 320px.
  - Click "Sign out": you return to the sign-in flow.
  - Set a service duration to hide its price and book it as a customer: the confirmation screen and the manage page show no Price or Currency row. With real email settings (optional), the customer email has no price and the admin and provider emails show it.
  - Set a provider's Booking count (for example 120) on the provider page: the helper text shows. On the booking page the provider card shows "120 bookings"; a count of 0 shows nothing.
  - On the booking page, "Already have a booking?" shows on the provider and service steps only, not on duration and slot. With one provider it shows on the service step only.
  - Session error screen: stop the API window and reload `/admin`. The screen shows "Your session could not be loaded. Please sign in again." with "Sign out" and "Retry" buttons. "Retry" tries again; "Sign out" returns you to the home page. Restart the API afterwards.

- [ ] 6. Deploy
  - Commit the changes. Ask the user for explicit approval before `git push`; earlier unpushed work ships in the same push.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties; unit tests cover specific examples and edge cases
- Existing tests updated: `test_prop_provider_order_counter.py`, `test_prop_email_templates_v2.py`, `test_prop_email_templates.py`, `confirmation.logo.test.tsx`
- Tasks that edit the same file are in different waves: `PublicBookingFlow.tsx` (3.1, 3.7) and `AdminBootstrap.tsx` (3.1, 3.12)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "3.1", "3.3", "3.4", "3.5", "3.6"] },
    { "id": 1, "tasks": ["1.3", "1.4", "1.5", "3.2", "3.7", "3.9", "3.10", "3.12"] },
    { "id": 2, "tasks": ["3.8", "3.11", "3.13"] }
  ]
}
```
