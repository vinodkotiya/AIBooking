# Requirements Document

## Introduction

Four additions to the booking app. (4) Each provider can store a private contact email and contact phone in the admin Details tab for later communication; neither is shown to customers. (1) Each tenant can set a business logo URL, shown in the public booking header and on the confirmation card. (2) Each duration option of a service can hide its price from customers. (3) The service form shows an optional payment redirect link directly after Booking type; prepay still requires it, and free services may offer it as an optional "Pay online now" button. The admin "Durations and prices" rows are also re-laid out so each row fits on one line on desktop.

## Glossary

- **API**: The FastAPI backend.
- **Admin_UI**: The authenticated admin pages (Profile, Provider detail service form).
- **Public_UI**: The unauthenticated booking flow under `/{slug}`.
- **Tenant**: A business document with name, slug, timezone, currency, theme, provider label and logo URL.
- **Logo_URL**: Optional https URL of the business logo, at most 500 characters.
- **Duration_Option**: One entry of a service's `duration_prices` (duration, price, hide_price).
- **Hidden_Option**: A Duration_Option with `hide_price` true.
- **Visible_Option**: A Duration_Option with `hide_price` false.
- **Payment_Link**: The service `payment_url`, an https URL.
- **Pay_Later_URL**: The `pay_later_url` field of a booking response, carrying the Payment_Link of a free service.
- **Public_Catalog**: Public tenant, provider and service responses plus the public booking response.
- **Provider**: A bookable person or resource of a Tenant, managed on the Admin_UI Provider detail page.
- **Contact_Email**: Optional private `contact_email` of a Provider, a valid email address of at most 254 characters.
- **Contact_Phone**: Optional private `contact_phone` of a Provider, trimmed, 3 to 30 characters, each being a digit, space, `+`, `-`, `(`, `)` or `.`.
- **Public_Provider_Allowlist**: The exact key set of a public provider response: id, name, image_url, description, availability.

## Requirements

### Requirement 1: Business logo URL

**User Story:** As a business admin, I want to set my logo URL, so that customers see my brand when booking.

#### Acceptance Criteria

1. WHEN an admin submits a tenant update containing a Logo_URL that starts with `https://`, has a host and is at most 500 characters, THE API SHALL store the Logo_URL on the Tenant.
2. WHEN an admin submits a tenant update containing an empty or whitespace-only Logo_URL, THE API SHALL remove the Logo_URL from the Tenant.
3. IF a submitted Logo_URL is longer than 500 characters or does not use the https scheme, THEN THE API SHALL respond with status 422 and leave the Tenant unchanged.
4. WHEN a tenant update contains only a Logo_URL, THE API SHALL accept the update as satisfying the at-least-one-field rule.
5. THE API SHALL include `logo_url` (a string or null) in the admin tenant response, the `/me` tenant response and the public tenant response.
6. THE Public_UI tenant response SHALL contain exactly the keys name, tenant_slug, timezone, currency, theme, provider_label and logo_url.
7. THE Admin_UI Profile page SHALL show a "Business logo URL" input and a preview image of the entered URL.
8. IF the preview image fails to load, THEN THE Admin_UI SHALL show a text fallback in place of the image.

### Requirement 2: Logo in public pages

**User Story:** As a customer, I want to see the business logo, so that I know I am on the right booking page.

#### Acceptance Criteria

1. WHERE the Tenant has a Logo_URL, THE Public_UI header SHALL show the logo image before the business name, with the business name as alt text, height 32 px on mobile and 40 px from the sm breakpoint, and object-contain fit.
2. IF the logo image fails to load, THEN THE Public_UI SHALL hide the logo image and keep the business name visible.
3. WHERE the Tenant has a Logo_URL, THE Public_UI confirmation card header SHALL show the logo at a height of 32 px or less.
4. WHILE the Tenant has no Logo_URL, THE Public_UI SHALL render the header exactly as before.

### Requirement 3: Hide price per duration option

**User Story:** As a business admin, I want to hide the price of a duration option, so that customers contact or pay me without seeing the amount.

#### Acceptance Criteria

1. THE API SHALL accept `hide_price` (boolean, default false) on each Duration_Option of a service create or update.
2. WHEN a stored service has a Duration_Option without `hide_price`, THE API SHALL treat the option as a Visible_Option.
3. THE Admin_UI service form SHALL show a "Hide price" checkbox in every Duration_Option row, with an interactive target of at least 44 px.
4. WHEN the Public_Catalog returns a Hidden_Option, THE API SHALL return `price` as null and `hide_price` as true for that option.
5. WHEN the Public_Catalog returns a Visible_Option, THE API SHALL return its real price and `hide_price` as false.
6. WHEN a booking is created for a Hidden_Option, THE API SHALL store the real price in the booking snapshot.
7. WHEN a booking is created for a Hidden_Option, THE API SHALL return `price` as null and `hide_price` as true in the booking response.
8. THE Admin_UI bookings list SHALL continue to show the stored real price for every booking.
9. WHEN a Duration_Option is hidden, THE Public_UI duration picker SHALL show the duration together with the text "Price on request".
10. WHEN every Duration_Option of a service is hidden, THE Public_UI service card SHALL show "Price on request" in place of a price badge.
11. WHEN a service has at least one Visible_Option and at least two options, THE Public_UI service card SHALL show "From" followed by the lowest price among Visible_Options.
12. WHEN the booking response has a null price, THE Public_UI confirmation SHALL show "Price on request".
13. WHERE a service has booking type prepay and a Hidden_Option is booked, THE API SHALL return the pending status and the Payment_Link as it does for a Visible_Option.

### Requirement 4: Payment redirect link

**User Story:** As a business admin, I want an optional payment link on any service, so that customers can pay online even when payment is not required.

#### Acceptance Criteria

1. THE Admin_UI service form SHALL show the field "Payment redirect link (optional)" immediately after the Booking type field for every booking type.
2. WHEN a service has booking type prepay, THE API SHALL require an https Payment_Link.
3. WHEN a service has booking type free and the Payment_Link is empty, THE API SHALL accept the service.
4. WHEN a service has booking type free and the Payment_Link is an https URL, THE API SHALL accept the service and store the Payment_Link.
5. IF a non-empty Payment_Link does not use the https scheme, THEN THE API SHALL respond with status 422 for any booking type.
6. WHEN a booking is created for a service with booking type free, THE API SHALL respond with status confirmed and `payment_url` null.
7. WHEN a booking is created for a service with booking type free and a Payment_Link, THE API SHALL return the Payment_Link as `pay_later_url`.
8. WHEN a booking is created for a service without a Payment_Link or with booking type prepay, THE API SHALL return `pay_later_url` as null.
9. THE API SHALL keep the existing booking outcome: prepay with a price above zero returns pending with the Payment_Link, every other case returns confirmed with `payment_url` null.
10. THE API SHALL omit `payment_url` from the public service catalog responses.
11. WHEN the booking response contains a `pay_later_url`, THE Public_UI confirmation SHALL show a "Pay online now (optional)" link that opens in a new tab with `rel="noopener noreferrer"`.
12. WHEN the booking response contains a `payment_url`, THE Public_UI SHALL redirect to it as it does today.

### Requirement 5: Duration row layout

**User Story:** As a business admin, I want each duration row on one line, so that the form is compact and readable.

#### Acceptance Criteria

1. WHILE the viewport is at least the sm breakpoint, THE Admin_UI SHALL render each Duration_Option row on one line containing the duration select, the price input, the "Hide price" checkbox and the Remove button.
2. WHILE the viewport is below the sm breakpoint, THE Admin_UI SHALL wrap each row into the duration select and price input on one line and the checkbox and Remove button on the next line, without horizontal overflow.

### Requirement 6: Preserved behavior

**User Story:** As a maintainer, I want existing behavior to stay intact, so that this change causes no regressions.

#### Acceptance Criteria

1. THE API SHALL keep all existing routes, tenant isolation, rate limits and the Cosmos `query_items` keyword-argument form.
2. THE Public_UI SHALL keep the theme, dark mode, provider label and availability cards unchanged.

### Requirement 7: Provider contact details

**User Story:** As a business admin, I want to store a contact email and phone for each provider, so that I can communicate with the provider later.

#### Acceptance Criteria

1. THE API SHALL accept optional `contact_email` and `contact_phone` on provider create and update, and return both (string or null) in the admin provider list, get, create and update responses.
2. WHEN an admin submits a Contact_Email that is a valid email address of at most 254 characters, THE API SHALL store the trimmed value on the Provider.
3. WHEN an admin submits a Contact_Phone of 3 to 30 characters after trimming, containing only digits, spaces, `+`, `-`, `(`, `)` and `.`, THE API SHALL store the trimmed value on the Provider.
4. WHEN an admin submits an empty or whitespace-only Contact_Email or Contact_Phone, THE API SHALL store null for that field.
5. IF a submitted Contact_Email is not a valid email address or is longer than 254 characters, THEN THE API SHALL respond with status 422 and leave the Provider unchanged.
6. IF a submitted Contact_Phone is outside 3 to 30 characters after trimming or contains a character outside the allowed set, THEN THE API SHALL respond with status 422 and leave the Provider unchanged.
7. THE API SHALL return public provider responses with exactly the keys of the Public_Provider_Allowlist, omitting `contact_email` and `contact_phone`.
8. THE API SHALL omit `contact_email` and `contact_phone` from every Public_Catalog response and every booking response.
9. THE Admin_UI Provider detail Details tab SHALL show a "Contact email" input (type email, autocomplete email) and a "Contact phone" input (type tel), each with the helper text "Private — not shown to customers".
10. WHEN an admin activates "Save details", THE Admin_UI SHALL send the Contact_Email and Contact_Phone in the existing provider update request.
11. WHEN an admin saves the weekly hours of a Provider, THE Admin_UI SHALL include the stored Contact_Email and Contact_Phone in the provider update request so that neither value changes.
12. WHERE a Provider has a Contact_Email or Contact_Phone, THE Admin_UI Providers list card SHALL show the value in small muted text.
