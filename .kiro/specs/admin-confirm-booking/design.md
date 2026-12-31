# Design Document

## Overview

Add a `pending -> confirmed` transition for admins. The transition lives in `BookingService.confirm_booking`, next to `cancel_booking`, and is exposed by `POST /api/admin/bookings/{id}/confirm`. The Bookings page gets a "Confirm payment" button. Language: Python (backend), TypeScript (frontend).

Pending bookings already hold their slot claims, so confirmation does not touch claims. Email sending is a later spec; `on_booking_confirmed` is the attachment point.

Future work (not in this spec): email notifications and the Remind button, auto-expiry of unpaid pending bookings.

## Architecture

```
Bookings.tsx --confirmBooking()--> POST /api/admin/bookings/{id}/confirm
  -> admin_bookings.confirm_booking (auth, id validation, error mapping, _serialize)
    -> BookingService.confirm_booking(tenant_id, booking_id, admin_id)
         read (etag) -> check status -> replace_item(IfNotModified) -> on_booking_confirmed(doc)
```

## Components and Interfaces

### booking_service.py

```python
class AlreadyConfirmed(Exception): ...
class CancelledNotConfirmable(Exception): ...

def on_booking_confirmed(booking: dict[str, Any]) -> None:
    """Future trigger point for admin/provider/customer emails. No-op for now."""

async def confirm_booking(self, tenant_id, booking_id, admin_id) -> dict:
    pk = str(tenant_id)
    read booking else BookingNotFound
    status = doc["status"]
    if status == "confirmed": raise AlreadyConfirmed
    if status == "cancelled": raise CancelledNotConfirmable
    doc["status"] = "confirmed"
    doc["confirmed_at"] = datetime.now(timezone.utc)
    doc["confirmed_by"] = admin_id
    replace_item(..., etag=etag, match_condition=IfNotModified)
    on CosmosAccessConditionFailedError: re-read and raise AlreadyConfirmed or
        CancelledNotConfirmable by the current status (BookingNotFound if gone)
    on_booking_confirmed(updated)
    return updated
```

The hook is called after a successful write and wrapped in try/except with logging, so a hook failure cannot undo or fail a committed confirmation.

`cancel_booking` already uses the same etag pattern, so a concurrent confirm and cancel cannot both succeed: the loser receives a precondition failure. Cancel's loser maps to `AlreadyCancelled` as it does today; confirm's loser re-reads and reports the actual state.

### admin_bookings.py

`POST /{booking_id}/confirm`, `Depends(get_current_admin)`. Invalid ObjectId -> 404 "Booking not found". Mapping: `BookingNotFound` -> 404, `AlreadyConfirmed` -> 409 "Booking already confirmed", `CancelledNotConfirmable` -> 409 "Cancelled bookings cannot be confirmed". Response built with the same `_serialize` code path as cancel (service, provider lookup, tenant timezone). `admin.user_id` (the existing field on `AdminContext`; verify its name during implementation) is passed as `admin_id`.

### models.py

Add optional `confirmed_at: datetime | None = None` and `confirmed_by: ObjectId | None = None` to `Booking` so the document round-trips through the codec.

### Frontend

- `api/adminBookings.ts`: `confirmBooking(id)` POSTs to `/admin/bookings/{id}/confirm`.
- `api/client.ts`: ensure `ConflictError` exposes the body `detail`; the page reads `err.body.detail` for the 409 message.
- `Bookings.tsx`: `confirmButton(r)` rendered for `r.status === "pending"` next to `cancelButton` in table and card. `onConfirm` mirrors `onCancel`: `window.confirm("Mark this booking as paid and confirmed?")`, set busy, call API, `toast.success("Booking confirmed")` (sonner, already mounted), always reload. 409 -> `ErrorAlert` with server message; other errors -> "Could not confirm booking.".
- `statusVariant`/badge: pending gets amber classes (`bg-amber-100 text-amber-900 border-amber-300`, dark variants), implemented as a helper `statusBadgeClass(status)` in `lib/bookingRow.ts` so it is unit-testable.

## Data Models

Booking gains `confirmed_at` (UTC datetime) and `confirmed_by` (admin user id). The Booking_Row response is unchanged.

## Error Handling

| Condition | Result |
|---|---|
| Bad/unknown id, other tenant | 404 "Booking not found" |
| Already confirmed | 409 "Booking already confirmed" |
| Cancelled | 409 "Cancelled bookings cannot be confirmed" |
| Etag conflict | Re-read, 409 per current status |
| Hook raises | Logged, confirmation still succeeds |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Confirm only transitions pending to confirmed

For any booking in a tenant, confirming it succeeds if and only if its status is `pending`, and the resulting status is `confirmed` with `confirmed_at` set (UTC) and `confirmed_by` equal to the acting admin.

**Validates: Requirements 1.1, 1.2**

### Property 2: Rejected confirmations leave the booking unchanged

For any booking with status `confirmed` or `cancelled`, or any unknown id, confirming it raises the matching error (409 or 404 with the specified message), leaves the stored document byte-for-byte unchanged, and does not call the hook.

**Validates: Requirements 2.1, 2.3, 2.4, 2.6**

### Property 3: Tenant isolation

For any two tenants A and B and any booking of A, confirming that booking as B returns 404 and the booking remains unchanged; confirming it as A does not change any booking of B.

**Validates: Requirements 2.2**

### Property 4: Concurrent confirm and cancel yield one state

For any pending booking, running confirm and cancel concurrently results in exactly one success, one 409, and a final status equal to the winner's target. If cancel wins, the slot claims are released; if confirm wins, the claims remain.

**Validates: Requirements 1.4, 3.1, 3.2**

### Property 5: Other fields are preserved

For any pending booking, after confirmation every field except `status`, `confirmed_at`, `confirmed_by` (and storage metadata such as the etag) equals its value before confirmation.

**Validates: Requirements 1.3, 5.3**

### Property 6: List reflects the new status

For any set of bookings, after confirming a pending booking the unfiltered list shows it as `confirmed`, the `pending` filter excludes it, and the `confirmed` filter includes it.

**Validates: Requirements 5.1, 5.2**

### Property 7: Pending-only confirm button

For any booking row status, the Confirm payment button is shown if and only if the status is `pending`.

**Validates: Requirements 4.1, 4.2**

## Testing Strategy

- Backend unit tests (fake Cosmos containers, existing `test_booking_cancel.py` and `test_admin_bookings_v2.py` style): success, 404, both 409s, auth, hook called once, hook failure tolerated, claims kept.
- Backend property tests (Hypothesis, at least 100 examples) for Properties 1-6.
- Frontend unit tests (vitest): API call path/method, button visibility per status, confirm declined sends nothing, success toast and reload, 409 message shown, amber badge class. Property 7 is a property test over the status enum with fast-check if available, otherwise a table-driven test.
- Tag format: **Feature: admin-confirm-booking, Property N: title**.
