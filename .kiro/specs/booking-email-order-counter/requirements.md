# Requirements Document

## Introduction

This feature adds booking emails and three small provider and booking improvements.

1. Booking emails sent through Azure Communication Services (ACS) Email to the tenant admin, the provider and the customer when a booking is created, confirmed or cancelled, plus an admin "Remind" button that resends the booking details to all three parties.
2. A confirmed guarantee, backed by tests, that a time slot cannot be booked twice: the first successful write wins, the second request gets HTTP 409. The existing slot claim mechanism is kept; no new algorithm is added.
3. A `display_order` integer on each provider that controls the order of providers on the public booking page and in the admin providers list.
4. A `booking_count` integer on each provider, editable by the admin and incremented by 1 on each new booking.
5. A consistent outline style for the row action buttons in Admin → Bookings.
6. An ACS email setup section in `docs/DEPLOYMENT.md` and minimal App Service settings in Bicep.

Out of scope: automatic reminders on a schedule, email delivery tracking, email for admin-side edits other than confirm and cancel, retry queues for failed sends, and any change to the slot claim algorithm.

## Glossary

- **Booking_API**: The FastAPI backend (public and admin booking endpoints).
- **Booking_Service**: The backend `BookingService` that creates, cancels and confirms bookings and owns slot claims.
- **Email_Service**: The backend module that builds booking emails, resolves recipients and sends them through an Email_Sender.
- **Email_Sender**: The component that delivers one email message. Implementations are the ACS sender, a no-op sender used when email is not configured, and a fake sender used in tests.
- **Email_Settings**: The app settings `ACS_EMAIL_CONNECTION_STRING`, `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`.
- **Email_Event**: One of `created`, `confirmed`, `cancelled` or `reminder`.
- **Recipient**: One of the three parties of a booking: the Admin_Recipients, the provider, the customer.
- **Admin_Recipients**: The tenant `notification_email` when set, otherwise the email of every user of the tenant with role `admin`.
- **Provider_Email**: The private `contact_email` of the booking's provider.
- **Customer_Email**: The `customer_email` of the booking.
- **Booking**: A booking document with status `pending`, `confirmed` or `cancelled`.
- **Live_Booking**: A booking with status `pending` or `confirmed`.
- **Slot_Claim**: The per-cell claim document that Booking_Service writes to reserve a provider time cell.
- **Remind_Endpoint**: POST `/api/admin/bookings/{id}/remind`.
- **Reminder_Interval**: 60 seconds.
- **Provider**: A provider document of a tenant.
- **Display_Order**: The integer `display_order` field of a Provider. A missing value is read as 0.
- **Booking_Counter**: The integer `booking_count` field of a Provider. A missing value is read as 0.
- **Provider_Sorter**: The function that orders providers by Display_Order ascending, then by name (case-insensitive), then by id.
- **Bookings_Page**: The admin frontend page `Bookings.tsx`.
- **Provider_Detail_Page**: The admin frontend page `ProviderDetail.tsx`, Details tab.
- **Profile_Page**: The admin frontend page `ProfilePage.tsx`.
- **Public_Booking_Page**: The public booking flow in the frontend.
- **Tenant_Timezone**: The IANA timezone stored on the tenant.
- **Hidden_Price**: A duration price option with `hide_price` true.
- **Safe_Text**: A string with carriage return and line feed characters removed, used in email subjects and sender or recipient display names.

## Requirements

### Requirement 1: Email configuration and delivery isolation

**User Story:** As an operator, I want email delivery configured through app settings and isolated from booking requests, so that an email problem never blocks or fails a booking.

#### Acceptance Criteria

1. THE Booking_API SHALL read the Email_Settings from environment variables only.
2. WHERE `ACS_EMAIL_CONNECTION_STRING` and `EMAIL_SENDER` are set, THE Email_Service SHALL send through ACS Email using the connection string.
3. WHERE `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER` are set and `ACS_EMAIL_CONNECTION_STRING` is empty, THE Email_Service SHALL send through ACS Email using the endpoint with the managed identity credential.
4. IF `EMAIL_SENDER` is empty or neither `ACS_EMAIL_CONNECTION_STRING` nor `ACS_EMAIL_ENDPOINT` is set, THEN THE Email_Service SHALL skip sending and write one log line stating that email is not configured.
5. WHEN an email is sent, skipped or fails, THE Email_Service SHALL log the event, the booking id and the outcome without logging the connection string, the access key or the message body.
6. WHEN a booking is created, confirmed, cancelled or reminded, THE Booking_API SHALL send the emails after the booking write has completed.
7. IF an email send raises an error, THEN THE Email_Service SHALL log the error and continue without changing the HTTP status or body of the booking request.
8. IF sending to one Recipient fails, THEN THE Email_Service SHALL still attempt every remaining Recipient.
9. THE Email_Service SHALL deliver each email to a single To address per message.

### Requirement 2: Email content

**User Story:** As a customer, provider or admin, I want a clear email with the booking details, so that I know what was booked and what to do next.

#### Acceptance Criteria

1. THE Email_Service SHALL render each email in two forms: plain text and basic HTML.
2. THE Email_Service SHALL include in each email the tenant name, service name, provider name, local start date and time in the Tenant_Timezone with the timezone name, duration in minutes, booking status and customer name.
3. THE Email_Service SHALL format the price with 2 decimal places followed by the booking currency code.
4. WHILE the booking has a Hidden_Price, THE Email_Service SHALL replace the price in the customer email with the text "Price on request".
5. WHILE the booking has a Hidden_Price, THE Email_Service SHALL show the real price in the admin and provider emails.
6. WHEN the Email_Event is `created` and the booking status is `pending`, THE Email_Service SHALL state that payment is awaiting confirmation.
7. WHEN the booking status is `pending` and the booking has a payment link, THE Email_Service SHALL include the payment link in the customer email.
8. WHEN the Email_Event is `created` and the booking status is `confirmed`, THE Email_Service SHALL state that the booking is confirmed and include the booking details.
9. WHEN the Email_Event is `confirmed`, THE Email_Service SHALL state that the booking is confirmed.
10. WHEN the Email_Event is `cancelled`, THE Email_Service SHALL state that the booking is cancelled.
11. WHEN the Email_Event is `reminder`, THE Email_Service SHALL state the current booking status and include the booking details.
12. THE Email_Service SHALL build every email subject and every display name from Safe_Text.
13. THE Email_Service SHALL escape the characters `&`, `<`, `>`, `"` and `'` in every value inserted into the HTML form.
14. WHEN the booking has a payment link that is not an https URL, THE Email_Service SHALL omit the payment link from the email.

### Requirement 3: Recipients

**User Story:** As a tenant admin, I want the right people notified, so that the admin, the provider and the customer all know about each booking.

#### Acceptance Criteria

1. WHEN an email is sent for an Email_Event, THE Email_Service SHALL send one message to the Customer_Email, one to the Provider_Email and one to each address of the Admin_Recipients.
2. WHERE the tenant has a non-empty `notification_email`, THE Email_Service SHALL use only that address as the Admin_Recipients.
3. WHERE the tenant has no `notification_email`, THE Email_Service SHALL use the email of every user of the tenant with role `admin` as the Admin_Recipients.
4. IF the Provider_Email is empty or missing, THEN THE Email_Service SHALL skip the provider message.
5. IF an address does not match the email address format, THEN THE Email_Service SHALL skip that address and log it.
6. IF the same address appears more than once among the Recipients (compared without regard to case), THEN THE Email_Service SHALL send one message to that address.
7. THE Email_Service SHALL read users only from the partition of the booking's tenant.

### Requirement 4: Triggers

**User Story:** As a tenant admin, I want emails sent automatically when a booking changes, so that nobody has to be told by hand.

#### Acceptance Criteria

1. WHEN a public booking is created successfully, THE Booking_API SHALL send the `created` emails.
2. WHEN Booking_Service confirms a booking, THE Booking_Service SHALL pass the confirmed booking to the existing `on_booking_confirmed` hook, and THE hook SHALL cause the `confirmed` emails to be sent.
3. WHEN an admin cancels a booking successfully, THE Booking_API SHALL send the `cancelled` emails.
4. IF a booking request is rejected or fails (slot taken, validation error, already confirmed, already cancelled, not found), THEN THE Booking_API SHALL send no email for that request.
5. THE Booking_API SHALL send emails only after the booking write succeeded.
6. IF the `on_booking_confirmed` hook raises an error, THEN THE Booking_Service SHALL log it and return the confirmed booking unchanged.

### Requirement 5: Remind endpoint

**User Story:** As a tenant admin, I want to resend the booking details to everyone, so that I can nudge a customer or a provider.

#### Acceptance Criteria

1. WHEN an admin sends POST `/api/admin/bookings/{id}/remind` for a Live_Booking of the admin's tenant, THE Booking_API SHALL send the `reminder` emails and respond with HTTP 200 and the JSON body `{"sent": true, "last_reminded_at": <UTC ISO timestamp>}`.
2. WHEN a reminder is accepted, THE Booking_Service SHALL store `last_reminded_at` on the booking as the current UTC time and leave all other booking fields unchanged.
3. IF the booking id does not exist, is not a valid id or belongs to another tenant, THEN THE Booking_API SHALL respond with HTTP 404 and the message "Booking not found".
4. IF the booking is cancelled, THEN THE Booking_API SHALL respond with HTTP 409 and the message "Cancelled bookings cannot be reminded".
5. IF the booking has `last_reminded_at` less than the Reminder_Interval before the current time, THEN THE Booking_API SHALL respond with HTTP 429 and the message "A reminder was sent recently. Try again in a minute." and send no email.
6. WHEN two remind requests for the same booking run concurrently, THE Booking_Service SHALL accept exactly one and reject the other with HTTP 429.
7. IF a remind request is rejected, THEN THE Booking_Service SHALL leave the booking unchanged.
8. IF a request is sent without valid admin authentication, THEN THE Booking_API SHALL reject it with the same response as other admin booking endpoints.
9. WHEN the Reminder_Interval has passed since `last_reminded_at`, THE Booking_API SHALL accept a new reminder for that booking.

### Requirement 6: Remind button in Admin → Bookings

**User Story:** As a tenant admin, I want a Remind button on each active booking, so that I can resend the emails from the admin panel.

#### Acceptance Criteria

1. WHILE a booking row has status `pending` or `confirmed`, THE Bookings_Page SHALL show a "Remind" button in the desktop table row and in the mobile card.
2. WHILE a booking row has status `cancelled`, THE Bookings_Page SHALL hide the "Remind" button.
3. WHEN the admin selects "Remind" and the request succeeds, THE Bookings_Page SHALL show the toast "Reminder sent".
4. IF the remind request fails with HTTP 429, THEN THE Bookings_Page SHALL show the server message in an error alert.
5. IF the remind request fails with HTTP 409, THEN THE Bookings_Page SHALL show the server message in an error alert and reload the list.
6. IF the remind request fails for any other reason, THEN THE Bookings_Page SHALL show the message "Could not send reminder." in an error alert.
7. WHILE a remind, confirm or cancel request is in progress, THE Bookings_Page SHALL disable the row action buttons.
8. THE Bookings_Page SHALL give the "Remind" button a touch target of at least 44 by 44 px and an accessible name that includes the customer name.

### Requirement 7: A slot cannot be booked twice

**User Story:** As a tenant admin, I want the first customer to get a slot and the second to be refused, so that two customers never hold the same slot.

#### Acceptance Criteria

1. WHEN two booking requests for the same provider overlap in time (buffer included), THE Booking_API SHALL create at most one booking and respond to the others with HTTP 409 and the message "Slot is no longer available".
2. WHEN booking requests for the same slot run concurrently, THE Booking_Service SHALL create exactly one booking.
3. WHILE a booking is pending, THE Booking_Service SHALL keep its Slot_Claims so that the slot stays unavailable.
4. WHEN a booking is cancelled, THE Booking_Service SHALL release its Slot_Claims so that the slot can be booked again.
5. IF a booking creation fails after some Slot_Claims were written, THEN THE Booking_Service SHALL release the Slot_Claims it wrote.
6. WHEN the Public_Booking_Page receives HTTP 409 from the booking request, THE Public_Booking_Page SHALL show a message that the time was just taken and return to slot selection with the slots reloaded.
7. THE Booking_Service SHALL keep the existing Slot_Claim mechanism and add no new reservation algorithm.

### Requirement 8: Provider display order

**User Story:** As a tenant admin, I want to choose the order of providers, so that the most important ones appear first on the booking page.

#### Acceptance Criteria

1. THE Provider SHALL have an integer Display_Order with a minimum of 0 and a maximum of 9999.
2. WHEN a provider is created without a Display_Order, THE Booking_API SHALL set it to the highest Display_Order among the tenant's providers plus 10, or 0 when the tenant has no providers.
3. WHEN the public provider list is requested, THE Booking_API SHALL return providers sorted by the Provider_Sorter.
4. WHEN the admin provider list is requested, THE Booking_API SHALL return providers sorted by the Provider_Sorter.
5. THE Booking_API SHALL NOT include `display_order` in public provider responses.
6. WHEN an admin updates a provider without a Display_Order in the request, THE Booking_API SHALL keep the stored Display_Order.
7. IF a Display_Order is not an integer or is outside 0 to 9999, THEN THE Booking_API SHALL respond with HTTP 422 and make no change.
8. THE Provider_Detail_Page SHALL show a "Display order" number input with the helper text "Lower numbers appear first on the booking page" in the Details tab, and send the value with "Save details" only when the admin changed it.
9. THE Public_Booking_Page SHALL show providers in the order received from the Booking_API.

### Requirement 9: Provider booking counter

**User Story:** As a tenant admin, I want a counter on each provider that counts bookings and that I can correct, so that I can track how many bookings each provider has had.

#### Acceptance Criteria

1. THE Provider SHALL have a non-negative integer Booking_Counter.
2. WHEN a public booking is created successfully, THE Booking_API SHALL increase the Booking_Counter of the booking's provider by 1.
3. WHEN a booking is confirmed, cancelled or reminded, THE Booking_API SHALL leave the Booking_Counter unchanged.
4. IF the Booking_Counter increment fails, THEN THE Booking_API SHALL log the error and still return the created booking with HTTP 201.
5. IF a booking request is rejected, THEN THE Booking_API SHALL leave the Booking_Counter unchanged.
6. WHEN an admin updates a provider with a Booking_Counter in the request, THE Booking_API SHALL store that value.
7. WHEN an admin updates a provider without a Booking_Counter in the request, THE Booking_API SHALL keep the stored Booking_Counter, including a value incremented after the admin loaded the page.
8. IF a Booking_Counter in a request is not an integer or is negative, THEN THE Booking_API SHALL respond with HTTP 422 and make no change.
9. THE Booking_API SHALL NOT include `booking_count` in public responses.
10. THE Provider_Detail_Page SHALL show a "Booking count" number input (minimum 0, step 1) in the Details tab, and send the value with "Save details" only when the admin changed it.
11. WHEN the admin saves the weekly hours, THE Provider_Detail_Page SHALL send no `booking_count` and no `display_order`.
12. WHILE a provider has no stored Booking_Counter, THE Booking_API SHALL treat it as 0 when incrementing and when returning it.

### Requirement 10: Consistent action buttons

**User Story:** As a tenant admin, I want the row buttons in Bookings to look consistent, so that the page looks tidy.

#### Acceptance Criteria

1. THE Bookings_Page SHALL render the "Confirm payment", "Remind" and "Cancel" buttons with the outline variant, a transparent background and the same height, padding and font size.
2. THE Bookings_Page SHALL render the "Cancel" button with a destructive text and border color and the other two buttons with the default text and border color.
3. THE Bookings_Page SHALL give each action button a touch target of at least 44 by 44 px.

### Requirement 11: Tenant notification email

**User Story:** As a tenant admin, I want to choose the address that receives booking emails, so that they reach my inbox or a shared mailbox.

#### Acceptance Criteria

1. THE Tenant SHALL have an optional `notification_email`.
2. WHEN an admin updates the tenant with a `notification_email`, THE Booking_API SHALL trim it, store it, and store nothing when the trimmed value is empty.
3. IF a non-empty `notification_email` is not a valid email address of at most 254 characters, THEN THE Booking_API SHALL respond with HTTP 422 and make no change.
4. THE Booking_API SHALL return `notification_email` from GET and PUT `/api/admin/tenant` and SHALL NOT include it in public tenant responses.
5. THE Profile_Page SHALL show a "Notification email (optional)" input with `type="email"` and the helper text "Booking emails go to this address. If empty, they go to all admins."

### Requirement 12: Documentation and infrastructure

**User Story:** As an operator, I want clear setup steps for ACS Email, so that I can turn emails on.

#### Acceptance Criteria

1. THE `docs/DEPLOYMENT.md` file SHALL contain a section that describes creating a Communication Service and an Email Communication Service, connecting a domain, choosing the sender address, and setting `ACS_EMAIL_CONNECTION_STRING` or `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER` as App Service settings.
2. THE `docs/DEPLOYMENT.md` file SHALL describe how to verify email delivery and state that email stays off while the settings are empty.
3. THE Bicep template `infra/modules/appservice.bicep` SHALL accept optional parameters `acsEmailEndpoint` and `emailSender`, both defaulting to an empty string, and map them to the app settings `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`.
4. THE Bicep templates SHALL contain no `ACS_EMAIL_CONNECTION_STRING` setting and no secret value.
5. THE `backend/requirements.txt` file SHALL list `azure-communication-email`.
