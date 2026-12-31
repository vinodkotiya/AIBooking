# Implementation Plan: logo-hideprice-paylink

## Overview

Backend first (models and validation, admin tenant, public serializers, booking response, provider contact fields), then a backend checkpoint, then frontend (API types, Profile logo, service form, public header, hidden price display, pay-later link), a frontend checkpoint, a local visual check and a deploy step. Languages: Python and TypeScript.

## Tasks

- [x] 1. Backend: logo, hide price and payment link
  - [x] 1.1 Update models and validation
    - In `app/domain/validation.py` add `validate_logo_url` and make `validate_service_conditionals` reject any non-empty non-https `payment_url` (prepay still requires one)
    - In `app/domain/models.py` add `Tenant.logo_url`, `TenantUpdateIn.logo_url` (empty clears, counted via `model_fields_set` in the at-least-one check) and `DurationPriceIn.hide_price: bool = False`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 3.1, 3.2, 4.2, 4.3, 4.4, 4.5_

  - [x] 1.2 Add logo_url to admin tenant and `/me`
    - In `admin_tenant.py` and `me.py` serializers return `logo_url`; `update_tenant` sets or removes it when present in `model_fields_set`
    - _Requirements: 1.1, 1.2, 1.4, 1.5_

  - [x] 1.3 Update public tenant and service serializers
    - In `routers/public.py` add `logo_url` to the tenant response
    - Add `_public_duration_prices` returning `{duration_minutes, hide_price, price}` with `price` null for hidden options; use it in `_public_service`; keep `payment_url` out of the catalog
    - Keep `query_items` keyword form untouched
    - _Requirements: 1.5, 1.6, 3.2, 3.4, 3.5, 4.10, 6.1_

  - [x] 1.4 Update the public booking response
    - In `create_booking` keep the real price in the stored snapshot; respond with `price` null and `hide_price` true for hidden options
    - Add `pay_later_url` (service link only when booking type is free and a link is set); leave `booking_outcome` and `payment_url` behavior unchanged
    - _Requirements: 3.6, 3.7, 3.13, 4.6, 4.7, 4.8, 4.9_

  - [x] 1.5 Update existing backend tests
    - Update public tenant allowlist tests to the key set {name, tenant_slug, timezone, currency, theme, provider_label, logo_url}
    - Adjust tests that assert prepay-only payment link handling or public `price` shape
    - _Requirements: 1.6, 4.5_

  - [x]* 1.6 Write property tests for validation
    - **Property 1: Logo URL validation**
    - **Property 8: Payment link conditional rules**
    - **Validates: Requirements 1.1, 1.2, 1.3, 4.2, 4.3, 4.4, 4.5**

  - [x]* 1.7 Write property test for rejected tenant update
    - **Property 2: Rejected tenant update leaves the tenant unchanged**
    - **Validates: Requirements 1.3**

  - [x]* 1.8 Write property tests for public serializers
    - **Property 3: Public tenant allowlist**
    - **Property 4: Hidden prices never leave the server**
    - **Property 5: Legacy services default to visible**
    - **Validates: Requirements 1.5, 1.6, 3.1, 3.2, 3.4, 3.5, 3.7, 4.10**

  - [x]* 1.9 Write property tests for booking creation
    - **Property 6: Booking snapshot keeps the real price**
    - **Property 9: Booking outcome unchanged**
    - **Property 10: pay_later_url presence**
    - **Validates: Requirements 3.6, 3.13, 4.6, 4.7, 4.8, 4.9**

  - [x] 1.10 Add provider contact details
    - In `app/domain/validation.py` add `validate_contact_email` and `validate_contact_phone`; in `app/domain/models.py` add `contact_email` and `contact_phone` to `ProviderIn` and `Provider` (empty clears to null)
    - In `app/routers/admin_providers.py` return both fields from GET (list and single), POST and PUT and store them; keep them out of `routers/public.py` (allowlist stays id, name, image_url, description, availability)
    - Extend the existing public provider allowlist test to assert the contact keys are absent
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8_

  - [x]* 1.11 Write property tests for provider contact
    - **Property 11: Provider contact validation**
    - **Property 12: Provider contact details stay private**
    - **Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8**

- [x] 2. Backend checkpoint
  - From `d:\KIRO\booking\backend` run `.\.venv\Scripts\python -m pytest -q`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend: logo, hidden price, payment link
  - [x] 3.1 Update API types
    - `adminTenant.ts`: `logo_url`; `adminServices.ts`: `hide_price` on duration rows; `publicApi.ts`: tenant `logo_url`, `DurationPrice.price: string | null` plus `hide_price`, booking `price: string | null`, `hide_price`, `pay_later_url`
    - Fix resulting type errors in callers and `src/lib/format.ts` usages (null price)
    - _Requirements: 1.5, 3.4, 3.7, 4.7_

  - [x] 3.2 Update price summary helper
    - In `pages/public/lib/pricing.ts` ignore hidden options, return `{kind:"onRequest"}` when all hidden, compute "from" over visible options only
    - _Requirements: 3.10, 3.11_

  - [x]* 3.3 Write property test for price summary
    - **Property 7: Price summary uses visible prices only**
    - **Validates: Requirements 3.10, 3.11**

  - [x] 3.4 Add logo field to ProfilePage
    - "Business logo URL" input with a small live preview image and text fallback on load error; send `logo_url` (empty string clears)
    - _Requirements: 1.1, 1.2, 1.7, 1.8_

  - [x] 3.5 Update the service form in ProviderDetail
    - Duration rows: `grid-cols-[1fr_7rem]` on mobile and `sm:grid-cols-[1fr_8rem_auto_auto]` on desktop; add a "Hide price" checkbox (44 px target) per row, sent as `hide_price`
    - Show "Payment redirect link (optional)" right after Booking type for all types; mark it required only for prepay; keep it https-only
    - _Requirements: 3.1, 3.3, 4.1, 4.2, 4.5, 5.1, 5.2_

  - [x] 3.6 Show the logo in the public header
    - In the PublicBookingFlow Shell/AppHeader render the logo (`h-8 sm:h-10 object-contain`, alt = business name) before the name; hide it on load error; no change without a logo
    - _Requirements: 2.1, 2.2, 2.4, 6.2_

  - [x] 3.7 Show "Price on request" in picker and cards
    - `DurationPicker.tsx`: hidden option shows duration plus "Price on request"
    - `ServiceList.tsx` `ServiceCard`: render the new summary kinds, including "Price on request"
    - _Requirements: 3.9, 3.10, 3.11_

  - [x] 3.8 Update the confirmation screen
    - `Confirmation.tsx`: null price shows "Price on request"; small logo (max 32 px) in the card header; `pay_later_url` renders a "Pay online now (optional)" link with `target="_blank"` and `rel="noopener noreferrer"`; existing `payment_url` redirect unchanged
    - _Requirements: 2.3, 3.12, 4.11, 4.12_

  - [x]* 3.9 Write unit tests for the UI changes
    - Header logo and error hiding, preview fallback, "Hide price" checkbox in each row, picker and confirmation texts, pay-later link attributes, payment link field visible for free
    - _Requirements: 1.8, 2.1, 2.2, 3.3, 3.9, 3.12, 4.1, 4.11_

  - [x] 3.10 Add contact fields to the provider admin UI
    - In `api/adminProviders.ts` add `contact_email` and `contact_phone` (`string | null`) to the provider type and create/update input
    - In `ProviderDetail.tsx` Details tab add "Contact email" (`type="email"`, `autoComplete="email"`) and "Contact phone" (`type="tel"`) inputs with helper text "Private — not shown to customers"; send them with "Save details"
    - Make the weekly-hours save PUT include the stored `contact_email` and `contact_phone` (extract the body builder as a pure function)
    - Optionally show email and phone in small muted text on the Providers list card
    - _Requirements: 7.9, 7.10, 7.11, 7.12_

  - [x]* 3.11 Write tests for provider contact UI
    - **Property 13: Weekly-hours save preserves contact details**
    - Unit tests: input types, autocomplete and helper text; "Save details" request includes both fields
    - **Validates: Requirements 7.9, 7.10, 7.11**

- [x] 4. Frontend checkpoint
  - From `d:\KIRO\booking\frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`. Ensure all tests pass, ask the user if questions arise.

- [~] 5. Local visual check (user)
  - Restart the API window first. The last manual test ran against an API process that had not been restarted, so it did not reflect the new code.
  - Then check: the duration rows fit on one line on desktop and wrap on a narrow window; "Hide price" hides the price on the public picker and cards; the payment link field appears for free services and shows "Pay online now (optional)" after booking; the logo shows in the header and confirmation; in a provider's Details tab, "Contact email" and "Contact phone" save and reload, survive a weekly-hours save, show on the Providers list card, and do not appear on the public booking page.

- [~] 6. Deploy
  - Commit the changes. Ask the user for approval before `git push`; earlier unpushed specs ship together in the same push.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Requirement 5 (layout) is verified visually in task 5
- Tasks 1.10 and 3.10 (Requirement 7) were added after the original numbering, so they follow the existing sub-tasks of their parents
- Tasks 1.1 and 1.10 both edit `models.py` and `validation.py`, so they sit in different waves

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.6", "1.10"] },
    { "id": 2, "tasks": ["1.4", "1.5", "1.7", "1.11"] },
    { "id": 3, "tasks": ["1.8", "1.9"] },
    { "id": 4, "tasks": ["3.1"] },
    { "id": 5, "tasks": ["3.2", "3.4", "3.5", "3.6", "3.8"] },
    { "id": 6, "tasks": ["3.3", "3.7", "3.10"] },
    { "id": 7, "tasks": ["3.9", "3.11"] }
  ]
}
```
