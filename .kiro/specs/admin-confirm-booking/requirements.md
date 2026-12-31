# Requirements Document

## Introduction

Prepay bookings are created with status `pending` and the customer is redirected to the provider's payment link. Today no admin action moves a pending booking forward. This feature lets an admin confirm a pending booking once payment is complete. Email notifications (admin, provider, customer, and the admin "Remind" button) are out of scope; this feature only leaves a hook function where those notifications will attach. Automatic expiry of unpaid pending bookings is also out of scope. Customer-facing behavior is unchanged.

## Glossary

- **Booking_API**: The FastAPI backend admin booking endpoints.
- **Booking_Service**: The backend `BookingService` that owns booking status transitions and slot claims.
- **Admin**: An authenticated administrator of one tenant.
- **Bookings_Page**: The admin frontend page `Bookings.tsx`.
- **Pending_Booking**: A booking with status `pending`.
- **Confirmed_Booking**: A booking with status `confirmed`.
- **Cancelled_Booking**: A booking with status `cancelled`.
- **Confirmation_Hook**: The function `on_booking_confirmed`, the future trigger point for email notifications.
- **Booking_Row**: The JSON shape returned by the list and cancel endpoints.

## Requirements

### Requirement 1

**User Story:** As an admin, I want to confirm a pending booking after payment is received, so that the booking is marked as paid and confirmed.

#### Acceptance Criteria

1. WHEN an Admin sends POST `/api/admin/bookings/{id}/confirm` for a Pending_Booking of the Admin's tenant, THE Booking_API SHALL change the booking status to `confirmed` and return the Booking_Row with HTTP 200.
2. WHEN a Pending_Booking is confirmed, THE Booking_Service SHALL store `confirmed_at` as the current UTC time and `confirmed_by` as the Admin user id.
3. WHEN a Pending_Booking is confirmed, THE Booking_Service SHALL leave all booking fields other than `status`, `confirmed_at` and `confirmed_by` unchanged.
4. WHEN a Pending_Booking is confirmed, THE Booking_Service SHALL keep the existing slot claims of the booking.
5. WHEN a Pending_Booking is confirmed, THE Booking_Service SHALL call the Confirmation_Hook once with the confirmed booking.
6. THE Confirmation_Hook SHALL perform no action in this release.

### Requirement 2

**User Story:** As an admin, I want invalid confirmations rejected, so that booking states stay consistent.

#### Acceptance Criteria

1. IF the booking id does not exist or is not a valid id, THEN THE Booking_API SHALL respond with HTTP 404 and the message "Booking not found".
2. IF the booking belongs to another tenant, THEN THE Booking_API SHALL respond with HTTP 404 and the message "Booking not found".
3. IF the booking is a Confirmed_Booking, THEN THE Booking_API SHALL respond with HTTP 409 and the message "Booking already confirmed".
4. IF the booking is a Cancelled_Booking, THEN THE Booking_API SHALL respond with HTTP 409 and the message "Cancelled bookings cannot be confirmed".
5. IF a request is sent without valid admin authentication, THEN THE Booking_API SHALL reject the request with the same response as other admin booking endpoints.
6. IF a confirmation is rejected, THEN THE Booking_Service SHALL leave the booking unchanged and not call the Confirmation_Hook.

### Requirement 3

**User Story:** As an admin, I want confirm and cancel not to conflict, so that a booking never ends in two states.

#### Acceptance Criteria

1. WHEN a confirm request and a cancel request for the same booking run concurrently, THE Booking_Service SHALL apply exactly one of them and reject the other with HTTP 409.
2. IF the booking changed between read and write during confirmation, THEN THE Booking_Service SHALL reject the confirmation with HTTP 409 and the message of the booking's current status (Requirement 2.3 or 2.4).
3. WHEN a Confirmed_Booking is cancelled, THE Booking_API SHALL continue to cancel it and release its slot claims as before.

### Requirement 4

**User Story:** As an admin, I want a Confirm payment button on pending bookings, so that I can confirm from the admin panel.

#### Acceptance Criteria

1. WHILE a booking row has status `pending`, THE Bookings_Page SHALL show a "Confirm payment" button in the desktop table row and in the mobile card.
2. WHILE a booking row has status `confirmed` or `cancelled`, THE Bookings_Page SHALL hide the "Confirm payment" button.
3. WHEN the Admin selects "Confirm payment", THE Bookings_Page SHALL ask "Mark this booking as paid and confirmed?" using the same confirmation mechanism as Cancel.
4. WHEN the Admin declines the confirmation prompt, THE Bookings_Page SHALL send no request.
5. WHEN the confirm request succeeds, THE Bookings_Page SHALL show a success toast, reload the list, and show the booking with the `confirmed` badge.
6. IF the confirm request fails with HTTP 409, THEN THE Bookings_Page SHALL show the server message in an error alert and reload the list.
7. IF the confirm request fails for any other reason, THEN THE Bookings_Page SHALL show the message "Could not confirm booking." in an error alert.
8. WHILE a confirm or cancel request is in progress, THE Bookings_Page SHALL disable the row action buttons.
9. THE Bookings_Page SHALL render the `pending` status badge in an amber style distinct from the `confirmed` and `cancelled` badges.

### Requirement 5

**User Story:** As an admin, I want the list to reflect the confirmed status, so that I see current data.

#### Acceptance Criteria

1. WHEN a booking is confirmed, THE Booking_API list endpoint SHALL return that booking with status `confirmed`.
2. WHEN the list is filtered by status `pending`, THE Booking_API SHALL exclude confirmed bookings.
3. THE Booking_Row SHALL keep its existing fields and shape.
