# Requirements Document

## Introduction

This feature restructures the Booking_System around Providers. Each Provider owns its own details, Weekly_Hours, Buffer, Blocked_Periods and Services. Each Service belongs to exactly one Provider and offers one or more Duration_Options, each with its own Price. The Tenant has a single currency. Bookings snapshot the provider, service, duration, price and currency at creation time. The Customer flow becomes provider, service, duration, slot, details, confirmation. The admin UI gains a Providers list and Provider detail page, and the separate Services and Availability tabs are removed. Existing tenant isolation, claims scheme, DST wall-time rule, rate limits, public routes (`/book/{slug}` and `/?t=`) and mobile-first 44px touch targets are preserved.

## Glossary

- **Booking_System**: The complete application, comprising the Backend_API and the Frontend_App.
- **Backend_API**: The FastAPI service exposing public and authenticated endpoints.
- **Frontend_App**: The React + Vite + TypeScript + Tailwind single-page application.
- **Tenant**: An organization using the Booking_System, identified by a Tenant_Slug and tenant_id.
- **Tenant_Slug**: The URL-safe unique string identifying a Tenant in public URLs.
- **Tenant_Timezone**: The IANA timezone stored on the Tenant.
- **Profile**: The per-Tenant settings document, which holds the Currency.
- **Currency**: An ISO 4217 three-letter uppercase code stored on the Profile, defaulting to CAD.
- **Customer**: An unauthenticated person who books through the public flow.
- **Admin_User**: A person authenticated through Microsoft Entra ID with a User_Record.
- **Owner**: The Admin_User who onboarded the Tenant.
- **Provider**: A person or resource that delivers Services, with name, image_url, description, Buffer, Weekly_Hours, Availability_Entries and an active flag.
- **Active_Provider**: A Provider whose active flag is true.
- **Service**: A bookable offering belonging to exactly one Provider, with name, description, image_url, Session_Type, meeting link or location, Booking_Type, Payment_URL, Duration_Prices and an active flag.
- **Active_Service**: A Service whose active flag is true and whose Provider is an Active_Provider.
- **Duration_Option**: One of 15, 30, 45, 60, 90 or 120 minutes.
- **Duration_Price**: A pair of one Duration_Option and a Price, belonging to a Service.
- **Price**: A non-negative numeric amount expressed in the Currency.
- **Buffer**: The number of minutes (buffer_minutes) after a Booking during which no other Booking for the same Provider may start.
- **Weekly_Hours**: Recurring availability windows per weekday of a Provider, in Tenant_Timezone wall time.
- **Availability_Entry**: A document with tenant_id, provider_id, date, start_time, end_time and type of blocked or available.
- **Blocked_Period**: An Availability_Entry of type blocked.
- **Booking**: A document in the bookings collection.
- **Booking_Snapshot**: The values provider_id, service_id, duration, price and currency stored on a Booking at creation.
- **Booking_Type**: One of free or prepay. The stored value free is shown to users as Free_Appointment_Label. A free Booking_Type means Free Appointment Booking (Pay Later): booked without payment, paid later at the appointment.
- **Free_Appointment_Label**: The user-facing text "Free Appointment Booking (Pay Later)" for the Booking_Type free. The user-facing text for prepay is "Prepay".
- **Pay_Later_Note**: The text "Pay later" shown next to the Price of a Service whose Booking_Type is free.
- **Session_Type**: One of in_person or online.
- **Payment_URL**: An external URL to which a Customer is redirected for a prepay Booking with a Price above 0.
- **Free_Booking**: A Booking whose Booking_Snapshot price equals 0.
- **Slot**: A start time inside the Provider's Weekly_Hours, outside all Blocked_Periods, that fits the selected duration and does not overlap another non-cancelled Booking of the same Provider plus Buffer.
- **Legacy_Document**: A document stored in the previous shape, lacking the Provider-based fields of this feature.
- **Reset_Script**: A command-line script that removes or migrates Legacy_Documents.

## Requirements

### Requirement 1: Tenant currency

**User Story:** As an Owner, I want to set one currency for my business, so that all prices display consistently.

#### Acceptance Criteria

1. THE Profile SHALL store a Currency as an ISO 4217 three-letter uppercase code.
2. WHEN a Tenant is created without a Currency, THE Backend_API SHALL set the Currency to CAD.
3. WHEN an Admin_User submits a Currency update, THE Backend_API SHALL store the Currency on the Profile of the Admin_User's Tenant.
4. IF an Admin_User submits a Currency that is not a valid ISO 4217 code, THEN THE Backend_API SHALL reject the request with a 422 status and leave the Currency unchanged.
5. WHEN the Currency changes, THE Backend_API SHALL leave the currency value of existing Booking_Snapshots unchanged.
6. THE Frontend_App SHALL format every displayed Price using the Currency of the Tenant.

### Requirement 2: Provider data model and management

**User Story:** As an Admin_User, I want to create and edit providers, so that each person or resource has its own profile and schedule.

#### Acceptance Criteria

1. THE Backend_API SHALL store for each Provider a tenant_id, name, image_url, description, buffer_minutes, Weekly_Hours and an active flag.
2. WHEN an Admin_User creates a Provider with a non-empty name, THE Backend_API SHALL store the Provider under the Admin_User's tenant_id with active set to true.
3. IF an Admin_User submits a Provider with an empty name or a negative buffer_minutes, THEN THE Backend_API SHALL reject the request with a 422 status.
4. WHEN an Admin_User updates a Provider, THE Backend_API SHALL persist the changed fields on that Provider.
5. THE Backend_API SHALL scope every Provider read and write to the tenant_id of the Admin_User.
6. IF an Admin_User requests a Provider belonging to another Tenant, THEN THE Backend_API SHALL respond with a 404 status.

### Requirement 3: Owner provisioned as first provider

**User Story:** As an Owner, I want to be set up as a provider at onboarding, so that I can accept bookings immediately.

#### Acceptance Criteria

1. WHEN a Tenant is onboarded, THE Backend_API SHALL create one Active_Provider for the Owner, using the Owner's display name as the Provider name.
2. WHEN a Tenant is onboarded, THE Backend_API SHALL create the Owner Provider in the same operation as the Tenant creation.
3. IF the Owner Provider creation fails during onboarding, THEN THE Backend_API SHALL return an error and leave no partially onboarded Tenant.
4. THE Backend_API SHALL permit the Owner Provider to be edited and deactivated like any other Provider.

### Requirement 4: Provider availability

**User Story:** As an Admin_User, I want to set hours and blocked periods per provider, so that each provider's schedule is independent.

#### Acceptance Criteria

1. THE Backend_API SHALL store Weekly_Hours per Provider, as zero or more windows per weekday.
2. THE Backend_API SHALL store each Availability_Entry with a provider_id.
3. IF an Admin_User submits a window whose end time is not later than its start time, THEN THE Backend_API SHALL reject the request with a 422 status.
4. IF an Admin_User submits overlapping windows on the same weekday of one Provider, THEN THE Backend_API SHALL reject the request with a 422 status.
5. WHEN an Admin_User deletes a Blocked_Period, THE Backend_API SHALL remove only that Availability_Entry of that Provider.
6. THE Backend_API SHALL interpret Weekly_Hours and Availability_Entries as wall time in Tenant_Timezone, including on days when daylight saving time changes.

### Requirement 5: Service data model with duration prices

**User Story:** As an Admin_User, I want each service to offer several durations with their own prices, so that customers can choose the length and cost that fit them.

#### Acceptance Criteria

1. THE Backend_API SHALL store each Service with exactly one provider_id, name, description, image_url, Session_Type, meeting link or location, Booking_Type, Payment_URL, active flag and a list of Duration_Prices.
2. WHEN an Admin_User creates a Service for a Provider of the Admin_User's Tenant, THE Backend_API SHALL store the Service with that provider_id.
3. IF an Admin_User submits a Service whose provider_id does not belong to the Admin_User's Tenant, THEN THE Backend_API SHALL reject the request with a 404 status.
4. IF an Admin_User submits a Service with zero Duration_Prices, THEN THE Backend_API SHALL reject the request with a 422 status.
5. IF an Admin_User submits a Duration_Price whose duration is not one of 15, 30, 45, 60, 90 or 120, THEN THE Backend_API SHALL reject the request with a 422 status.
6. IF an Admin_User submits two Duration_Prices with the same duration on one Service, THEN THE Backend_API SHALL reject the request with a 422 status.
7. IF an Admin_User submits a Duration_Price whose Price is negative or not numeric, THEN THE Backend_API SHALL reject the request with a 422 status.
8. WHERE the Booking_Type is prepay, THE Backend_API SHALL require a Payment_URL on the Service.
9. WHERE the Session_Type is online, THE Backend_API SHALL require a meeting link on the Service.
10. WHERE the Session_Type is in_person, THE Backend_API SHALL require a location on the Service.
11. THE Backend_API SHALL scope every Service read and write to the tenant_id of the Admin_User.

### Requirement 6: Deactivation

**User Story:** As an Admin_User, I want to deactivate providers and services without losing bookings, so that I can pause offerings safely.

#### Acceptance Criteria

1. WHEN an Admin_User deactivates a Provider, THE Backend_API SHALL set the Provider active flag to false regardless of upcoming Bookings.
2. WHEN an Admin_User deactivates a Service, THE Backend_API SHALL set the Service active flag to false regardless of upcoming Bookings.
3. WHEN a Provider or Service is deactivated, THE Backend_API SHALL keep all of its existing Bookings with their status unchanged.
4. WHILE a Provider is inactive, THE Backend_API SHALL exclude that Provider and all Services of that Provider from public responses.
5. WHILE a Service is inactive, THE Backend_API SHALL exclude that Service from public responses.
6. WHILE a Provider or Service is inactive, THE Backend_API SHALL continue to return its details and Bookings to Admin_Users.
7. WHEN an Admin_User reactivates a Provider, THE Backend_API SHALL restore the public visibility of that Provider and of each of its Services whose active flag is true.
8. IF a Customer submits a Booking for an inactive Provider or an inactive Service, THEN THE Backend_API SHALL reject the request with a 404 status.

### Requirement 7: Public catalog

**User Story:** As a Customer, I want to see providers, their services, and prices, so that I can choose what to book.

#### Acceptance Criteria

1. WHEN a Customer requests the public Provider list of a Tenant, THE Backend_API SHALL return only Active_Providers having at least one Active_Service, with name, image_url and description.
2. WHEN a Customer requests the Services of an Active_Provider, THE Backend_API SHALL return only Active_Services with their Duration_Prices and the Currency.
3. THE Backend_API SHALL exclude Buffer, Weekly_Hours, Payment_URL and tenant-internal identifiers other than provider_id and service_id from public catalog responses.
4. IF a Customer requests a Tenant_Slug that does not exist, THEN THE Backend_API SHALL respond with a 404 status.
5. THE Backend_API SHALL apply the existing public-route rate limits to the public catalog endpoints.

### Requirement 8: Customer booking flow

**User Story:** As a Customer, I want a clear step-by-step flow, so that I can book the right provider, service and duration on my phone.

#### Acceptance Criteria

1. WHEN the Customer opens `/book/{slug}` or `/?t=`, THE Frontend_App SHALL present the provider step, then service, duration, date and slot, contact details, and confirmation, in that order.
2. WHEN a Tenant has exactly one Active_Provider with at least one Active_Service, THE Frontend_App SHALL skip the provider step and start at the service step.
3. WHEN the Customer selects a Service, THE Frontend_App SHALL display each Duration_Price as a duration with its Price in the Currency.
4. WHEN the Customer selects a Duration_Price, THE Frontend_App SHALL request Slots for the selected Provider, duration and date.
5. WHEN the Customer submits name, email and phone, THE Frontend_App SHALL submit the Booking with the selected Provider, Service, duration and Slot.
6. THE Frontend_App SHALL display on the confirmation step the Provider, Service, duration, Price, Currency and start time in Tenant_Timezone.
7. THE Frontend_App SHALL render every interactive control in the flow with a touch target of at least 44 by 44 CSS pixels.
8. IF a Tenant has no Active_Provider with an Active_Service, THEN THE Frontend_App SHALL display a message that no bookings are currently available.
9. THE Frontend_App SHALL display on each Service in the service step the Booking_Type label, using Free_Appointment_Label for free and "Prepay" for prepay.
10. WHERE the Booking_Type of the selected Service is free, THE Frontend_App SHALL display each Duration_Price row in the duration step with its formatted Price and the Pay_Later_Note.
11. WHERE the Booking_Type of the selected Service is free, THE Frontend_App SHALL display on the confirmation step the formatted Price and the Pay_Later_Note.
12. WHEN a Duration_Price has a Price equal to 0, THE Frontend_App SHALL display the Price as "Free".

### Requirement 9: Slot generation

**User Story:** As a Customer, I want to see only times the provider can actually serve, so that my booking will not conflict.

#### Acceptance Criteria

1. WHEN the Backend_API computes Slots, THE Backend_API SHALL use the Weekly_Hours of the selected Provider.
2. WHEN the Backend_API computes Slots, THE Backend_API SHALL exclude any start time overlapping a Blocked_Period of the selected Provider.
3. WHEN the Backend_API computes Slots, THE Backend_API SHALL exclude any start time whose interval, extended by the Buffer of the selected Provider, overlaps a non-cancelled Booking of the selected Provider.
4. WHEN the Backend_API computes Slots, THE Backend_API SHALL ignore Bookings of other Providers of the same Tenant.
5. WHEN the Backend_API computes Slots, THE Backend_API SHALL return only Slots whose full duration ends within a Weekly_Hours window.
6. THE Backend_API SHALL compute Slot boundaries as wall time in Tenant_Timezone and store start and end datetimes in UTC.
7. IF the requested duration is not a Duration_Option of the selected Service, THEN THE Backend_API SHALL respond with a 422 status.

### Requirement 10: Booking creation and snapshot

**User Story:** As a Tenant owner, I want each booking to record what was sold and at what price, so that later edits to services do not change past bookings.

#### Acceptance Criteria

1. WHEN a Customer submits a valid Booking, THE Backend_API SHALL store the Booking_Snapshot with provider_id, service_id, duration, price and currency.
2. WHEN a Customer submits a Booking, THE Backend_API SHALL take the price from the Duration_Price stored on the Service and ignore any price supplied by the client.
3. IF the submitted duration is not a Duration_Option of the Service, THEN THE Backend_API SHALL reject the request with a 422 status.
4. IF the requested Slot overlaps a non-cancelled Booking of the same Provider including Buffer, THEN THE Backend_API SHALL reject the request with a 409 status and create no Booking.
5. WHEN two Booking requests for the same Provider and overlapping time arrive concurrently, THE Backend_API SHALL accept at most one of them.
6. WHEN two Booking requests for different Providers and the same time arrive, THE Backend_API SHALL accept both.
7. WHEN the price or duration options of a Service change after a Booking, THE Backend_API SHALL leave the Booking_Snapshot of that Booking unchanged.
8. THE Backend_API SHALL apply the existing public-route rate limits to Booking creation.
9. THE Backend_API SHALL store the Booking under the tenant_id resolved from the Tenant_Slug.

### Requirement 11: Free and prepay outcomes

**User Story:** As a Customer, I want zero-priced options to confirm instantly, so that I am not sent to a payment page for a free session.

#### Acceptance Criteria

1. WHERE the Booking_Type is free, THE Backend_API SHALL create the Booking with status confirmed.
2. WHERE the Booking_Type is prepay and the price of the selected Duration_Price is greater than 0, THE Backend_API SHALL create the Booking with status pending and return the Payment_URL.
3. WHERE the Booking_Type is prepay and the price of the selected Duration_Price equals 0, THE Backend_API SHALL create the Booking with status confirmed and return no Payment_URL.
4. WHEN the Backend_API returns a Payment_URL, THE Frontend_App SHALL redirect the Customer to the Payment_URL.
5. WHEN the Backend_API returns a Free_Booking without a Payment_URL, THE Frontend_App SHALL display the confirmation step without a redirect.
6. WHERE the Booking_Type is free, THE Backend_API SHALL create the Booking with status confirmed and return no Payment_URL, regardless of the Price of the selected Duration_Price.

### Requirement 12: Admin Providers list and detail

**User Story:** As an Admin_User, I want one place per provider to manage everything about them, so that I do not switch between separate tabs.

#### Acceptance Criteria

1. THE Frontend_App SHALL provide a Providers list page showing each Provider of the Tenant with name, image, active status and number of Services.
2. WHEN an Admin_User selects a Provider in the list, THE Frontend_App SHALL open a Provider detail page.
3. THE Frontend_App SHALL show on the Provider detail page the Provider details, Weekly_Hours, Buffer and Blocked_Periods.
4. THE Frontend_App SHALL show on the Provider detail page the Services of that Provider, each with its Duration_Price rows of duration and Price.
5. WHEN an Admin_User adds, edits, removes or deactivates a Service or a Duration_Price on the Provider detail page, THE Frontend_App SHALL save the change through the Backend_API and show the updated state.
6. THE Frontend_App SHALL remove the Services tab and the Availability tab from the admin navigation.
7. THE Frontend_App SHALL display a Currency control on the admin settings page.
8. THE Frontend_App SHALL render every interactive control on the admin pages with a touch target of at least 44 by 44 CSS pixels.
9. IF a save request fails, THEN THE Frontend_App SHALL display the error message and keep the unsaved input.
10. THE Frontend_App SHALL label the Booking_Type options in the Service form on the Provider detail page as Free_Appointment_Label for the stored value free and "Prepay" for the stored value prepay.

### Requirement 13: Admin Bookings view

**User Story:** As an Admin_User, I want to see provider, service, duration and price on each booking, so that I know what was sold.

#### Acceptance Criteria

1. THE Frontend_App SHALL display for each Booking on the Bookings page the Provider name, Service name, duration, Price and Currency from the Booking_Snapshot.
2. THE Backend_API SHALL return Provider name and Service name for each Booking, including Bookings whose Provider or Service is inactive.
3. WHEN an Admin_User filters Bookings by Provider, THE Backend_API SHALL return only Bookings with that provider_id.
4. THE Backend_API SHALL scope the Bookings list to the tenant_id of the Admin_User.
5. THE Frontend_App SHALL display for each Booking on the Bookings page the Booking_Type label, using Free_Appointment_Label for free and "Prepay" for prepay.

### Requirement 14: Tenant isolation and authentication

**User Story:** As a Tenant owner, I want my providers, services and bookings isolated from other tenants, so that data stays private.

#### Acceptance Criteria

1. THE Backend_API SHALL apply the Tenant_Middleware to every authenticated Provider, Service, Availability_Entry, Profile and Booking route.
2. THE Backend_API SHALL accept authenticated requests using the existing claims scheme without change.
3. IF a request is unauthenticated on an admin route, THEN THE Backend_API SHALL respond with a 401 status.
4. THE Backend_API SHALL include tenant_id in every query on providers, services, availability and bookings.

### Requirement 15: Legacy document handling

**User Story:** As an operator, I want old-shape data to be handled safely, so that the new release does not crash on existing databases.

#### Acceptance Criteria

1. IF the Backend_API reads a Legacy_Document, THEN THE Backend_API SHALL skip that document and continue processing the request without raising an error.
2. THE Backend_API SHALL return a 2xx response for list endpoints when the collection contains Legacy_Documents.
3. THE Booking_System SHALL provide a Reset_Script that removes Legacy_Documents from the services, availability and bookings collections.
4. WHEN the Reset_Script runs without a confirmation flag, THE Reset_Script SHALL report the number of Legacy_Documents per collection and delete none.
5. WHEN the Reset_Script runs with a confirmation flag, THE Reset_Script SHALL delete the Legacy_Documents and report the number deleted per collection.
6. WHEN the Reset_Script runs for a Tenant that has no Provider, THE Reset_Script SHALL create the Owner Provider for that Tenant.
7. THE Reset_Script SHALL leave documents already in the new shape unchanged.
