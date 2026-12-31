# Implementation Plan

Write the exploration and preservation tests BEFORE the fix, and run them on the UNFIXED code to understand the bug. Follow the observation-first method for preservation tests. Tests use the in-memory fakes only; nothing writes to live Cosmos.

- [x] 1. Write bug condition exploration test (public resilience)
  - **Property 1: Bug Condition** - Public reads never return a bare 500
  - **CRITICAL**: This test MUST FAIL on unfixed code. Failure confirms the bug. Do NOT fix the code or the test when it fails.
  - **GOAL**: Surface counterexamples that show public reads turning odd data or infrastructure errors into a bare 500
  - **Scoped PBT Approach**: scope to the concrete failing inputs: (a) `Registry.find_tenant_by_slug` / services `query_items` raising `ClientAuthenticationError`, `CosmosHttpResponseError(status_code in 429, 500, 503)`, `ServiceRequestError`; (b) tenant docs missing `name` and/or `timezone`; (c) provider docs with junk `weekly_hours`
  - Create `backend/tests/test_prop_public_resilience.py` using `make_repos`/`make_client` from `tests/conftest.py`, `tests/seed.py`, `hypothesis`
  - Assert from the design (isBugCondition, expectedBehavior): GET `/api/public/tenants/{slug}` and `/providers` return 200 with the exact tenant key set, or 503 with JSON `{"detail": "Service temporarily unavailable"}`; never plain-text 500 or an escaped exception (use `raise_server_exceptions=False` and `True` variants)
  - Run: `.\.venv\Scripts\python -m pytest tests/test_prop_public_resilience.py -q` from `backend`
  - **EXPECTED OUTCOME**: FAILS (`KeyError: 'timezone'`, uncaught `ClientAuthenticationError`)
  - Document counterexamples
  - _Requirements: 1.1, 1.2, 2.1, 2.2_

- [x] 2. Write bug condition exploration test (hide_price persistence)
  - **Property 1: Bug Condition** - hide_price persists end to end
  - **GOAL**: Pin that `hide_price` survives POST/PUT -> stored item -> admin response -> public services response; locates the failing layer if there is one
  - Create `backend/tests/test_prop_hide_price_persist.py`: generate 1 to 6 distinct durations from `{15, 30, 45, 60, 90, 120}`, price in `0..500` with 2 decimals, random `hide_price`; POST then PUT through the admin client (see `tests/test_admin_services_v2.py` for auth override setup)
  - Assert: stored item row `hide_price` equals the input; admin response echoes it; public provider services response has `price: null` and `hide_price: true` exactly for hidden rows
  - Run on UNFIXED code
  - **EXPECTED OUTCOME**: likely PASSES, because the investigation showed the current source persists `hide_price` and the live symptom came from a stale uvicorn (started 00:12, before `hide_price` existed). Record the result with `update_pbt_status` ("unexpected_pass" is the expected note). If it FAILS, the failing layer is the root cause and task 4.2 fixes it there
  - _Requirements: 1.3, 1.4, 2.3, 2.4_

- [x] 3. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Valid data and non-failing requests are unchanged
  - **IMPORTANT**: Follow observation-first methodology. Observe the unfixed outputs first, then assert them
  - Observe on UNFIXED code: public tenant key set and values for valid docs; providers list and provider services allowlists; 404 for unknown slug/provider/service; `hide_price` false/absent stores `false` and shows the price; free booking -> `confirmed` with no `payment_url`; prepay with price > 0 and https link -> `pending` with `payment_url`; hidden-price booking response `price: null`, `hide_price: true` while the stored booking keeps the real price; invalid service bodies keep their 422 detail
  - Create `backend/tests/test_prop_public_preservation.py` with property tests over random valid tenant/provider/service docs and bookings capturing those observations; reuse existing helpers from `tests/seed.py`
  - Run: `.\.venv\Scripts\python -m pytest tests/test_prop_public_preservation.py -q` and the existing suites `test_prop_public_tenant_keys.py test_prop_public_allowlist_v3.py test_public_catalog_v2.py test_public_hidden_price.py test_booking_hidden_price.py test_prop_booking_outcome.py test_prop_legacy_skip.py test_cosmos_query_signature.py`
  - **EXPECTED OUTCOME**: PASS on unfixed code
  - _Requirements: 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_

- [x] 4. Fix public 500 and hide_price persistence

  - [x] 4.1 Add infrastructure error handler and tolerant public reads
    - `backend/app/main.py` `create_app`: register handlers for `ClientAuthenticationError`, `ServiceRequestError`, `ServiceResponseError`, and `CosmosHttpResponseError` (status codes other than 404/409/412 only; re-raise those so existing route handling is untouched). Log with `logger.exception` including method and path. Return `JSONResponse(status_code=503, content={"detail": "Service temporarily unavailable"})`
    - `backend/app/routers/public.py`: `get_tenant` uses `tenant.get("name") or tenant["tenant_slug"]` and `tenant.get("timezone") or "UTC"`; keep the key set. Add `_safe_availability(doc)` that returns `[]` and logs a warning when `group_availability` raises; use it in `_public_provider`. Add `_tenant_timezone(tenant)` used where `tenant["timezone"]` is read in slots, available-dates and booking creation
    - Do not change `booking_outcome`, `payment_url` rules, `parse_or_skip`, or the `query_items` keyword form
    - _Bug_Condition: isBugCondition(input) where cosmosRaisesNonNotFound OR tenant name/timezone missing OR provider weekly_hours malformed_
    - _Expected_Behavior: status IN {200, 503}, JSON body, never bare 500 (design Property 1)_
    - _Preservation: valid docs and 4xx/422 responses unchanged (design Property 2)_
    - _Requirements: 2.1, 2.2, 3.1, 3.2, 3.3, 3.7, 3.8_

  - [x] 4.2 Fix hide_price persistence if task 2 found a drop
    - Apply the fix at the layer task 2 names (`DurationPriceIn`/`Service` model, `codec`, or `TenantScopedRepository.update` merge). If task 2 passed, make no source change here; keep the test as the regression guard
    - _Bug_Condition: isBugCondition(input) where any duration row has hide_price = true_
    - _Expected_Behavior: stored, echoed and publicly returned as hide_price true with price null_
    - _Requirements: 2.3, 2.4, 3.4_

  - [x] 4.3 Add prepay regression test and local-run notes
    - Add a test (extend `tests/test_booking_creation.py` or a new `tests/test_prepay_redirect_data.py`) asserting prepay + price > 0 + https link returns 201, `status == "pending"` and `payment_url == link`; and a vitest check that `redirectToPaymentIfNeeded` navigates when `payment_url` is set (extend the existing paymentRedirect test if present)
    - Document in `docs/DEPLOYMENT.md` (local section) running the API from `backend` as `.\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload`, restarting it after backend changes, and that an expired `az login` now yields a logged 503
    - _Requirements: 2.5, 3.5_

  - [x] 4.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Public reads never return a bare 500; hide_price persists
    - **IMPORTANT**: Re-run the SAME tests from tasks 1 and 2. Do NOT write new tests
    - **EXPECTED OUTCOME**: both PASS
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [x] 4.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Valid data and non-failing requests are unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 3. Do NOT write new tests
    - **EXPECTED OUTCOME**: PASS, no regressions
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_

- [x] 5. Checkpoint - Ensure all tests pass
  - Backend, from `d:\KIRO\booking\backend`: `.\.venv\Scripts\python -m pytest -q`
  - Frontend, from `d:\KIRO\booking\frontend`: `npx tsc --noEmit`, `npx vitest --run`, `npm run build`
  - Ask the user if questions arise

- [~] 6. User re-check locally after restarting the API
  - Stop the running uvicorn (PID 48204 / 30604) and start a fresh one from `backend` with `az login` current: `.\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload` (run it manually in a terminal; do not run it from the agent)
  - Check `GET http://localhost:8000/api/public/tenants/utopia-wellness-gifts` and `.../providers` return 200; if you see 503, run `az login` and retry, and check the uvicorn log for the one logged exception
  - Open `http://localhost:8000/openapi.json` and confirm `hide_price` appears
  - In the admin service form tick "Hide price" on a duration, save, reload the form (box still ticked), then open the public provider page (price shows "Price on request")
  - Set a service to Prepay with an https payment link, book a slot as a customer: the browser redirects to the payment link, and the booking in admin shows status `pending`
  - If anything still fails, send the uvicorn log lines around the failing request

## Notes

- Remember: write and run exploration tests on UNFIXED code first, then implement the fix.
- Task 2 is expected to pass on unfixed code; the live "hide price not saving" symptom came from the stale API process, and the test guards against a real drop returning.
- Tasks 1, 2 and 3 only add new test files, so they can run together.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1", "2", "3"] },
    { "id": 1, "tasks": ["4.1", "4.2"] },
    { "id": 2, "tasks": ["4.3"] },
    { "id": 3, "tasks": ["4.4", "4.5"] },
    { "id": 4, "tasks": ["5"] },
    { "id": 5, "tasks": ["6"] }
  ]
}
```
