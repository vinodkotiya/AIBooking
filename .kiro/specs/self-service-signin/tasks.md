# Implementation Plan: Self-Service Sign-in

## Overview

Backend (Python, FastAPI) gains configurable token validation, an `Identity` model, `GET /api/me`, `POST /api/onboarding`, a per-`oid` rate limiter and a `name` field on `PUT /api/admin/tenant`. Frontend (TypeScript, React, MSAL) gains working sign-in buttons, an `AdminBootstrap` gate, a profile page and a 401 retry-once client. The workflow, Bicep, deploy scripts and `docs/DEPLOYMENT.md` are extended, and the plan ends with explicit manual and confirm steps for External ID setup and go-live.

Property tests use Hypothesis (backend) and fast-check (frontend). The workflow test lives at `backend/tests/test_workflow.py` and the Bicep consistency test at `backend/tests/test_bicep_consistency.py`.

## Tasks

- [x] 1. Backend configuration and token validator
  - [x] 1.1 Add auth and onboarding settings and make the validator configurable
    - In `backend/app/config.py` add `auth_issuers`, `auth_jwks_url`, `auth_audiences`, `onboarding_rate_limit` (5), `onboarding_rate_window_seconds` (60) and the `issuer_list` / `audience_list` properties
    - Relax `JwtValidator.__init__` to accept either both Entra IDs or all of jwks_uri, issuers and audiences; add `build_validator(settings)` used by `get_validator()`
    - Document `AUTH_ISSUERS`, `AUTH_JWKS_URL`, `AUTH_AUDIENCES`, `ONBOARDING_RATE_LIMIT`, `ONBOARDING_RATE_WINDOW_SECONDS` with defaults in `backend/.env.example`
    - With only `ENTRA_*` set, behavior must equal today's
    - _Requirements: 3.1, 10.3, 14.2, 15.8_

  - [x]* 1.2 Write property test for token verification
    - File: `backend/tests/test_property_token_validation.py` (locally generated RSA key)
    - **Property 1: Token verification accepts exactly the valid tokens**
    - **Validates: Requirements 3.1, 3.2, 3.6**

- [x] 2. Identity extraction and authentication dependencies
  - [x] 2.1 Implement `Identity`, `identity_from_claims`, `get_current_identity`, and split `get_current_admin`
    - Create `backend/app/auth/identity.py` (`Identity`, `IdentityError`, `identity_from_claims` with `email` then `emails[0]` then `preferred_username` containing `@`)
    - In `backend/app/auth/dependencies.py` add `get_current_identity` (401 on any failure, no detail), `find_user_for_identity` (oid then email), and rebuild `get_current_admin` on top of them (403 when no user)
    - _Requirements: 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 4.1, 4.2, 4.3, 14.2_

  - [x]* 2.2 Write property test for identity claim extraction
    - File: `backend/tests/test_property_identity.py`
    - **Property 2: Identity claim extraction**
    - **Validates: Requirements 3.3, 3.4, 3.5, 3.7, 3.8**

- [x] 3. Tenant onboarding
  - [x] 3.1 Implement slug, name and timezone helpers
    - In `backend/app/tenancy/onboarding.py` add `RESERVED_SLUGS`, `slugify`, `slug_candidates`, `derive_tenant_name`, `resolve_timezone`
    - _Requirements: 6.4, 6.5, 6.6, 6.7, 8.1, 8.2, 8.3, 8.4_

  - [x]* 3.2 Write property test for slug normalization
    - File: `backend/tests/test_property_slugify.py`
    - **Property 3: Slug normalization always yields a valid slug**
    - **Validates: Requirements 8.1, 8.2**

  - [x]* 3.3 Write property test for slug selection
    - File: `backend/tests/test_property_slug_candidates.py`
    - **Property 4: Slug selection avoids reserved and taken slugs**
    - **Validates: Requirements 8.3, 8.4**

  - [x]* 3.4 Write property test for name and timezone derivation
    - File: `backend/tests/test_property_tenant_derivation.py`
    - **Property 5: Tenant name and timezone derivation**
    - **Validates: Requirements 6.4, 6.5, 6.6, 6.7**

  - [x] 3.5 Implement the `onboard` service
    - In `backend/app/tenancy/onboarding.py` add `OnboardingResult`, `OnboardingFailed`, `EmailInUse`, `onboard`, `_create_tenant_with_slug`, `_compensate_user`, `_await_winner`
    - User-first order via `create_user`, then slug loop via `create_tenant` built through the `Tenant` model defaults; cleanup swallows its own errors
    - _Requirements: 6.3, 6.8, 6.9, 7.1, 7.2, 7.3, 8.5, 9.1, 9.3_

  - [x]* 3.6 Create in-memory fake registry, tenant and user stores with failure injection
    - File: `backend/tests/fakes_onboarding.py`, mimicking Cosmos `create_item` conflict semantics and supporting an injected failure at a chosen step
    - _Requirements: 7.2, 9.1_

  - [x]* 3.7 Write property test for first onboarding
    - File: `backend/tests/test_property_onboarding_create.py`
    - **Property 6: First onboarding creates exactly one linked tenant and user**
    - **Validates: Requirements 6.3, 6.8, 6.9, 7.3, 8.5**

  - [x]* 3.8 Write property test for idempotent onboarding
    - File: `backend/tests/test_property_onboarding_idempotent.py`
    - **Property 7: Onboarding is idempotent**
    - **Validates: Requirements 7.1, 14.3**

  - [x]* 3.9 Write property test for concurrent onboarding
    - File: `backend/tests/test_property_onboarding_concurrent.py`
    - **Property 8: Concurrent onboarding for one oid creates one tenant**
    - **Validates: Requirements 7.2, 7.3**

  - [x]* 3.10 Write property test for failure cleanup and retry
    - File: `backend/tests/test_property_onboarding_failure.py`
    - **Property 9: Failed onboarding leaves nothing behind and can be retried**
    - **Validates: Requirements 9.1, 9.2, 9.3**

- [x] 4. Rate limiting and API routes
  - [x] 4.1 Add the per-`oid` rate limit dependency
    - In `backend/app/ratelimit.py` add `make_identity_rate_limit_dependency` and `get_onboarding_limiter()` built from settings; 429 with `Retry-After` of at least 1
    - _Requirements: 10.1, 10.2, 10.3_

  - [x]* 4.2 Write property test for the rate limiter
    - File: `backend/tests/test_property_onboarding_ratelimit.py` (fake clock)
    - **Property 10: Rate limiter bounds requests per oid**
    - **Validates: Requirements 10.1, 10.2, 10.3**

  - [x] 4.3 Add `GET /api/me` and `POST /api/onboarding` routers
    - Create `backend/app/routers/me.py` and `backend/app/routers/onboarding.py`
    - `OnboardingIn.timezone` is `str | None` with no strict validation; 201 on create, 200 on existing, 409 `EmailInUse`, 500 body `Onboarding failed` with details only in logs
    - Routers are auto-discovered; do not edit `main.py`
    - _Requirements: 5.1, 5.2, 5.3, 6.9, 7.1, 9.2, 10.2_

  - [x] 4.4 Add `name` to `PUT /api/admin/tenant`
    - In `backend/app/routers/admin_tenant.py` make `TenantUpdateIn` accept optional `name` (1 to 100 chars after strip) and `timezone`, require at least one, write only present fields, never change `tenant_slug`
    - _Requirements: 8.6, 11.5, 11.6, 11.7, 14.2_

  - [x]* 4.5 Write property test for tenant update validation
    - File: `backend/tests/test_property_tenant_update.py`
    - **Property 11: Tenant update validation leaves tenant unchanged on rejection**
    - **Validates: Requirements 8.6, 11.5, 11.6, 11.7**

  - [x]* 4.6 Write unit tests for new routes and settings
    - File: `backend/tests/test_signin_routes.py`: `/api/me` (provisioned, unprovisioned, 401), admin endpoint with unprovisioned identity gives 403, onboarding 201 then 200, 409, 429 with `Retry-After`, 500 body without exception text, settings defaults, `.env.example` contains every new setting
    - _Requirements: 4.3, 5.1, 5.2, 5.3, 7.1, 9.2, 10.2, 15.8_

- [x] 5. Checkpoint - Backend complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Frontend sign-in, onboarding and profile
  - [x] 6.1 Make MSAL config and the API client auth-aware
    - `frontend/src/auth/msalConfig.ts`: `VITE_ENTRA_AUTHORITY` with workforce fallback, `knownAuthorities` for `ciamlogin.com`
    - `frontend/src/api/client.ts`: `requiresAuth(path)` covering admin paths, `/me`, `/onboarding`; retry once with `getToken(true)` after a 401; sign out via `logoutRedirect` after a second 401; update the auth handler wiring so `getToken(forceRefresh)` reaches `acquireTokenSilent`
    - _Requirements: 13.3, 13.4_

  - [x]* 6.2 Write property test for the 401 retry
    - File: `frontend/src/api/client.property.test.ts` (fast-check)
    - **Property 12: Client retries a 401 exactly once, then signs out**
    - **Validates: Requirements 13.4**

  - [x] 6.3 Implement working Sign in and Get started buttons
    - `frontend/src/pages/landing/AuthButtons.tsx`: both call `loginRedirect`; failure or cancel shows an error and keeps buttons enabled
    - `LandingPage`: `<Navigate to="/admin" replace />` when authenticated; update `LandingPage.test.tsx` labels
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.6_

  - [x] 6.4 Implement `AdminBootstrap` and `useMe` context
    - Create `frontend/src/auth/AdminBootstrap.tsx`: `GET /me`, post `/onboarding` with the browser IANA timezone when tenant is null, loading indicator, error with Retry, StrictMode guard
    - Wrap `<Outlet/>` inside `RequireAdmin` in `frontend/src/App.tsx`
    - _Requirements: 6.1, 6.2, 6.10, 13.1, 13.2, 14.3_

  - [x] 6.5 Implement the profile page, route, and nav link
    - Create `frontend/src/pages/admin/ProfilePage.tsx` (name, timezone with datalist, read-only link `https://booking.onekarma.ai/book/{slug}`, success and error states, field errors)
    - Add the `profile` route in `adminRoutes.tsx`; add `Profile` to `ADMIN_NAV_LINKS` in `AdminLayout.tsx`, read the tenant name from `useMe()`, keep the Sign out button on `logoutRedirect`
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.8, 11.9, 12.1, 12.2_

  - [x]* 6.6 Write frontend unit tests
    - Files: `AuthButtons.test.tsx`, `AdminBootstrap.test.tsx`, `ProfilePage.test.tsx`, `AdminLayout.test.tsx` (MSAL mocked)
    - Cover login errors, onboarding post with the Intl timezone, Retry, link text, save success and failure, Sign out, bearer header
    - _Requirements: 1.6, 6.1, 6.10, 11.3, 11.4, 11.8, 12.2, 13.2, 13.3_

- [x] 7. Checkpoint - Frontend complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. GitHub workflow build variables
  - [x] 8.1 Pass the new variables to the frontend build
    - In `.github/workflows/deploy.yml` add `VITE_ENTRA_AUTHORITY: ${{ vars.VITE_ENTRA_AUTHORITY }}` and `VITE_ENTRA_API_SCOPE: ${{ vars.VITE_ENTRA_API_SCOPE }}` to the frontend build `env` next to the existing `VITE_ENTRA_*` entries
    - _Requirements: 15.5_

  - [x] 8.2 Update `backend/tests/test_workflow.py`
    - Assert the build step env maps both new variables from `vars.*`
    - _Requirements: 15.5_

- [x] 9. Infrastructure and deploy scripts
  - [x] 9.1 Add optional auth params to `infra/modules/appservice.bicep`
    - Params `authIssuers`, `authJwksUrl`, `authAudiences` (string, default `''`) mapped to app settings `AUTH_ISSUERS`, `AUTH_JWKS_URL`, `AUTH_AUDIENCES`
    - _Requirements: 3.1, 15.6_

  - [x] 9.2 Thread the params through `infra/main.bicep`
    - Same three params with empty defaults, passed to the appservice module
    - _Requirements: 15.6_

  - [x] 9.3 Add the values to `infra/main.bicepparam`
    - Empty defaults for `authIssuers`, `authJwksUrl`, `authAudiences`
    - _Requirements: 15.6_

  - [x] 9.4 Accept the params in `scripts/deploy.ps1`
    - Optional `-AuthIssuers`, `-AuthJwksUrl`, `-AuthAudiences`, passed to the Bicep deployment only when supplied
    - _Requirements: 15.6_

  - [x] 9.5 Accept the params in `scripts/deploy.sh`
    - Optional equivalents (flags or env vars matching the script's existing style), passed to Bicep only when supplied
    - _Requirements: 15.6_

  - [x] 9.6 Keep `backend/tests/test_bicep_consistency.py` passing
    - Run it; update it only if it enumerates app settings or params and needs the three new entries
    - _Requirements: 15.6_

- [x] 10. Setup documentation
  - [x] 10.1 Add "External ID sign-in setup" to `docs/DEPLOYMENT.md`
    - Exact portal steps: create the external tenant; app registration (SPA) with redirect URIs `https://booking.onekarma.ai`, `https://booking.onekarma.ai/admin`, `http://localhost:5173`; Expose an API with scope `access_as_user`; set `accessTokenAcceptedVersion` to 2 in the manifest; add the `email` optional claim to access tokens; add API permission and grant admin consent; create a sign-up and sign-in user flow with email one-time passcode only (no password, no social providers) and associate the app; read `issuer` and `jwks_uri` from `https://<subdomain>.ciamlogin.com/<tenant-id>/v2.0/.well-known/openid-configuration`; set GitHub variables (`VITE_ENTRA_AUTHORITY`, `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_TENANT_ID`, `VITE_ENTRA_API_SCOPE`) and App Service settings (`AUTH_ISSUERS`, `AUTH_JWKS_URL`, `AUTH_AUDIENCES`, onboarding rate limit); redeploy frontend and backend
    - _Requirements: 2.3, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7_

- [x] 11. Checkpoint - Code and docs complete
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 12. Go-live (manual and confirmation steps)
  - [x] 12.1 [MANUAL] Create the External ID tenant, app registration and user flow
    - Follow "External ID sign-in setup" in `docs/DEPLOYMENT.md`
    - Give the agent: tenant subdomain, tenant id, client id (and `issuer` / `jwks_uri` from openid-configuration)
    - _Requirements: 2.1, 2.2, 15.1, 15.2, 15.3, 15.4_

  - [x] 12.2 [CONFIRM] Set App Service settings via the deploy script
    - Using the values from 12.1, ask the user to confirm, then run `scripts/deploy.ps1` (or `deploy.sh`) with `AuthIssuers`, `AuthJwksUrl`, `AuthAudiences`
    - _Requirements: 3.1, 15.6_

  - [x] 12.3 [MANUAL] Set GitHub variables and push
    - User sets repository variables `VITE_ENTRA_AUTHORITY`, `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_TENANT_ID`, `VITE_ENTRA_API_SCOPE`, then pushes to trigger the deploy
    - _Requirements: 15.5, 15.7_

  - [~] 12.4 [CONFIRM] Verify live sign-in
    - User signs in at https://booking.onekarma.ai with a Gmail address using the one-time passcode; confirm a tenant is created and the profile page at `/admin/profile` shows the booking link `https://booking.onekarma.ai/book/{slug}`
    - _Requirements: 1.4, 2.2, 6.2, 11.3_

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Tasks 12.1 to 12.4 need the user and are not run by a coding agent
- Each task references specific requirements for traceability
- Property tests validate the 12 correctness properties; unit tests cover wiring and UI

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "6.1", "8.1", "9.1", "10.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "6.2", "6.3", "8.2", "9.2", "9.4", "9.5"] },
    { "id": 2, "tasks": ["2.2", "3.1", "4.1", "6.4", "9.3"] },
    { "id": 3, "tasks": ["3.2", "3.3", "3.4", "3.5", "3.6", "4.2", "4.4", "6.5", "9.6"] },
    { "id": 4, "tasks": ["3.7", "3.8", "3.9", "3.10", "4.3", "4.5", "6.6"] },
    { "id": 5, "tasks": ["4.6"] },
    { "id": 6, "tasks": ["12.1"] },
    { "id": 7, "tasks": ["12.2"] },
    { "id": 8, "tasks": ["12.3"] },
    { "id": 9, "tasks": ["12.4"] }
  ]
}
```
