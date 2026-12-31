# public-500-hideprice Bugfix Design

## Overview

Two local symptoms: bare 500s on the public tenant and providers endpoints, and "Hide price" not persisting. The investigation (see `bugfix.md`) found that the hide-price code path is correct end to end in the current source (`ServiceIn` -> `Service` -> `codec.to_item` -> Cosmos -> `Service.from_document` -> `_public_duration_prices`) and that the running uvicorn process (started 00:12, no `--reload`) predates `DurationPriceIn.hide_price`; `extra="ignore"` made it drop the field silently. The public 500 could not be reproduced (current code and the running server both return 200 against live data, and every live doc parses), but the public routes have no protection against Cosmos/credential failures or odd stored values, and both end as an unlogged, bare 500.

Fix strategy, kept small:

1. Public reads never raise on odd stored values: tolerant field access with defaults and a warning log.
2. A single exception handler maps Cosmos/credential failures to a logged JSON 503.
3. Lock hide-price persistence with an end-to-end test and make the admin response echo it (already true; the test pins it).
4. Dev hygiene: document and default local runs to `uvicorn --reload` so the process cannot run stale code.

No change to `booking_outcome`, `payment_url` rules or the frontend redirect (verified, pinned by test).

## Glossary

- **Bug_Condition (C)**: a public read where Cosmos raises a non-not-found error or where a stored tenant/provider doc is missing `name`/`timezone` or has malformed `weekly_hours`; or a service save with `hide_price=true` on any duration row.
- **Property (P)**: public reads return 200 (tolerant) or a JSON 503, never a bare 500; saved `hide_price` is stored and publicly returned as `hide_price: true, price: null`.
- **Preservation**: all behavior for valid documents and for non-failing requests.
- **get_tenant** / **list_providers** in `backend/app/routers/public.py`: the two failing public endpoints.
- **Registry.find_tenant_by_slug** in `backend/app/repo/registry.py`: slug claim read plus tenant read; returns the raw decoded tenant dict.
- **_public_provider** in `public.py`: builds the provider card, calls `group_availability(doc.get("weekly_hours") or [])`.
- **DurationPriceIn.hide_price** in `backend/app/domain/models.py`: per-duration flag, default false.
- **Stale process**: a uvicorn started without `--reload` before the latest source edits.

## Bug Details

### Bug Condition

The bug manifests when a public read meets a failure the route does not handle, or when a service is saved through an API process whose loaded model lacks `hide_price`. The first leaves the client with `Internal Server Error` and the operator with nothing to diagnose. The second drops the field with no signal.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type PublicReadRequest OR ServiceSaveRequest
  OUTPUT: boolean

  IF input is PublicReadRequest THEN
    RETURN cosmosRaisesNonNotFound(input)
        OR tenantDoc(input).name IS MISSING
        OR tenantDoc(input).timezone IS MISSING
        OR providerDoc(input).weekly_hours IS MALFORMED
  ELSE
    RETURN EXISTS row IN input.body.duration_prices WHERE row.hide_price = true
  END IF
END FUNCTION
```

### Examples

- `GET /api/public/tenants/utopia-wellness-gifts` while `az login` has expired: `ClientAuthenticationError` escapes, client sees plain `Internal Server Error`. Expected: logged, `503 {"detail":"Service temporarily unavailable"}`.
- Tenant doc without `timezone`: `KeyError: 'timezone'` -> 500. Expected: 200 with `timezone: "UTC"`.
- Provider doc with `weekly_hours: [{"weekday": "x"}]`: `group_availability` raises -> 500. Expected: provider listed with `availability: []`.
- PUT service with `duration_prices[0].hide_price = true` against a stale process: 200, stored row has no `hide_price`. Expected (current source): stored `hide_price: true`, public row `{hide_price: true, price: null}`.
- Edge: tenant slug unknown -> 404 `Tenant not found` (unchanged).

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- 404 for unknown or malformed slug, provider or service.
- Public tenant response keys are exactly `name, tenant_slug, timezone, currency, theme, provider_label, logo_url`.
- Catalog allowlists (no `payment_url`, `tenant_id`, `schema_version`, `meeting_link`, `location`).
- `booking_outcome`: free -> confirmed; prepay with price > 0 -> pending plus `payment_url`; hidden price returns `price: null` in the booking response while the stored booking keeps the real price.
- Validation messages and 422 behavior of `ServiceIn`.
- `parse_or_skip` behavior in lists; `query_items` keyword usage (`test_cosmos_query_signature`).

**Scope:** Every request whose stored data is valid and where Cosmos succeeds is unaffected. 4xx and 422 responses are never converted to 503.

## Hypothesized Root Cause

1. **Stale API process (confirmed for hide price)**: process start 00:12:46, `models.py` edited 00:24, `public.py` 00:35, no `--reload`; OpenAPI of the running server has 0 `hide_price` occurrences; stored services have no `hide_price`. `_Request.extra="ignore"` hides the drop.
2. **Unhandled infrastructure error (most likely for the public 500)**: no handler for `ClientAuthenticationError`, `CosmosHttpResponseError`, or network errors; Starlette returns a bare 500. Fits "worked earlier today" if the Azure CLI token or Cosmos call failed transiently. Not proven: it cannot be reproduced now.
3. **Brittle direct indexing on stored data**: `tenant["name"]`, `tenant["timezone"]`, and raw `weekly_hours` into `group_availability`. Live docs are fine today, but any legacy or half-written doc turns into a 500.
4. **Refuted**: `Tenant`/`Provider`/`Service` model validators rejecting live values (all live docs parse), `codec` dropping `hide_price` (round trip keeps it), frontend not sending `hide_price` (it does), `provider_label`/`theme`/`logo_url` breaking the public tenant response (the route does not parse `Tenant`).

## Correctness Properties

Property 1: Bug Condition - Public reads never return a bare 500 and hide_price persists

_For any_ public tenant or provider read where Cosmos raises a non-not-found error, or the stored tenant/provider document is missing `name`/`timezone` or has malformed `weekly_hours`, the fixed handlers SHALL return either 200 with safe defaults or a JSON `503 {"detail": "Service temporarily unavailable"}`, never a plain-text 500; and _for any_ service save whose `duration_prices` rows carry `hide_price=true`, the stored item and the admin response SHALL carry `hide_price=true` on those rows and the public services response SHALL return `hide_price: true, price: null` for them.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

Property 2: Preservation - Valid data and non-failing requests are unchanged

_For any_ input where the bug condition does NOT hold (valid stored documents, successful Cosmos calls, or `hide_price` false/absent), the fixed code SHALL produce the same result as the original code, including the exact public tenant key set, catalog allowlists, 404/422 responses, booking outcome (free confirmed; prepay with price > 0 pending with `payment_url`), and hidden-price booking responses.

**Validates: Requirements 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8**

## Fix Implementation

### Changes Required

**File**: `backend/app/main.py`

**Function**: `create_app`

1. **Infrastructure error handler**: register exception handlers for `azure.core.exceptions.ClientAuthenticationError`, `azure.core.exceptions.ServiceRequestError`/`ServiceResponseError`, and `azure.cosmos.exceptions.CosmosHttpResponseError` (excluding `CosmosResourceNotFoundError` and `CosmosResourceExistsError`, which routes already handle; they are subclasses, so check `status_code` and re-raise/skip 404/409/412). Handler logs with `logger.exception` including `request.method` and `request.url.path` and returns `JSONResponse(503, {"detail": "Service temporarily unavailable"})`. `HTTPException` and `RequestValidationError` keep their default handlers.

**File**: `backend/app/routers/public.py`

**Functions**: `get_tenant`, `_public_provider`, `list_providers`

2. **Tolerant tenant response**: use `tenant.get("name") or tenant.get("tenant_slug")`, `tenant.get("timezone") or "UTC"`; keep the same key set and the existing defaults for `currency`, `theme`, `provider_label`, `logo_url`. Log a warning when a default is used.
3. **Tolerant provider card**: wrap `group_availability(...)` in a helper that returns `[]` and logs a warning on `Exception`; use `doc.get("name") or ""`.
4. **Timezone on slot routes**: use the same `UTC` fallback via a small `_tenant_timezone(tenant)` helper where `tenant["timezone"]` is read in `get_slots`, `get_available_dates`, `create_booking`; an invalid zone string keeps returning the existing error path.

**File**: `backend/app/routers/admin_services.py`, `backend/app/domain/models.py`

5. **hide_price persistence**: no source change expected (round trip verified). Add a regression test. If the exploration test finds a real drop, fix at the layer it names (model field, `codec`, or `update` merge) rather than in the route.
6. **Fail loudly on unknown row keys (optional, small)**: leave `extra="ignore"` (it is the tenant_id safety rule, Requirement 9.5), so no change; the stale-process cause is handled by item 7.

**File**: `docs/` (local run notes) and the local run instructions

7. **Dev hygiene**: document `.\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload` (run from `backend`) and "restart the API after pulling backend changes"; mention `az login` expiry as a cause of 503s. No runtime code.

**Frontend**: no change expected. `toServiceInput`/`fromService` already round-trip `hide_price`; `redirectToPaymentIfNeeded` already redirects on `payment_url`. Add a test only if the exploration suite finds a gap.

## Testing Strategy

### Validation Approach

First surface counterexamples on the unfixed code, then verify the fix and preservation. Tests use the existing in-memory fakes (`tests/conftest.py` `make_repos`/`make_client`, `tests/seed.py`) and `hypothesis`; no test touches live Cosmos.

### Exploratory Bug Condition Checking

**Goal**: Show the public routes turn odd data and infrastructure errors into bare 500s, and pin hide_price persistence.

**Test Plan**: Property tests in `backend/tests/test_prop_public_resilience.py` and `backend/tests/test_prop_hide_price_persist.py`. Run on UNFIXED code.

**Test Cases**:
1. **Cosmos failure -> 503**: monkeypatch `Registry.find_tenant_by_slug` (and the services container `query_items`) to raise `ClientAuthenticationError`, `CosmosHttpResponseError(status_code=429|500|503)`, `ServiceRequestError`; assert the status is 503 with JSON `{"detail": ...}` (will fail on unfixed code: the exception propagates / 500).
2. **Tenant missing fields**: generate tenant docs dropping `name` and/or `timezone`; assert GET tenant returns 200 with key set `{name, tenant_slug, timezone, currency, theme, provider_label, logo_url}` (will fail with `KeyError`).
3. **Malformed weekly hours**: generate provider docs with junk `weekly_hours` entries; assert providers list returns 200 and that provider has `availability == []` (may fail depending on `group_availability`).
4. **hide_price round trip**: generate 1-6 distinct durations from `{15,30,45,60,90,120}` with random price and `hide_price`; POST then PUT a service via the admin client; assert the stored Cosmos item rows carry the same `hide_price`, the admin response echoes it, and the public services response shows `price: null` iff hidden (expected to PASS on current source; it documents that the live symptom was the stale process).

**Expected Counterexamples**:
- Test cases 1 to 3 fail on unfixed code with an uncaught exception from the route (`KeyError: 'timezone'`, `ClientAuthenticationError`).
- Test case 4 passes; if it fails, the failing layer is the root cause to fix.

### Fix Checking

**Goal**: For all inputs where the bug condition holds, the fixed handlers return the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := handle_fixed(input)
  IF input is PublicReadRequest THEN
    ASSERT result.status IN {200, 503} AND result.status != 500 AND isJson(result.body)
  ELSE
    ASSERT storedItem(result).duration_prices[row].hide_price = true
       AND publicService(result).duration_prices[row] = {hide_price: true, price: null}
  END IF
END FOR
```

### Preservation Checking

**Goal**: For all inputs where the bug condition does NOT hold, the fixed code matches the original.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT handle_original(input) = handle_fixed(input)
END FOR
```

**Testing Approach**: Property-based, recording behavior on the unfixed code first. Existing suites already cover most of it (`test_prop_public_tenant_keys`, `test_prop_public_allowlist_v3`, `test_public_catalog_v2`, `test_public_hidden_price`, `test_booking_hidden_price`, `test_prop_booking_outcome`, `test_prop_legacy_skip`, `test_cosmos_query_signature`); the new preservation test adds randomized valid docs.

**Test Cases**:
1. **Valid public docs**: random valid tenant/provider/service docs give identical responses before and after.
2. **Unknown slug / ids**: still 404 with the same `detail`.
3. **Prepay outcome**: prepay + price > 0 + https link -> `pending` and `payment_url`; free -> `confirmed`, no `payment_url`.
4. **Validation**: invalid service bodies keep their 422 responses; 4xx is not mapped to 503.

### Unit Tests

- Exception handler: each mapped exception type yields 503 JSON and one log record; `HTTPException(404)` and `RequestValidationError` are untouched.
- `_public_provider` with junk `weekly_hours` returns `availability == []`.
- `get_tenant` with missing `timezone`/`name` returns defaults.
- Admin PUT with `hide_price` true then false persists each.

### Property-Based Tests

- Random duration/price/hide_price sets round trip through admin save and the public services response.
- Random tenant/provider docs with random missing or junk fields never produce a 5xx other than 503.
- Random valid docs: response unchanged by the fix.

### Integration Tests

- Admin saves hide price, then the public provider services response hides the price and the booking response returns `price: null, hide_price: true`.
- Prepay booking via the public route returns `pending` plus `payment_url`; frontend `redirectToPaymentIfNeeded` navigates to it (existing vitest).
- Local verification after restarting the API with `--reload` (final task).
