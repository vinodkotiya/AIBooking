# Implementation Plan: deploy-and-onboarding

## Overview

Migrate the backend from MongoDB (Motor/mongomock) to Azure Cosmos DB for NoSQL behind a narrow `Container` protocol, with a `Fake_Container` for tests. Then add the landing page, Bicep infrastructure, deploy scripts and docs, and a GitHub Actions workflow. The last group of tasks performs the actual Azure deployment and custom domain binding. Steps that need user input (subscription, region, DNS records, secrets) are explicit manual/confirm tasks marked **[MANUAL]**.

Languages: Python 3.11 (backend), TypeScript/React (frontend), Bicep (infra), YAML (CI).

Existing code that is replaced: `backend/app/db.py`, `backend/app/tenancy/repository.py`, `backend/app/domain/slot_loader.py`, `backend/app/auth/dependencies.py`, all routers, `backend/tests/conftest.py`.

## Tasks

- [x] 1. Container protocol, container specs, and codec
  - [x] 1.1 Create the `app/repo` package with the Container protocol and container specs
    - Create `backend/app/repo/__init__.py`, `backend/app/repo/container.py` (the `Container` Protocol: `create_item`, `read_item`, `replace_item`, `delete_item`, `query_items`), and `backend/app/repo/specs.py` (`CONTAINER_SPECS` for the 7 containers: partition key `/tenant_id`, unique keys for `tenants` `/tenant_slug` and `users` `/oid`, `/email`)
    - Add `azure-cosmos` and `azure-identity` to `backend/requirements.txt` (keep `pymongo` for `bson.ObjectId`; Motor and mongomock are removed in task 4.5)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 3.1, 3.6_

  - [x] 1.2 Implement the codec and retarget the model round trip
    - Create `backend/app/repo/codec.py` with `to_item` / `from_item`: `_id` to `id`, ObjectId fields to hex strings, datetimes to fixed-width UTC ISO strings, Decimal to string, system fields stripped, `_etag` kept on read only
    - Change `_to_bson` / `_from_bson` in `backend/app/domain/models.py` to `_to_item` / `_from_item` delegating to the codec
    - Update `backend/tests/test_models_roundtrip.py` to use the new function names
    - _Requirements: 1.1, 8.1_

  - [x] 1.3 Write property test for codec round trip
    - File: `backend/tests/test_prop_codec.py`
    - **Property 10: Codec round trip**
    - **Validates: Requirements 1.1, 8.1**

- [x] 2. Fake_Container
  - [x] 2.1 Implement Fake_Container
    - Create `backend/tests/fakes/__init__.py` and `backend/tests/fakes/fake_container.py`
    - Per-partition storage, 409 on duplicate id or unique-key clash within a partition, `_etag` and `_ts` on every write, 412 on stale ETag for replace/delete, 404 for reads outside the supplied partition
    - Parse the restricted query grammar (`WHERE` with `= != < <= > >= IN`, `ORDER BY`, parameters); raise `NotImplementedError` for anything else; `partition_key=None` means cross-partition; return copies
    - `await asyncio.sleep(0)` before each operation, a `fail_on(op, nth, exc)` hook, and a call log of `(op, partition_key)`
    - Raise the real `azure.cosmos.exceptions` classes
    - Add a `make_fake_container(spec)` factory driven by `CONTAINER_SPECS`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 2.2 Write property test for create conflicts and ETag preconditions
    - File: `backend/tests/test_prop_fake_etag.py`
    - **Property 5: Fake_Container create conflicts and ETag preconditions**
    - **Validates: Requirements 3.2, 3.3**

  - [x] 2.3 Write property test for partition restriction
    - File: `backend/tests/test_prop_fake_partition.py`
    - **Property 6: Fake_Container partition restriction**
    - **Validates: Requirements 3.4**

  - [x] 2.4 Write property test for per-partition unique keys
    - File: `backend/tests/test_prop_fake_unique.py`
    - **Property 7: Fake_Container unique keys are per partition**
    - **Validates: Requirements 3.5**

- [x] 3. Repository, registry, and booking service
  - [x] 3.1 Rewrite TenantScopedRepository on the Container protocol
    - Rewrite `backend/app/tenancy/repository.py`: `Cond` dataclass; `get`, `list(where, order_by)`, `insert`, `update` (read, merge, ETag replace, retry 3x on 412), `delete`
    - Every call passes `partition_key=str(tenant_id)`; override caller-supplied `tenant_id`, `id`, and `kind`; `get` returns `None` on `kind` mismatch; build parameterized queries only
    - _Requirements: 1.5, 1.7, 8.2_

  - [x] 3.2 Implement the registry and tenant/user provisioning
    - Create `backend/app/repo/registry.py` (`find_tenant_by_slug`, `find_user("oid"|"email", value)`, `reindex()`; email key is the SHA-256 of the lowercased, stripped address; slug validated against `^[a-z0-9]+(-[a-z0-9]+)*$`)
    - Create `backend/app/tenancy/provisioning.py` (`create_tenant`, `create_user`) with claim-first creation and compensation, `SlugTaken` and `UserExists`
    - _Requirements: 1.3, 1.4, 8.3_

  - [x] 3.3 Implement claims and the booking service
    - Create `backend/app/repo/claims.py` (`CELL_MIN`, `claim_cells`, `claim_id`) and `backend/app/repo/booking_service.py`
    - `create_booking`: acquire claims in ascending cell order, write the booking with a pre-generated id, release on failure, raise `SlotTaken` on 409; `_acquire` reclaims orphan claims older than 60 s using the claim's ETag
    - `cancel_booking`: ETag `IfNotModified` replace, then delete claims; raise `AlreadyCancelled` on 412 or on an already cancelled booking
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_

  - [x] 3.4 Add Repositories and the get_repos dependency
    - Rewrite `backend/app/db.py`: `Repositories` (seven container handles, `scoped(name, tenant_id, kind)`), module-level holder, and `get_repos()` FastAPI dependency replacing `get_db`; remove Motor client, `create_indexes`, and `ensure_collections`
    - _Requirements: 1.1, 1.6, 3.6_

  - [x] 3.5 Write property test for tenant-scoped repository calls
    - File: `backend/tests/test_prop_tenant_scope.py`
    - **Property 8: Repository calls are tenant-scoped**
    - **Validates: Requirements 1.7, 8.2**

  - [x] 3.6 Write property test for registry uniqueness and lookup
    - File: `backend/tests/test_prop_registry.py`
    - **Property 9: Registry uniqueness and lookup**
    - **Validates: Requirements 1.3, 1.4**

  - [x] 3.7 Write property test for claim id determinism and overlap
    - File: `backend/tests/test_prop_claim_ids.py`
    - **Property 2: Claim ids are deterministic and cover overlap**
    - **Validates: Requirements 2.1, 2.8**

  - [x] 3.8 Write property test for claim exclusivity under concurrency
    - File: `backend/tests/test_prop_claim_exclusivity.py`
    - **Property 1: Claim exclusivity under concurrency**
    - **Validates: Requirements 2.1, 2.2, 2.8**

  - [x] 3.9 Write property test for booking failure cleanup
    - File: `backend/tests/test_prop_booking_failure.py`
    - **Property 3: Booking failure leaves no claims**
    - **Validates: Requirements 2.3, 2.4**

  - [x] 3.10 Write property test for cancel and stale ETag
    - File: `backend/tests/test_prop_cancel.py`
    - **Property 4: Cancel releases claims, stale ETag does not**
    - **Validates: Requirements 2.5, 2.6, 2.7**

- [x] 4. Migrate slot loader, auth, routers, and tests
  - [x] 4.1 Migrate slot_loader and admin auth
    - `backend/app/domain/slot_loader.py`: `slots_for(repos, ...)` using scoped `list` and `get` with `Cond`
    - `backend/app/auth/dependencies.py`: `get_current_admin` uses `Registry.find_user("oid")` then `("email")`; keep the 401/403 behavior
    - _Requirements: 1.7, 8.1, 8.3_

  - [x] 4.2 Migrate the public router
    - `backend/app/routers/public.py`: replace `get_db` with `get_repos`; tenant lookup through `Registry.find_tenant_by_slug` (404 on miss or invalid slug); service reads through scoped repos; `create_booking` through `BookingService` (`SlotTaken` to HTTP 409); remove the rival check
    - Keep request/response schemas and status codes unchanged
    - _Requirements: 2.1, 2.2, 8.1, 8.2_

  - [x] 4.3 Migrate the admin routers
    - `backend/app/routers/admin_bookings.py`, `admin_providers.py`, `admin_services.py`, `admin_availability.py`, `admin_tenant.py`
    - Use `repos.scoped(...)`, `list(where, order_by)`, `Cond("id","IN",ids)` for service names, `BookingService.cancel_booking` for cancel (`AlreadyCancelled` to HTTP 409), point reads for tenant tz, and ETag read-modify-replace for tenant update
    - _Requirements: 2.5, 2.6, 2.7, 8.1, 8.2, 8.3_

  - [x] 4.4 Rewrite test fixtures on Fake_Container
    - `backend/tests/conftest.py`: `fake_repos` fixture building `Repositories` from `Fake_Container` per spec, `app.dependency_overrides[get_repos]`, and `seed_*` helpers that use the codec; remove `AsyncMongoMockClient` and `create_indexes` usage
    - _Requirements: 3.6, 3.7_

  - [x] 4.5 Port existing tests and remove Motor/mongomock
    - Update every existing test under `backend/tests/` that uses `db`, `indexed_db`, or `db.<coll>.insert_one(...)` to the new fixtures and seed helpers (not `test_models_roundtrip.py`, done in 1.2)
    - Remove `motor` and `mongomock` from `backend/requirements.txt`; keep `pymongo` only for `bson`
    - Run the full backend suite and fix regressions
    - _Requirements: 1.6, 3.7, 8.1, 8.2, 8.3_

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Configuration and lifespan
  - [x] 6.1 Update settings
    - `backend/app/config.py`: replace `mongodb_uri` / `mongodb_db_name` with `COSMOS_ENDPOINT`, optional `COSMOS_KEY`, `COSMOS_DATABASE` (default `booking`); `FRONTEND_ORIGINS` comma-separated list with `FRONTEND_ORIGIN` as fallback
    - Update `backend/.env.example`
    - _Requirements: 1.8, 5.5, 5.6_

  - [x] 6.2 Update lifespan and CORS
    - `backend/app/db.py`: `build_repositories(settings)` creating one async `CosmosClient` (`DefaultAzureCredential` when `COSMOS_KEY` is empty) and container handles; close the client on shutdown
    - `backend/app/main.py`: lifespan creates repositories, runs one `read_item` health probe, and no longer creates indexes or containers; `CORSMiddleware` uses `FRONTEND_ORIGINS`
    - _Requirements: 1.1, 1.8, 5.6_

  - [x] 6.3 Add Cosmos helper scripts
    - `backend/scripts/init_cosmos.py` (create database and containers from `CONTAINER_SPECS` for the emulator/local use)
    - `backend/scripts/reindex_registry.py` (rebuild registry documents via `Registry.reindex()`)
    - _Requirements: 1.2, 1.3, 1.4_

  - [x] 6.4 Write unit tests for settings parsing
    - File: `backend/tests/test_config.py`
    - Cover `FRONTEND_ORIGINS` splitting and trimming, the `FRONTEND_ORIGIN` fallback, empty `COSMOS_KEY`, and database default
    - _Requirements: 1.8, 5.6_

  - [x] 6.5 Write unit tests for startup and no-Mongo dependency
    - File: `backend/tests/test_startup.py`
    - Cover CORS headers for each configured origin and a source scan asserting no `motor` or `mongomock` import in `backend/app` or `requirements.txt`
    - _Requirements: 1.6, 5.6_

- [x] 7. Landing page and routing
  - [x] 7.1 Add the routing classifier
    - Create `frontend/src/lib/routing.ts` with `classifyLocation` (`admin`, `booking`, `landing`, `other`)
    - Add `fast-check` to `frontend/package.json` devDependencies if absent
    - _Requirements: 4.1, 4.6, 4.7, 4.8_

  - [x] 7.2 Write property test for routing
    - File: `frontend/src/lib/routing.test.ts` (fast-check)
    - **Property 11: Landing and booking routing**
    - **Validates: Requirements 4.1, 4.6, 4.7, 4.8**

  - [x] 7.3 Build the landing page components
    - Create `frontend/src/pages/landing/` with `LandingPage.tsx`, `Hero.tsx`, `AuthButtons.tsx`, `PlaceholderNotice.tsx` (`role="status"`), `FeatureList.tsx`
    - `AuthButtons` holds local state only and imports no API client or MSAL; copy says the service is free and has no pricing, currency, plan, or payment text
    - _Requirements: 4.2, 4.3, 4.4, 4.5_

  - [x] 7.4 Wire routing into the app
    - `frontend/src/routes/publicRoutes.tsx`: `RootRoute` renders `LandingPage` when `classifyLocation` returns `landing`, otherwise the existing tenant flow
    - `frontend/src/App.tsx`: render the landing page without the narrow `max-w-screen-sm` wrapper; leave `/book/:slug` and `/admin` unchanged
    - _Requirements: 4.1, 4.6, 4.7, 4.8_

  - [x] 7.5 Write unit tests for the landing page
    - File: `frontend/src/pages/landing/LandingPage.test.tsx`
    - Cover headline, description, both buttons, placeholder message on click with no network call, "free" statement, absence of pricing text, and `/?t=slug` rendering the booking flow
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6_

- [x] 8. Bicep infrastructure
  - [x] 8.1 Cosmos module
    - `infra/modules/cosmos.bicep`: account (`disableLocalAuth: true`), SQL database `booking`, 7 containers with partition key `/tenant_id` and the unique key policies
    - _Requirements: 5.1, 1.2, 1.3, 1.4_

  - [x] 8.2 App Service module
    - `infra/modules/appservice.bicep`: Linux plan (B1 default), web app `PYTHON|3.11`, system-assigned identity, startup command `bash startup.sh`, app settings `COSMOS_ENDPOINT`, `COSMOS_DATABASE`, `FRONTEND_ORIGINS`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `SCM_DO_BUILD_DURING_DEPLOYMENT`; no secrets, no platform CORS
    - _Requirements: 5.2, 5.5, 5.6_

  - [x] 8.3 Static Web Apps module
    - `infra/modules/staticwebapp.bicep`: `Microsoft.Web/staticSites` with outputs for name and default hostname
    - _Requirements: 5.3_

  - [x] 8.4 RBAC module
    - `infra/modules/rbac.bicep`: Cosmos data-plane role assignment (Built-in Data Contributor) for the web app principal id
    - _Requirements: 5.5_

  - [x] 8.5 Custom domain module
    - `infra/modules/domain.bicep`: `Microsoft.Web/staticSites/customDomains` for `booking.onekarma.ai`
    - _Requirements: 6.1_

  - [x] 8.6 Main template and parameters
    - `infra/main.bicep` (params `location`, `namePrefix`, `customDomain`, `bindCustomDomain` default `false`, `entraTenantId`, `entraClientId`; module wiring and order; outputs `apiUrl`, `staticWebAppName`, `staticWebAppDefaultHostname`, `cosmosEndpoint`, `dnsRecords`) and `infra/main.bicepparam` with non-secret defaults
    - _Requirements: 5.4, 5.5, 5.6, 5.7, 6.1, 6.2_

  - [x] 8.7 Write smoke tests for Bicep and container specs
    - File: `backend/tests/test_bicep_consistency.py`
    - Assert every `CONTAINER_SPECS` entry and unique key appears in `cosmos.bicep` with `/tenant_id`, and that no secret literals appear in `infra/`; run `az bicep build infra/main.bicep` when the CLI is available (skip otherwise)
    - _Requirements: 5.1, 5.5_

- [x] 9. Deploy scripts and documentation
  - [x] 9.1 PowerShell deploy script
    - `scripts/deploy.ps1`: takes subscription id, resource group, region, prefix, and Entra ids as parameters; runs `az account set`, `az group create`, `az deployment group create`; supports `-BindCustomDomain`; prints the `dnsRecords` output
    - _Requirements: 5.4, 5.7, 6.2_

  - [x] 9.2 Bash deploy script
    - `scripts/deploy.sh` with the same parameters and behavior
    - _Requirements: 5.4, 5.7, 6.2_

  - [x] 9.3 Deployment guide
    - `docs/DEPLOYMENT.md`: az commands, parameters, outputs, creating the CNAME (and optional TXT) at the DNS provider manually, re-running with `bindCustomDomain=true` after DNS resolves, repeating when DNS is not yet resolvable, GitHub secrets and variables list, Entra redirect URI step
    - _Requirements: 5.7, 6.3, 6.4, 7.4_

- [x] 10. GitHub Actions
  - [x] 10.1 Deployment workflow
    - `.github/workflows/deploy.yml` on push to `main`: `test` job (pytest on Fake_Container); `deploy-backend` and `deploy-frontend` jobs with `needs: test`; OIDC `azure/login`, zip deploy with `azure/webapps-deploy`, frontend build with `VITE_API_BASE_URL` from `vars.API_BASE_URL`, `Azure/static-web-apps-deploy` with the token from secrets
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [x] 10.2 Write a workflow structure test
    - File: `backend/tests/test_workflow.py`
    - Parse the YAML and assert the `main` push trigger, `needs: test` on both deploy jobs, credentials only via `secrets.*`, and `VITE_API_BASE_URL` in the frontend build
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

- [x] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 12. Azure deployment and domain binding (manual / confirm steps)
  - [x] 12.1 [MANUAL] Confirm deployment inputs with the user
    - Ask the user for: Azure subscription id, region, resource group name, name prefix, Entra tenant id and client id, and confirmation that `booking.onekarma.ai` is the domain
    - Do not guess or default these values; do not proceed until the user confirms
    - _Requirements: 5.4_

  - [x] 12.2 [CONFIRM] Provision Azure resources
    - Confirm the target subscription with the user, then run `scripts/deploy.ps1` (or `deploy.sh`) with `bindCustomDomain=false`
    - Record the outputs: `apiUrl`, `staticWebAppName`, `staticWebAppDefaultHostname`, `cosmosEndpoint`, `dnsRecords`
    - _Requirements: 5.1, 5.2, 5.3, 5.7, 6.2_

  - [~] 12.3 [MANUAL] Configure GitHub secrets and variables
    - User creates the GitHub repository (if absent) and sets secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_STATIC_WEB_APPS_API_TOKEN` and variables `API_APP_NAME`, `API_BASE_URL`, `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_TENANT_ID`; also sets up the OIDC federated credential for the deploy identity
    - _Requirements: 7.3, 7.4_

  - [x] 12.4 [CONFIRM] Trigger the first deployment
    - With user confirmation, push to `main` and check that the `test`, `deploy-backend`, and `deploy-frontend` jobs succeed
    - _Requirements: 7.1, 7.2, 7.5_

  - [x] 12.5 [MANUAL] Create DNS records for booking.onekarma.ai
    - User creates the CNAME `booking` pointing to the Static Web Apps default hostname (and the TXT validation record if the provider requires it) at the `onekarma.ai` DNS provider; confirm with `nslookup booking.onekarma.ai`
    - _Requirements: 6.2, 6.3_

  - [x] 12.6 [CONFIRM] Bind the custom domain
    - After the user confirms DNS resolves, re-run the deploy script with `bindCustomDomain=true`; if binding fails because DNS has not propagated, wait and repeat
    - _Requirements: 6.1, 6.4_

  - [~] 12.7 [MANUAL] Add the Entra redirect URI
    - User adds `https://booking.onekarma.ai` as a SPA redirect URI on the Entra app registration
    - _Requirements: 4.8_

  - [~] 12.8 [CONFIRM] Verify the live deployment
    - Check with the user that `https://booking.onekarma.ai/` shows the landing page, `/?t=<slug>` and `/book/<slug>` load the booking flow, `/admin` requires sign-in, and the API answers from the custom domain origin without CORS errors
    - _Requirements: 4.1, 4.6, 4.7, 4.8, 5.6, 6.1_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Tasks marked **[MANUAL]** need the user to act outside the repository; tasks marked **[CONFIRM]** run commands only after explicit user confirmation.
- Each task references specific requirements for traceability.
- Checkpoints ensure incremental validation.
- Property tests validate the 11 correctness properties; unit and smoke tests cover examples, configuration, and IaC consistency.
- Tasks in the same wave touch disjoint files.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "7.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "7.2", "7.3", "8.1", "8.2", "8.3", "8.4", "8.5"] },
    { "id": 2, "tasks": ["1.3", "2.2", "2.3", "2.4", "3.1", "3.2", "3.3", "7.4", "7.5", "8.6"] },
    { "id": 3, "tasks": ["3.4", "6.1", "8.7", "9.1", "9.2", "10.1"] },
    { "id": 4, "tasks": ["3.5", "3.6", "3.7", "3.8", "3.9", "3.10", "4.1", "4.4", "6.3", "6.4", "9.3", "10.2"] },
    { "id": 5, "tasks": ["4.2", "4.3", "6.2"] },
    { "id": 6, "tasks": ["4.5", "6.5"] },
    { "id": 7, "tasks": ["12.1"] },
    { "id": 8, "tasks": ["12.2"] },
    { "id": 9, "tasks": ["12.3", "12.5", "12.7"] },
    { "id": 10, "tasks": ["12.4", "12.6"] },
    { "id": 11, "tasks": ["12.8"] }
  ]
}
```
