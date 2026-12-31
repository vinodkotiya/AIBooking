# Implementation Plan: Admin Confirm Booking

## Overview

Backend first: `confirm_booking` in `BookingService`, then the admin route. Then the frontend API function, the Bookings page button, and tests. Ends with a local visual check and a deploy step that needs approval before push. Email notifications and auto-expiry are out of scope.

## Tasks

- [x] 1. Backend: confirm transition and route
  - [x] 1.1 Add `confirm_booking` and the hook to `booking_service.py`
    - Add `AlreadyConfirmed`, `CancelledNotConfirmable`, no-op `on_booking_confirmed(booking)` documented as the future email trigger
    - Implement `confirm_booking(tenant_id, booking_id, admin_id)` with etag `IfNotModified`; on conflict re-read and raise by current status
    - Call the hook after a successful write, catching and logging hook errors
    - Add optional `confirmed_at` and `confirmed_by` to `Booking` in `app/domain/models.py`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.6, 3.1, 3.2_

  - [x] 1.2 Add `POST /{booking_id}/confirm` to `routers/admin_bookings.py`
    - Same auth and serialization path as cancel; map errors to 404/409 messages from the design
    - _Requirements: 1.1, 2.1, 2.2, 2.3, 2.4, 2.5, 3.3, 5.1, 5.3_

  - [x]* 1.3 Write backend unit tests
    - Success, unknown/invalid id, other tenant, already confirmed, cancelled, no auth, hook called once, hook failure tolerated, claims kept, cancel after confirm still works
    - Extend `test_admin_bookings_v2.py` and `test_booking_cancel.py` style; new file `test_booking_confirm.py`
    - _Requirements: 1.1-1.6, 2.1-2.6, 3.3_

  - [x]* 1.4 Write property test for pending-only transition
    - **Property 1: Confirm only transitions pending to confirmed**
    - **Validates: Requirements 1.1, 1.2**

  - [x]* 1.5 Write property test for rejected confirmations
    - **Property 2: Rejected confirmations leave the booking unchanged**
    - **Validates: Requirements 2.1, 2.3, 2.4, 2.6**

  - [x]* 1.6 Write property test for tenant isolation
    - **Property 3: Tenant isolation**
    - **Validates: Requirements 2.2**

  - [x]* 1.7 Write property test for concurrent confirm and cancel
    - **Property 4: Concurrent confirm and cancel yield one state**
    - **Validates: Requirements 1.4, 3.1, 3.2**

  - [x]* 1.8 Write property test for field preservation
    - **Property 5: Other fields are preserved**
    - **Validates: Requirements 1.3, 5.3**

  - [x]* 1.9 Write property test for list reflection
    - **Property 6: List reflects the new status**
    - **Validates: Requirements 5.1, 5.2**

- [x] 2. Backend checkpoint
  - From `backend`, run `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Frontend: API and Bookings page
  - [x] 3.1 Add `confirmBooking(id)` to `src/api/adminBookings.ts`
    - POST `/admin/bookings/{id}/confirm`; make the 409 server message readable (extend `ConflictError` in `api/client.ts` if it does not expose `detail`)
    - _Requirements: 4.5, 4.6_

  - [x] 3.2 Add `statusBadgeClass` to `src/lib/bookingRow.ts`
    - Amber classes (light and dark) for `pending`; existing styles for the other statuses
    - _Requirements: 4.9_

  - [x] 3.3 Update `src/pages/admin/Bookings.tsx`
    - `confirmButton` for pending rows in table and cards; `onConfirm` with `window.confirm("Mark this booking as paid and confirmed?")`, busy state, `toast.success`, reload, 409 server message via `ErrorAlert`, fallback "Could not confirm booking."
    - Disable all row actions while busy; use `statusBadgeClass` on both badges
    - _Requirements: 4.1-4.9, 5.1_

  - [x]* 3.4 Write frontend unit tests
    - API path/method; button only on pending (desktop and mobile); declined prompt sends nothing; success toast and reload; 409 message shown; other error message; amber badge class
    - _Requirements: 4.1-4.9_

  - [x]* 3.5 Write property test for pending-only button
    - **Property 7: Pending-only confirm button**
    - **Validates: Requirements 4.1, 4.2**

- [x] 4. Frontend checkpoint
  - From `frontend`, run `npx tsc --noEmit`, `npx vitest --run`, and `npm run build`. Ensure all pass, ask the user if questions arise.

- [ ] 5. Local visual check
  - [~] 5.1 Verify locally
    - Restart the API with `--reload`, create a prepay booking, confirm it from the Bookings page on desktop and mobile widths, check badge, toast, and the 409 message after cancelling in another tab
    - _Requirements: 4.1-4.9, 5.1_

- [ ] 6. Deploy
  - [~] 6.1 Commit the changes
    - Commit with a descriptive message. Ask the user for approval before `git push`; earlier unpushed specs ship together in the same push.
    - _Requirements: all_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Task 5.1 is a manual check by the user or an operator; task 6.1 requires explicit approval before push
- Future specs: email notifications with the Remind button (attach to `on_booking_confirmed`), auto-expiry of unpaid pending bookings

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "3.2"] },
    { "id": 1, "tasks": ["1.2", "3.3"] },
    { "id": 2, "tasks": ["1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9", "3.4", "3.5"] },
    { "id": 3, "tasks": ["5.1"] },
    { "id": 4, "tasks": ["6.1"] }
  ]
}
```
