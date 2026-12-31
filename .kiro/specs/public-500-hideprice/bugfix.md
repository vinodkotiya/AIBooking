# Bugfix Requirements Document

## Introduction

On the local setup (uvicorn on `http://localhost:8000` against the live Cosmos account `onekarma-booking-cos-qopmjjxzy755e`, Vite on `:5173`) the user reported three things:

1. `GET /api/public/tenants/utopia-wellness-gifts` and `.../providers` returned `500 Internal Server Error` (body length 21). It had worked earlier the same day.
2. The admin service form "Hide price" checkbox did not persist, so prices kept showing publicly.
3. The user expects a prepay booking to end with a redirect to the payment link and a `pending` status.

### Investigation findings (read-only against live data, nothing written)

| Check | Result |
|---|---|
| In-process `TestClient(app.main.app)` (with lifespan) against live Cosmos: tenant and providers endpoints | Both return **200** with current code. No traceback to capture. |
| Live tenant doc `6b34bd516fecc87ea66b2ccd` parsed with `Tenant.from_document` | Parses. Values: `theme=warm`, `provider_label="Psychic reader"`, `currency=CAD`; no `logo_url` key. |
| All 4 docs in that partition (2 providers, 2 services) parsed with `Provider` / `Service` | All parse. No `contact_email`/`contact_phone` or `hide_price` keys stored (defaults apply). |
| Running API on :8000 right now (`GET` tenant, providers, provider services) | All return **200**. |
| Running API process | `uvicorn app.main:app --port 8000` (PID 48204/30604), started **00:12:46**, without `--reload`. `app/domain/models.py` and `admin_providers.py` were last edited at **00:24** and `routers/public.py` at **00:35**. The process runs code older than the files on disk. |
| Running API OpenAPI schema | Contains **zero** occurrences of `hide_price`. Public services response is `{"duration_minutes":30,"price":"78"}` with no `hide_price` key. |
| Admin PUT/POST path replayed offline: `ServiceIn` with `hide_price=true` -> `Service(**body.model_dump())` -> `model_dump(by_alias=True)` -> `codec.to_item` -> `Service.from_document` | `hide_price: True` survives every step. Current source does not drop it. |
| Frontend `ProviderDetail.tsx` `toServiceInput` / `fromService`, `adminServices.ts` `DurationPrice` | Send and read `hide_price` correctly. |
| Prepay flow: `booking_outcome("prepay", price>0, url)` returns `("pending", url)`; `create_booking` returns `payment_url`; `redirectToPaymentIfNeeded` calls `window.location.assign(payment_url)` | Already implemented. |

### Root causes

**Symptom 2 (hide price not saved): stale API process, not a source bug.** The API on :8000 was started before `DurationPriceIn.hide_price` existed in its loaded code. `_Request` uses `extra="ignore"`, so the old model silently discards `hide_price` from the PUT/POST body. The stored service docs confirm it: no `hide_price` key exists in either service. The public response from the running server also lacks `hide_price`. Restarting uvicorn (or running it with `--reload`) picks up the code that persists it. Nothing in the source prevents this class of silent drop from recurring, and nothing tells the admin that the field was ignored.

**Symptom 1 (public 500): not reproducible with current code or data, so the exact trigger is unconfirmed.** What the investigation did establish:

- The 500 body is Starlette's generic "Internal Server Error", i.e. an unhandled exception escaped a route. The public routes have no error handling around Cosmos calls (`registry_lookup.find_tenant_by_slug` does two point reads and only catches `CosmosResourceNotFoundError`). Any other failure surfaces as a bare 500 with no JSON body and no application log line: an expired `az login` token (`ClientAuthenticationError` from `DefaultAzureCredential`), a transient Cosmos 429/503, or a network error.
- `GET /api/public/tenants/{slug}` indexes `tenant["name"]`, `tenant["timezone"]` directly and `_public_provider` passes raw `weekly_hours` to `group_availability`. A tenant or provider doc with a missing or malformed value raises `KeyError` or a similar error, which is also a bare 500. Today's live docs do not trigger this.
- The user's process was started at 00:12 and ran code that was edited afterwards, and the user was editing tenant fields (theme, provider label) in the same period, so the process and data were out of step. Whether that produced the 500 cannot be shown, because the same process returns 200 now.

The fix therefore covers what is provable: public reads must tolerate odd stored values, and infrastructure failures must become a logged, structured 503 instead of a bare 500, so the next occurrence is diagnosable from one log line.

**Symptom 3 (prepay redirect): verified, no defect.** No code change is needed. A regression test pins it.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN a public tenant or provider read hits a Cosmos or credential failure (expired `az login`, throttling, network error) THEN the system returns a bare `500 Internal Server Error` (plain text, 21 bytes) with no application log entry and no JSON error body.

1.2 WHEN a stored tenant document lacks `name` or `timezone`, or a stored provider document has malformed `weekly_hours`, THEN the public tenant or providers endpoint raises `KeyError` (or a similar error) and returns a bare 500 instead of a usable response.

1.3 WHEN the admin saves a service with "Hide price" checked and the running API was started before `DurationPriceIn.hide_price` was added THEN the system silently ignores `hide_price`, returns 200, and the stored service has no `hide_price`, so the public price keeps showing.

1.4 WHEN a service create or update request body contains a `hide_price` key inside `duration_prices` THEN nothing verifies end to end (API -> Cosmos item -> public response) that the value is stored and returned, so a silent drop goes unnoticed.

### Expected Behavior (Correct)

2.1 WHEN a public tenant or provider read hits a Cosmos or credential failure THEN the system SHALL log the exception once with the request path and return `503` with a JSON body `{"detail": "Service temporarily unavailable"}`, never a bare 500.

2.2 WHEN a stored tenant document lacks `name` or `timezone`, or a stored provider document has malformed `weekly_hours`, THEN the system SHALL return 200 using safe defaults (`name` falls back to the slug, `timezone` to `UTC`, malformed weekly hours to an empty availability list) and log a warning, and SHALL NOT raise.

2.3 WHEN the admin saves a service with `hide_price=true` on a duration row THEN the system SHALL store `hide_price=true` on that row, return it in the admin response, and the public services endpoint SHALL return `hide_price: true` with `price: null` for that row.

2.4 WHEN a service create or update succeeds THEN the admin response SHALL echo `hide_price` for every duration row, so the form can show what was stored, and a backend test SHALL cover the PUT -> stored item -> public response round trip.

2.5 WHEN a prepay service with price greater than zero and a payment link is booked THEN the system SHALL keep returning status `pending` and the `payment_url`, and the frontend SHALL keep redirecting to it (verified behavior, pinned by a regression test).

### Unchanged Behavior (Regression Prevention)

3.1 WHEN the tenant slug does not exist or is malformed THEN the system SHALL CONTINUE TO return 404 `Tenant not found`.

3.2 WHEN stored documents are valid THEN the public tenant response SHALL CONTINUE TO contain exactly the keys `name, tenant_slug, timezone, currency, theme, provider_label, logo_url` with the same values.

3.3 WHEN stored provider and service documents are valid THEN the providers list, provider services, slots and available-dates endpoints SHALL CONTINUE TO return the same data, and `payment_url`, `tenant_id`, `schema_version`, `meeting_link` and `location` SHALL CONTINUE TO be absent from the catalog.

3.4 WHEN `hide_price` is false or absent THEN the system SHALL CONTINUE TO store the row with `hide_price=false` and show the price publicly.

3.5 WHEN a booking is created for a free service, or a prepay service with price 0 THEN the system SHALL CONTINUE TO return `confirmed` and no `payment_url`; for a hidden-price option the booking response SHALL CONTINUE TO return `price: null` and `hide_price: true` while the stored booking keeps the real price.

3.6 WHEN a service body is invalid (duplicate duration, prepay without https link, and so on) THEN the system SHALL CONTINUE TO return 422 with the same messages.

3.7 WHEN a document fails to parse in admin or catalog lists THEN the system SHALL CONTINUE TO skip it via `parse_or_skip`.

3.8 WHEN a request does not involve a Cosmos or credential failure THEN `/api/health` and all admin, auth and `/me` routes SHALL CONTINUE TO behave as before; `HTTPException` (4xx) and validation (422) responses SHALL NOT be converted to 503.
