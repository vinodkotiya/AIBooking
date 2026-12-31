# Requirements Document

## Introduction

Customers on the public booking screen can currently pick any date in a native date input, even when the provider does not work that day. The slot step also shows only the service name, not the provider. This feature adds a public available-dates endpoint, replaces the date input with a date strip where only bookable dates are enabled, and shows the provider's photo and name on the service, duration and slot steps.

## Glossary

- **Availability_API**: The public endpoint `GET /api/public/tenants/{slug}/services/{sid}/available-dates`.
- **Slot_Engine**: The existing `slots_for` function that computes bookable slot starts for a provider on a local date.
- **Available_Date**: A tenant-local date on which Slot_Engine returns at least one slot for the service duration.
- **Range**: The dates from `from` (inclusive) up to `from + days` (exclusive).
- **Date_Strip**: The frontend control listing the 28 dates of the current Range.
- **Slot_Step**: The frontend step where the customer picks a date and a time.
- **Provider_Header**: The frontend block showing provider photo and name.
- **Public_Allowlist**: The rule that public responses omit weekly hours, buffer, payment URL, tenant id, schema version, meeting link and location.

## Requirements

### Requirement 1: Available dates endpoint

**User Story:** As a customer, I want the booking screen to tell me which dates the provider is bookable, so that I do not click dates that have no times.

#### Acceptance Criteria

1. WHEN a client requests the Availability_API with a valid duration, THE Availability_API SHALL return `timezone` and `dates`, where `dates` is the ascending list of Available_Dates in the Range formatted `YYYY-MM-DD`.
2. THE Availability_API SHALL compute each Available_Date using Slot_Engine so that weekly hours, blocked periods, existing bookings, buffer, the DST rule and the not-in-the-past rule apply.
3. WHERE the `days` parameter is omitted, THE Availability_API SHALL use 28 days.
4. WHERE the `from` parameter is omitted, THE Availability_API SHALL use today's date in the tenant timezone.
5. IF `days` is less than 1 or greater than 60, THEN THE Availability_API SHALL respond with status 422.
6. IF the tenant slug, service or its provider does not exist or is inactive, THEN THE Availability_API SHALL respond with status 404.
7. IF the duration is not offered by the service, THEN THE Availability_API SHALL respond with status 422.
8. THE Availability_API SHALL apply the same rate limit as the slots endpoint.
9. THE Availability_API SHALL conform to the Public_Allowlist.
10. THE Availability_API SHALL read data only for the tenant resolved from the slug.

### Requirement 2: Date strip selection

**User Story:** As a customer, I want only bookable dates to be selectable, so that I avoid frustration.

#### Acceptance Criteria

1. WHEN the Slot_Step opens, THE Date_Strip SHALL display 28 consecutive dates starting today in the tenant timezone.
2. THE Date_Strip SHALL enable a date if and only if the date is an Available_Date.
3. THE Date_Strip SHALL render each disabled date with a disabled visual style, `aria-disabled="true"`, and no selection action.
4. THE Date_Strip SHALL render each date control with a minimum touch target of 44 by 44 pixels.
5. WHEN the Available_Dates are loaded and at least one exists, THE Slot_Step SHALL select the earliest Available_Date and load its slots.
6. WHEN the customer selects an enabled date, THE Slot_Step SHALL load the slots for that date.
7. THE Slot_Step SHALL display a summary line "Available on:" followed by the distinct weekday abbreviations of the Available_Dates, in Monday-to-Sunday order.
8. IF the Available_Dates list is empty, THEN THE Slot_Step SHALL display "No available dates in the next 4 weeks".
9. WHERE a "Later dates" action is shown, WHEN the customer activates it, THE Slot_Step SHALL load and display the next 28 dates.
10. IF loading the Available_Dates fails, THEN THE Slot_Step SHALL display an error message and a retry action.
11. THE Slot_Step SHALL display the times for the selected date in the tenant timezone label.

### Requirement 3: Provider header

**User Story:** As a customer, I want to see who I am booking with, so that I trust the booking.

#### Acceptance Criteria

1. WHILE the service, duration or slot step is displayed, THE Provider_Header SHALL show the selected provider's name.
2. WHILE the service, duration or slot step is displayed, THE Provider_Header SHALL show the provider's `image_url` as a photo.
3. IF the provider has no `image_url` or the image fails to load, THEN THE Provider_Header SHALL show a placeholder with the provider's initials.
4. WHILE the provider step was skipped because the tenant has a single provider, THE Provider_Header SHALL show that provider.
5. THE Confirmation view SHALL continue to display the provider name from the booking response.

### Requirement 4: Preserved behavior

**User Story:** As a tenant owner, I want existing behavior preserved, so that current customers are unaffected.

#### Acceptance Criteria

1. THE System SHALL keep the public routes `/book/{slug}` and `/?t=`.
2. THE System SHALL keep the slots and bookings endpoints, their rate limits and responses unchanged.
3. THE System SHALL keep Cosmos `query_items` calls in keyword-argument form.
