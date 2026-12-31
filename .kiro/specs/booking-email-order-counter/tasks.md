# Implementation Plan: booking-email-order-counter

## Overview

Backend first: settings and models, the email package (sender, templates, notify), booking service hook and reminder, provider counter and ordering, routes, then Bicep and docs. A backend checkpoint follows. Then the frontend: API clients, Bookings page (Remind and consistent buttons), provider Details inputs, Profile notification email, then a frontend checkpoint, a local check by the user and a deploy step. The slot claim mechanism is not changed; tests pin the double-booking guarantee. Languages: Python and TypeScript.

## Tasks

- [x] 1. Backend: email, reminder, double-booking tests, provider order and counter
  - [x] 1.1 Settings, validation and models
    - In `app/config.py` add `acs_email_connection_string`, `acs_email_endpoint`, `email_sender` (all default empty); add them to `backend/.env.example` without values
    - In `app/domain/validation.py` add `is_valid_email` (length <= 254, existing pattern, no CR/LF) and make `validate_contact_email` use it
    - In `app/domain/models.py` add `ProviderIn.display_order` (`StrictInt | None`, 0..9999) and `booking_count` (`StrictInt | None`, >= 0); `Provider.display_order` and `booking_count` (default 0); `Tenant.notification_email` and `TenantUpdateIn.notification_email` (validated, empty clears, counted in the at-least-one check through `model_fields_set`); `Booking.hide_price` and `Booking.last_reminded_at` (optional)
    - In `app/domain/schema.py` add `sort_providers` (display_order or 0, name casefold, id)
    - Add `azure-communication-email>=1.0` to `backend/requirements.txt` and install it into the venv
    - _Requirements: 1.1, 8.1, 8.7, 9.1, 9.8, 11.1, 11.2, 11.3, 12.5_

  - [x] 1.2 Email sender and templates
    - Create `app/email/__init__.py`, `app/email/sender.py` (`EmailMessage`, `EmailSender`, `NullEmailSender`, `AcsEmailSender` using the sync `EmailClient` in `asyncio.to_thread` with `begin_send` only, `get_email_sender`, `set_email_sender`) and `app/email/templates.py` (`safe_text`, `format_price`, `BookingEmailData`, `render_booking_email` with plain text and basic HTML, HTML escaping, hidden price rule, https-only payment link)
    - Connection string first, endpoint with `DefaultAzureCredential` second, Null sender when `EMAIL_SENDER` or both credentials are empty; never log the connection string or message body
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 1.9, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 2.14_

  - [x] 1.3 Booking service hook, reminder and counter helper
    - In `app/repo/booking_service.py` add `_confirmed_listeners`, make `on_booking_confirmed` call each listener (errors logged), add `RemindTooSoon`, `CancelledNotRemindable` and `BookingService.mark_reminded` (etag `IfNotModified` write of `last_reminded_at`; 412 maps to `RemindTooSoon`); keep claim creation, cancel and confirm logic unchanged
    - Create `app/repo/provider_counter.py` with `increment_booking_count` (etag read-replace, 3 attempts, missing counter reads as 0)
    - _Requirements: 4.2, 4.6, 5.2, 5.5, 5.6, 5.7, 5.9, 7.7, 9.2, 9.12_

  - [x] 1.4 Provider and tenant admin routes
    - `admin_providers.py`: serialize `display_order` and `booking_count` (missing -> 0), return the list through `sort_providers`, default `display_order` on create to max + 10 (0 when none), and on PUT include `display_order` and `booking_count` in the patch only when sent
    - `admin_tenant.py`: return `notification_email`; set or remove it when present in `model_fields_set`
    - _Requirements: 8.2, 8.4, 8.6, 9.6, 9.7, 11.2, 11.3, 11.4_

  - [x] 1.5 Notification service and lifespan wiring
    - Create `app/email/notify.py`: `resolve_recipients` (customer, provider, admin; validation; case-insensitive dedup; admin users read with `repos.users.query_items(query=..., parameters=..., partition_key=str(tenant_id))`), `build_email_data` (tenant timezone, hide_price from booking or service lookup), `send_booking_emails` (never raises, per-address try/except, one To per message, logs outcome without secrets), `schedule_booking_email`, `drain`, `register_confirmation_listener`
    - In `app/main.py` lifespan register the listener after `set_repositories` and unregister it on shutdown
    - _Requirements: 1.5, 1.6, 1.7, 1.8, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 4.2_

  - [x] 1.6 Public routes: counter, order and created email
    - `routers/public.py`: store `hide_price` on the booking document; after `create_booking` succeeds call `increment_booking_count` inside try/except (log) and `schedule_booking_email(..., "created")`; return providers through `sort_providers`; keep the public provider allowlist unchanged
    - _Requirements: 4.1, 4.4, 4.5, 8.3, 8.5, 9.2, 9.3, 9.4, 9.5, 9.9_

  - [x] 1.7 Admin bookings routes: cancel email and remind
    - `routers/admin_bookings.py`: schedule the `cancelled` email after a successful cancel; add `POST /{booking_id}/remind` (404, 409, 429 messages from the design, 200 `{"sent": true, "last_reminded_at": ...}`), scheduling the `reminder` email after the write
    - _Requirements: 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 9.3_

  - [x] 1.8 Bicep and deployment guide
    - `infra/modules/appservice.bicep`: params `acsEmailEndpoint` and `emailSender` (default empty) mapped to `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`; pass them from `infra/main.bicep` as optional params; regenerate `infra/main.json` with `az bicep build` when `az` is available
    - `docs/DEPLOYMENT.md`: add "11. Email notifications (Azure Communication Services)": create Communication Service and Email Communication Service, connect an Azure-managed or custom domain (for example onekarma.ai), pick the sender address, set `ACS_EMAIL_CONNECTION_STRING` (or `ACS_EMAIL_ENDPOINT` with a managed identity role on the Communication Service) and `EMAIL_SENDER`, restart the app, verify with a test booking and a Remind click; state that email stays off while the settings are empty
    - _Requirements: 12.1, 12.2, 12.3, 12.4_

  - [x]* 1.9 Write property tests for templates
    - **Property 1: Safe_Text removes line breaks**
    - **Property 2: HTML escaping**
    - **Property 3: Email content completeness and price format**
    - **Property 4: Hidden price never reaches the customer**
    - **Property 5: Event and status wording**
    - **Property 6: Payment link rules**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 2.14**

  - [x]* 1.10 Write property tests and examples for the sender
    - **Property 9: Unconfigured email skips sending**
    - **Property 10: Secrets are not logged**
    - Example tests: ACS message shape with a stubbed client for both the connection-string and the endpoint path
    - **Validates: Requirements 1.2, 1.3, 1.4, 1.5**

  - [x]* 1.11 Write property tests for recipients and delivery
    - Add `tests/fakes/fake_email.py` (`FakeEmailSender` that records messages and raises for chosen addresses)
    - **Property 7: Recipient resolution**
    - **Property 8: Delivery failures are isolated**
    - **Validates: Requirements 1.7, 1.8, 1.9, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7**

  - [x]* 1.12 Write property tests for confirm hook and remind
    - **Property 12: Confirmation hook is the confirm trigger**
    - **Property 13: Remind accepts or rejects by state and interval**
    - **Property 14: Concurrent reminds accept exactly one**
    - Example tests: remind 404 (unknown, invalid id, other tenant), 409, 429, 200 body, unauthenticated request rejected like other admin routes
    - **Validates: Requirements 4.2, 4.6, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9**

  - [x]* 1.13 Write property tests for provider order, counter fields and tenant email
    - **Property 16: Provider ordering**
    - **Property 17: New provider display order**
    - **Property 18: Display order and counter validation**
    - **Property 21: Provider update preserves omitted fields**
    - **Property 23: Tenant notification email validation**
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 9.1, 9.6, 9.7, 9.8, 9.9, 11.2, 11.3, 11.4**

  - [x]* 1.14 Write property tests for booking routes
    - **Property 11: Booking responses are independent of email outcome**
    - **Property 15: Slot exclusivity and release** (two customers on the same slot sequentially and with `asyncio.gather`; overlapping times with buffer; pending keeps the slot; cancel frees it; failed creation releases claims)
    - **Property 19: Counter increments once per accepted booking only**
    - **Property 20: Counter failure does not fail the booking**
    - Example tests: cancel and confirm send the expected emails; rejected requests send none
    - **Validates: Requirements 1.6, 4.1, 4.3, 4.4, 4.5, 7.1, 7.2, 7.3, 7.4, 7.5, 9.2, 9.3, 9.4, 9.5, 9.12**

  - [x]* 1.15 Write smoke tests for infra and dependencies
    - In `tests/test_bicep_consistency.py` assert `appservice.bicep` maps `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`, and that no Bicep file contains `ACS_EMAIL_CONNECTION_STRING`
    - Assert `requirements.txt` lists `azure-communication-email`
    - _Requirements: 12.3, 12.4, 12.5_

- [x] 2. Backend checkpoint
  - From `d:\KIRO\booking\backend` run `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend: Remind button, button style, provider inputs, notification email
  - [x] 3.1 API clients and types
    - `api/adminBookings.ts`: add `remindBooking(id)`; `api/adminProviders.ts`: `display_order` and `booking_count` on `Provider` and `ProviderInput`
    - `api/client.ts`: make sure a 429 error carries the server `detail` so the Bookings page can show it
    - _Requirements: 5.1, 6.4, 8.8, 9.10_

  - [x] 3.2 Bookings page: Remind and consistent buttons
    - In `pages/admin/Bookings.tsx` add the "Remind" button for `pending` and `confirmed` rows (table and card), `onRemind` with toast "Reminder sent", 429 and 409 messages from `err.detail`, fallback "Could not send reminder.", reload on 409, buttons disabled while busy
    - Give "Confirm payment", "Remind" and "Cancel" the shared outline style (`variant="outline"`, transparent background, `min-h-11 min-w-11`); only Cancel gets the destructive text and border color
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 10.1, 10.2, 10.3_

  - [x] 3.3 Provider Details: display order and booking count
    - In `pages/admin/ProviderDetail.tsx` add "Display order" (helper "Lower numbers appear first on the booking page") and "Booking count" number inputs (`min=0`, `step=1`, `min-h-11`); track loaded values and send each in "Save details" only when changed
    - `providerUpdateBody` must not copy `display_order` or `booking_count` from the provider; the weekly-hours save sends neither; refresh both inputs from the saved provider
    - _Requirements: 8.8, 9.10, 9.11_

  - [x] 3.4 Profile: notification email
    - In `pages/admin/ProfilePage.tsx` add "Notification email (optional)" (`type="email"`, `autoComplete="email"`, helper "Booking emails go to this address. If empty, they go to all admins."); send `notification_email` (empty string clears); show a field error from a 422
    - _Requirements: 11.4, 11.5_

  - [x] 3.5 Providers list: booking count text
    - In `pages/admin/Providers.tsx` show a small muted "N bookings" line on each card; keep the order returned by the API
    - _Requirements: 8.4, 9.1_

  - [x]* 3.6 Write tests for the Bookings page
    - **Property 24: Remind button visibility**
    - Unit tests: Remind success toast, 429 and 409 alerts, other-error text, disabled while busy, accessible name with customer name, shared outline classes and destructive Cancel only
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 10.1, 10.2, 10.3**

  - [x]* 3.7 Write tests for provider inputs
    - **Property 22: Client body preserves counter and order**
    - Unit tests: inputs and helper text render, "Save details" sends `display_order` and `booking_count` only when changed, weekly-hours save sends neither
    - **Validates: Requirements 8.8, 9.10, 9.11**

  - [x]* 3.8 Write unit tests for Profile, Providers list and public order
    - Profile notification email input, helper text, request body and 422 message; Providers card count text; `ProviderList` renders providers in received order; the existing public flow test for "That time was just taken" and the slot refetch still passes
    - _Requirements: 7.6, 8.9, 11.5_

- [x] 4. Frontend checkpoint
  - From `d:\KIRO\booking\frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`. Ensure all tests pass, ask the user if questions arise.

- [x] 5. Local check (user)
  - Restart the API window and the dev server so they run the new code, and install the new package: `.\.venv\Scripts\python -m pip install -r requirements.txt` in `backend`.
  - Without email settings: create, confirm, cancel and remind a booking. The API log should show "email not configured" lines and every action should still succeed. The remind button shows "Reminder sent"; clicking it again within a minute shows the rate-limit message.
  - With real settings (optional, set `ACS_EMAIL_CONNECTION_STRING` and `EMAIL_SENDER` in the API window): book as a customer and check that the admin, provider (needs a contact email) and customer inboxes get a message; a hidden-price service shows "Price on request" to the customer.
  - Open two browser windows on the same slot, submit both: the second one shows "That time was just taken" and reloads the slots.
  - Provider page: set "Display order" on two providers and check the public booking page order; check "Booking count" goes up by 1 per new booking, can be edited and saved, and is not changed by saving the weekly hours.
  - Admin → Bookings: Confirm payment, Remind and Cancel buttons look the same except the red Cancel.

- [-] 6. Deploy
  - Commit the changes. Ask the user for explicit approval before `git push`; earlier unpushed specs ship together in the same push.
  - After deployment, follow the new DEPLOYMENT.md email section to create the ACS resources and set the app settings; email stays off until then.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties; unit tests cover specific examples
- Requirement 7 needs no production change: the slot claims already enforce it, and task 1.14 pins the behavior with tests
- Tasks 1.1, 1.3, 1.4, 1.5, 1.6 and 1.7 edit different files, but 1.1 owns `models.py` and `validation.py`, so it runs alone first
- The confirmation email is attached to the existing `on_booking_confirmed` hook through a listener registered in the app lifespan, so tests that do not start the lifespan send nothing

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "1.8"] },
    { "id": 2, "tasks": ["1.5", "1.9", "1.10", "1.13", "1.15"] },
    { "id": 3, "tasks": ["1.6", "1.7", "1.11"] },
    { "id": 4, "tasks": ["1.12", "1.14"] },
    { "id": 5, "tasks": ["3.1"] },
    { "id": 6, "tasks": ["3.2", "3.3", "3.4", "3.5"] },
    { "id": 7, "tasks": ["3.6", "3.7", "3.8"] }
  ]
}
```
