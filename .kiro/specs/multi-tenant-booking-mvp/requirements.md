# Requirements Document

## Introduction

Phase 1 MVP for booking.onekarma.ai, a mobile-first, multi-tenant booking system served from a single domain. Customers browse a tenant's active services, pick a date and time, and book without an account. Tenant admins sign in with Microsoft Entra ID and manage services, providers, availability, and bookings for their own tenant only.

Stack: FastAPI backend, React + Vite + TypeScript + Tailwind frontend, Azure Cosmos DB (MongoDB API), Microsoft Entra ID JWT authentication, Azure App Service and Azure Static Web Apps. Images are referenced by URL only. Payment processing, file upload, SMS, email templates, analytics, and a super-admin panel are out of scope.

## Glossary

- **Booking_System**: The complete application, comprising the Backend_API and the Frontend_App.
- **Backend_API**: The FastAPI service that exposes public and authenticated endpoints.
- **Frontend_App**: The React + Vite + TypeScript + Tailwind single-page application.
- **Tenant**: An organization using the Booking_System, identified by a unique tenant_slug and a tenant_id.
- **Tenant_Slug**: A URL-safe unique string identifying a Tenant in public URLs.
- **Tenant_Timezone**: The single IANA timezone stored on the Tenant document.
- **Customer**: An unauthenticated person who books a Service through the public flow.
- **Admin_User**: A person authenticated through Microsoft Entra ID who has a User_Record.
- **User_Record**: A document in the users collection mapping an Entra identity (oid or email) to a tenant_id and a role.
- **Tenant_Middleware**: The Backend_API component that resolves the Admin_User's tenant_id from the User_Record and applies it to every database query on authenticated routes.
- **Service**: A bookable offering with name, description, image_url, durations, buffer_minutes, price, booking_type, session_type, meeting link or location, and optional provider_id.
- **Active_Service**: A Service whose active flag is true.
- **Duration_Option**: One of 15, 30, 45, or 60 minutes.
- **Buffer**: The number of minutes (buffer_minutes) reserved after a Booking during which no other Booking for the same provider or service may start.
- **Provider**: A person or resource attached to a Service, having a name and an image_url.
- **Booking**: A document in the bookings collection with tenant_id, service_id, customer_name, customer_email, customer_phone, start_datetime, end_datetime, status, payment_url, and created_at.
- **Booking_Status**: One of confirmed, cancelled, or pending.
- **Booking_Type**: One of free or prepay.
- **Session_Type**: One of in_person or online.
- **Weekly_Hours**: Recurring availability windows per weekday, expressed in Tenant_Timezone, set at the Service level or the Provider level.
- **Availability_Entry**: A document in the availability collection with tenant_id, provider_id or service_id, date, start_time, end_time, and type of blocked or available.
- **Blocked_Period**: An Availability_Entry of type blocked.
- **Slot**: A start time within Weekly_Hours that is not covered by a Blocked_Period, does not overlap an existing non-cancelled Booking plus its Buffer, and fits the selected Duration_Option.
- **Payment_URL**: An external URL to which a Customer is redirected for a prepay Booking.

## Requirements

### Requirement 1: Tenant Resolution from Public URL

**User Story:** As a Customer, I want to open a tenant's booking page through a simple link, so that I see that tenant's services.

#### Acceptance Criteria

1. WHEN a Customer opens the path /book/{tenant_slug}, THE Frontend_App SHALL load the Tenant identified by the Tenant_Slug.
2. WHEN a Customer opens the root path with the query parameter t={slug}, THE Frontend_App SHALL load the Tenant identified by the Tenant_Slug.
3. IF the Tenant_Slug does not match any Tenant, THEN THE Frontend_App SHALL display a "tenant not found" message.
4. THE Backend_API SHALL store the Tenant_Slug as a unique value per Tenant.

### Requirement 2: Public Service Listing

**User Story:** As a Customer, I want to see a tenant's available services, so that I can choose what to book.

#### Acceptance Criteria

1. WHEN a Customer opens a tenant booking page, THE Backend_API SHALL return only the Active_Services belonging to that Tenant.
2. THE Frontend_App SHALL display for each listed Service the name, short description, image_url, available Duration_Options, and price.
3. WHEN a Service has a price of 0, THE Frontend_App SHALL display the price as "Free".
4. IF a Service image_url fails to load, THEN THE Frontend_App SHALL display a placeholder image in its place.
5. THE Frontend_App SHALL render the service list in a single-column layout on viewports narrower than 640 pixels.

### Requirement 3: Service Details and Slot Selection

**User Story:** As a Customer, I want to see a service's details and open times, so that I can choose a date and time.

#### Acceptance Criteria

1. WHEN a Customer selects a Service, THE Frontend_App SHALL display the Service details including name, description, image_url, session_type, Duration_Options, and price.
2. WHEN a Customer selects a Duration_Option and a date, THE Backend_API SHALL return the Slots for that Service on that date.
3. THE Backend_API SHALL return Slot times in Tenant_Timezone.
4. THE Frontend_App SHALL display Slot times in Tenant_Timezone and label the timezone name.
5. IF no Slots exist for the selected date, THEN THE Frontend_App SHALL display a message that no times are available for that date.
6. THE Backend_API SHALL exclude from the returned Slots any start time earlier than the current time.

### Requirement 4: Slot Computation

**User Story:** As a tenant, I want offered times to respect my hours, blocks, and existing bookings, so that customers only see times I can honor.

#### Acceptance Criteria

1. THE Backend_API SHALL compute Slots from the Weekly_Hours of the Service, or of the Service's Provider when the Service has no Weekly_Hours of its own, evaluated in Tenant_Timezone.
2. THE Backend_API SHALL remove from the Slots every start time that falls inside a Blocked_Period for the same Service or Provider.
3. WHERE an Availability_Entry of type available exists for a date, THE Backend_API SHALL include its time range as additional availability for that date.
4. THE Backend_API SHALL remove from the Slots every start time whose interval from start to end plus Buffer overlaps a non-cancelled Booking for the same Provider or Service.
5. THE Backend_API SHALL remove from the Slots every start time whose end time exceeds the end of the applicable Weekly_Hours window.
6. THE Backend_API SHALL treat Bookings with Booking_Status confirmed or pending as occupying time, and Bookings with Booking_Status cancelled as not occupying time.
7. WHEN a day has a Tenant_Timezone daylight-saving transition, THE Backend_API SHALL compute Slots using the correct UTC offset for each local time.

### Requirement 5: Customer Booking Form

**User Story:** As a Customer, I want to enter my contact details and confirm a time, so that I can complete a booking in under 90 seconds.

#### Acceptance Criteria

1. WHEN a Customer selects a Slot, THE Frontend_App SHALL display a form requesting name, email, and phone.
2. IF the name is empty, the email is not a valid email address, or the phone is empty, THEN THE Frontend_App SHALL display a field-level error and not submit the form.
3. WHEN a Customer submits a valid form, THE Backend_API SHALL validate the same fields and reject invalid input with an HTTP 422 response.
4. THE Frontend_App SHALL present the flow from service list to submitted booking as a sequence of mobile-first screens with touch targets of at least 44 by 44 pixels.

### Requirement 6: Booking Creation and No Double Booking

**User Story:** As a tenant, I want bookings stored atomically without overlaps, so that no two customers get the same time.

#### Acceptance Criteria

1. WHEN a Customer submits a valid booking request, THE Backend_API SHALL re-validate that the requested start time is a current Slot before creating the Booking.
2. THE Backend_API SHALL store start_datetime and end_datetime of each Booking in UTC.
3. THE Backend_API SHALL store the tenant_id on each Booking.
4. IF the requested start time is not a current Slot, THEN THE Backend_API SHALL reject the request with an HTTP 409 response and THE Frontend_App SHALL prompt the Customer to select another time.
5. IF two requests for overlapping times for the same Provider or Service are received concurrently, THEN THE Backend_API SHALL create at most one Booking.
6. THE Backend_API SHALL set the Booking end_datetime to the start_datetime plus the selected Duration_Option.

### Requirement 7: Free and Prepay Booking Outcomes

**User Story:** As a Customer, I want a free booking confirmed immediately and a prepay booking sent to payment, so that I know what to do next.

#### Acceptance Criteria

1. WHEN a Customer books a Service with Booking_Type free, THE Backend_API SHALL create the Booking with Booking_Status confirmed.
2. WHEN a Customer books a Service with Booking_Type prepay, THE Backend_API SHALL create the Booking with Booking_Status pending and store the Service's Payment_URL on the Booking.
3. WHEN the Backend_API creates a prepay Booking, THE Frontend_App SHALL redirect the Customer to the Payment_URL.
4. THE Booking_System SHALL perform no payment processing and SHALL not receive payment confirmations.
5. WHEN a Booking is created, THE Frontend_App SHALL display a confirmation screen showing service name, date, time in Tenant_Timezone, Duration, and Booking_Status.
6. WHERE the Service has Session_Type online, THE Frontend_App SHALL show the meeting link on the confirmation screen for a confirmed Booking.
7. WHERE the Service has Session_Type in_person, THE Frontend_App SHALL show the location on the confirmation screen.

### Requirement 8: Admin Authentication

**User Story:** As an Admin_User, I want to sign in with my Microsoft account, so that I can manage my tenant securely.

#### Acceptance Criteria

1. WHEN an Admin_User opens the admin area, THE Frontend_App SHALL authenticate the Admin_User through Microsoft Entra ID using a single app registration.
2. WHEN a request reaches an authenticated route, THE Backend_API SHALL validate the JWT signature, expiry, issuer, and audience.
3. IF the JWT is missing or invalid, THEN THE Backend_API SHALL respond with HTTP 401.
4. WHEN a JWT is valid, THE Backend_API SHALL look up the User_Record by the oid claim or, when no match exists, by the email claim.
5. IF no User_Record matches the JWT identity, THEN THE Backend_API SHALL respond with HTTP 403.
6. THE Backend_API SHALL derive tenant_id solely from the User_Record and SHALL ignore the Entra tid claim for tenant identification.
7. THE Backend_API SHALL perform the User_Record lookup on every authenticated request.

### Requirement 9: Tenant Isolation

**User Story:** As a tenant owner, I want my data invisible to other tenants, so that customer information stays private.

#### Acceptance Criteria

1. THE Backend_API SHALL store a tenant_id on every document in the tenants, users, services, bookings, and availability collections, where the tenants document uses its own identifier as tenant_id.
2. THE Tenant_Middleware SHALL apply the Admin_User's tenant_id as a filter to every read, update, and delete query on authenticated routes.
3. THE Tenant_Middleware SHALL set the tenant_id on every document created on authenticated routes.
4. IF an authenticated request references a document belonging to a different tenant_id, THEN THE Backend_API SHALL respond with HTTP 404.
5. IF a request body or query parameter contains a tenant_id value, THEN THE Backend_API SHALL ignore that value on authenticated routes.
6. WHEN a public route is called, THE Backend_API SHALL resolve tenant_id from the Tenant_Slug and apply it to every query.

### Requirement 10: Admin Service Management

**User Story:** As an Admin_User, I want to create, edit, and deactivate services, so that I control what customers can book.

#### Acceptance Criteria

1. WHEN an Admin_User submits a new Service, THE Backend_API SHALL create the Service with the Admin_User's tenant_id.
2. THE Backend_API SHALL accept for a Service: name, description, image_url, one or more Duration_Options, buffer_minutes, price, Booking_Type, Session_Type, meeting link or location, Payment_URL, and an optional provider_id.
3. IF a Service has no Duration_Option or contains a duration outside 15, 30, 45, and 60, THEN THE Backend_API SHALL reject the request with HTTP 422.
4. IF price is negative or buffer_minutes is negative, THEN THE Backend_API SHALL reject the request with HTTP 422.
5. WHEN price is 0, THE Backend_API SHALL accept Booking_Type free only.
6. WHERE Booking_Type is prepay, THE Backend_API SHALL require a Payment_URL that is a valid https URL.
7. WHERE Session_Type is online, THE Backend_API SHALL require a meeting link.
8. WHERE Session_Type is in_person, THE Backend_API SHALL require a location.
9. WHERE a provider_id is supplied, THE Backend_API SHALL require that the Provider belongs to the same tenant_id.
10. WHEN an Admin_User deactivates a Service, THE Backend_API SHALL set the Service active flag to false and retain existing Bookings.
11. THE Frontend_App SHALL provide a Service form with a multi-select control for Duration_Options.

### Requirement 11: Admin Provider Management

**User Story:** As an Admin_User, I want to manage basic providers, so that I can attach them to services.

#### Acceptance Criteria

1. WHEN an Admin_User submits a Provider with a name and an optional image_url, THE Backend_API SHALL create the Provider with the Admin_User's tenant_id.
2. THE Backend_API SHALL allow an Admin_User to edit and delete Providers of the Admin_User's tenant.
3. IF an Admin_User deletes a Provider that is referenced by a Service, THEN THE Backend_API SHALL respond with HTTP 409.
4. IF the Provider name is empty, THEN THE Backend_API SHALL respond with HTTP 422.

### Requirement 12: Admin Availability Management

**User Story:** As an Admin_User, I want to set weekly hours and block dates or times, so that customers only book when I am available.

#### Acceptance Criteria

1. THE Backend_API SHALL allow an Admin_User to set Weekly_Hours on a Service or on a Provider.
2. THE Backend_API SHALL interpret Weekly_Hours start and end times in Tenant_Timezone.
3. IF a Weekly_Hours window has an end time earlier than or equal to its start time, THEN THE Backend_API SHALL respond with HTTP 422.
4. WHEN an Admin_User creates a Blocked_Period with a date, start_time, and end_time for a Service or Provider, THE Backend_API SHALL store an Availability_Entry of type blocked with the Admin_User's tenant_id.
5. WHEN an Admin_User deletes a Blocked_Period, THE Backend_API SHALL remove the Availability_Entry and restore the affected Slots.
6. THE Frontend_App SHALL provide an admin screen for editing Weekly_Hours and managing Blocked_Periods.

### Requirement 13: Admin Booking Management

**User Story:** As an Admin_User, I want to see and cancel bookings, so that I can manage my schedule.

#### Acceptance Criteria

1. WHEN an Admin_User opens the bookings view, THE Backend_API SHALL return the Bookings of the Admin_User's tenant_id.
2. THE Frontend_App SHALL display in the bookings table the service name, customer name, customer email, customer phone, start time in Tenant_Timezone, and Booking_Status.
3. WHEN an Admin_User cancels a Booking, THE Backend_API SHALL set the Booking_Status to cancelled.
4. WHEN a Booking is cancelled, THE Backend_API SHALL make the freed time, including its Buffer, available as Slots.
5. IF an Admin_User cancels a Booking that is already cancelled, THEN THE Backend_API SHALL respond with HTTP 409.
6. WHERE the Admin_User applies a Booking_Status filter, THE Backend_API SHALL return only Bookings with that Booking_Status.

### Requirement 14: Tenant Timezone

**User Story:** As a tenant, I want all times handled in my local timezone, so that customers and staff see consistent times.

#### Acceptance Criteria

1. THE Backend_API SHALL store exactly one IANA timezone on each Tenant document.
2. IF a Tenant is saved with a timezone that is not a valid IANA identifier, THEN THE Backend_API SHALL reject the change.
3. THE Backend_API SHALL store all Booking datetimes in UTC.
4. THE Frontend_App SHALL display all customer-facing and admin-facing times in Tenant_Timezone.

### Requirement 15: Data Model and Persistence

**User Story:** As a developer, I want a defined set of collections, so that the data is consistent across the application.

#### Acceptance Criteria

1. THE Backend_API SHALL persist data in Azure Cosmos DB through the MongoDB API using the collections tenants, users, services, bookings, and availability.
2. THE Backend_API SHALL store on each Booking the fields tenant_id, service_id, customer_name, customer_email, customer_phone, start_datetime, end_datetime, status, payment_url, and created_at.
3. THE Backend_API SHALL store on each Availability_Entry the fields tenant_id, provider_id or service_id, date, start_time, end_time, and type.
4. THE Backend_API SHALL store images as image_url string values only and provide no file upload endpoint.
5. THE Backend_API SHALL set Booking created_at to the UTC time of creation.

### Requirement 16: Deployment and Interface

**User Story:** As an operator, I want the system deployable on Azure, so that it runs on a single domain.

#### Acceptance Criteria

1. THE Booking_System SHALL serve the Frontend_App from Azure Static Web Apps and the Backend_API from Azure App Service under the domain booking.onekarma.ai.
2. THE Backend_API SHALL read secrets and connection strings from environment configuration.
3. THE Backend_API SHALL restrict cross-origin requests to the origin of the Frontend_App.
4. WHEN the Backend_API receives a public booking request, THE Backend_API SHALL apply a rate limit per client IP address.
5. THE Frontend_App SHALL render without horizontal scrolling on viewports of 360 pixels width and wider.
