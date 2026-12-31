# Requirements Document

## Introduction

The public booking page is redesigned around compact cards. Provider cards show a photo, a name, a weekly availability summary (for example "Mon, Tue 11 AM–5 PM" or "All week days 9 AM–5 PM") and a collapsible description that keeps line breaks. Several cards fit on one phone screen so a customer can compare providers at a glance. Service cards use the same design. When the selected provider has exactly one active service, the service step is skipped and the duration step is shown directly with that service's card above the duration options.

Each business can name its providers (Consultant, Massage therapist, Psychic reader). The admin Profile gets a "Provider label" field, and the label replaces the word "provider" in the public booking flow and in the admin Providers page.

**Interpretation of "card for summary goes same":** service cards use the same card design as provider cards (image, name, booking-type badge, price summary, collapsible description with line breaks).

**Known limitation:** plural forms add "s" unless the label already ends in "s" (so "Therapist" becomes "Therapists" and "Mistress" stays "Mistress"). Irregular plurals are not handled.

## Glossary

- **Booking_Page**: The public, tenant-themed booking flow at `/book/{slug}`.
- **Provider_Card**: A card on the Booking_Page representing one provider.
- **Service_Card**: A card on the Booking_Page representing one service, using the same design as Provider_Card.
- **Disclosure**: A button-controlled collapsible region that shows or hides a description; collapsed by default.
- **Availability_Group**: An object `{days, start, end}` where `days` is an ascending list of weekday numbers (0 = Monday … 6 = Sunday) and `start`/`end` are `HH:MM` strings in the tenant timezone.
- **Availability_Summary**: The backend-computed list of Availability_Groups for one provider.
- **Availability_Formatter**: The frontend pure function that turns Availability_Groups into display text.
- **Provider_Label**: The tenant-level singular noun for providers, 1–30 characters, default "Provider".
- **Public_API**: The unauthenticated endpoints under `/api/public/tenants`.
- **Admin_API**: The authenticated endpoints under `/api/admin`.
- **Flow_Resolver**: The pure function in `lib/flow.ts` that decides steps and navigation from provider and service counts.
- **Profile_Page**: The admin page where the tenant edits business details.

## Requirements

### Requirement 1: Availability summary from the backend

**User Story:** As a customer, I want to see when each provider works, so that I can pick one without opening every provider.

#### Acceptance Criteria

1. WHEN the Public_API returns the provider list, THE Public_API SHALL include an `availability` list of Availability_Groups for each provider.
2. THE Public_API SHALL build each Availability_Group so that the union of (weekday, start, end) triples across all groups equals the provider's weekly windows exactly.
3. THE Public_API SHALL list a given weekday at most once within groups that have the same start and end.
4. THE Public_API SHALL order Availability_Groups by first weekday (Monday first), then by start time, and SHALL order `days` ascending.
5. WHEN a provider has no weekly windows, THE Public_API SHALL return an empty `availability` list for that provider.
6. THE Public_API SHALL exclude `weekly_hours` and `buffer_minutes` from every provider response.

### Requirement 2: Availability display

**User Story:** As a customer, I want availability shown in plain words, so that I can read it quickly.

#### Acceptance Criteria

1. WHEN an Availability_Group covers all seven weekdays, THE Availability_Formatter SHALL render the days as "All week days".
2. WHEN an Availability_Group covers exactly Monday to Friday, THE Availability_Formatter SHALL render the days as "Mon–Fri".
3. WHEN an Availability_Group contains a run of three or more consecutive weekdays, THE Availability_Formatter SHALL render that run as "First–Last" (for example "Mon–Wed").
4. WHEN an Availability_Group contains weekdays that are not part of a run of three or more, THE Availability_Formatter SHALL render them as comma-separated abbreviations in ascending order (for example "Mon, Tue").
5. THE Availability_Formatter SHALL render times in 12-hour format with an AM or PM suffix and SHALL omit minutes when they are ":00" (for example "11 AM–5 PM", "9:30 AM–5 PM").
6. WHEN the availability list is empty, THE Availability_Formatter SHALL render "No set hours".
7. WHEN the availability list has several groups, THE Provider_Card SHALL show each group on its own line.
8. THE Booking_Page SHALL show the tenant timezone once as context for the displayed times.

### Requirement 3: Provider cards

**User Story:** As a customer, I want compact provider cards, so that I can compare several providers on one screen.

#### Acceptance Criteria

1. THE Provider_Card SHALL show the provider photo (initials when no photo or when the photo fails to load), the provider name, and the availability lines.
2. THE Provider_Card SHALL render the provider description inside a Disclosure that is collapsed by default.
3. WHEN the customer activates the Disclosure toggle, THE Provider_Card SHALL expand or collapse the description and SHALL set `aria-expanded` to match.
4. THE Provider_Card SHALL preserve line breaks in the description.
5. WHEN the provider description is empty, THE Provider_Card SHALL omit the Disclosure.
6. WHEN the customer activates the card's select action, THE Booking_Page SHALL select that provider.
7. WHEN the customer activates the Disclosure toggle, THE Booking_Page SHALL leave the selection unchanged.
8. THE Booking_Page SHALL lay out Provider_Cards in one column below the `sm` breakpoint and two columns at and above it.
9. THE Provider_Card SHALL keep every interactive control at least 44 px high and wide.

### Requirement 4: Service cards

**User Story:** As a customer, I want service cards that look like provider cards, so that the page feels consistent.

#### Acceptance Criteria

1. THE Service_Card SHALL show the service image when present, the service name, the booking-type badge, and a price summary.
2. WHEN a service has one duration option, THE Service_Card SHALL show the duration and price as one chip.
3. WHEN a service has several duration options, THE Service_Card SHALL show "From {lowest price}".
4. THE Service_Card SHALL render the service description in a Disclosure that is collapsed by default and preserves line breaks.
5. WHEN the customer activates the Disclosure toggle on a Service_Card, THE Booking_Page SHALL leave the selection unchanged.

### Requirement 5: Single-service shortcut

**User Story:** As a customer, I want to skip choosing a service when only one exists, so that I book faster.

#### Acceptance Criteria

1. WHEN the selected provider has exactly one active service, THE Booking_Page SHALL skip the service step and show the duration step directly.
2. WHILE the duration step is shown for a single-service provider, THE Booking_Page SHALL show the Service_Card above the duration options.
3. WHEN the selected provider has two or more active services, THE Booking_Page SHALL show the service step.
4. WHEN the customer goes back from the duration step and the service step was skipped, THE Booking_Page SHALL return to the provider step.
5. WHEN the tenant has one provider and that provider has one service, THE Booking_Page SHALL show no Back control on the duration step.
6. WHEN the service step is skipped, THE Booking_Page SHALL omit it from the step indicator and number the remaining steps consecutively.
7. IF loading the provider's services fails, THEN THE Booking_Page SHALL show the existing error message and remain on the service step.

### Requirement 6: Provider label setting

**User Story:** As a business admin, I want to name my providers (consultant, massage therapist, psychic reader), so that my booking page uses my own terms.

#### Acceptance Criteria

1. THE Admin_API SHALL store `provider_label` on the tenant with the default "Provider".
2. WHEN the admin submits a `provider_label`, THE Admin_API SHALL trim it and accept it only if it is 1–30 characters long, contains at least one letter, and contains only letters, spaces, hyphens, and apostrophes.
3. IF the submitted `provider_label` is invalid, THEN THE Admin_API SHALL respond with 422 and leave the stored tenant unchanged.
4. WHEN the admin submits a tenant update containing only `provider_label`, THE Admin_API SHALL accept the update.
5. THE Admin_API and the `/api/me` response SHALL include `provider_label` (default "Provider" when unset).
6. THE Public_API tenant response SHALL include `provider_label`.
7. THE Profile_Page SHALL show a "Provider label" input with the examples Consultant, Massage therapist, and Psychic reader, and a preview of the resulting booking-page headings.

### Requirement 7: Provider label in the interface

**User Story:** As a customer or admin, I want the page to use the business's own term, so that the wording fits.

#### Acceptance Criteria

1. THE Booking_Page SHALL render the provider step heading as "Choose a {label}" using the lowercase label, with "a" or "an" chosen by whether the label starts with a vowel letter (A, E, I, O, U).
2. THE Booking_Page SHALL replace the other occurrences of the word "provider" that it shows to customers with the lowercase label.
3. THE admin Providers page SHALL use the plural label as its title and "Add {lowercase label}" as its create button text.
4. THE admin navigation link to the Providers page SHALL use the plural label.
5. THE pluralisation helper SHALL return the label unchanged when it ends in "s" or "S", and the label followed by "s" otherwise.
6. WHEN the label is not available yet, THE interface SHALL use "Provider".

### Requirement 8: Preserved behavior

**User Story:** As the product owner, I want existing guarantees kept, so that the redesign does not regress the system.

#### Acceptance Criteria

1. THE Public_API SHALL keep existing routes, tenant isolation, and rate limits.
2. THE Booking_Page SHALL keep tenant theming and dark mode support.
3. THE Public_API tenant and provider responses SHALL contain only allowlisted keys (tenant: name, tenant_slug, timezone, currency, theme, provider_label; provider: id, name, image_url, description, availability).
4. THE backend SHALL keep calling Cosmos `query_items` with keyword arguments.
