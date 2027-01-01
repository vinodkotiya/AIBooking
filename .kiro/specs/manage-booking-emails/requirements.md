# Requirements Document

## Introduction

This feature improves booking emails and lets customers manage their own bookings without signing in.

1. Redesigned booking emails: clean mobile-friendly HTML plus plain text, a subject that names the service, date and time, a Reply-To address, the business contact details in the footer, and calendar links.
2. Add to calendar: Google Calendar, Outlook and Apple/ICS links, a standards-compliant `.ics` endpoint, and an `.ics` attachment on customer emails.
3. A private manage link per booking (`{PUBLIC_BASE_URL}/manage/{token}`). The token is the only credential. Only its SHA-256 hash is stored, and a registry document makes the lookup a point read.
4. A public manage page where the customer sees the booking, adds it to a calendar, cancels it or moves it to another time, within a tenant-defined cutoff.
5. A confirmation screen with calendar buttons, a manage link and a "Book another appointment" button.
6. An "Already have a booking?" box that emails the manage links for upcoming bookings without revealing whether any exist.
7. New tenant Profile fields: business phone, business email and a cancellation/reschedule cutoff in hours.

Out of scope: automatic scheduled reminders, SMS, payment refunds on cancellation, customer accounts, changing the service or provider during a reschedule, and email delivery tracking. The existing `booking-email-order-counter` behavior (recipients, delivery isolation, remind endpoint rate limit, counter) stays unchanged except where a requirement below says otherwise. Rescheduling does not change the provider booking counter.

## Glossary

- **Booking_API**: The FastAPI backend.
- **Booking_Service**: The backend `BookingService` that creates, cancels, confirms and reschedules bookings and owns Slot_Claims.
- **Email_Service**: The backend module that builds booking emails, resolves recipients and sends them.
- **Email_Sender**: The component that delivers one email message (ACS sender, no-op sender, test fake).
- **Email_Templates**: The pure functions that render the subject, plain text and HTML of an email.
- **ICS_Builder**: The pure function that renders an RFC 5545 calendar file for one booking.
- **Link_Builder**: The pure functions that build the Manage_Link, the Action_Links and the Calendar_Links.
- **Live_Booking**: A booking with status `pending` or `confirmed`.
- **Slot_Claim**: The per-cell claim document that reserves a provider time cell.
- **Public_Base_URL**: The setting `PUBLIC_BASE_URL`, default `https://booking.onekarma.ai`, without a trailing slash.
- **Manage_Token**: A random string created with `secrets.token_urlsafe(32)` (at least 43 characters) that identifies one booking for the customer.
- **Token_Hash**: The lowercase hexadecimal SHA-256 digest of a Manage_Token.
- **Token_Registry**: Documents in the existing `registry` container with id and partition key `manage:{Token_Hash}`, holding the tenant id and the booking id.
- **Manage_Link**: `{Public_Base_URL}/manage/{Manage_Token}`.
- **Action_Links**: The Manage_Link with `?action=cancel` or `?action=reschedule`.
- **Manage_Expiry**: 90 days after the booking `end_datetime`, stored as `manage_expires_at`.
- **Manage_API**: The public endpoints under `/api/public/manage/{token}`.
- **Manage_Links_Endpoint**: `POST /api/public/tenants/{slug}/manage-links`.
- **Manage_Page**: The public frontend page at `/manage/:token`.
- **Confirmation_Screen**: The frontend step shown after a booking is created.
- **Lookup_Box**: The "Already have a booking?" component of the public booking page.
- **Profile_Page**: The admin frontend page `ProfilePage.tsx`.
- **Business_Phone**: The optional tenant field `business_phone`.
- **Business_Email**: The optional tenant field `business_email`.
- **Notification_Email**: The existing optional tenant field `notification_email`.
- **Cutoff_Hours**: The tenant integer `cancellation_cutoff_hours`, 0 to 720, default 24.
- **Cutoff_Rule**: A Live_Booking can be changed when the current time plus Cutoff_Hours is not later than the booking start.
- **Calendar_Links**: The Google Calendar URL, the Outlook URL and the ICS URL of one booking.
- **Booking_Ref**: The last 8 characters of the booking id, uppercased.
- **Hidden_Price**: A booking whose `hide_price` is true.
- **Masked_Email**: A customer email with the local part reduced to its first character followed by `***`, for example `j***@gmail.com`.
- **Safe_Text**: A string with CR, LF and other control characters removed and whitespace collapsed.
- **Rate_Limiter**: The in-process sliding-window limiter in `app/ratelimit.py`.
- **Tenant_Timezone**: The IANA timezone stored on the tenant.
- **Not_Found_Response**: The HTTP 404 response with the body `{"detail": "Booking not found"}`.

## Requirements

### Requirement 1: Public base URL setting

**User Story:** As an operator, I want the public site address configurable, so that manage links work in production and in local development.

#### Acceptance Criteria

1. THE Booking_API SHALL read `PUBLIC_BASE_URL` from the environment with the default `https://booking.onekarma.ai`.
2. THE Link_Builder SHALL remove trailing slashes from Public_Base_URL before building any link.
3. THE Link_Builder SHALL build the Manage_Link as Public_Base_URL, then `/manage/`, then the Manage_Token.
4. IF `PUBLIC_BASE_URL` is neither an https URL nor an http URL on `localhost` or `127.0.0.1`, THEN THE Booking_API SHALL use the default value and write one warning log line.
5. THE deployment files SHALL document `PUBLIC_BASE_URL`: `backend/.env.example` lists the variable, `infra/modules/appservice.bicep` sets it as a non-secret app setting with the default value, and `docs/DEPLOYMENT.md` states when to override it.

### Requirement 2: Business contact details and cutoff on the tenant

**User Story:** As a business owner, I want to set a business phone, a business email and a cancellation cutoff, so that customers know how to reach me and when they can change a booking.

#### Acceptance Criteria

1. THE Booking_API SHALL store the optional tenant fields `business_phone`, `business_email` and `cancellation_cutoff_hours`.
2. WHEN the admin sends `business_phone`, THE Booking_API SHALL accept an empty string (clears the value) or 3 to 30 characters of digits, space, `+`, `-`, `(`, `)` and `.`.
3. WHEN the admin sends `business_email`, THE Booking_API SHALL accept an empty string (clears the value) or a valid email address of at most 254 characters.
4. WHEN the admin sends `cancellation_cutoff_hours`, THE Booking_API SHALL accept an integer from 0 to 720 and reject any other value with HTTP 422 before any write.
5. THE admin tenant endpoints SHALL return `business_phone`, `business_email` and `cancellation_cutoff_hours`, using 24 when no cutoff is stored.
6. THE public tenant endpoint `GET /api/public/tenants/{slug}` SHALL NOT return `business_phone`, `business_email` or `cancellation_cutoff_hours`.
7. THE Profile_Page SHALL show the inputs "Business phone", "Business email" and "Cancellation / reschedule cutoff (hours)", each with a control height of at least 44px, and SHALL send the three values with the existing save request.
8. IF the Booking_API rejects a profile field with HTTP 422, THEN THE Profile_Page SHALL show the field error next to that field.

### Requirement 3: Manage token lifecycle

**User Story:** As a customer, I want a private link for my booking, so that I can manage it without an account.

#### Acceptance Criteria

1. WHEN a booking is created, THE Booking_API SHALL generate a Manage_Token with `secrets.token_urlsafe(32)`.
2. WHEN a Manage_Token is generated, THE Booking_API SHALL store the Token_Hash in the booking field `manage_token_hash` and SHALL NOT store the Manage_Token itself in any document or log line.
3. WHEN a Manage_Token is generated, THE Booking_API SHALL create the Token_Registry document `manage:{Token_Hash}` containing the tenant id and the booking id.
4. THE Booking_API SHALL set `manage_expires_at` on each booking to the booking `end_datetime` plus 90 days.
5. WHEN the Booking_API receives a Manage_Token, THE Booking_API SHALL compute the Token_Hash, read the Token_Registry document by point read, read the booking in the tenant partition and confirm that the booking id matches the registry document.
6. IF the Token_Registry document is missing, the booking is missing, the booking id does not match, the Manage_Token is malformed, or the current time is later than Manage_Expiry, THEN THE Booking_API SHALL return the Not_Found_Response.
7. WHEN an email for an existing booking needs a Manage_Link and the raw token is not available, THE Booking_API SHALL generate an additional Manage_Token with its own Token_Registry document and SHALL keep earlier tokens of the same booking valid.
8. IF the Token_Registry write fails during booking creation, THEN THE Booking_API SHALL still create the booking, log the failure without the token, and omit the Manage_Link from the response and the emails.
9. IF booking creation fails after the Token_Registry document was written, THEN THE Booking_API SHALL delete that Token_Registry document on a best-effort basis.

### Requirement 4: Email content and layout

**User Story:** As a customer, I want a clear booking email that works on my phone and in my mail app, so that I can see the details at a glance.

#### Acceptance Criteria

1. THE Email_Templates SHALL render each email as plain text and as HTML in a single-column table layout with inline styles and a maximum width of 600px.
2. THE Email_Templates SHALL declare the color scheme in the HTML head and SHALL set an explicit text color and background color on every container so that the text stays readable in dark mode.
3. THE Email_Templates SHALL open each email with the greeting "Hi {first name}", where the first name is the first word of the customer name.
4. THE Email_Templates SHALL show the rows Service, Date (for example "Thursday, 22 January 2026"), Time (for example "10:00 AM – 10:30 AM (PST)" using the Tenant_Timezone abbreviation), Provider, Location, Price, Booking ID and a status line.
5. WHERE the service is online and the booking status is `confirmed`, THE Email_Templates SHALL show the meeting link as the Location row; WHERE the service is online and the status is not `confirmed`, THE Email_Templates SHALL show "Online" without the link.
6. WHERE the service is in person, THE Email_Templates SHALL show the address and a link to `https://www.google.com/maps/search/?api=1&query={url-encoded address}`.
7. WHILE the audience is the customer and the booking is a Hidden_Price booking, THE Email_Templates SHALL show "Price on request" in the Price row; WHILE the booking is not a Hidden_Price booking or the audience is not the customer, THE Email_Templates SHALL show the price with two decimals and the currency code.
8. THE Email_Templates SHALL show the Booking_Ref in the Booking ID row.
9. WHEN the tenant has a `logo_url` that is an https URL, THE Email_Templates SHALL show the logo and the business name in the header and the logo in the footer; otherwise THE Email_Templates SHALL show the business name only.
10. THE Email_Templates SHALL end each email with these footer lines when the data exists: "Questions? Reply to this email or call us at {Business_Phone}", "Email: {Business_Email}", "Thank you, {business name}" and "You're receiving this email because you booked an appointment at {business name}."
11. THE Email_Templates SHALL escape every dynamic value for HTML and SHALL output only https URLs in `href` and `src` attributes.
12. WHEN the audience is the provider or the admin, THE Email_Templates SHALL replace the greeting with a first line "{event label} from {customer name} ({customer email}, {customer phone})" and SHALL omit the Manage_Link, the Action_Links and the Calendar_Links.
13. WHEN the audience is the customer and the booking is not cancelled, THE Email_Templates SHALL include a "Manage booking" link, a "Reschedule" link and a "Cancel booking" link built from the Manage_Link, and the three Calendar_Links.
14. WHILE the booking is cancelled, THE Email_Templates SHALL omit the Calendar_Links and the Reschedule and Cancel links, and SHALL show "Book again" with a link to `{Public_Base_URL}/book/{slug}`.
15. WHILE the booking is pending and has an https `payment_url`, THE Email_Templates SHALL show the payment link to the customer.

### Requirement 5: Email subject

**User Story:** As a customer, I want the subject to say what happened and when, so that I can find the email later.

#### Acceptance Criteria

1. WHEN the event is `created` and the status is `confirmed`, or the event is `confirmed`, THE Email_Templates SHALL build the subject "Booking Confirmed: {Service} – {Thu 22 Jan} at {10:00 AM}".
2. WHEN the event is `created` and the status is `pending`, THE Email_Templates SHALL build the subject "Booking Received – Payment Pending: {Service} – {Thu 22 Jan} at {10:00 AM}".
3. WHEN the event is `cancelled`, `rescheduled` or `reminder`, THE Email_Templates SHALL build the subject "Booking Cancelled: …", "Booking Rescheduled: …" or "Reminder: …" with the same service, date and time part.
4. THE Email_Templates SHALL produce every subject as Safe_Text, with the weekday and month abbreviations taken from a fixed English table that does not depend on the server locale.

### Requirement 6: Reply-To and attachments

**User Story:** As a customer, I want replies to reach the business, so that I can ask questions about my booking.

#### Acceptance Criteria

1. THE Email_Service SHALL set Reply-To on each email to Business_Email when valid, otherwise to Notification_Email when valid, otherwise SHALL omit Reply-To.
2. THE ACS sender SHALL pass Reply-To as `replyTo: [{"address": …}]` in the message payload only when a Reply-To address exists.
3. WHEN the audience is the customer and the event is not `cancelled`, THE Email_Service SHALL attach the `.ics` file to the email with `name` `booking-{Booking_Ref}.ics`, `contentType` `text/calendar` and `contentInBase64`.
4. THE ACS sender SHALL pass attachments as `attachments: [{"name", "contentType", "contentInBase64"}]` only when the message has attachments.
5. IF the ICS_Builder raises an error, THEN THE Email_Service SHALL send the email without the attachment and log the error type.

### Requirement 7: Calendar links and ICS file

**User Story:** As a customer, I want to add the appointment to my calendar, so that I do not forget it.

#### Acceptance Criteria

1. THE Link_Builder SHALL build the Google Calendar URL `https://calendar.google.com/calendar/render?action=TEMPLATE` with url-encoded `text`, `dates` (`YYYYMMDDTHHMMSSZ/YYYYMMDDTHHMMSSZ` in UTC), `details` and `location`.
2. THE Link_Builder SHALL build the Outlook URL `https://outlook.live.com/calendar/0/deeplink/compose` with `path`, `rp`, url-encoded `subject`, `startdt`, `enddt` (ISO 8601 UTC), `body` and `location`.
3. THE Link_Builder SHALL build the ICS link as the Manage_Link with the query `?action=ics`, because the backend does not know the public API host; the Manage_Page starts the download from the ICS endpoint (Requirement 16.10).
4. THE ICS_Builder SHALL produce a `VCALENDAR` with `VERSION:2.0`, `PRODID`, `CALSCALE:GREGORIAN`, one `VEVENT` and CRLF line endings.
5. THE ICS_Builder SHALL set `UID` to `{booking id}@{host of Public_Base_URL}`, `DTSTART` and `DTEND` in UTC with a trailing `Z`, `DTSTAMP`, `SUMMARY`, `LOCATION` and a `DESCRIPTION` that contains the Manage_Link.
6. THE ICS_Builder SHALL escape backslash, semicolon, comma and newline in text values and SHALL fold every content line longer than 75 octets without splitting a UTF-8 character.
7. WHILE the booking is active, THE ICS_Builder SHALL emit `METHOD:PUBLISH`, `STATUS:CONFIRMED` (or `STATUS:TENTATIVE` for pending) and `SEQUENCE` equal to `reschedule_count`.
8. WHILE the booking is cancelled, THE ICS_Builder SHALL emit `METHOD:CANCEL`, `STATUS:CANCELLED` and `SEQUENCE` equal to `reschedule_count` plus 1.

### Requirement 8: ICS endpoint

**User Story:** As a customer, I want to download the calendar file from my booking page, so that I can open it in any calendar app.

#### Acceptance Criteria

1. WHEN a request `GET /api/public/manage/{token}/calendar.ics` has a valid Manage_Token, THE Manage_API SHALL respond with HTTP 200, `Content-Type: text/calendar; charset=utf-8` and `Content-Disposition: attachment; filename="booking-{Booking_Ref}.ics"`.
2. THE Manage_API SHALL apply the Rate_Limiter to the ICS endpoint.
3. IF the token is invalid or expired, THEN THE Manage_API SHALL return the Not_Found_Response.

### Requirement 9: Manage details API

**User Story:** As a customer, I want to see my booking details from the manage link, so that I know what I booked.

#### Acceptance Criteria

1. WHEN a request `GET /api/public/manage/{token}` has a valid Manage_Token, THE Manage_API SHALL return HTTP 200 with the booking details built from an allowlist of fields.
2. THE Manage_API SHALL return the Booking_Ref, status, local start and end times, timezone name and abbreviation, duration, service name, provider name, session type, location, meeting link (only while confirmed), price and currency, the Masked_Email, the customer name, the tenant name, slug, logo, theme, Business_Phone and Business_Email, Cutoff_Hours, `can_cancel`, `can_reschedule`, `reason`, the Calendar_Links and the "book again" path.
3. THE Manage_API SHALL NOT return the customer phone, the full customer email, the tenant id, the Token_Hash, the notification email, internal ids or any other booking.
4. WHILE the booking is a Hidden_Price booking, THE Manage_API SHALL return `price` as null.
5. THE Manage_API SHALL set `can_cancel` and `can_reschedule` to true only when the booking is a Live_Booking and the Cutoff_Rule holds; for `can_reschedule` the service and the provider SHALL also be active.
6. WHEN `can_cancel` or `can_reschedule` is false, THE Manage_API SHALL return `reason` as `cancelled`, `past`, `cutoff` or `unavailable`, in that order of precedence.
7. THE Manage_API SHALL apply the Rate_Limiter to every Manage_API endpoint and SHALL send `Cache-Control: no-store`.

### Requirement 10: Cancel from the manage link

**User Story:** As a customer, I want to cancel my booking from the link, so that the time is released for others.

#### Acceptance Criteria

1. WHEN a request `POST /api/public/manage/{token}/cancel` has a valid Manage_Token and the booking is a Live_Booking that satisfies the Cutoff_Rule, THE Manage_API SHALL cancel the booking through `Booking_Service.cancel_booking`, release its Slot_Claims and return the updated details.
2. IF the booking is already cancelled, THEN THE Manage_API SHALL return HTTP 409 with the detail "Booking is already cancelled".
3. IF the booking starts in the past or inside Cutoff_Hours, THEN THE Manage_API SHALL return HTTP 409 with a detail naming the reason and SHALL leave the booking unchanged.
4. WHEN a customer cancellation succeeds, THE Email_Service SHALL send the `cancelled` emails to the customer, the provider and the admin recipients.
5. IF a concurrent reschedule changes the booking between the read and the write, THEN THE Manage_API SHALL re-read the booking and retry the cancellation once.

### Requirement 11: Browse times for rescheduling

**User Story:** As a customer, I want to see free dates and times for the same service, so that I can pick a new time.

#### Acceptance Criteria

1. WHEN a request `GET /api/public/manage/{token}/available-dates` or `GET /api/public/manage/{token}/slots?date=` has a valid Manage_Token and `can_reschedule` is true, THE Manage_API SHALL return the same response shape as the public endpoints for the service and duration of the booking.
2. IF `can_reschedule` is false, THEN THE Manage_API SHALL return HTTP 409 with a detail naming the reason.
3. THE Manage_API SHALL accept `days` from 1 to 60 and the `from` and `date` parameters with the same rules as the public endpoints.

### Requirement 12: Reschedule

**User Story:** As a customer, I want to move my booking to another time, so that I do not have to cancel and book again.

#### Acceptance Criteria

1. WHEN a request `POST /api/public/manage/{token}/reschedule` with `start_datetime` has a valid Manage_Token, `can_reschedule` is true and the new start is in the slots returned by `slots_for` for the same provider and duration, THE Manage_API SHALL move the booking to the new time.
2. IF the new start is not in the offered slots, THEN THE Manage_API SHALL return HTTP 409 with the detail "That time was just taken".
3. THE Booking_Service SHALL claim the new cells that the booking does not already hold first, then replace the booking times with an etag condition, then release the old cells that are not part of the new time.
4. IF claiming a new cell fails because another booking holds the cell, THEN THE Booking_Service SHALL release the cells it claimed in this attempt, leave the booking unchanged and raise a conflict that the Manage_API maps to HTTP 409 "That time was just taken".
5. IF the etag replace fails or any step after the first claim raises an error, THEN THE Booking_Service SHALL release the cells it claimed in this attempt and leave the old claims in place.
6. WHEN a reschedule succeeds, THE Booking_Service SHALL keep the booking status, set `rescheduled_at`, increase `reschedule_count` by 1, recompute `end_datetime`, `buffer_end_datetime` and `manage_expires_at`, and SHALL NOT change the provider booking counter.
7. IF the booking is cancelled, THEN THE Manage_API SHALL return HTTP 409 for a reschedule request and SHALL NOT create any Slot_Claim.
8. WHEN a reschedule succeeds, THE Email_Service SHALL send the `rescheduled` emails to the customer, the provider and the admin recipients.
9. IF two requests try to move different bookings to the same free slot at the same time, THEN THE Booking_Service SHALL let exactly one succeed and SHALL leave no Slot_Claim of the failed booking.

### Requirement 13: Emails for later events and lazy tokens

**User Story:** As a business owner, I want every email about a booking to carry a working manage link, so that customers can always act on it.

#### Acceptance Criteria

1. WHEN the Email_Service sends a `confirmed`, `reminder`, `rescheduled` or `cancelled` email and the raw Manage_Token is not available, THE Email_Service SHALL issue an additional Manage_Token for the booking before rendering the customer email.
2. WHEN the admin sends a reminder for an old booking without any token, THE Email_Service SHALL issue a Manage_Token and set `manage_token_hash` and `manage_expires_at` on the booking.
3. THE Email_Service SHALL use the Manage_Token returned by the create-booking response for the `created` email.
4. IF issuing a Manage_Token fails, THEN THE Email_Service SHALL render the customer email without Manage_Link, Action_Links and Calendar_Links that need a token and SHALL still send it.

### Requirement 14: Find my booking by email

**User Story:** As a customer who lost the email, I want the links sent to me again, so that I can manage my booking.

#### Acceptance Criteria

1. WHEN a request `POST /api/public/tenants/{slug}/manage-links` with a valid email is accepted, THE Manage_Links_Endpoint SHALL respond with HTTP 202 and the body `{"message": "If you have upcoming bookings, we've emailed the links to {email}."}`, whether or not any booking exists.
2. IF the email is not syntactically valid, THEN THE Manage_Links_Endpoint SHALL respond with HTTP 422; IF the slug is unknown, THEN THE Manage_Links_Endpoint SHALL respond with HTTP 404.
3. WHEN a request is accepted, THE Manage_Links_Endpoint SHALL do the booking lookup and the email sending in a background task after the response is built.
4. THE background task SHALL find bookings of that tenant, in the tenant partition, whose customer email equals the submitted email ignoring case, whose status is `pending` or `confirmed` and whose end time is in the future, at most 10, ordered by start time.
5. WHEN at least one booking matches, THE Email_Service SHALL issue a Manage_Token for each booking and send one email to the submitted address that lists each booking with service, date, time and its Manage_Link.
6. IF no booking matches, THEN THE Email_Service SHALL send nothing.
7. THE Manage_Links_Endpoint SHALL allow at most 10 requests per client IP and at most 3 requests per tenant and email address in any 15 minutes, counting every request regardless of whether bookings exist.
8. IF a limit is exceeded, THEN THE Manage_Links_Endpoint SHALL respond with HTTP 429 and a `Retry-After` header.

### Requirement 15: Create-booking response

**User Story:** As the booking page, I want the manage data in the create response, so that the confirmation screen can offer calendar and manage actions.

#### Acceptance Criteria

1. WHEN a booking is created, THE Booking_API SHALL add `manage_token`, `manage_url`, `booking_ref`, `customer_email` and `calendar_links` to the existing response body without removing existing fields.
2. WHILE the Token_Registry write failed, THE Booking_API SHALL return `manage_token`, `manage_url` and the ICS link as null.
3. WHEN the booking has a `payment_url`, THE Booking_API SHALL keep the existing `payment_url` field so that the frontend payment redirect continues to work.

### Requirement 16: Manage page

**User Story:** As a customer, I want a simple page to view, move or cancel my booking on my phone, so that I stay in control.

#### Acceptance Criteria

1. THE Manage_Page SHALL be served at `/manage/:token`, SHALL use the tenant theme and SHALL work on a 360px wide screen.
2. WHEN the page loads, THE Manage_Page SHALL show a loading state, then the booking details card (service, date, time with timezone, provider, location or meeting link, price, Booking_Ref, status) or, on the Not_Found_Response, a message "This booking link is not valid or has expired."
3. THE Manage_Page SHALL show "Add to calendar" buttons for Google, Outlook and Apple/ICS while the booking is not cancelled.
4. WHILE `can_reschedule` is true, THE Manage_Page SHALL show a "Reschedule" button; WHILE `can_cancel` is true, THE Manage_Page SHALL show a "Cancel booking" button. Each button SHALL be at least 44px high.
5. WHEN the customer presses "Cancel booking", THE Manage_Page SHALL open a confirm dialog and SHALL call the cancel endpoint only after the customer confirms.
6. WHEN a cancellation succeeds, THE Manage_Page SHALL show a cancelled confirmation and a "Book again" link to `/book/{slug}`.
7. WHEN the customer presses "Reschedule", THE Manage_Page SHALL show the date strip and slot picker for the booking, then a confirm step with the old and the new time, then a success screen with the new time.
8. IF the reschedule request returns HTTP 409, THEN THE Manage_Page SHALL show "That time was just taken. Please choose another time." and SHALL reload the slots.
9. WHILE `can_cancel` and `can_reschedule` are false, THE Manage_Page SHALL show the reason text for `cancelled`, `past`, `cutoff` or `unavailable` and a line "Contact {business} at {phone} / {email}" with the values that exist.
10. WHEN the URL contains `?action=cancel`, THE Manage_Page SHALL open the cancel confirm dialog once the details have loaded and `can_cancel` is true; WHEN the URL contains `?action=reschedule`, THE Manage_Page SHALL open the reschedule view once `can_reschedule` is true; WHEN the URL contains `?action=ics`, THE Manage_Page SHALL start the ICS download once the details have loaded.
11. THE Manage_Page SHALL show the Masked_Email, SHALL NOT show the customer phone and SHALL ask search engines not to index the page.

### Requirement 17: Confirmation screen

**User Story:** As a customer who just booked, I want next steps on the screen, so that I can add the event to my calendar or change it later.

#### Acceptance Criteria

1. THE Confirmation_Screen SHALL show the booking summary, the three calendar buttons (when `calendar_links` exist) and a "Manage booking" link to `/manage/{manage_token}` with the text "Cancel or reschedule".
2. THE Confirmation_Screen SHALL show the text "A confirmation email has been sent to {email}".
3. WHEN the customer presses "Book another appointment", THE Confirmation_Screen SHALL reset the booking flow to its first step and clear the previous selection.
4. WHEN the created booking has a `payment_url`, THE public booking flow SHALL redirect to the payment URL as before and SHALL NOT show the Confirmation_Screen; the emailed Manage_Link SHALL provide the manage access.
5. WHERE the manage data is null, THE Confirmation_Screen SHALL hide the calendar buttons and the manage link and keep the rest.
6. THE Confirmation_Screen SHALL render every button and link with a touch target of at least 44px.

### Requirement 18: Lookup box

**User Story:** As a customer without the email, I want to request my links on the booking page, so that I can find my booking.

#### Acceptance Criteria

1. THE public booking page SHALL show the Lookup_Box with the heading "Already have a booking?", an email input and a "View booking" button, each with a height of at least 44px.
2. WHEN the customer submits a syntactically valid email, THE Lookup_Box SHALL call the Manage_Links_Endpoint and SHALL show "If you have upcoming bookings, we've emailed the links to {email}." for every HTTP 202 response.
3. IF the email is not syntactically valid, THEN THE Lookup_Box SHALL show a field error and SHALL NOT call the Manage_Links_Endpoint.
4. IF the Manage_Links_Endpoint returns HTTP 429, THEN THE Lookup_Box SHALL show "Too many requests. Please wait a few minutes and try again."
5. WHILE a request is in progress, THE Lookup_Box SHALL disable the button.

### Requirement 19: Routing

**User Story:** As a customer, I want the manage link to open the page directly, so that email links work.

#### Acceptance Criteria

1. THE frontend router SHALL route `/manage/:token` to the Manage_Page.
2. THE `staticwebapp.config.json` navigation fallback SHALL rewrite `/manage/*` to `/index.html` and SHALL NOT exclude it.
3. THE route classifier SHALL give `/manage/:token` its own page width so that the Manage_Page sets its inner width like the booking page.

### Requirement 20: Security and privacy

**User Story:** As a customer, I want my booking to stay private, so that nobody else can see or change it.

#### Acceptance Criteria

1. THE Booking_API SHALL return the same Not_Found_Response for a malformed, unknown, expired or mismatched Manage_Token.
2. THE Booking_API SHALL NOT write a Manage_Token, a customer email address or an email body to any log line.
3. THE Manage_API SHALL read the booking only from the tenant partition named by the Token_Registry document.
4. THE Email_Templates SHALL escape HTML in all dynamic values and THE ICS_Builder SHALL escape text values.
5. THE Email_Templates and the Link_Builder SHALL use only https URLs for logo, map, meeting, payment and calendar links, except a Public_Base_URL on `localhost` or `127.0.0.1` in local development.
6. THE Manage_Page and the Confirmation_Screen SHALL open external links with `rel="noopener noreferrer"`.
