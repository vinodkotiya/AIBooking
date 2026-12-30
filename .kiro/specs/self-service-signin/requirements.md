# Requirements Document

## Introduction

This feature adds self-service sign-in and automatic onboarding to the multi-tenant booking application deployed at https://booking.onekarma.ai. Visitors sign in through Microsoft Entra External ID (CIAM) using an email one-time passcode, with any email address accepted, including Gmail. On first sign-in the system creates a tenant and an admin user automatically. Signed-in users manage their name and timezone on a profile page and see their public booking link. Public booking pages and existing admin endpoints continue to work unchanged.

Out of scope: billing, multiple users per tenant, invitations, Google federation, and slug editing.

## Glossary

- **Booking_App**: The complete system consisting of the Frontend and the Backend.
- **Frontend**: The React, Vite, TypeScript single-page application that uses MSAL.
- **Backend**: The FastAPI service that stores data in Cosmos NoSQL.
- **External_ID**: The Microsoft Entra External ID (CIAM) tenant that authenticates users.
- **User_Flow**: The External_ID sign-up and sign-in user flow configured for email one-time passcode only.
- **Access_Token**: A JWT issued by External_ID for the `access_as_user` API scope.
- **Token_Validator**: The Backend component that validates Access_Tokens.
- **Identity**: The authenticated principal extracted from a valid Access_Token, containing the `oid` claim, the email, and the display name.
- **Email_Claim**: The email address in the Access_Token, read from the `email` claim or, when absent, from the first entry of the `emails` claim.
- **Tenant**: A business account holding a name, slug, timezone, and booking configuration.
- **Slug**: The URL-safe identifier of a Tenant used in its public booking link.
- **Reserved_Slug**: A Slug that conflicts with an application route or system name (for example `admin`, `api`, `login`).
- **Admin_User**: A user record linked to exactly one Tenant with the role `admin`.
- **Onboarding_Service**: The Backend component that implements `POST /api/onboarding`.
- **Provisioning**: The existing Backend functions `create_tenant` and `create_user` and the registry claim records.
- **Registry_Claim**: A Cosmos record reserving a unique value (Slug or user identity) to prevent duplicates.
- **Landing_Page**: The public Frontend page at `/`.
- **Profile_Page**: The Frontend page at `/admin/profile`.
- **Admin_Nav**: The navigation bar of the Frontend admin area.
- **Setup_Guide**: The documentation that lists manual configuration steps (extending `docs/DEPLOYMENT.md`).

## Requirements

### Requirement 1: Sign-in entry points on the Landing Page

**User Story:** As a visitor, I want working Sign in and Get started buttons, so that I can begin using the booking app.

#### Acceptance Criteria

1. THE Landing_Page SHALL display a Sign in button and a Get started button that replace the placeholder buttons.
2. WHEN a visitor activates the Sign in button, THE Frontend SHALL start an MSAL login redirect against External_ID using the User_Flow.
3. WHEN a visitor activates the Get started button, THE Frontend SHALL start an MSAL login redirect against External_ID using the User_Flow.
4. WHEN a visitor without an External_ID account completes the User_Flow, THE External_ID SHALL create the account within the same User_Flow.
5. WHEN an authenticated visitor loads the Landing_Page, THE Frontend SHALL navigate the visitor to `/admin`.
6. IF the MSAL login fails or the visitor cancels it, THEN THE Frontend SHALL display an error message on the Landing_Page and keep the Sign in and Get started buttons enabled.

### Requirement 2: Email one-time passcode authentication

**User Story:** As a visitor with any email address, I want to sign in with a one-time passcode, so that I do not need to create a password or use a Microsoft account.

#### Acceptance Criteria

1. THE User_Flow SHALL authenticate users by email one-time passcode only.
2. THE User_Flow SHALL accept any valid email address, including addresses at gmail.com.
3. THE Setup_Guide SHALL state that password and social identity providers are not enabled in the User_Flow.

### Requirement 3: Access token validation

**User Story:** As the operator, I want the Backend to validate External_ID tokens, so that only authenticated users reach protected endpoints.

#### Acceptance Criteria

1. THE Token_Validator SHALL read the issuer, the JWKS URL, and the audience from Backend configuration settings.
2. WHEN a request carries a bearer token, THE Token_Validator SHALL verify the token signature against the configured JWKS, the issuer, the audience, and the expiry time.
3. WHEN a token is valid, THE Token_Validator SHALL produce an Identity containing the `oid` claim, the Email_Claim, and the display name when present.
4. WHERE the token contains the `email` claim, THE Token_Validator SHALL use the `email` claim as the Email_Claim.
5. WHERE the token lacks the `email` claim and contains the `emails` claim, THE Token_Validator SHALL use the first entry of the `emails` claim as the Email_Claim.
6. IF the token is missing, malformed, expired, or fails signature, issuer, or audience verification, THEN THE Backend SHALL respond with HTTP status 401.
7. IF the token lacks the `oid` claim, THEN THE Backend SHALL respond with HTTP status 401.
8. IF the token contains neither the `email` claim nor a non-empty `emails` claim, THEN THE Backend SHALL respond with HTTP status 401.

### Requirement 4: Authenticated but unprovisioned identity

**User Story:** As a developer, I want a dependency that accepts valid identities without a tenant, so that onboarding and the current-user endpoint can serve first-time users.

#### Acceptance Criteria

1. THE Backend SHALL provide an authentication dependency that returns the Identity for a valid Access_Token without requiring an existing Admin_User or Tenant.
2. THE Backend SHALL keep the existing admin authentication dependency requiring a provisioned Admin_User and Tenant.
3. IF a request to an existing admin endpoint carries a valid Access_Token for an Identity without an Admin_User, THEN THE Backend SHALL respond with HTTP status 403.

### Requirement 5: Current user endpoint

**User Story:** As the Frontend, I want to ask who is signed in and which tenant they own, so that I can decide whether onboarding is needed.

#### Acceptance Criteria

1. WHEN an authenticated request is sent to `GET /api/me` and the Identity has an Admin_User, THE Backend SHALL respond with HTTP status 200 containing the user (identifier, email, display name, role) and the Tenant (identifier, name, slug, timezone).
2. WHEN an authenticated request is sent to `GET /api/me` and the Identity has no Admin_User, THE Backend SHALL respond with HTTP status 200 containing the Identity email and a tenant value of null.
3. IF a request to `GET /api/me` lacks a valid Access_Token, THEN THE Backend SHALL respond with HTTP status 401.

### Requirement 6: Automatic tenant creation on first sign-in

**User Story:** As a new user, I want my business account created automatically when I first sign in, so that I can start using the app without a setup form.

#### Acceptance Criteria

1. WHEN the Frontend receives a `GET /api/me` response with a tenant value of null, THE Frontend SHALL call `POST /api/onboarding` automatically, sending the browser timezone as an IANA timezone identifier.
2. WHEN `POST /api/onboarding` succeeds, THE Frontend SHALL load the admin area for the new Tenant without further user input.
3. WHEN an Identity without an Admin_User calls `POST /api/onboarding`, THE Onboarding_Service SHALL create one Tenant and one Admin_User with the role `admin` linked to the Identity `oid`, using Provisioning.
4. WHEN the display name is present, THE Onboarding_Service SHALL set the Tenant business name to the display name.
5. WHEN the display name is absent, THE Onboarding_Service SHALL set the Tenant business name to the part of the Email_Claim before the `@` character.
6. THE Onboarding_Service SHALL set the Tenant timezone to the timezone submitted by the Frontend.
7. IF the submitted timezone is missing or is not a valid IANA timezone identifier, THEN THE Onboarding_Service SHALL set the Tenant timezone to `UTC`.
8. THE Onboarding_Service SHALL apply the default Tenant configuration used by existing Provisioning for all other Tenant settings.
9. WHEN the Onboarding_Service creates a Tenant, THE Onboarding_Service SHALL respond with HTTP status 201 containing the user and the Tenant.
10. IF the Onboarding_Service fails to create the Tenant, THEN THE Frontend SHALL display an error message with a Retry button that calls `POST /api/onboarding` again.

### Requirement 7: Idempotent onboarding

**User Story:** As a user, I want repeated or concurrent onboarding requests to be safe, so that I never end up with duplicate tenants.

#### Acceptance Criteria

1. WHEN an Identity that already has an Admin_User calls `POST /api/onboarding`, THE Onboarding_Service SHALL respond with HTTP status 200 containing the existing user and Tenant and SHALL create no new records.
2. WHEN two `POST /api/onboarding` requests for the same `oid` run concurrently, THE Onboarding_Service SHALL result in exactly one Tenant and one Admin_User for that `oid`.
3. THE Onboarding_Service SHALL ensure that one Admin_User belongs to exactly one Tenant.

### Requirement 8: Slug generation

**User Story:** As a new user, I want a clean public booking link generated for me, so that clients can reach my booking page.

#### Acceptance Criteria

1. WHEN the Onboarding_Service creates a Tenant, THE Onboarding_Service SHALL generate the Slug from the Tenant business name by converting to lowercase ASCII letters, digits, and hyphens.
2. IF the generated Slug is empty after normalization, THEN THE Onboarding_Service SHALL use the Slug base `business`.
3. IF the generated Slug equals a Reserved_Slug, THEN THE Onboarding_Service SHALL append a numeric suffix so that the final Slug is not a Reserved_Slug.
4. IF the generated Slug is already claimed by another Tenant, THEN THE Onboarding_Service SHALL append a numeric suffix starting at 2 and increment the suffix until an unclaimed Slug is found.
5. WHEN the Onboarding_Service creates a Tenant, THE Onboarding_Service SHALL create the Slug Registry_Claim as part of Provisioning.
6. THE Backend SHALL reject any attempt to change the Slug of an existing Tenant.

### Requirement 9: Failure cleanup

**User Story:** As the operator, I want failed onboarding to leave no partial data, so that the user can retry cleanly.

#### Acceptance Criteria

1. IF any step of Tenant creation fails, THEN THE Onboarding_Service SHALL delete every Tenant record, user record, and Registry_Claim created during that request.
2. IF Tenant creation fails, THEN THE Onboarding_Service SHALL respond with HTTP status 500 and an error body that omits internal exception details.
3. WHEN onboarding is retried after a failure, THE Onboarding_Service SHALL create the Tenant using the same rules as a first attempt.

### Requirement 10: Onboarding rate limiting

**User Story:** As the operator, I want onboarding rate limited, so that abusive clients cannot create tenants in bulk.

#### Acceptance Criteria

1. THE Onboarding_Service SHALL limit `POST /api/onboarding` to a configurable maximum number of requests per Identity `oid` within a configurable time window.
2. IF a client exceeds the onboarding limit, THEN THE Backend SHALL respond with HTTP status 429 and a `Retry-After` header stating the remaining seconds in the window.
3. THE Backend SHALL provide default onboarding limits of 5 requests per 60 seconds per `oid`.

### Requirement 11: Profile page

**User Story:** As an admin, I want a profile page, so that I can update my business name and timezone and find my booking link.

#### Acceptance Criteria

1. THE Frontend SHALL serve the Profile_Page at `/admin/profile` for signed-in Admin_Users.
2. THE Profile_Page SHALL display the Tenant name and timezone in editable fields.
3. THE Profile_Page SHALL display the public booking link of the Tenant, `https://booking.onekarma.ai/book/{slug}`, as read-only text.
4. WHEN the admin saves valid values, THE Frontend SHALL send `PUT /api/admin/tenant` and display a success confirmation.
5. THE Backend SHALL accept a `name` field in `PUT /api/admin/tenant` in addition to the fields it accepts today.
6. IF the submitted name is empty or longer than 100 characters, THEN THE Backend SHALL respond with HTTP status 422 and leave the Tenant unchanged.
7. IF the submitted timezone is not a valid IANA timezone identifier, THEN THE Backend SHALL respond with HTTP status 422 and leave the Tenant unchanged.
8. IF `PUT /api/admin/tenant` fails, THEN THE Profile_Page SHALL display an error message and keep the entered values.
9. THE Admin_Nav SHALL contain a link to the Profile_Page.

### Requirement 12: Sign out

**User Story:** As a signed-in user, I want to sign out, so that I can end my session on a shared device.

#### Acceptance Criteria

1. THE Admin_Nav SHALL display a Sign out button.
2. WHEN the user activates the Sign out button, THE Frontend SHALL end the MSAL session and navigate to the Landing_Page.

### Requirement 13: Route protection

**User Story:** As the operator, I want admin routes available only to signed-in users, so that anonymous visitors cannot see admin screens.

#### Acceptance Criteria

1. WHEN an unauthenticated visitor requests any path under `/admin`, THE Frontend SHALL start the MSAL login redirect.
2. WHILE onboarding is in progress, THE Frontend SHALL display a loading indicator in place of admin content.
3. WHEN the Frontend sends an API request for an authenticated route, THE Frontend SHALL attach a bearer Access_Token for the `access_as_user` scope.
4. IF the Backend responds with HTTP status 401 to an authenticated request, THEN THE Frontend SHALL acquire a new token and retry the request once, and when the retry also returns 401 THE Frontend SHALL sign the user out.

### Requirement 14: Backward compatibility

**User Story:** As an existing customer and client, I want current booking pages and admin features to keep working, so that the new sign-in causes no disruption.

#### Acceptance Criteria

1. THE Booking_App SHALL serve all public booking pages and public booking endpoints without requiring authentication and with unchanged request and response formats.
2. WHEN an Admin_User with an existing Tenant calls an existing admin endpoint with a valid Access_Token, THE Backend SHALL respond with the same behavior as before this feature.
3. WHEN an existing Admin_User signs in, THE Booking_App SHALL load the admin area without creating a new Tenant.

### Requirement 15: Configuration and manual setup documentation

**User Story:** As the operator, I want a complete setup checklist, so that I can configure External_ID and redeploy successfully.

#### Acceptance Criteria

1. THE Setup_Guide SHALL list the creation of an External_ID tenant.
2. THE Setup_Guide SHALL list the creation of a single-page application registration with the redirect URIs `https://booking.onekarma.ai`, `https://booking.onekarma.ai/admin`, and `http://localhost:5173`.
3. THE Setup_Guide SHALL list the exposure of an API scope named `access_as_user` and the granting of that scope to the SPA registration.
4. THE Setup_Guide SHALL list the creation of a sign-up and sign-in user flow with email one-time passcode and the association of the SPA registration with that flow.
5. THE Setup_Guide SHALL list the GitHub repository variables required by the Frontend build (External_ID authority, client identifier, and API scope).
6. THE Setup_Guide SHALL list the Azure App Service settings required by the Backend (issuer, JWKS URL, audience, and onboarding rate limit values).
7. THE Setup_Guide SHALL list a redeploy of the Frontend and Backend after configuration.
8. THE Backend SHALL document each new configuration setting with its default value in `backend/.env.example`.
