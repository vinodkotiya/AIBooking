# Implementation Plan: manage-booking-emails

## Overview

Backend first: settings, validation and models, pure helpers (cutoff rules, date formats, link builders, ICS), the manage token store, rate limiters, the ACS sender (`replyTo`, attachments), the reschedule operation in `BookingService`, the redesigned templates and notify service, the tenant admin fields, the create-booking additions, the Manage API and manage-links routers, wiring, and Bicep and docs. A backend checkpoint follows. Then the frontend: API client, view model and calendar buttons, `SlotPicker` fetchers, the Manage page, routing, the Confirmation screen, the Lookup box, the booking flow wiring and the Profile fields. A frontend checkpoint, a local check by the user and a deploy step close the plan. Languages: Python and TypeScript.

## Tasks

- [x] 1. Backend: manage tokens, emails, calendar, manage API
  - [x] 1.1 Settings, validation, models and codec
    - `app/config.py`: add `public_base_url` (default `https://booking.onekarma.ai`) and a `public_base_url_clean` property (strip trailing `/`; fall back to the default with one warning log when the value is neither https nor http on `localhost`/`127.0.0.1`); add `PUBLIC_BASE_URL` with a comment to `backend/.env.example`
    - `app/domain/validation.py`: add `validate_cutoff_hours` (integer 0..720)
    - `app/domain/models.py`: `Tenant` and `TenantUpdateIn` get `business_phone` (`validate_contact_phone`), `business_email` (`validate_contact_email`), `cancellation_cutoff_hours` (`StrictInt | None`, 0..720); empty string clears (use `model_fields_set`); extend the at-least-one check; `Booking` gets `manage_token_hash`, `manage_expires_at`, `rescheduled_at`, `reschedule_count` (default 0)
    - `app/repo/codec.py`: add `manage_expires_at` and `rescheduled_at` to `DATETIME_FIELDS`
    - _Requirements: 1.1, 1.2, 1.4, 2.1, 2.2, 2.3, 2.4, 3.2, 3.4_

  - [x] 1.2 Pure helpers: manage rules, formatting, links, ICS
    - Create `app/domain/manage_rules.py` (`booking_ref`, `mask_email`, `evaluate` returning `ManageState`)
    - Create `app/email/formatting.py` (`long_date`, `short_date`, `clock`, `time_range`, `tz_abbrev` with fixed English tables, no `strftime` names)
    - Create `app/email/links.py` (`manage_url`, `action_url`, `book_again_url`, `map_url`, `google_calendar_url`, `outlook_calendar_url`, `calendar_links`, `CalendarEvent`)
    - Create `app/email/ics.py` (`escape_text`, `fold_line` by octets without splitting UTF-8, `build_ics`, `IcsEvent`; `METHOD:PUBLISH`/`CANCEL`, `SEQUENCE`, `STATUS`)
    - _Requirements: 1.3, 4.4, 4.6, 4.8, 5.4, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 9.5, 9.6_

  - [x] 1.3 Manage token store
    - Create `app/repo/manage_tokens.py`: `new_token`, `hash_token`, `registry_key`, `expiry_for`, `TOKEN_RE`, `ManageTokens.issue` (registry document with `id` and `tenant_id` both `manage:{hash}`, `target_tenant_id`, `booking_id`), `delete`, `resolve` (malformed -> None before any read; registry point read; booking point read in the tenant partition; id match; expiry from `manage_expires_at` or end + 90 days)
    - Never log tokens; log only error types
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 20.1, 20.2, 20.3_

  - [x] 1.4 Rate limiters
    - `app/ratelimit.py`: add `manage_rate_limit` dependency (60 per 60 s per IP), `get_manage_links_ip_limiter` (10 per 900 s), `get_manage_links_email_limiter` (3 per 900 s, key `sha256(slug + ":" + lower(email))`); make `SlidingWindowRateLimiter.check` drop empty deques so the key map stays bounded; keep the existing `rate_limit` behavior
    - _Requirements: 9.7, 14.7, 14.8_

  - [x] 1.5 ACS sender: Reply-To and attachments
    - `app/email/sender.py`: add `EmailAttachment`; `EmailMessage.reply_to` and `attachments` with defaults; `AcsEmailSender._send_sync` adds `replyTo: [{"address": …}]` and `attachments: [{"name", "contentType", "contentInBase64"}]` only when present; keep the Null sender and `set_email_sender`
    - _Requirements: 6.2, 6.4_

  - [x] 1.6 BookingService: reschedule
    - `app/repo/booking_service.py`: add `RescheduleConflict`, `NotReschedulable` and `BookingService.reschedule_booking` (claim `new_cells - old_cells` with the booking id, etag replace with new times, `rescheduled_at`, `reschedule_count + 1`, `manage_expires_at = expiry_for(new_end)`, then release `old_cells - new_cells`; release `held` on every failure path); leave `create_booking`, `cancel_booking`, `confirm_booking`, `mark_reminded` unchanged
    - _Requirements: 12.3, 12.4, 12.5, 12.6, 12.7, 12.9_

  - [x] 1.7 Email templates redesign
    - `app/email/templates.py`: extend `Event` with `rescheduled`; add the new `BookingEmailData` fields with defaults; `render_subject`; table-based HTML (600px, inline styles, color-scheme meta, explicit colors), plain text, greeting, rows, status line, buttons, calendar links, footer, logo; provider/admin prefix line; `render_manage_links_email`; keep `safe_text`, `format_price` and the hidden price and payment link rules
    - Update the existing template tests that assert the old subject and body wording
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12, 4.13, 4.14, 4.15, 5.1, 5.2, 5.3, 5.4_

  - [x] 1.8 Notify service
    - `app/email/notify.py`: fill the new template data (end time, location, meeting link only when confirmed, logo https only, ref, slug); `resolve_reply_to`; `send_booking_emails(..., manage_token=None)` obtains or issues a token for the customer (a failure is logged and the links are left out), builds links and the `.ics` attachment (a failure is logged and the attachment dropped), skips links and attachment for `cancelled`, sets `reply_to` on every message; issuing for an old booking stores `manage_token_hash` and `manage_expires_at` with an etag replace; `schedule_booking_email(..., manage_token=None)`; `send_manage_links_email`
    - Use the keyword form `query_items(query=..., parameters=..., partition_key=...)`; never log tokens, emails or bodies
    - _Requirements: 6.1, 6.3, 6.5, 13.1, 13.2, 13.3, 13.4, 20.2_

  - [x] 1.9 Admin tenant routes
    - `app/routers/admin_tenant.py`: `_serialize` returns `business_phone`, `business_email`, `cancellation_cutoff_hours` (default 24); the PUT sets or removes them like `notification_email`; the public tenant route stays unchanged
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [x] 1.10 Public create-booking additions
    - `app/routers/public.py`: pre-generate the booking id, issue the token before the booking write (a failure is logged and the token omitted), set `manage_token_hash`, `manage_expires_at`, `reschedule_count`, delete the registry document best-effort when creation fails, pass the raw token to `schedule_booking_email`, and add `manage_token`, `manage_url`, `booking_ref`, `customer_email`, `calendar_links` to the 201 body; keep every existing field including `payment_url`
    - _Requirements: 3.1, 3.2, 3.3, 3.8, 3.9, 15.1, 15.2, 15.3_

  - [x] 1.11 Manage API router
    - Create `app/routers/manage.py` with `router` (`/api/public/manage`): `GET /{token}`, `GET /{token}/calendar.ics`, `POST /{token}/cancel` (one retry), `GET /{token}/available-dates`, `GET /{token}/slots`, `POST /{token}/reschedule`; `manage_rate_limit` and `Cache-Control: no-store` on all routes; allowlisted response; `409` details per the design; schedule `cancelled` and `rescheduled` emails
    - Reuse `get_active_service`, `get_active_provider`, `slots_for`, `available_dates` and `_tenant_timezone` from the public router
    - _Requirements: 8.1, 8.2, 8.3, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 10.1, 10.2, 10.3, 10.4, 10.5, 11.1, 11.2, 11.3, 12.1, 12.2, 12.7, 12.8, 20.1, 20.3_

  - [x] 1.12 Manage-links router
    - Create `app/routers/manage_links.py` with `POST /api/public/tenants/{slug}/manage-links`: `is_valid_email` (422), tenant lookup (404), IP and email limiters (429 with `Retry-After`), schedule a background task, return 202 with the fixed message; the task queries the tenant partition with `LOWER(c.customer_email) = @email`, live status, future end, schema version, `ORDER BY c.start_datetime ASC`, caps at 10, issues a token per booking and calls `send_manage_links_email`; sends nothing when there is no match; logs error types only
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8, 20.2_

  - [x] 1.13 Wire routers
    - `app/main.py`: include `manage.router` and `manage_links.router`
    - _Requirements: 8.1, 14.1_

  - [x] 1.14 Bicep, deployment guide
    - `infra/modules/appservice.bicep`: param `publicBaseUrl` (default `https://booking.onekarma.ai`) mapped to `PUBLIC_BASE_URL`; pass it from `infra/main.bicep` and `infra/main.bicepparam`; regenerate `infra/main.json` with `az bicep build` when `az` is available
    - `docs/DEPLOYMENT.md` section 11: add a "Manage links and public base URL" subsection (what `PUBLIC_BASE_URL` does, set it in production only when the public site differs from the default, `http://localhost:5173` for local development, do not forward `/api/public/manage/*` request paths to shared log sinks)
    - _Requirements: 1.5_

  - [x]* 1.15 Write property test for link builders
    - **Property 1: Link builders**
    - **Validates: Requirements 1.2, 1.3, 1.4, 7.3**

  - [x]* 1.16 Write property tests for ICS
    - **Property 14: ICS text round trip and folding**
    - **Property 15: ICS structure and status mapping**
    - Include a `parse_ics` helper in the test (unfold, split, unescape)
    - **Validates: Requirements 7.4, 7.5, 7.6, 7.7, 7.8, 20.4**

  - [x]* 1.17 Write property test for date, time and subject formats
    - **Property 8: Date, time and subject formats** (run with a non-English `LC_TIME` set when available)
    - **Validates: Requirements 4.4, 5.1, 5.2, 5.3, 5.4**

  - [x]* 1.18 Write property tests for templates
    - **Property 9: Email content completeness**
    - **Property 10: Escaping and https-only URLs**
    - **Property 11: Links by audience and event**
    - **Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12, 4.13, 4.14, 4.15, 20.4, 20.5**

  - [x]* 1.19 Write property test and examples for Reply-To and attachments
    - **Property 12: Reply-To and attachments**
    - Example tests: ACS payload shape with a stubbed client (`replyTo`, `attachments`, absent keys), ICS build failure still sends
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**

  - [x]* 1.20 Write property test for calendar URLs
    - **Property 13: Calendar URL round trip**
    - **Validates: Requirements 7.1, 7.2**

  - [x]* 1.21 Write property tests for tokens
    - **Property 2: Token generation and storage**
    - **Property 3: Token resolution round trip**
    - **Property 4: Uniform not found and tenant isolation**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 8.3, 13.1, 20.1, 20.3**

  - [x]* 1.22 Write property test for the cutoff rule
    - **Property 5: Cutoff rule and reason precedence**
    - **Validates: Requirements 9.5, 9.6**

  - [x]* 1.23 Write property test for tenant contact fields
    - **Property 7: Tenant contact field validation** (through the admin endpoint for 422 and no write)
    - **Validates: Requirements 2.2, 2.3, 2.4**

  - [x]* 1.24 Write property test for the details response
    - **Property 6: Private data stays private** (manage details allowlist, masked email, hidden price, public tenant response)
    - **Validates: Requirements 2.6, 9.2, 9.3, 9.4**

  - [x]* 1.25 Write property test for manage cancel
    - **Property 16: Cancel releases claims**
    - Example tests: retry after an etag conflict (10.5), email recipients (10.4)
    - **Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5**

  - [x]* 1.26 Write property tests for reschedule
    - **Property 17: Reschedule result**
    - **Property 18: Reschedule rollback** (conflict, etag failure, claim failure injected into the fake container)
    - **Property 19: Concurrent reschedule exclusivity** (including cancel versus reschedule on the same booking)
    - Example tests: cancelled booking gives 409 and no claims (12.7), emails for three audiences (12.8), slot and date endpoints match the public shape (11.1), 409 reasons (11.2), `days` bounds (11.3)
    - **Validates: Requirements 11.1, 11.2, 11.3, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9**

  - [x]* 1.27 Write property tests for manage-links
    - **Property 20: Manage-links reveals nothing**
    - **Property 21: Manage-links matching and content**
    - **Property 22: Manage-links rate limit**
    - Example tests: 422 and 404, 202 returned before the background task finishes, `Retry-After` header
    - **Validates: Requirements 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8**

  - [x]* 1.28 Write property tests for create response and logs
    - **Property 23: Create response additions** (including registry failure and prepay `payment_url`)
    - **Property 24: No secrets in logs**
    - **Validates: Requirements 3.2, 3.8, 3.9, 15.1, 15.2, 15.3, 20.2**

  - [x]* 1.29 Write example and smoke tests for the manage endpoints and infra
    - ICS endpoint headers and rate limit (8.1, 8.2), `Cache-Control: no-store` (9.7), legacy booking remind issues a token and stores the hash (13.2), created email token equals response token (13.3), token issue failure still sends (13.4), registry rollback when booking creation fails (3.9)
    - In `tests/test_bicep_consistency.py` assert `appservice.bicep` maps `PUBLIC_BASE_URL`, `.env.example` lists it, and `DEPLOYMENT.md` mentions it (1.1, 1.5)
    - _Requirements: 1.1, 1.5, 3.9, 8.1, 8.2, 9.7, 13.2, 13.3, 13.4_

- [x] 2. Backend checkpoint
  - From `d:\KIRO\booking\backend` run `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend: manage page, confirmation, lookup, profile
  - [x] 3.1 API client and types
    - Create `src/api/manageApi.ts`: `ManageDetails`, `ManageReason`, `CalendarLinks`, `getManage`, `cancelManage`, `getManageDates`, `getManageSlots`, `rescheduleManage`, `icsDownloadUrl`, `requestManageLinks`; map 404, 409 and 429 to the existing error classes (check `src/api/client.ts` and add a `ConflictError` only if none exists)
    - `src/api/publicApi.ts`: add `manage_token`, `manage_url`, `booking_ref`, `customer_email`, `calendar_links` (all nullable except `booking_ref` and `customer_email`) to `BookingResponse`
    - _Requirements: 15.1, 16.2_

  - [x] 3.2 View model and calendar buttons
    - Create `src/pages/public/manage/manageView.ts` (`viewModel`, `reasonText`, `contactLine`, `actionOpens`) and `src/components/CalendarButtons.tsx` (Google, Outlook, Apple / ICS; `min-h-11`; `rel="noopener noreferrer"`)
    - _Requirements: 16.3, 16.4, 16.9, 16.10, 17.1, 17.6, 20.6_

  - [x] 3.3 SlotPicker fetchers
    - `src/pages/public/steps/SlotPicker.tsx`: add the optional `fetchers` prop (`dates`, `slots`) that defaults to the public API calls; keep the existing props and behavior
    - _Requirements: 16.7_

  - [x] 3.4 Manage page
    - Create `src/pages/public/manage/ManagePage.tsx`, `CancelDialog.tsx`, `RescheduleView.tsx`; states `loading`, `not-found`, `error`, `details`, `cancel-confirm`, `cancelled`, `reschedule`, `reschedule-confirm`, `rescheduled`; `TenantScope` theme, details card, masked email, calendar buttons, `Reschedule` and `Cancel booking` buttons (`min-h-11`), reason and contact line, `?action=cancel|reschedule|ics` handling, 409 handling with slot reload, `Book again` link, `noindex` meta tag through an effect
    - `src/routes/publicRoutes.tsx`: add `{ path: "/manage/:token", element: <ManagePage /> }`
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.10, 16.11, 19.1_

  - [x] 3.5 Route classifier and SPA fallback
    - `src/lib/routing.ts`: add kind `manage` for `/manage/:token`; `src/App.tsx`: treat `manage` like `booking` (own width)
    - `staticwebapp.config.json`: confirm that `/manage/*` is rewritten to `/index.html` and not excluded (edit only if needed)
    - _Requirements: 19.2, 19.3_

  - [x] 3.6 Confirmation screen
    - `src/pages/public/steps/Confirmation.tsx`: add props `manageToken`, `calendarLinks`, `customerEmail`, `onBookAnother`; show `CalendarButtons`, the "Cancel or reschedule" link to `/manage/{token}`, the text "A confirmation email has been sent to {email}" and the "Book another appointment" button (`min-h-11`); hide the manage parts when the data is null
    - _Requirements: 17.1, 17.2, 17.3, 17.5, 17.6_

  - [x] 3.7 Lookup box
    - Create `src/pages/public/LookupBox.tsx`: heading "Already have a booking?", email input, "View booking" button (`min-h-11`), email validation, `requestManageLinks`, generic success message, 429 message, disabled while pending
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5_

  - [x] 3.8 Booking flow wiring
    - `src/pages/public/PublicBookingFlow.tsx`: pass the new props to `Confirmation`; `onBookAnother` resets provider, service, duration, start, booking, notice and `step` to `initialStep(providers)`; keep `redirectToPaymentIfNeeded` first in `onBooked`; render `LookupBox` under the card for every step except `details` and `confirmation`
    - _Requirements: 17.3, 17.4, 18.1_

  - [x] 3.9 Profile fields
    - `src/pages/admin/ProfilePage.tsx`: add "Business phone", "Business email" and "Cancellation / reschedule cutoff (hours)" (`type="number"`, `min=0`, `max=720`, `step=1`, `min-h-11`, helper text), load and send the values (empty strings clear phone and email; the cutoff is sent as an integer), show 422 field errors
    - _Requirements: 2.7, 2.8_

  - [x]* 3.10 Write tests for the Manage page
    - **Property 25: Manage page view model**
    - Example tests: loading, details, 404 message, error with retry, confirm dialog before the API call, cancelled screen with `/book/{slug}` link, reschedule flow to the success screen, 409 message and slot reload, masked email and no phone, `noindex`
    - **Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.10, 16.11**

  - [x]* 3.11 Write tests for the Confirmation screen
    - **Property 26: Confirmation screen content**
    - Example tests: "Book another appointment" resets the flow, null manage data hides the manage parts
    - **Validates: Requirements 17.1, 17.2, 17.3, 17.5, 17.6**

  - [x]* 3.12 Write tests for the Lookup box
    - **Property 27: Lookup box**
    - Example tests: 429 text, disabled while pending, heading and control heights
    - **Validates: Requirements 18.1, 18.2, 18.3, 18.4, 18.5**

  - [x]* 3.13 Write tests for routing and the SPA fallback
    - **Property 28: Route classification**
    - Example tests: `/manage/abc` renders the Manage page; `staticwebapp.config.json` rewrites `/manage/{token}` and does not exclude it
    - **Validates: Requirements 19.1, 19.2, 19.3**

  - [x]* 3.14 Write tests for the Profile fields
    - Example tests: three inputs and labels, request body values and clearing, integer cutoff, 422 field errors, `min-h-11`
    - _Requirements: 2.7, 2.8_

  - [x]* 3.15 Write tests for the booking flow
    - Example tests: a prepay booking redirects to `payment_url` and does not render the confirmation, a free booking shows the confirmation with manage data, the Lookup box shows on provider and service steps but not on details and confirmation, the existing "That time was just taken" test still passes
    - _Requirements: 17.4, 18.1_

- [x] 4. Frontend checkpoint
  - From `d:\KIRO\booking\frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`. Ensure all tests pass, ask the user if questions arise.

- [~] 5. Local check (user)
  - Restart the API window and the dev server. Set `PUBLIC_BASE_URL=http://localhost:5173` in the API window so that links open locally.
  - In Admin > Profile set Business phone, Business email and a cutoff (for example 24); save and reload to check the values stay.
  - Book a free service as a customer. The confirmation screen shows the summary, three calendar buttons, "Cancel or reschedule" and "Book another appointment"; the last button returns to the first step.
  - Without email settings, read the manage link from the browser (Confirmation > Cancel or reschedule). On the manage page: download the `.ics` and open it, try Google and Outlook, reschedule to another time and check the success screen and the admin Bookings list, then cancel with the confirm dialog and check "Book again".
  - Set the cutoff to 720 and open a manage link: the page shows the cutoff reason and the contact line instead of the buttons.
  - Open `?action=cancel` and `?action=reschedule` on a manage link: the dialog and the reschedule view open directly.
  - Prepay service: the page still redirects to the payment link.
  - On the booking page, use "Already have a booking?" with an address that has a booking and one that does not: the same message appears; a fourth request in 15 minutes shows the rate limit text.
  - With real email settings (optional): check the email layout on a phone and in dark mode, subject, Reply-To, `.ics` attachment, hidden price shows "Price on request" for the customer, and the admin and provider emails start with the customer line.

- [~] 6. Deploy
  - Commit the changes. Ask the user for explicit approval before `git push`; earlier unpushed work ships in the same push.
  - After deployment, set `PUBLIC_BASE_URL` in the production app settings only if the public site is not `https://booking.onekarma.ai`. Then open a production manage link from a test booking.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties; unit tests cover specific examples and edge cases
- Rescheduling never changes the provider `booking_count`
- The raw manage token is never stored; later emails issue an additional token, and earlier links stay valid until the booking expires
- Existing tests that assert the old email subject or body wording are updated in task 1.7
- Tasks that edit the same file are in different waves: `booking_service.py` (1.6), `notify.py` (1.8), `templates.py` (1.7), `public.py` (1.10), `main.py` (1.13), `SlotPicker.tsx` (3.3), `Confirmation.tsx` (3.6), `PublicBookingFlow.tsx` (3.8), `ProfilePage.tsx` (3.9), `publicRoutes.tsx` (3.4)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.4", "1.5", "1.14"] },
    { "id": 1, "tasks": ["1.3", "1.7", "1.9", "1.15", "1.16", "1.17", "1.20", "1.22"] },
    { "id": 2, "tasks": ["1.6", "1.8", "1.18", "1.21", "1.23"] },
    { "id": 3, "tasks": ["1.10", "1.11", "1.12", "1.19"] },
    { "id": 4, "tasks": ["1.13"] },
    { "id": 5, "tasks": ["1.24", "1.25", "1.26", "1.27", "1.28", "1.29", "3.1", "3.3", "3.9"] },
    { "id": 6, "tasks": ["3.2", "3.5", "3.7", "3.14"] },
    { "id": 7, "tasks": ["3.4", "3.6"] },
    { "id": 8, "tasks": ["3.8", "3.10", "3.11", "3.12", "3.13"] },
    { "id": 9, "tasks": ["3.15"] }
  ]
}
```
