# Requirements Document

## Introduction

This feature moves the multi-tenant booking app (spec `multi-tenant-booking-mvp`) from MongoDB (Motor/mongomock) to Azure Cosmos DB for NoSQL, adds a Calendly-style public landing page, and provides Azure deployment automation (Bicep/az CLI, GitHub Actions) with the custom domain `booking.onekarma.ai`. All existing booking behavior must be preserved.

Assumptions:
- The Azure subscription and region are chosen at deploy time.
- The user adds the DNS records output by the deployment manually.
- A GitHub repository is required for CI/CD.

Out of scope: SSO/Entra setup, password authentication, payments, and tenant self-service signup that creates data.

## Glossary

- **Booking_API**: The Python backend service (FastAPI) running on Azure App Service Linux.
- **Frontend**: The single-page web application hosted on Azure Static Web Apps.
- **Landing_Page**: The Frontend page rendered at `/` when the query parameter `t` is absent.
- **Cosmos_Account**: The Azure Cosmos DB for NoSQL (Core API) account used by the Booking_API.
- **Repository**: The data-access interface used by the Booking_API for all persistence operations.
- **Cosmos_Repository**: The Repository implementation using the async `azure-cosmos` SDK.
- **Fake_Container**: An in-memory test implementation of a Cosmos container.
- **Claim_Document**: A document with a deterministic id derived from resource and slot, used to guarantee exclusive reservation of a slot.
- **Resource**: A provider or service whose time slot can be booked.
- **Slot**: A bookable start time for a Resource.
- **Tenant**: An organization with its own isolated booking data, identified by `tenant_id` and `tenant_slug`.
- **Provider**: A bookable person stored in the services container with `kind="provider"`.
- **Infra_Template**: The Bicep templates and az CLI scripts that provision Azure resources.
- **CI_Workflow**: The GitHub Actions workflows that build and deploy Booking_API and Frontend on push.
- **Custom_Domain**: `booking.onekarma.ai`.
- **DNS_Records**: The DNS records (CNAME and TXT validation) the user must create for the Custom_Domain.

## Requirements

### Requirement 1: Cosmos DB NoSQL Persistence

**User Story:** As a platform operator, I want data stored in Cosmos DB NoSQL, so that the app runs on a managed Azure database.

#### Acceptance Criteria

1. THE Cosmos_Repository SHALL persist all application data in the Cosmos_Account using the async `azure-cosmos` SDK.
2. THE Cosmos_Repository SHALL use `/tenant_id` as the partition key for every container.
3. THE Cosmos_Repository SHALL enforce a unique key on `tenant_slug` for tenants.
4. THE Cosmos_Repository SHALL enforce unique keys on `oid` and on `email` for users.
5. THE Cosmos_Repository SHALL store providers in the services container with `kind="provider"`.
6. THE Booking_API SHALL contain no dependency on Motor or mongomock.
7. WHEN a query targets tenant data, THE Cosmos_Repository SHALL scope the query to the partition of the requesting Tenant's `tenant_id`.
8. THE Booking_API SHALL read the Cosmos_Account endpoint, key or identity settings, and database name from environment variables.

### Requirement 2: Race-Free Slot Booking

**User Story:** As a customer, I want a slot to be bookable by only one person, so that double-booking never occurs.

#### Acceptance Criteria

1. WHEN a booking is requested, THE Booking_API SHALL create a Claim_Document with a deterministic id derived from the Resource and Slot before writing the booking document.
2. IF the Claim_Document id already exists, THEN THE Booking_API SHALL reject the request with HTTP status 409 and create no booking document.
3. WHEN the Claim_Document is created, THE Booking_API SHALL write the booking document.
4. IF writing the booking document fails after the Claim_Document is created, THEN THE Booking_API SHALL delete the Claim_Document.
5. WHEN a booking is cancelled, THE Booking_API SHALL delete the corresponding Claim_Document.
6. WHEN a booking is cancelled, THE Booking_API SHALL update the booking document using an ETag conditional replace.
7. IF the ETag condition fails during cancellation, THEN THE Booking_API SHALL return HTTP status 409 and leave the Claim_Document in place.
8. WHEN two concurrent requests target the same Resource and Slot, THE Booking_API SHALL confirm exactly one booking.

### Requirement 3: Fake Cosmos Container for Tests

**User Story:** As a developer, I want a fake Cosmos container for tests, so that tests run without Azure and behave like Cosmos.

#### Acceptance Criteria

1. THE Fake_Container SHALL implement the same interface as the Cosmos container operations used by the Cosmos_Repository.
2. IF an item is created with an id that already exists in the same partition, THEN THE Fake_Container SHALL raise a conflict error equivalent to HTTP 409.
3. IF an ETag-conditional replace or delete supplies a stale ETag, THEN THE Fake_Container SHALL raise a precondition-failed error equivalent to HTTP 412.
4. THE Fake_Container SHALL restrict reads and queries to the supplied partition key value.
5. THE Fake_Container SHALL enforce configured unique keys within a partition scope.
6. THE Repository interface SHALL remain unchanged for callers when switching between Cosmos_Repository and Fake_Container.
7. WHEN the existing backend test suite runs against the Fake_Container, THE Booking_API SHALL pass all tests that passed before the migration.

### Requirement 4: Landing Page

**User Story:** As a visitor, I want a clear landing page, so that I understand the product and can reach booking pages.

#### Acceptance Criteria

1. WHEN a visitor opens `/` without the query parameter `t`, THE Frontend SHALL display the Landing_Page.
2. THE Landing_Page SHALL display a Calendly-style layout with a headline, product description, and Sign up and Sign in buttons.
3. WHEN a visitor activates the Sign up or Sign in button, THE Frontend SHALL display a placeholder message and create no data and perform no authentication.
4. THE Landing_Page SHALL state that the service is free.
5. THE Landing_Page SHALL omit pricing and payment content.
6. WHEN a visitor opens `/?t=<tenant_slug>`, THE Frontend SHALL display the booking page for that Tenant as before.
7. WHEN a visitor opens `/book/:slug`, THE Frontend SHALL display the booking page for that Tenant as before.
8. WHEN a visitor opens `/admin`, THE Frontend SHALL require MSAL sign-in as before.

### Requirement 5: Azure Provisioning

**User Story:** As a platform operator, I want repeatable Azure provisioning, so that I can create the environment from code.

#### Acceptance Criteria

1. THE Infra_Template SHALL provision a Cosmos_Account, a database, and containers with partition key `/tenant_id` and the unique keys defined in Requirement 1.
2. THE Infra_Template SHALL provision an App Service Linux plan and web app configured for the Python runtime to host the Booking_API.
3. THE Infra_Template SHALL provision an Azure Static Web Apps resource to host the Frontend.
4. THE Infra_Template SHALL accept subscription, resource group, and region as deploy-time parameters.
5. THE Infra_Template SHALL set Booking_API application settings from template parameters and resource outputs, and contain no secrets in source files.
6. THE Infra_Template SHALL configure CORS on the Booking_API to allow the Static Web Apps hostname and the Custom_Domain.
7. THE Infra_Template SHALL be deployable through the `az` CLI with documented commands.

### Requirement 6: Custom Domain

**User Story:** As a platform operator, I want the app served at booking.onekarma.ai, so that users reach it on our domain.

#### Acceptance Criteria

1. THE Infra_Template SHALL bind the Custom_Domain to the Frontend with an Azure-managed certificate.
2. WHEN deployment completes, THE Infra_Template SHALL output the DNS_Records required for the Custom_Domain.
3. THE deployment documentation SHALL instruct the user to create the DNS_Records manually at the DNS provider.
4. IF the DNS_Records are not yet resolvable, THEN THE deployment documentation SHALL describe how to re-run the domain binding step after the DNS_Records are created.

### Requirement 7: Push-to-Deploy

**User Story:** As a developer, I want push-to-deploy, so that merged changes reach Azure automatically.

#### Acceptance Criteria

1. WHEN a commit is pushed to the `main` branch, THE CI_Workflow SHALL build and deploy the Booking_API to App Service.
2. WHEN a commit is pushed to the `main` branch, THE CI_Workflow SHALL build and deploy the Frontend to Static Web Apps.
3. THE CI_Workflow SHALL pass the Booking_API base URL to the Frontend build as a build-time environment variable.
4. THE CI_Workflow SHALL read deployment credentials from GitHub secrets.
5. IF the backend tests fail, THEN THE CI_Workflow SHALL skip the deployment.

### Requirement 8: Behavior Preservation

**User Story:** As a product owner, I want existing behavior preserved, so that the migration does not regress the app.

#### Acceptance Criteria

1. THE Booking_API SHALL retain all endpoints, request schemas, response schemas, and status codes defined by spec `multi-tenant-booking-mvp`.
2. THE Booking_API SHALL retain tenant isolation so that a request for one Tenant returns no data of another Tenant.
3. THE Booking_API SHALL retain the existing authentication and authorization behavior for admin endpoints.
